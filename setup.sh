#!/usr/bin/env bash
# Installs Aheadline, or updates it and keeps your settings and data. Safe to run again.
set -Eeuo pipefail
cd "$(dirname "$(readlink -f "$0")")"
py=.venv/bin/python version=$(sed -n 's/^VERSION = "\(.*\)"/\1/p' aheadline/__init__.py)
yes="" mode=install log=data/install.log started=$SECONDS

usage() {
  cat <<EOF
Aheadline $version

  bash setup.sh               install, or update and keep settings and data
  bash setup.sh --check       only look whether this computer is ready
  bash setup.sh --uninstall   stop Aheadline and remove the service; your data stays
  bash setup.sh --yes         ask nothing, for automatic installation
  bash setup.sh --help        this text
EOF
}
for arg in "$@"; do
  case $arg in --yes|-y) yes=1 ;; --check) mode=check ;; --uninstall) mode=uninstall ;; --help|-h) usage; exit 0 ;; *) usage; exit 2 ;; esac
done

# --- how it looks -----------------------------------------------------------------------------------
tty="" bold="" dim="" red="" green="" amber="" blue="" off="" ok="ok" bad="!!" note="--" bar="-" frames='|/-\'
if [ -t 1 ]; then tty=1; fi
if [ -n "$tty" ] && [ -z "${NO_COLOR:-}" ] && [ "$(tput colors 2>/dev/null || echo 0)" -ge 8 ]; then
  bold=$'\e[1m' dim=$'\e[2m' red=$'\e[31m' green=$'\e[32m' amber=$'\e[33m' blue=$'\e[34m' off=$'\e[0m'
fi
case "${LC_ALL:-${LC_CTYPE:-${LANG:-}}}" in *[Uu][Tt][Ff]*) ok="✓" bad="✗" note="•" bar="─" frames='⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏' ;; esac
line() { local i out=""; for ((i = 0; i < 64; i++)); do out+=$bar; done; printf '  %s%s%s\n' "$dim" "$out" "$off"; }
step=0
title() { step=$((step + 1)); printf '\n  %s%s  %s%s\n' "$bold" "$step" "$*" "$off"; }
fact() { printf '     %s%s%s  %-28s %s\n' "$1" "$2" "$off" "$3" "$4"; }        # colour, sign, what, value
fine() { fact "$green" "$ok" "$1" "${2:-}"; }
warn() { fact "$amber" "$note" "$1" "${2:-}"; }
stop() { trap - ERR; printf '\n     %s%s  %s%s\n' "$red" "$bad" "$1" "$off" >&2; shift; for l in "$@"; do printf '        %s\n' "$l" >&2; done; echo >&2; exit 1; }
oops() { # something nobody expected
  local code=$?
  trap - ERR
  if [ -n "$tty" ]; then printf '\r\e[K'; fi
  printf '\n     %s%s  Something went wrong (line %s).%s\n' "$red" "$bad" "$1" "$off" >&2
  if [ -s "$log" ]; then printf '        The last lines of %s:\n\n' "$log" >&2; tail -n 12 "$log" | sed 's/^/        /' >&2; fi
  printf '\n        Nothing of yours is lost. You can run this again at any time.\n\n' >&2
  exit "$code"
}
trap 'oops $LINENO' ERR
work() { # label, command ...: shows that something happens and keeps the noise in the log
  local label=$1 since=$SECONDS i=0 pid code; shift
  printf '\n### %s: %s\n' "$(date '+%F %T')" "$*" >> "$log"
  ( trap - ERR; "$@" ) >> "$log" 2>&1 < /dev/null &
  pid=$!
  if [ -n "$tty" ]; then
    while kill -0 "$pid" 2>/dev/null; do printf '\r     %s%s%s  %s' "$blue" "${frames:$((i++ % ${#frames})):1}" "$off" "$label"; sleep 0.12; done
    printf '\r\e[K'
  fi
  if wait "$pid"; then code=0; else code=$?; fi
  if [ "$code" -eq 0 ]; then fine "$label" "$dim$((SECONDS - since)) s$off"; fi
  return "$code"
}
admin() { # the password question of sudo must not hide behind a turning wheel
  sudo -n true 2>/dev/null || { warn "Administrator" "The service needs your password for sudo once."; sudo -v; }
}
installed() { [ -f /etc/systemd/system/aheadline.service ] || systemctl cat aheadline.service >/dev/null 2>&1; }

printf '\n'
if [ "$bar" = "─" ]; then
  printf '  %s▄▀▄%s      %sAheadline %s%s\n  %s█%s▀▀▀▀▀%s   %sA head start on the news, on your own computer%s\n' "$bold" "$off" "$bold" "$version" "$off" "$bold" "$blue" "$off" "$dim" "$off"
