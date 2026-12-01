#!/bin/bash
# Install the profile reader's module and TOML data. The command comes from the overlay.
set -euo pipefail
source "$(dirname "$(realpath "$0")")/config.sh"
assert_rootfs
PYTHONDONTWRITEBYTECODE=1 python3 -m pytest -q -p no:cacheprovider "$TOP/src/profile/tests"

LIB="$ROOTFS/usr/local/lib/handtop-profile"
PROFILES="$ROOTFS/usr/local/share/handtop/profiles"
# Start with empty destinations so a reused rootfs cannot ship a stale module or profile.
for dest in "$LIB" "$PROFILES"; do
  [ ! -e "$dest" ] || safe_rm -r "$dest"
done
install -d -m755 -o root -g root "$LIB" "$PROFILES/platforms" "$PROFILES/models"
rsync -a --chown=root:root --chmod=D755,F644 --exclude __pycache__ --exclude '*.pyc' \
  "$TOP/src/profile/handtop_profile" "$LIB/"
for layer in platforms models; do
  for profile in "$TOP/ports/profiles/$layer/"*.toml; do
    [ -f "$profile" ] || die "no TOML profiles in ports/profiles/$layer"
    install -m644 -o root -g root "$profile" "$PROFILES/$layer/"
  done
done
echo "Handtop profiles installed."
