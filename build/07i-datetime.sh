#!/bin/bash
# Install Date & time and its polkit rule. The launcher comes from the overlay.
set -euo pipefail
source "$(dirname "$(realpath "$0")")/config.sh"
assert_rootfs
PYTHONDONTWRITEBYTECODE=1 python3 -m pytest -q -p no:cacheprovider "$TOP/src/datetime/tests"

lib="$ROOTFS/usr/local/lib/handtop-datetime"
[ ! -e "$lib" ] || safe_rm -r "$lib"
install -d -m755 -o root -g root "$lib"
rsync -a --chown=root:root --chmod=D755,F644 --exclude __pycache__ \
  "$TOP/src/datetime/handtop_datetime" "$lib/"
install -D -m644 -o root -g root "$TOP/overlay/usr/local/share/rg35xxh/icons/app-datetime.png" \
  "$ROOTFS/usr/local/share/icons/hicolor/scalable/apps/handtop-datetime.png"

# Quote the configured account as a JavaScript string before installing the rule.
rule=$(python3 - "$USER_NAME" "$TOP/src/datetime/50-handtop-datetime.rules.in" <<'PY'
import json
from pathlib import Path
import sys

user, template = sys.argv[1:]
print(Path(template).read_text(encoding="utf-8").replace("@DESKTOP_USER@", json.dumps(user)), end="")
PY
)
install -D -m644 -o root -g root /dev/stdin \
  "$ROOTFS/etc/polkit-1/rules.d/50-handtop-datetime.rules" <<< "$rule"
echo "Date & time installed."
