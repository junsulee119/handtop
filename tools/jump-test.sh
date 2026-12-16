#!/bin/bash
# Test the update a card makes after skipping releases: from a released image's packages straight to this
# checkout's (release 1 of the test archive tools/update-device-archive.sh built), then back with
# handtop=previous, then forward again, in a chroot copy of that image's root filesystem. Every release
# from v0.6.4 on runs it from the v0.6.3 image: the release every card moved from v0.4.x lands on
# (docs/release-checklist.md). The installed release's packages, kept for going back, come from a copy
# of the published archive (HANDTOP_ARCHIVE_TREE, trixie-stable), as on a card. Debian's sources stay
# on: a jump can need new Debian packages. The boot partition's side of going back is the device test's.
#
#   sudo HANDTOP_ARCHIVE_TREE=<published tree> tools/jump-test.sh <handtop-...-vX.Y.Z.img.xz>
#   (in a second checkout or worktree, after tools/update-device-archive.sh; uses a fresh scratch
#   directory under WORK)
set -euo pipefail
source "$(dirname "$(realpath "$0")")/../build/config.sh"
source "$TOP/build/lib/chroot.sh"
IMG=$(realpath "${1:?usage: jump-test.sh <image.img.xz>}")
[ -f "$IMG" ] || die "no release image at $IMG"
TREE=$(realpath "${HANDTOP_ARCHIVE_TREE:?HANDTOP_ARCHIVE_TREE=<the published archive tree>}")
[ -f "$TREE/dists/trixie-stable/main/binary-all/Packages" ] || die "no trixie-stable in $TREE"
ARCH_DIR="${HANDTOP_TEST_ARCHIVE:-$WORK/device-archive/r1}"
[ -f "$ARCH_DIR/Packages" ] || die "no test archive in $ARCH_DIR: run tools/update-device-archive.sh first"
topver() { awk -v want="$2" '/^Package: /{p=$2} /^Version: /{if (p == want) print $2}' "$1" | sort -V | tail -1; }
g() { git -c safe.directory='*' -C "$TOP" "$@"; }   # (root, in someone else's checkout)
this_build() {   # this_build <version>: built from this checkout's HEAD (09b's version), not a stale archive
  if [[ "$1" == *+*.g* ]]; then
    [ "$(g rev-parse -q --verify "${1##*.g}^{commit}" 2>/dev/null)" = "$(g rev-parse HEAD)" ]
  else g tag --points-at HEAD | grep -qxF "v$1"; fi
}
V1=$(topver "$ARCH_DIR/Packages" handtop)
[ -n "$V1" ] || die "no handtop package in $ARCH_DIR/Packages"
this_build "$V1" || die "the test archive in $ARCH_DIR ($V1) isn't from this checkout's HEAD: run tools/update-device-archive.sh again"
REL=$(basename "$IMG" | grep -oE 'v[0-9]+\.[0-9]+\.[0-9]+' | head -1)
[ -n "$REL" ] || die "no release version in the image's name: $(basename "$IMG")"

detach_image() {
  local attached
  [ "$IMAGE_ATTACHING" = 1 ] || return 0
  attached=$(losetup -l -n -O NAME -j "$IMAGE")
  if [ -n "$attached" ]; then
    [ -z "$LOOP" ] || [ "$attached" = "$LOOP" ] || die "unexpected loop attachment for $IMAGE"
    losetup -d "$attached"
  fi
  IMAGE_ATTACHING=0
}
cleanup() {
  if [ "$CHROOT_STARTED" = 1 ]; then chroot_umount --mounts-only; fi
  if [ "$TREE_MOUNTED" = 1 ] && mountpoint -q "$ROOTFS/srv/handtop-archive"; then umount "$ROOTFS/srv/handtop-archive"; fi
  if [ "$BOOT_MOUNT_TRIED" = 1 ] && mountpoint -q "$ROOTFS/boot/firmware"; then
    umount "$ROOTFS/boot/firmware" || true
  fi
  mountpoint -q "$MNT" && umount "$MNT"
  assert_no_mounts "$RUN_DIR"
  detach_image
  WORK="$BASE_WORK" safe_rm -r "$RUN_DIR"
}

chroot_test_lock
BASE_WORK=$WORK
RUN_DIR=$(mktemp -d "$BASE_WORK/jump-test.XXXXXX")
WORK=$RUN_DIR
ROOTFS="$WORK/rootfs"
MNT="$WORK/jump-mnt"
IMAGE="$WORK/jump.img"
LOOP="" IMAGE_ATTACHING=0 CHROOT_STARTED=0 BOOT_MOUNT_TRIED=0 TREE_MOUNTED=0
trap cleanup EXIT
mkdir -p "$MNT"
echo "== scratch directory $WORK"
echo "== $(basename "$IMG"): root filesystem and boot partition"
xz -dc "$IMG" > "$IMAGE"
IMAGE_ATTACHING=1
LOOP=$(losetup -P --show -f "$IMAGE")
mount -o ro "${LOOP}p2" "$MNT"
rsync -aHAXx --delete --numeric-ids "$MNT/" "$ROOTFS/"
umount "$MNT"
FATCOPY="$WORK/jump-fat"; mkdir -p "$FATCOPY"
mount -o ro "${LOOP}p1" "$MNT"
cp -a "$MNT/." "$FATCOPY/"
umount "$MNT"
detach_image
safe_rm "$IMAGE"
mkdir -p "$ROOTFS/boot/firmware"
BOOT_MOUNT_TRIED=1
mount -t tmpfs -o size=96m handtop-test-fat "$ROOTFS/boot/firmware"
cp -a "$FATCOPY/." "$ROOTFS/boot/firmware/"

V0=$(chroot "$ROOTFS" dpkg-query -W -f '${Version}' handtop 2>/dev/null) || die "$(basename "$IMG") has no handtop package (v0.5.0 or newer)"
[ "$V0" = "${REL#v}" ] || die "$(basename "$IMG") has handtop $V0, not ${REL#v}: not the release image it is named after"
dpkg --compare-versions "$V1" gt "$V0" || die "this checkout's packages ($V1) aren't newer than $V0"
grep -qxF "Version: $V0" "$TREE/dists/trixie-stable/main/binary-all/Packages" ||
  die "handtop $V0 is not in $TREE's trixie-stable: going back would have nothing to install"
echo "== from $V0 straight to $V1"

R="$ROOTFS/srv/handtop-test"; mkdir -p "$R"; cp "$ARCH_DIR"/* "$R/"
mkdir -p "$ROOTFS/srv/handtop-archive"; TREE_MOUNTED=1     # read-only: the published tree stays as it is
mount --bind "$TREE" "$ROOTFS/srv/handtop-archive"; mount -o remount,bind,ro "$ROOTFS/srv/handtop-archive"
# In place of the live archive: the published stable (the installed release) and this checkout's packages.
SL=/etc/apt/sources.list.d
rm -f "$ROOTFS$SL/handtop-testing.sources"
printf 'Types: deb\nURIs: copy:/srv/handtop-archive\nSuites: trixie-stable\nComponents: main\nTrusted: yes\n\nTypes: deb\nURIs: copy:/srv/handtop-test\nSuites: ./\nTrusted: yes\n' \
  > "$ROOTFS$SL/handtop.sources"
CHROOT_STARTED=1
chroot_mount

pass=0; fail=0
ok()  { echo "PASS: $*"; pass=$((pass+1)); }
bad() { echo "FAIL: $*"; fail=$((fail+1)); }
ver() { chroot "$ROOTFS" dpkg-query -W -f '${Version}' "$1" 2>/dev/null || echo none; }
js()  { python3 -c "import json,sys
try:
    d=json.load(sys.stdin); print($1)
except Exception as e:
    print('ERR', e)"; }
hu() { chroot "$ROOTFS" env HANDTOP_UPDATE_NO_POWER_ACTION=1 HANDTOP_UPDATE_CHROOT=1 /usr/local/sbin/handtop-update "$@"; }
hr() { chroot "$ROOTFS" env HANDTOP_UPDATE_NO_POWER_ACTION=1 /usr/local/sbin/handtop-recovery; }
SD=/var/lib/handtop-update
PKGS="handtop handtop-core handtop-desktop handtop-video handtop-profiles handtop-platform-h700 handtop-modules-h700-$KVER"
at() {   # at <version> <when>: every Handtop package (but the keyring) at <version>, dpkg clean
  local p v bad_=""
  for p in $PKGS; do v=$(ver "$p"); [ "$v" = "$1" ] || bad_="$bad_ $p=$v"; done
  [ -z "$bad_" ] && ok "Handtop's packages at $1 ($2)" || bad "$2: not at $1:$bad_"
  [ -z "$(chroot "$ROOTFS" dpkg --audit)" ] && ok "dpkg --audit clean ($2)" || bad "dpkg --audit ($2): $(chroot "$ROOTFS" dpkg --audit | head -3)"
  v=$(chroot "$ROOTFS" dpkg --verify handtop-core handtop-desktop handtop-video handtop-keyring 2>&1 | grep -v " $SL/handtop.sources\$" || true)
  [ -z "$v" ] && ok "dpkg --verify clean but the test's handtop.sources ($2)" || bad "dpkg --verify ($2): $v"
}
update_to() {   # update_to <version> <when>: check, download, schedule and install, each step succeeding
  local out pid gen
  if out=$(hu check) && [ "$(echo "$out" | js "[u['new'] for u in d['updates'] if u['name']=='handtop']")" = "['$1']" ] &&
     [ "$(echo "$out" | js 'd["new_image_needed"]')" = "[]" ]; then
    ok "check offers $1, no new image needed ($2)"
  else bad "check ($2): $(echo "$out" | head -c 400)"; fi
  if out=$(hu download) && [ "$(echo "$out" | js 'd["ok"] and d["rollback"]["possible"]')" = True ]; then
    pid=$(echo "$out" | js 'd["plan"]'); ok "downloaded, going back possible ($2)"
  else bad "download ($2): $(echo "$out" | head -c 400)"; return; fi
  if out=$(hu schedule) && [ "$(echo "$out" | js 'd["plan"]')" = "$pid" ] && [ -L "$ROOTFS/system-update" ]; then
    gen=$(js 'd["gen"]' < "$ROOTFS$SD/schedule.json"); ok "scheduled ($2)"
  else bad "schedule ($2): $out"; return; fi
  applied "$pid" "$gen" "$2"
}
applied() {   # applied <plan> <gen> <when>: the maintenance boot installed exactly that scheduling
  local st=""
  if hu apply > "$WORK/apply.out" 2>&1 && st=$(hu status) &&
     [ "$(echo "$st" | js 'd["last_result"]["ok"] and d["last_result"]["final"] and d["last_result"]["plan"]')" = "$1" ] &&
     [ "$(echo "$st" | js 'd["last_result"]["gen"]')" = "$2" ] && [ ! -L "$ROOTFS/system-update" ] && [ ! -e "$ROOTFS/system-update" ]; then
    ok "installed ($3): its own result, marker gone"
  else bad "install ($3): $(tail -3 "$WORK/apply.out" | tr '\n' ' ') result: $(echo "$st" | js 'd["last_result"]')"; fi
}

echo "== the jump"
update_to "$V1" "the jump"
at "$V1" "after the jump"
[ "$(hu status | js 'd["previous_release"]')" = "$V0" ] && ok "previous/ is $V0" || bad "previous: $(hu status | js 'd["previous_release"]')"

echo "== handtop=previous: back to $V0 (the keyring stays)"
printf 'handtop=previous\n' > "$ROOTFS/boot/firmware/recovery.txt"
hr >/dev/null 2>&1 || true
st=$(hu status)
if [ -L "$ROOTFS/system-update" ] && [ "$(echo "$st" | js 'd["kind"]')" = recovery ]; then
  ok "going back scheduled"
  applied "$(echo "$st" | js 'd["plan"]')" "$(js 'd["gen"]' < "$ROOTFS$SD/schedule.json")" "going back"
else bad "no recovery plan: $st"; fi
at "$V0" "after going back"
[ "$(ver handtop-keyring)" = "$V1" ] && ok "keyring stays at $V1" || bad "keyring is $(ver handtop-keyring)"

echo "== forward again"
update_to "$V1" "forward again"
at "$V1" "forward again"

echo "$(basename "$IMG") to $V1: $pass passed, $fail failed"
[ "$fail" = 0 ]
