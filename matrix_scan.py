#!/usr/bin/env python3
"""
Matrix.org username availability scanner (methode fiable via MAS).

Lit un fichier texte (une ligne = un pseudo) et determine si le pseudo est
libre ou deja pris sur matrix.org.

Pourquoi pas /profile ? Sur matrix.org l'auth est deleguee au MAS
(Matrix Authentication Service, account.matrix.org). Beaucoup de comptes
existants renvoient quand meme "No row found (profiles)" sur l'endpoint
/profile -> faux positifs (ex: void, ghost, zero).

Methode fiable : on rejoue la VALIDATION du formulaire d'inscription du MAS.
    1. GET  <issuer>/register/password       -> recupere cookie + jeton CSRF
    2. POST <issuer>/register/password       -> avec username + mots de passe
       volontairement NON concordants (password != password_confirm).
       -> le formulaire echoue toujours (aucun compte cree),
          MAIS le MAS valide quand meme le username et renvoie
          "This username is already taken" si le pseudo est pris.

Sortie par pseudo : TAKEN / FREE / INVALID / ERROR.
Aucun compte n'est jamais cree (mot de passe volontairement invalide).
"""

import argparse
import asyncio
import re
import sys
import time
from pathlib import Path

import aiohttp

DEFAULT_HOMESERVER = "https://matrix.org"

# Grammaire des localparts autorises par la spec Matrix
VALID_LOCALPART = re.compile(r"^[a-z0-9._=/+-]+$")

# Marqueurs dans la reponse HTML du MAS
TAKEN_MARKER = "already taken"
INVALID_MARKERS = ("can only contain", "invalid username", "too short", "too long", "reserved")
CSRF_RE = re.compile(r'name="csrf"\s+value="([^"]+)"')

# Statuts internes
FREE = "FREE"
TAKEN = "TAKEN"
INVALID = "INVALID"
ERROR = "ERROR"


def load_usernames(path: Path) -> list[str]:
    seen = set()
    out = []
    for raw in path.read_text(encoding="utf-8", errors="replace").splitlines():
        name = raw.strip()
        if not name or name.startswith("#"):
            continue
        if name.startswith("@"):
            name = name[1:]
        if ":" in name:
            name = name.split(":", 1)[0]
        name = name.lower()
        if name in seen:
            continue
        seen.add(name)
        out.append(name)
    return out


async def discover_register_url(session: aiohttp.ClientSession, homeserver: str) -> str:
    """Trouve l'URL du MAS via auth_metadata, renvoie <issuer>/register/password."""
    url = homeserver.rstrip("/") + "/_matrix/client/v1/auth_metadata"
    try:
        async with session.get(url) as resp:
            data = await resp.json(content_type=None)
            issuer = data.get("issuer", "").rstrip("/")
            if issuer:
                return issuer + "/register/password"
    except Exception:
        pass
    # fallback matrix.org
    return "https://account.matrix.org/register/password"


async def fetch_csrf(session: aiohttp.ClientSession, register_url: str) -> str | None:
    async with session.get(register_url) as resp:
        html = await resp.text()
    m = CSRF_RE.search(html)
    return m.group(1) if m else None


async def check_one(
    session: aiohttp.ClientSession,
    register_url: str,
    csrf_box: dict,
    username: str,
    sem: asyncio.Semaphore,
    max_retries: int = 4,
) -> tuple[str, str, str]:
    """Retourne (username, statut, detail). Ne cree jamais de compte."""
    if not VALID_LOCALPART.match(username):
        return username, INVALID, "caracteres non autorises"

    attempt = 0
    while True:
        attempt += 1
        # mots de passe volontairement differents -> l'inscription echoue toujours
        form = {
            "csrf": csrf_box["token"],
            "username": username,
            "password": "x",
            "password_confirm": "y",
            "email": "",
        }
        try:
            async with sem:
                async with session.post(register_url, data=form) as resp:
                    if resp.status == 429:
                        if attempt > max_retries:
                            return username, ERROR, "rate limited"
                        await asyncio.sleep(2.0 * attempt)
                        continue
                    html = (await resp.text()).lower()

            # jeton CSRF invalide/expire -> on le renouvelle et on retente
            if "csrf" in html and TAKEN_MARKER not in html and 'name="username"' not in html:
                if attempt > max_retries:
                    return username, ERROR, "csrf invalide"
                new = await fetch_csrf(session, register_url)
                if new:
                    csrf_box["token"] = new
                continue

            if TAKEN_MARKER in html:
                return username, TAKEN, ""
            if any(m in html for m in INVALID_MARKERS):
                return username, INVALID, "refuse par le serveur"
            # formulaire renvoye sans erreur de username -> libre
            if 'name="username"' in html:
                return username, FREE, ""
            return username, ERROR, f"reponse inattendue ({resp.status})"

        except (aiohttp.ClientError, asyncio.TimeoutError) as e:
            if attempt > max_retries:
                return username, ERROR, f"network: {e}"
            await asyncio.sleep(1.0 * attempt)