else
  printf '  %sAheadline %s%s\n  A head start on the news, on your own computer\n' "$bold" "$version" "$off"
fi
line

[ "$(id -u)" -ne 0 ] || stop "Please run this without sudo:" "bash setup.sh"

if [ "$mode" = uninstall ]; then
  if installed; then
    admin; mkdir -p data
    work "Stopping Aheadline" sudo systemctl disable --now aheadline
    work "Removing the service" sudo rm -f /etc/systemd/system/aheadline.service
    work "Telling the system" sudo systemctl daemon-reload
  else
    fine "Nothing to stop" "there is no service"
  fi
  rm -rf .venv
  fine "Programs removed"
  printf '\n     Your settings and data are still here: %s\n     To delete them too:  rm -rf %q\n\n' "$PWD" "$PWD"
  exit 0
fi

# --- 1 ------------------------------------------------------------------------------------------------
title "This computer"
model=$({ tr -d '\0' < /proc/device-tree/model; } 2>/dev/null || true)
os=$(. /etc/os-release 2>/dev/null && echo "${PRETTY_NAME:-Linux}" || echo Linux)
bits=$(getconf LONG_BIT) memory=$(awk '/MemTotal/ {printf "%d", $2 / 1024}' /proc/meminfo) free=$(df -Pm . | awk 'NR == 2 {print $4}')
fine "Computer" "${model:-$(uname -m)}"
if [ "$bits" = 64 ]; then fine "System" "$os, 64 bit"; else warn "System" "$os, 32 bit. Translation needs 64 bit, everything else works."; fi
command -v systemctl >/dev/null || stop "This system does not use systemd." "Aheadline runs as a systemd service. Raspberry Pi OS, Debian and Ubuntu have it."
command -v python3 >/dev/null || stop "Python is missing." "sudo apt install python3 python3-venv"
python3 -c 'import sys; sys.exit(sys.version_info < (3, 11))' || stop "Python 3.11 or newer is needed, this is $(python3 --version)." "Raspberry Pi OS 12 (Bookworm) and later have it."
fine "Python" "$(python3 -c 'import platform; print(platform.python_version())')"
if [ "$memory" -ge 900 ]; then fine "Memory" "$memory MB"; else warn "Memory" "$memory MB. It may be too little; 1 GB is the least that was tested."; fi
[ "$free" -ge 700 ] || stop "Only $free MB are free on the disk." "Aheadline needs at least 700 MB, better 4 GB."
if [ "$free" -ge 4000 ]; then fine "Free space" "$((free / 1024)) GB"; else warn "Free space" "$free MB. Enough to start, 4 GB are better."; fi
if command -v vcgencmd >/dev/null && power=$(vcgencmd get_throttled 2>/dev/null) && [ $(( ${power#*=} & 0x50005 )) -ne 0 ]; then
  warn "Power supply" "The Pi reports too little voltage or heat. A stronger supply or a cooler makes it faster."
fi
if python3 -c 'import urllib.request as u; u.urlopen("https://pypi.org/simple/pip/", timeout=8)' 2>/dev/null; then fine "Internet" "pypi.org answers"; else warn "Internet" "pypi.org does not answer. The packages come from there."; fi
if [ -e .git ] && command -v git >/dev/null && commit=$(git rev-parse --short HEAD 2>/dev/null); then
  changed=$(git status --porcelain --untracked-files=no 2>/dev/null | wc -l)
  if [ "$changed" -eq 0 ]; then fine "Package" "from git, $commit"; else warn "Package" "from git, $commit, with $changed changed $([ "$changed" -eq 1 ] && echo file || echo files)"; fi
elif [ ! -f files.sha256 ]; then
  warn "Package" "There is no list of files to compare with. Use the zip of a release or git clone."
elif broken=$(sha256sum --quiet -c files.sha256 2>&1); then
  fine "Package" "$(wc -l < files.sha256) files, all complete"
else
  warn "Package" "These files are missing, incomplete or changed:"
  printf '%s\n' "$broken" | grep -v WARNING | sed 's/^/          /' || true
  [ -z "$yes" ] && [ "$mode" != check ] && [ -t 0 ] || stop "The package is not complete." "Copy aheadline.zip again."
  read -rp "        If you did not change them yourself, stop here and copy aheadline.zip again. Continue anyway? [y/N] " go || go=n
  [[ $go == [yY]* ]] || exit 1
fi
home_of() { sed -n "s/^WorkingDirectory=//p" "/etc/systemd/system/$1.service" 2>/dev/null || true; }
other=$(home_of aheadline)
if [ ! -f config.yaml ] && [ -n "$other" ] && [ -f "$other/config.yaml" ] && [ "$(readlink -f "$other")" != "$PWD" ]; then
  stop "Aheadline already lives in $other, with your data." "To update it, bring the new files into that folder and run bash setup.sh there." "docs/installation.md shows how, also for changing from the zip to git."
fi
# Up to version 1.3 the program was called newsradar and lived in a folder of its own. Its data and settings move here.
before=""
if [ ! -f config.yaml ]; then
  for d in "$(home_of newsradar)" ~/newsradar; do
    if [ -n "$d" ] && [ -d "$d/newsradar" ] && [ -f "$d/config.yaml" ] && [ "$(readlink -f "$d")" != "$PWD" ]; then before=$(readlink -f "$d"); break; fi
  done
fi
if [ -n "$before" ]; then fine "Earlier version" "newsradar in $before, its data and settings will move here"; fi
if [ "$mode" = check ]; then printf '\n     This computer is ready.  bash setup.sh\n\n'; exit 0; fi
mkdir -p data; chmod 700 data; : > "$log"; chmod 600 "$log"

# --- 2 ------------------------------------------------------------------------------------------------
new=1; if [ -f config.yaml ] || [ -n "$before" ]; then new=""; fi
title "$([ -n "$new" ] && echo "Installing the parts" || echo "Loading the parts, the old version still runs")"
if ! $py -c '' 2>/dev/null; then
  rm -rf .venv
  if ! python3 -m venv .venv >> "$log" 2>&1; then
    admin; work "Adding python3-venv" sudo sh -c 'apt-get update -q && apt-get install -y python3-venv'
    rm -rf .venv; python3 -m venv .venv >> "$log" 2>&1
  fi
  fine "Own Python environment"
fi
# Exactly the versions that were tested, and each file must have the known fingerprint. If that is not possible here (another kind of processor), the newest ones.
get() { $py -m pip install -q --disable-pip-version-check --only-binary :all: --require-hashes -r "$1.lock"; }
newest() { $py -m pip install -q --disable-pip-version-check "${@:2}" -r "$1.txt"; }
if ! work "Program" get requirements; then
  warn "Program" "The tested versions do not fit this system, taking the newest ones."
  work "Program, newest version" newest requirements || stop "The packages could not be loaded." "They come from pypi.org. Check the internet connection and run this again." "$([ -n "$new" ] || echo "The version that runs now goes on until then.")" "The details are in $log"
fi
if ! work "Translation (40 MB)" get requirements-translate && ! work "Translation, newest" newest requirements-translate --only-binary :all:; then warn "Translation" "Not available on this system. Everything else works."; fi
if ! work "Meaning (40 MB)" get requirements-meaning && ! work "Meaning, newest" newest requirements-meaning --only-binary :all:; then warn "Meaning" "Not available on this system. Everything else works."; fi

# --- 3 ------------------------------------------------------------------------------------------------
title "Settings"
admin
if installed; then work "Stopping Aheadline" sudo systemctl stop aheadline; fi
if [ -n "$before" ]; then
  if [ -f /etc/systemd/system/newsradar.service ]; then work "Stopping newsradar" sudo systemctl disable --now newsradar; fi
  olddata=$(cd "$before" && { .venv/bin/python -m newsradar folder 2>> "$OLDPWD/$log" || echo "$before/data"; })
  olddata=$(cd "$before" && readlink -f "$olddata")
  take_over() { # The settings come last: if this stops half way, the next run sees the earlier version again and goes on.
    local f to
    if [ "$olddata" = "$before/data" ]; then
      for f in "$olddata"/* "$olddata"/.[!.]*; do
        [ -e "$f" ] || continue
        to=$(basename "$f"); case $to in install.log) to=install-before.log ;; newsradar.log*) to=aheadline.log${to#newsradar.log} ;; esac
        [ ! -e "data/$to" ] || { echo "data/$to is already here, so $f stays where it is"; continue; }
        mv "$f" "data/$to"
      done
    fi
    for f in .env config.yaml.bak config.yaml; do if [ -f "$before/$f" ] && [ ! -e "$f" ]; then mv "$before/$f" "$f"; fi; done
    printf 'newsradar is now called Aheadline. Your data and settings moved to %s on %s.\nThis folder is no longer needed:  rm -rf %q\n' "$PWD" "$(date '+%F %T')" "$before" > "$before/MOVED.txt"
  }
  work "Moving data and settings" take_over
  if [ -f /etc/systemd/system/newsradar.service ]; then work "Removing the old service" sudo sh -c 'rm -f /etc/systemd/system/newsradar.service && systemctl daemon-reload'; fi
fi
if [ -z "$new" ]; then fine "Your data" "$([ -n "$before" ] && echo "moved, nothing in it was changed" || echo "stays as it is")"; fi
email=()
if [ -n "$new" ] && [ -z "$yes" ] && [ -t 0 ]; then
  printf '     Sites like to know whom to write to if a program misbehaves; Wikipedia and the SEC ask for it.\n     An email or a web address. It is stored only in config.yaml. Leave it empty to decide later.\n'
  while true; do
    read -rp "     Contact: " address || address=""
    if [ -z "$address" ]; then break; fi
    if [[ $address =~ ^[^@[:space:]]+@[^@[:space:]]+\.[^@[:space:]]+$ || $address =~ ^https?://[^[:space:]]+$ ]]; then email=(--email "$address"); break; fi
    printf '     That is neither an email address nor a web address.\n'
  done
fi
result=$($py -m aheadline upgrade "${email[@]}" --find-port 2>> "$log")
printf '%s\n' "$result" >> "$log"
port=${result##*port }
fine "Settings" "$([ -n "$new" ] && echo "created: config.yaml" || echo "brought to version $version, the old ones are in config.yaml.bak")"
fine "Address" "port $port"
folder=$($py -m aheadline folder)
if [ -s "$folder/web.json" ]; then
  fine "Password" "already set"
elif [ -t 0 ] && [ -z "$yes" ]; then
  until $py -m aheadline password --if-missing; do echo "     Please try again."; done
elif ! $py -m aheadline password --if-missing < /dev/null >> "$log" 2>&1; then
  warn "Password" "Not set. The page stays locked until you run: $py -m aheadline password"
fi

# --- 4 ------------------------------------------------------------------------------------------------
title "Starting"
if [ -d "$folder" ]; then chmod 700 "$folder"; fi  # your data is nobody else's business
chmod go-rwx config.yaml
more=""
case $folder/ in "$PWD"/*) ;; *) more="BindPaths=$folder" ;; esac
service() { # locked in, or free if this system cannot do that
  sed "s|/home/pi/aheadline|$PWD|g; s|^User=pi|User=$(id -un)|" aheadline.service | if [ "$1" = locked ]; then awk -v more="$more" '{print} /^BindPaths=/ && more {print more}'; else sed '/^# --- locked in: begin/,/^# --- locked in: end/d'; fi |
    sudo tee /etc/systemd/system/aheadline.service >/dev/null
  sudo systemctl daemon-reload
  sudo systemctl enable -q aheadline
  sudo systemctl reset-failed aheadline 2>/dev/null || true
  sudo systemctl restart aheadline
}
answers() { # waits up to $1 seconds
  for _ in $(seq "$1"); do
    sleep 1
    if $py -c "import urllib.request as u; u.urlopen('http://127.0.0.1:$port/api/hello', timeout=2)" 2>/dev/null; then return 0; fi
  done
  return 1
}
work "Service, with strict limits" service locked
if ! work "Waiting for the page" answers 60; then
  warn "Strict limits" "This system cannot do that, so it runs without them. Everything works, only the extra protection is missing."
  work "Service" service free
  if ! work "Waiting for the page" answers 45; then
    sudo journalctl -u aheadline -n 25 --no-pager >> "$log" 2>&1 || true
    tail -n 25 "$log" | sed 's/^/        /' >&2
    stop "The page does not answer yet." "Please copy the lines above and ask for help. The whole log: $log"
  fi
fi

echo; line
printf '  %s%s  Aheadline %s is running%s   %s%s min %s s%s\n\n' "$bold$green" "$ok" "$version" "$off" "$dim" "$(((SECONDS - started) / 60))" "$(((SECONDS - started) % 60))" "$off"
name=Open
for url in "$(hostname).local" $(hostname -I 2>/dev/null); do case $url in *:*|172.1[7-9].*) ;; *) printf '     %-10s %shttp://%s:%s%s\n' "$name" "$bold" "$url" "$port" "$off"; name="" ;; esac; done
printf '     %-10s %s\n     %-10s %s\n     %-10s %s\n' "Log" "sudo journalctl -u aheadline -f" "Update" "$([ -e .git ] && echo "git pull && bash setup.sh" || echo "unzip the new aheadline.zip over this folder, then: bash setup.sh")" "Remove" "bash setup.sh --uninstall"
if [ -n "$before" ]; then printf '\n     Everything from newsradar is here now. Its folder is no longer needed:  rm -rf %q\n     If the page looks odd, reload it once with Ctrl+F5.\n' "$before"; fi
if [ -n "$new" ]; then printf '\n     The first stories appear within a few minutes, the worldwide ones after about 15.\n'; fi
line; echo
