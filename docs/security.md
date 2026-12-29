# Security and privacy

Aheadline reads text from hundreds of strangers, all day, on a computer in your home. So it is built as if one of them were hostile.

To report a hole, see [SECURITY.md](../SECURITY.md).

## What is protected, and how

| Against | How |
|---|---|
| **A hole in the program itself** | The service runs locked in by systemd: no administrator rights and no way to get any, no other files of yours, no devices, no system settings, only its own folder and the internet. `systemd-analyze security aheadline` shows the details |
| **Somebody in your network who wants to read** | Every address but the sign-in needs a session. Encryption can be switched on; compare the fingerprint of the certificate once |
| **Guessing the password** | Stored only as a slow hash (scrypt, as OWASP recommends). Wrong attempts make the next one wait, one attempt is checked at a time, and very common passwords are refused |
| **Stolen session files** | Only fingerprints are stored. Sessions end on the server when you sign out, after 30 days without a visit, and after 180 days in any case. The list with "end" is under Settings, Password and access |
| **Forged requests from other sites** | Cookies with `SameSite=Strict` and `HttpOnly`, a header of its own for every POST, and a check where a request comes from |
| **Headlines that contain code** | Text is only ever shown as text. The browser is told to run nothing but the page's own scripts (`Content-Security-Policy` with `default-src 'none'`) and to refuse anything that turns text into code (Trusted Types) |
| **Sites that send too much** | A limit after unpacking and a time limit for every answer. Large answers are read in a process without keys, database or network |
| **Sites that redirect** | No redirect leads to an address in your own network |
| **Headlines that give orders to a language model** | The model has no tools. Its answers are checked field by field; numbers, countries, companies and names that the material does not contain are thrown away |
| **Changed packages** | Python packages are installed in fixed versions with fingerprints (`requirements*.lock`). The zip of a release and the models that are loaded later are checked too |
| **Guests** | A short list of pages and nothing else. A test goes through all addresses and fails if a new one is left open |

## What is not protected

- Somebody with access to the Pi itself, its disk or your user account. The database is not encrypted.
- Somebody at your browser while you are signed in.
- Your traffic at home, as long as encryption is off.
- That the sites you read see that you read them. With [your own WireGuard server](optional-parts.md#requests-and-your-own-wireguard-server) they see its address instead.

## Privacy

**On the Pi stay** your password, sessions, watchlist, settings, briefings, corrections, the list of your own places, and what you look at. The report for finding errors leaves out keys, password, mail address, watchlist, stocks, the server of the tunnel and your places.

**Out go**, and only where it is needed for the answer:

- to the sites that are read: the name of the program, your contact if you set one, and which page, stock, flight or area is asked for. For your own places that is the middle of a region, never the single place;
- to a language model, if you switch one on: headlines, readings and your questions. Of your own places only names of regions and numbers, and only when you ask on that page;
- to your phone, if you switch it on: one headline with its impact and one sentence, through the ntfy server you choose.

There are no usage statistics, no advertising and no account. Nothing is sent to the author.

**Personal data of others.** Headlines and posts can name people. Aheadline makes no profiles of private people and follows nobody. The list of investors holds what funds, family offices and well-known owners have to publish. Posts that are deleted on Bluesky are deleted here too. Whoever opens a page for others may need a legal notice and a privacy statement, see [Guests](guests.md).

## Good habits

1. Do not open the port in your router. Use a VPN.
2. Keep the system current: `sudo apt update && sudo apt full-upgrade`, or `unattended-upgrades`.
3. Update Aheadline: `git pull && bash setup.sh`.
4. Use a password that you use nowhere else.
5. Before you publish anything from the folder: `config.yaml`, `.env` and `data` are yours. Git ignores them; a zip you make by hand does not.
