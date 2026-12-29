# Installation

## What you need

| | |
|---|---|
| Computer | Raspberry Pi 4 with 2 GB or more; any computer with Debian, Ubuntu or Raspberry Pi OS works |
| System | 64 bit, systemd, Python 3.11 or newer (Raspberry Pi OS 12 "Bookworm" and later have it) |
| Disk | 700 MB to start, 4 GB are better. Stories need one to two GB a year. A USB SSD lasts longer than an SD card |
| Memory | about 450 MB in normal use |
| Internet | outgoing HTTPS is enough. No port has to be opened |

## Install with git

```bash
sudo apt install -y git
git clone https://github.com/onlineorchid/aheadline.git ~/aheadline
cd ~/aheadline && bash setup.sh
```

Run it as a normal user, not with sudo. The script

1. checks the computer and the files,
2. loads the packages in exactly the tested versions, each checked against a known fingerprint,
3. asks for a **contact** (an email or web address that the sites you read may use if the program misbehaves; you may leave it empty) and a **password** for the page,
4. starts the service, locked in as described under [Security](security.md), and prints the address.

`bash setup.sh --check` only looks whether the computer is ready. `--yes` asks nothing.

## Install without git

Take `aheadline-<version>.zip` from the [releases](https://github.com/onlineorchid/aheadline/releases) and copy it to the Pi. "Download ZIP" under the green button on GitHub is something else: its folder has another name, and the list of fingerprints is missing. Then:

```bash
cd ~ && unzip -o aheadline*.zip && cd aheadline && bash setup.sh
```

The zip contains a list of fingerprints, and the script checks that every file arrived complete.

## Update

```bash
cd ~/aheadline && git pull && bash setup.sh        # with git
cd ~ && unzip -o aheadline*.zip && cd aheadline && bash setup.sh        # with a zip
```

The old version goes on until the new parts are loaded. Then it stops for less than a minute. Settings, data, password and sessions stay; the settings before the update are in `config.yaml.bak`. If the page looks odd afterwards, reload it once with Ctrl+F5.

### Change from the zip to git

Your installation stays where it is; only the program files are replaced by those of the repository.

```bash
cd ~/aheadline && git init -q -b main
git remote add origin https://github.com/onlineorchid/aheadline.git
git fetch -q origin && git reset -q --hard origin/main && git branch -q -u origin/main
bash setup.sh
```

From then on, `git pull && bash setup.sh` is enough. Settings and data are not touched: git ignores them.

## Move from newsradar

Up to version 1.3 the program was called **newsradar**. Install Aheadline into its own folder as above. The script finds the earlier version and moves everything over:

- the folder `data` with stories, prices, keys, password, sessions, certificate, own places and language models,
- `config.yaml` with all your settings, and `.env` if there is one,
- the service: `newsradar` is stopped and removed, `aheadline` takes its place on the same port.

Nothing is copied twice and nothing is asked again. If it is interrupted, run it again and it goes on where it stopped. Afterwards the old folder only holds the old program and can go: `rm -rf ~/newsradar`.

**Back to newsradar**, as long as that folder is still there:

```bash
sudo systemctl disable --now aheadline
cd ~/newsradar && mv ~/aheadline/data/* data/ && mv ~/aheadline/config.yaml . && bash setup.sh
```

## Open it from outside

Use a VPN such as WireGuard or Tailscale on the Pi or your router. Do not open the port to the internet. For testers there is another way, see [Guests](guests.md).

## Remove

```bash
cd ~/aheadline && bash setup.sh --uninstall        # stops the service; settings and data stay
rm -rf ~/aheadline                                 # deletes them too
```
