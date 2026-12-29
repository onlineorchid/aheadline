# Letting others test Aheadline

Aheadline lives on your Pi and stays there. For testers outside your home, run a **second one** on a small rented server. Do not open a port in your router: a hole in the program would then be a hole into your home.

| | Your Pi | Server for testers |
|---|---|---|
| Who gets in | you | you and invited guests |
| Address | `http://raspberrypi.local:8080` | `https://aheadline.example.org` |
| Settings | yours: stocks, watchlist, contact, tunnel, keys | neutral, nothing of yours |
| Sources only for private use | on | paused by itself |
| Language model | if you like | off, unless you want to pay for it |

## What is built in

- **Invitations** (Settings, Guests): a link for one person, for a week to 90 days. Only a fingerprint of the code is stored. Remove somebody, and they are signed out at once.
- **Guests only look.** Every address of the program is closed for them except a short list of pages. Settings, briefings, logs, keys and everything that costs money are not on it. A test goes through all addresses and fails if a new one is left open.
- **`public:`** in the settings: Aheadline then listens only to a proxy on the same machine, answers only to its own name, sets cookies that the browser never sends unencrypted, and tells search engines to stay away.
- **`shared: true`** (on by itself with `public:`): sources that are only for private use are paused. Which ones, and why, is under Settings, Sources and licences.
- **Feedback**: guests have a button for it. You read it under Settings, Guests.

## Set it up, about half an hour

You need a server with 2 GB of memory and Debian 12 or 13 (from about 5 euros a month), and a name that points to it, here `aheadline.example.org`.

1. **Lock the server.** Sign in only with a key, and let in only SSH and the web.

   ```bash
   sudo apt update && sudo apt full-upgrade -y && sudo apt install -y ufw unattended-upgrades unzip python3-venv caddy
   sudo sed -i 's/^#\?PasswordAuthentication.*/PasswordAuthentication no/' /etc/ssh/sshd_config && sudo systemctl restart ssh
   sudo ufw allow OpenSSH && sudo ufw allow 80,443/tcp && sudo ufw enable
   ```

   Try your key in a second window before you close the first one.
2. **Install Aheadline** as a normal user, not as root: clone the repository or copy `aheadline.zip`, as in [Installation](installation.md), then

   ```bash
   cd ~/aheadline && bash setup.sh
   ```

   Do not copy `config.yaml` or the folder `data` from your Pi.
3. **Tell it that it is public.** In `config.yaml`, under `web`:

   ```yaml
   web:
     enabled: true
     port: 8080
     public: aheadline.example.org
     imprint: https://example.org/imprint
     privacy: https://example.org/privacy
   ```

   Then `sudo systemctl restart aheadline`.
4. **Put the proxy in front.** Caddy gets and renews the certificate by itself. `/etc/caddy/Caddyfile`:

   ```
   aheadline.example.org {
       reverse_proxy 127.0.0.1:8080
       request_body {
           max_size 1MB
       }
   }
   ```

   Then `sudo systemctl reload caddy`, and open `https://aheadline.example.org`.
5. **Invite** under Settings, Guests. Send each link to one person, by a channel that others cannot read.

Look now and then: `sudo ss -tlnp` must show port 8080 only on 127.0.0.1, and Settings, Guests who was there.

## Before the first tester

- **Legal notice and privacy.** Whoever runs a page for others in Germany usually needs both. Stored about guests: the name you typed, when they came last, kind of browser, their feedback. Not stored: what they read, and with `public:` not their address either, except in memory for ten minutes to stop password guessing. Caddy writes no access log unless you ask it to.
- **Headlines belong to the publishers.** A few invited testers are not the public, but an open page is.
- **It is a test.** Say so, and say that nothing on the page is investment advice.

## If something goes wrong

Stop everything with `sudo systemctl stop caddy`. Nobody gets in then, and Aheadline goes on collecting. When the test is over, delete the server: it holds nothing that you need.
