<h1 align="center">🧩 matrix-checker</h1>

<p align="center">
  <b>Fast, reliable username availability scanner for Matrix.org</b><br>
  <i>Feed it a wordlist — get back which handles are free to register.</i>
</p>

<p align="center">
  <img alt="Python" src="https://img.shields.io/badge/python-3.9%2B-blue?logo=python&logoColor=white">
  <img alt="Async" src="https://img.shields.io/badge/async-aiohttp-green">
  <img alt="License" src="https://img.shields.io/badge/license-MIT-lightgrey">
  <img alt="Platform" src="https://img.shields.io/badge/platform-linux%20%7C%20macOS%20%7C%20windows-informational">
</p>

---

## ✨ Why this exists

Every naive "is this Matrix username taken?" script hits
`GET /_matrix/client/v3/profile/@name:matrix.org` and calls it a day.
**That method lies.** On `matrix.org`, auth is delegated to the
**Matrix Authentication Service (MAS)** — so tons of *existing* accounts still
return `No row found (profiles)` and get reported as "free" (e.g. `void`,
`ghost`, `zero`, `hex`, `cipher`).

`matrix-checker` talks to the **real source of truth**: it replays the MAS
registration form validation. The result is a clean **TAKEN / FREE** verdict
with zero false positives — and **it never creates an account**.

## 🔬 How it works

```
1. GET  <issuer>/register/password     → grab session cookie + CSRF token
2. POST <issuer>/register/password     → username + INTENTIONALLY mismatched
                                          password (password != confirm)
   ├─ form always fails  → no account is ever created
   └─ MAS still validates the username and answers:
        "This username is already taken"  → TAKEN
        (no such error)                   → FREE
```

The MAS endpoint is auto-discovered from
`/_matrix/client/v1/auth_metadata`, so it also works on other homeservers
that delegate to a MAS instance.

## 🚀 Install

```bash
git clone https://github.com/Miro-sh/matrix-checker.git
cd matrix-checker
pip install -r requirements.txt
```

## ⚡ Usage

```bash
# check a list (one username per line)
python3 matrix_scan.py -i wordlists/pokemon.txt

# tune concurrency, save the free ones
python3 matrix_scan.py -i input.txt -c 4 -o available.txt

# target another homeserver that uses MAS
python3 matrix_scan.py -s https://example.org -i input.txt
```

### Options

| Flag | Default | Description |
|------|---------|-------------|
| `-i, --input` | `input.txt` | Input file, one username per line |
| `-s, --homeserver` | `https://matrix.org` | Homeserver base URL |
| `-c, --concurrency` | `3` | Parallel requests |
| `-t, --timeout` | `20` | Per-request timeout (seconds) |
| `-o, --available-out` | `available.txt` | Where to write the FREE usernames |

Input is forgiving: blank lines and `#` comments are skipped, duplicates are
de-duplicated, and `@user:matrix.org` is normalized to `user`.

## 📟 Example output

```
[*] MAS register endpoint : https://account.matrix.org/register/password
[*] 7 pseudos a verifier | concurrence 2

[+] zzq9x7k2vplm4random      FREE
[-] ghost                    TAKEN
[-] cipher                   TAKEN
[-] void                     TAKEN
[+] qwlkjzxcv8827aa          FREE

[*] Termine en 0.3s
    Libres    : 2
    Pris      : 5
    Invalides : 0
    Erreurs   : 0
```

Legend: `+` free · `-` taken · `x` invalid localpart · `!` error.

## 📚 Wordlists

Ready-to-use themed lists live in [`wordlists/`](wordlists/):

| File | Theme |
|------|-------|
| `attacks.txt` | Web/network attack techniques |
| `bugbounty.txt` | Bug bounty tooling & jargon |
| `pokemon.txt` | Stylish French Pokémon names |
| `pays.txt` | Country names (FR) |
| `nouns_en.txt` | Common English nouns |
| `nouns_fr.txt` | Common French nouns |

Combine them easily:

```bash
cat wordlists/*.txt > input.txt
python3 matrix_scan.py -i input.txt -o available.txt
```

## 🧠 Notes & limits

- **Be gentle.** Keep concurrency modest (3–5). The MAS may rate-limit bursts;
  the scanner respects `429` and backs off automatically.
- Only **lowercase** localparts matching Matrix grammar
  `[a-z0-9._=/+-]` are queried; anything else is flagged `INVALID`.
- No credentials, no account creation, no data written server-side — the
  registration attempt is deliberately invalid.

## ⚖️ Disclaimer

This tool is for checking the **availability of your own desired usernames**.
Use it responsibly and within Matrix.org's terms of service. The authors are
not responsible for misuse.

## 📄 License

[MIT](LICENSE) © Miro