async def run(args) -> int:
    infile = Path(args.input)
    if not infile.exists():
        print(f"[!] Fichier introuvable : {infile}", file=sys.stderr)
        return 1

    usernames = load_usernames(infile)
    if not usernames:
        print("[!] Aucun pseudo a verifier.", file=sys.stderr)
        return 1

    timeout = aiohttp.ClientTimeout(total=args.timeout)
    headers = {"User-Agent": "Mozilla/5.0 matrix-scan/2.0"}
    connector = aiohttp.TCPConnector(limit=args.concurrency)
    jar = aiohttp.CookieJar()

    results: dict[str, list[str]] = {FREE: [], TAKEN: [], INVALID: [], ERROR: []}
    start = time.time()

    async with aiohttp.ClientSession(
        timeout=timeout, headers=headers, connector=connector, cookie_jar=jar
    ) as session:
        register_url = await discover_register_url(session, args.homeserver)
        print(f"[*] MAS register endpoint : {register_url}")
        csrf = await fetch_csrf(session, register_url)
        if not csrf:
            print("[!] Impossible de recuperer le jeton CSRF.", file=sys.stderr)
            return 1
        csrf_box = {"token": csrf}

        print(f"[*] {len(usernames)} pseudos a verifier | concurrence {args.concurrency}\n")
        sem = asyncio.Semaphore(args.concurrency)
        tasks = [check_one(session, register_url, csrf_box, u, sem) for u in usernames]
        for coro in asyncio.as_completed(tasks):
            username, status, detail = await coro
            results[status].append(username)
            symbol = {FREE: "+", TAKEN: "-", INVALID: "x", ERROR: "!"}[status]
            line = f"[{symbol}] {username:<24} {status}"
            if detail:
                line += f"  ({detail})"
            print(line)

    elapsed = time.time() - start
    print(f"\n[*] Termine en {elapsed:.1f}s")
    print(f"    Libres    : {len(results[FREE])}")
    print(f"    Pris      : {len(results[TAKEN])}")
    print(f"    Invalides : {len(results[INVALID])}")
    print(f"    Erreurs   : {len(results[ERROR])}")

    if args.available_out and results[FREE]:
        Path(args.available_out).write_text("\n".join(results[FREE]) + "\n", encoding="utf-8")
        print(f"\n[*] Pseudos libres ecrits dans {args.available_out}")

    return 0


def main():
    p = argparse.ArgumentParser(description="Scanner de disponibilite de pseudos Matrix.org (via MAS)")
    p.add_argument("-i", "--input", default="input.txt", help="Fichier d'entree (defaut: input.txt)")
    p.add_argument("-s", "--homeserver", default=DEFAULT_HOMESERVER, help="Homeserver (defaut: https://matrix.org)")
    p.add_argument("-c", "--concurrency", type=int, default=3, help="Requetes paralleles (defaut: 3)")
    p.add_argument("-t", "--timeout", type=float, default=20.0, help="Timeout par requete en s (defaut: 20)")
    p.add_argument("-o", "--available-out", default="available.txt", help="Fichier de sortie des pseudos libres")
    args = p.parse_args()

    try:
        rc = asyncio.run(run(args))
    except KeyboardInterrupt:
        print("\n[!] Interrompu.", file=sys.stderr)
        rc = 130
    sys.exit(rc)


if __name__ == "__main__":
    main()
