#!/usr/bin/env bash
# Makes dist/aheadline-<version>.zip for people without git, with a list of fingerprints that setup.sh checks.
set -Eeuo pipefail
cd "$(dirname "$(readlink -f "$0")")/.."
version=$(sed -n 's/^VERSION = "\(.*\)"/\1/p' aheadline/__init__.py)
work=$(mktemp -d); trap 'rm -rf "$work"' EXIT
mkdir -p dist "$work/aheadline"

if git rev-parse --is-inside-work-tree >/dev/null 2>&1; then
  git ls-files -z
else # without git: everything that .gitignore does not name
  find . \( -path ./data -o -path ./dist -o -path ./.venv -o -name __pycache__ -o -name .pytest_cache \) -prune -o -type f ! -name 'config.yaml*' ! -name '.env*' ! -name '*.pem' ! -name '*.key' ! -name '*.db*' ! -name '*.log' ! -name files.sha256 -printf '%P\0'
fi | sort -z > "$work/list"
tar --null -T "$work/list" -cf - | tar -xf - -C "$work/aheadline"

if grep -rIlE 'BEGIN [A-Z ]*PRIVATE KEY|sk-ant-[A-Za-z0-9]|ghp_[A-Za-z0-9]{20}' "$work/aheadline" --exclude-dir=tests --exclude=pack.sh; then
  echo "There is a secret in these files. Nothing was packed." >&2; exit 1
fi

(cd "$work/aheadline" && xargs -0 sha256sum -- < "$work/list" > files.sha256)
python3 - "$work" "dist/aheadline-$version.zip" <<'P'
import sys, zipfile
from pathlib import Path
root, target = Path(sys.argv[1]), sys.argv[2]
with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
    for f in sorted((root / "aheadline").rglob("*")):
        if f.is_file():                             # the same files always give the same zip
            info = zipfile.ZipInfo(str(f.relative_to(root)), (2026, 1, 1, 0, 0, 0))
            info.external_attr, info.compress_type = (0o755 if f.suffix == ".sh" else 0o644) << 16, zipfile.ZIP_DEFLATED
            z.writestr(info, f.read_bytes())
P
(cd dist && sha256sum "aheadline-$version.zip" > "aheadline-$version.zip.sha256")
echo "dist/aheadline-$version.zip, $(wc -l < "$work/aheadline/files.sha256") files, $(du -k "dist/aheadline-$version.zip" | cut -f1) kB"
