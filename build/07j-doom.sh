#!/bin/bash
# Only the hub is packaged. Image extras come from 04 and the fresh home from 10.
set -euo pipefail
source "$(dirname "$(realpath "$0")")/config.sh"
assert_rootfs
PYTHONDONTWRITEBYTECODE=1 python3 -m pytest -q -p no:cacheprovider "$TOP/src/doom/tests"
lib="$ROOTFS/usr/local/lib/handtop-doom"
[ ! -e "$lib" ] || safe_rm -r "$lib"
install -d -m755 -o root -g root "$lib/handtop_doom"
install -m644 -o root -g root "$TOP"/src/doom/handtop_doom/*.py "$lib/handtop_doom/"
install -D -m644 -o root -g root "$TOP/overlay/usr/local/share/rg35xxh/icons/app-doom.png" \
  "$ROOTFS/usr/local/share/icons/hicolor/scalable/apps/handtop-doom.png"
