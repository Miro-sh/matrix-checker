# matrix-checker

A username availability scanner for Matrix.org. Give it a list of names, one per
line, and it tells you which ones are still free to register.

## Why not just use /profile

Most scripts check a Matrix username by calling
`GET /_matrix/client/v3/profile/@name:matrix.org`. On matrix.org that check is
wrong a lot of the time. Authentication there is handled by the Matrix
Authentication Service (MAS), and many accounts that already exist still return
`No row found (profiles)` from the profile endpoint. Names like `void`, `ghost`,
`zero`, `hex`, and `cipher` all read as "free" that way, even though they are
taken.

matrix-checker asks the component that actually owns the accounts. It replays the
username validation step of the MAS registration form and reads the answer. There
are no false positives from the profile trick, and it never creates an account.

## How it works

1. `GET <issuer>/register/password` to get a session cookie and a CSRF token.
2. `POST <issuer>/register/password` with the username and a password that does
   not match its confirmation field.

The mismatched password makes the form fail every time, so registration never
completes. The server still validates the username first and returns
"This username is already taken" when the name is in use. No such message means
the name is free.

The MAS endpoint is read from `/_matrix/client/v1/auth_metadata`, so the same
approach works on other homeservers that delegate to a MAS instance.

## Install

```bash
git clone https://github.com/Miro-sh/matrix-checker.git
cd matrix-checker
pip install -r requirements.txt
```

## Usage

```bash
# check a list, one username per line
python3 matrix_scan.py -i wordlists/pokemon.txt

# raise concurrency and save the free names
python3 matrix_scan.py -i input.txt -c 4 -o available.txt

# point at another homeserver that uses MAS
python3 matrix_scan.py -s https://example.org -i input.txt
```

### Options

| Flag | Default | Description |
|------|---------|-------------|
| `-i, --input` | `input.txt` | Input file, one username per line |
| `-s, --homeserver` | `https://matrix.org` | Homeserver base URL |
| `-c, --concurrency` | `3` | Parallel requests |
| `-t, --timeout` | `20` | Per-request timeout in seconds |
| `-o, --available-out` | `available.txt` | Where to write the free usernames |

Blank lines and lines starting with `#` are skipped, duplicates are removed, and
`@user:matrix.org` is reduced to `user` before checking.

## Example output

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

The prefix on each line is `+` for free, `-` for taken, `x` for an invalid
localpart, and `!` for an error.

## Wordlists

The `wordlists/` folder has a few themed lists you can use as input.

| File | Theme |
|------|-------|
| `attacks.txt` | Web and network attack techniques |
| `bugbounty.txt` | Bug bounty tooling and jargon |
| `pokemon.txt` | French Pokémon names |
| `pays.txt` | Country names in French |
| `nouns_en.txt` | Common English nouns |
| `nouns_fr.txt` | Common French nouns |

Combine them into one file first if you want:

```bash
cat wordlists/*.txt > input.txt
python3 matrix_scan.py -i input.txt -o available.txt
```

## Notes and limits

Keep concurrency low, around 3 to 5. The MAS rate-limits bursts, and the scanner
backs off on a `429` and retries. Only lowercase localparts that match the Matrix
grammar `[a-z0-9._=/+-]` are queried; anything else is marked `INVALID`. Nothing
is written on the server side, because the registration attempt is invalid on
purpose.

## Disclaimer

Use this to check names you want to register yourself, and stay within
matrix.org's terms of service.

## License

MIT. See [LICENSE](LICENSE).
