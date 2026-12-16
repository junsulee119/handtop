#!/bin/bash
# Test moving a released v0.4.x card onto packages (tools/apt/handtop-migrate and the update worker's
# migrate plan) in a chroot copy of the release image's root filesystem. The target:
#   - once the bridge is published (build/pkg/bridge.txt): the bridge itself, from a copy of the
#     published archive (HANDTOP_ARCHIVE_TREE, e.g. the archive owner's ~/.handtop-apt/public, checked against the
#     record), then an update to this checkout's packages (the test archive's release 1);
#   - before that: release 1 of the test archive tools/update-device-archive.sh built, then an update
#     to its release 2.
# Debian's sources stay on: a v0.4.0 card needs new Debian packages (python3-mpv, ristretto, tumbler),
# and Debian's packages under the bridge keep changing (why this runs every release).
# Before migrating, the test changes one config file (must stay, with the package's version next
# to it) and one other Handtop file (must be backed up, then replaced). After: every Handtop package
# installed, dpkg clean, unchanged config files at the package's version, identity files, the boot
# partition's recovery.txt (and on v0.4.0 the rescue input file), the result, a second run refused,
# the bridge's source gone and handtop.sources (trixie-stable) as the package ships it, and an update
# afterwards. Also checks mode-only changes to an executable and a sudoers conffile, Handtop sources
# left from an earlier move or someone else's, an undo record left by the previous script version
# (git tag v0.6.2), and a resume after a cut that came after handtop-keyring was installed.
#
#   sudo [HANDTOP_ARCHIVE_TREE=<published tree>] tools/migrate-test.sh <handtop-...-v0.4.x.img.xz>
#   (in a second checkout or worktree with its tags, after tools/update-device-archive.sh; uses a
#   fresh scratch directory under WORK)
set -euo pipefail
source "$(dirname "$(realpath "$0")")/../build/config.sh"
source "$TOP/build/lib/chroot.sh"
IMG=$(realpath "${1:?usage: migrate-test.sh <image.img.xz>}")
[ -f "$IMG" ] || die "no release image at $IMG"
ARCH_DIR="${HANDTOP_TEST_ARCHIVE:-$WORK/device-archive/r1}"   # run.sh: shared by parallel runs with their own WORK
[ -f "$ARCH_DIR/Packages" ] || die "no test archive in $ARCH_DIR: run tools/update-device-archive.sh first"
g() { git -c safe.directory='*' -C "$TOP" "$@"; }   # (root, in someone else's checkout)
this_build() {   # this_build <version>: built from this checkout's HEAD (09b's version), not a stale archive
  if [[ "$1" == *+*.g* ]]; then
    [ "$(g rev-parse -q --verify "${1##*.g}^{commit}" 2>/dev/null)" = "$(g rev-parse HEAD)" ]
  else g tag --points-at HEAD | grep -qxF "v$1"; fi
}
topver() { awk -v want="$2" '/^Package: /{p=$2} /^Version: /{if (p == want) print $2}' "$1" | sort -V | tail -1; }
RECORD="$TOP/build/pkg/bridge.txt"
if [ -f "$RECORD" ]; then
  MODE=bridge
  TREE=$(realpath "${HANDTOP_ARCHIVE_TREE:?the bridge is published: HANDTOP_ARCHIVE_TREE=<the published archive tree>}")
  for a in all arm64; do
    f="$TREE/dists/trixie-bridge/main/binary-$a/Packages"
    [ -f "$f" ] && [ "$(sha256sum < "$f" | cut -d' ' -f1)" = "$(sed -n "s|^main/binary-$a/Packages ||p" "$RECORD")" ] ||
      die "$TREE: trixie-bridge's $a index is not the recorded bridge ($RECORD)"
  done
  NEXT_DIR="$ARCH_DIR"
  V1=$(topver "$TREE/dists/trixie-bridge/main/binary-all/Packages" handtop)
  FF1=$(topver "$TREE/dists/trixie-bridge/main/binary-arm64/Packages" libavcodec61)
else
  MODE=release
  NEXT_DIR="${HANDTOP_TEST_ARCHIVE_NEXT:-$(dirname "$ARCH_DIR")/r2}"
  [ -f "$NEXT_DIR/Packages" ] || die "no release 2 in $NEXT_DIR: run tools/update-device-archive.sh first"
  V1=$(topver "$ARCH_DIR/Packages" handtop)      # a release build's is a bare 0.5.0 (review #81)
  FF1="$FFMPEG_HANDTOP_VERSION"
fi
VN=$(topver "$NEXT_DIR/Packages" handtop)
[ -n "$V1" ] && [ -n "$VN" ] && [ -n "$FF1" ] || die "no handtop or FFmpeg version in the archives"
R1V=$(topver "$ARCH_DIR/Packages" handtop)
this_build "$R1V" || die "the test archive in $ARCH_DIR ($R1V) isn't from this checkout's HEAD: run tools/update-device-archive.sh again"
dpkg --compare-versions "$VN" gt "$V1" || die "the update after the move ($VN) isn't newer than the move's target ($V1)"
OLD_SCRIPT=$(g show v0.6.2:tools/apt/handtop-migrate) || die "no tag v0.6.2 in $TOP (the previous script version)"

detach_image() {
  local attached
  [ "$IMAGE_ATTACHING" = 1 ] || return 0
  # Check the backing file in case an interrupted detach already freed the loop number.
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
# Refuse an attachment left by an older harness before taking ownership of any test files.
if [ -e "$WORK/migrate.img" ]; then
  attached=$(losetup -j "$WORK/migrate.img")
  [ -z "$attached" ] || die "$WORK/migrate.img is still attached to a loop device; detach it first"
fi
BASE_WORK=$WORK
RUN_DIR=$(mktemp -d "$BASE_WORK/migrate-test.XXXXXX")
WORK=$RUN_DIR
ROOTFS="$WORK/rootfs"
MNT="$WORK/migrate-mnt"
IMAGE="$WORK/migrate.img"
LOOP="" IMAGE_ATTACHING=0 CHROOT_STARTED=0 BOOT_MOUNT_TRIED=0 TREE_MOUNTED=0
trap cleanup EXIT
mkdir -p "$MNT"
echo "== scratch directory $WORK"
echo "== target: $MODE (Handtop $V1, FFmpeg $FF1), then an update to $VN"
echo "== $(basename "$IMG"): root filesystem and boot partition"
xz -dc "$IMG" > "$IMAGE"
IMAGE_ATTACHING=1
LOOP=$(losetup -P --show -f "$IMAGE")
mount -o ro "${LOOP}p2" "$MNT"
rsync -aHAXx --delete --numeric-ids "$MNT/" "$ROOTFS/"
umount "$MNT"
FATCOPY="$WORK/migrate-fat"; [ -e "$FATCOPY" ] && safe_rm -r "$FATCOPY"; mkdir -p "$FATCOPY"
mount -o ro "${LOOP}p1" "$MNT"
cp -a "$MNT/." "$FATCOPY/"
umount "$MNT"
detach_image
safe_rm "$IMAGE"
mkdir -p "$ROOTFS/boot/firmware"
BOOT_MOUNT_TRIED=1
mount -t tmpfs -o size=64m handtop-test-fat "$ROOTFS/boot/firmware"
cp -a "$FATCOPY/." "$ROOTFS/boot/firmware/"
REL=$(basename "$IMG" | grep -o 'v0\.4\.[0-9]*')

R="$ROOTFS/srv/handtop-test"; [ -e "$R" ] && safe_rm -r "$R"; mkdir -p "$R"
cp "$ARCH_DIR"/* "$R/"
RN="$ROOTFS/srv/handtop-next"; [ -e "$RN" ] && safe_rm -r "$RN"; mkdir -p "$RN"
[ "$MODE" = bridge ] || cp "$NEXT_DIR"/* "$RN/"
if [ "$MODE" = bridge ]; then        # read-only: nothing here may change the published tree
  mkdir -p "$ROOTFS/srv/handtop-archive"; TREE_MOUNTED=1
  mount --bind "$TREE" "$ROOTFS/srv/handtop-archive"; mount -o remount,bind,ro "$ROOTFS/srv/handtop-archive"
  MSRC=$'URIs: copy:/srv/handtop-archive\nSuites: trixie-bridge\nComponents: main'
  # After the move: what a card follows then, published stable (it must still have the bridge's packages,
  # for going back), and this checkout's packages as the newest release.
  NSRC=$'Types: deb\nURIs: copy:/srv/handtop-archive\nSuites: trixie-stable\nComponents: main\nTrusted: yes\n\nTypes: deb\nURIs: copy:/srv/handtop-test\nSuites: ./\nTrusted: yes\n'
else
  MSRC=$'URIs: copy:/srv/handtop-test\nSuites: ./'
  NSRC=$'Types: deb\nURIs: copy:/srv/handtop-next\nSuites: ./\nTrusted: yes\n'   # r2 holds r1's packages too
fi
mkdir -p "$ROOTFS/root/m"
cp "$TOP/tools/apt/handtop-migrate" "$TOP/overlay/usr/share/keyrings/handtop-archive.asc" "$ROOTFS/root/m/"
printf '%s\n' "$OLD_SCRIPT" > "$ROOTFS/root/m/handtop-migrate-v0.6.2"
CHROOT_STARTED=1
chroot_mount

pass=0; fail=0
ok()  { echo "PASS: $*"; pass=$((pass+1)); }
bad() { echo "FAIL: $*"; fail=$((fail+1)); }
ver() { chroot "$ROOTFS" dpkg-query -W -f '${Version}' "$1" 2>/dev/null || true; }
js()  { python3 -c "import json,sys
try:
    d=json.load(sys.stdin); print($1)
except Exception as e:
    print('ERR', e)"; }
ENVV=(env HANDTOP_UPDATE_NO_POWER_ACTION=1 HANDTOP_UPDATE_CHROOT=1)
migrate() { chroot "$ROOTFS" "${ENVV[@]}" HANDTOP_MIGRATE_SOURCE="$MSRC" \
              HANDTOP_MIGRATE_YES=1 HANDTOP_MIGRATE_NO_RESTART=1 bash /root/m/handtop-migrate; }
migrate_ask() { chroot "$ROOTFS" "${ENVV[@]}" HANDTOP_MIGRATE_SOURCE="$MSRC" \
              HANDTOP_MIGRATE_NO_RESTART=1 bash "/root/m/${1:-handtop-migrate}"; }
hu() { chroot "$ROOTFS" "${ENVV[@]}" /usr/local/sbin/handtop-update "$@"; }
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
SD=/var/lib/handtop-update
SL=/etc/apt/sources.list.d
nothing_left() { [ ! -e "$ROOTFS$SL/handtop.sources" ] && [ ! -e "$ROOTFS$SL/handtop-bridge.sources" ] &&
  [ ! -e "$ROOTFS/etc/systemd/system/handtop-update-apply.service" ] &&
  [ ! -e "$ROOTFS$SD/plan.json" ] && [ ! -e "$ROOTFS$SD/migrate-undo" ] && [ "$(chroot "$ROOTFS" apt-mark showhold | sort | xargs)" = "$holds0" ]; }

echo "== the user's changes before migrating"
CONF=/etc/rg35xxh/power.conf; OTHER=/usr/local/bin/rg35xxh-theme
MOD="/usr/lib/modules/$KVER/extra/usb_f_fs_xinput.ko"
echo "# changed by the user (migrate-test)" >> "$ROOTFS$CONF"
echo "# changed by the user (migrate-test)" >> "$ROOTFS$OTHER"
MODEF=/usr/local/bin/rg35xxh-battery; chmod 700 "$ROOTFS$MODEF"     # permissions only (review #44)
MODECONF=/etc/sudoers.d/rg35xxh-lowpower; chmod 400 "$ROOTFS$MODECONF"  # dpkg keeps the conffile mode (#76)
OLDH=/usr/include/libavutil/avutil.h; KEEPH=/usr/include/libavutil/common.h   # v0.4.x's own FFmpeg (#42)
echo "/* changed by the user (migrate-test) */" >> "$ROOTFS$KEEPH"
chroot "$ROOTFS" apt-mark hold nano >/dev/null                       # the user's own hold
chroot "$ROOTFS" systemctl disable rg35xxh-bootlog.timer >/dev/null 2>&1   # a service the user turned off
holds0=$(chroot "$ROOTFS" apt-mark showhold | sort | xargs)

echo "== answering No puts everything back"
out=$(echo n | migrate_ask 2>&1 || true)
grep -q "cancelled: nothing installed" <<<"$out" && ok "No: cancelled" || bad "No: $(echo "$out" | tail -3)"
[ ! -e "$ROOTFS$SL/handtop-bridge.sources" ] && [ ! -e "$ROOTFS$SL/handtop.sources" ] &&
  [ ! -e "$ROOTFS/etc/systemd/system/handtop-update-apply.service" ] &&
  [ ! -e "$ROOTFS/var/lib/handtop-update/plan.json" ] && ok "No: sources, apply unit and plan gone" || bad "No: leftovers"
[ "$(chroot "$ROOTFS" apt-mark showhold | sort | xargs)" = "$holds0" ] && ok "No: holds as before ($holds0)" ||
  bad "No: holds $(chroot "$ROOTFS" apt-mark showhold | sort | xargs), were $holds0"

echo "== no rootfix.cpio on the boot partition: refused, nothing changed (review 2026-11-26 #65)"
mv "$ROOTFS/boot/firmware/rootfix.cpio" "$WORK/rootfix.keep"
out=$(migrate 2>&1 || true)
grep -q "no rootfix.cpio to recognise it by" <<<"$out" && nothing_left && ok "missing rootfix.cpio refused, everything put back" ||
  bad "missing rootfix.cpio: $(echo "$out" | tail -2)"
mv "$WORK/rootfix.keep" "$ROOTFS/boot/firmware/rootfix.cpio"

echo "== another source for Handtop's archive: refused before any change"
for site in junsulee119.github.io/handtop-apt apt.handtop.org handtop.github.io/handtop-apt; do
  if [ "$site" = apt.handtop.org ]; then
    other=$SL/someone-else.sources
    printf 'Types: deb\nURIs:\n https://%s/\nSuites: trixie-stable\nComponents: main\n' "$site" > "$ROOTFS$other"
  else
    other=$SL/someone-else.list
    printf 'deb https://%s trixie-stable main\n' "$site" > "$ROOTFS$other"
  fi
  out=$(migrate 2>&1 || true)
  grep -Fq "another source for Handtop's archive is set up: $other" <<<"$out" && nothing_left &&
    ok "$site source refused, nothing changed" || bad "other source: $(echo "$out" | tail -2)"
  safe_rm "$ROOTFS$other"
done

# A run killed while asking (power cut): its undo record is on the card. The answer comes from a FIFO this
# test holds open (no answer: it waits). Only processes whose root is this test's ROOTFS are killed:
# another test may run the same script in its own chroot.
kill_while_asking() {   # kill_while_asking <script in /root/m>
  local L="$ROOTFS/var/log/handtop-migrate.log" n0 ANS="$WORK/migrate-answer" MP RR p
  n0=$(stat -c %s "$L" 2>/dev/null || echo 0)
  [ -e "$ANS" ] && safe_rm "$ANS"; mkfifo "$ANS"
  migrate_ask "$1" < "$ANS" >/dev/null 2>&1 & MP=$!
  exec 7> "$ANS"
  for _ in $(seq 900); do tail -c +$((n0 + 1)) "$L" 2>/dev/null | grep "4/4 Install at the next start" >/dev/null &&
    [ -e "$ROOTFS$SD/plan.json" ] && break; sleep 1; done
  RR=$(realpath "$ROOTFS")
  for p in $(pgrep -f "bash /root/m/$1" || true); do
    [ "$(readlink "/proc/$p/root" 2>/dev/null)" = "$RR" ] && kill -9 "$p" 2>/dev/null
  done
  exec 7>&-; wait "$MP" 2>/dev/null || true; safe_rm "$ANS"
}
echo "== a run killed before the answer (power cut): the next run puts it back first (review 2026-11-26 #73)"
kill_while_asking handtop-migrate
[ -d "$ROOTFS$SD/migrate-undo" ] && [ -e "$ROOTFS$SL/handtop-bridge.sources" ] &&
  ok "killed while asking: changes and their undo record are on the card" || bad "killed run left no undo record"
out=$(echo n | migrate_ask 2>&1 || true)
grep -q "An earlier run stopped before the move was scheduled" <<<"$out" && nothing_left &&
  ok "next run put the killed run's changes back (source, unit, plan, holds)" || bad "after a killed run: $(echo "$out" | tail -3)"

echo "== the same with the previous script version (it wrote handtop.sources): this one puts it back"
kill_while_asking handtop-migrate-v0.6.2
[ -d "$ROOTFS$SD/migrate-undo" ] && [ -e "$ROOTFS$SL/handtop.sources" ] &&
  ok "the previous version, killed while asking, left its undo record" || bad "the previous version left no undo record"
out=$(echo n | migrate_ask 2>&1 || true)
grep -q "An earlier run stopped before the move was scheduled" <<<"$out" && nothing_left &&
  ok "its handtop.sources and other changes put back" || bad "after the previous version: $(echo "$out" | tail -3)"

echo "== Handtop sources left from an earlier, unfinished move point at a newer release: not used"
# (Both pointed at the newer release: if the move planned with them, it would install $VN.)
printf 'Types: deb\nURIs: copy:/srv/handtop-test\nSuites: ./\nTrusted: yes\n' > "$ROOTFS$SL/handtop.sources"
printf 'Types: deb\nURIs: copy:/srv/handtop-test\nSuites: ./\nTrusted: yes\n' > "$ROOTFS$SL/handtop-testing.sources"
[ "$MODE" = bridge ] || sed -i 's|copy:/srv/handtop-test|copy:/srv/handtop-next|' "$ROOTFS$SL/handtop.sources" "$ROOTFS$SL/handtop-testing.sources"

echo "== handtop-migrate (plan, download, schedule)"
if out=$(migrate 2>&1); then ok "handtop-migrate scheduled"; else bad "handtop-migrate failed: $(echo "$out" | tail -5)"; fi
echo "$out" | tail -12
grep -q "This card: Handtop $REL" <<<"$out" && ok "card named $REL" || bad "card not named $REL"
grep -q "kept, you changed it: $CONF" <<<"$out" && ok "changed config file announced" || bad "changed config not announced"
grep -q "you changed $OTHER" <<<"$out" && ok "changed Handtop file announced" || bad "changed file not announced"
if ! grep -Fq "you changed $MOD:" <<<"$out" &&
   [ "$(js "any(p == '$MOD' for p, _, _ in d['adoption']['stock'])" < "$ROOTFS$SD/plan.json")" = True ]; then
  ok "stock USB module recognised without a change notice"
else
  bad "stock USB module not recognised or announced as changed"
fi
[ "$(readlink "$ROOTFS/system-update")" = /var/lib/handtop-update ] && ok "maintenance boot scheduled" || bad "no marker"
[ -z "$(ver handtop)" ] && ok "nothing installed before the restart" || bad "handtop installed before the restart"

echo "== the move stops after its attempts: kept, the app can't replace it, the command resumes it (#63, #73)"
python3 - "$ROOTFS$SD/schedule.json" <<'PY'
import json, sys
d = json.load(open(sys.argv[1])); d["attempts"] = 3; json.dump(d, open(sys.argv[1], "w"))
PY
hu apply >/dev/null 2>&1 || true
st=$(hu status)
[ "$(echo "$st" | js 'd["migration_kept"] and d["kind"]')" = migrate ] && ok "plan kept after the attempt limit" || bad "status: $st"
chroot "$ROOTFS" apt-mark showhold | grep -x libavcodec61 >/dev/null && ok "FFmpeg held again meanwhile" ||
  bad "holds after the failed move: $(chroot "$ROOTFS" apt-mark showhold | xargs)"
out=$(hu download 2>&1 || true); grep -q "hasn't finished" <<<"$out" && ok "download refused while the move is kept" || bad "download: $out"
out=$(hu channel testing 2>&1 || true); grep -q "hasn't finished" <<<"$out" && ok "channel switch refused while the move is kept" || bad "channel: $out"
pid=$(echo "$st" | js 'd["plan"]')
# A cut in the middle of an attempt, after handtop-keyring was installed: its handtop.sources is there now,
# next to the bridge's source, which the resume still needs.
echo "{\"plan\": \"$pid\", \"time\": $(date +%s)}" > "$ROOTFS$SD/plan-changed.json"
kdeb=$(basename "$(ls "$ROOTFS$SD"/cache/handtop-keyring_*.deb)")
chroot "$ROOTFS" dpkg -i --force-confold "$SD/cache/$kdeb" >/dev/null &&
  [ -e "$ROOTFS$SL/handtop.sources" ] && [ -e "$ROOTFS$SL/handtop-bridge.sources" ] &&
  ok "an attempt that installed handtop-keyring: both sources there" || bad "keyring install for the cut"
deb=$(ls "$ROOTFS$SD"/cache/handtop-desktop_*.deb); printf 'XXXX' | dd of="$deb" bs=1 seek=2000 conv=notrunc status=none
out=$(hu schedule restart "$pid" 2>&1 || true)
grep -q "damaged" <<<"$out" && chroot "$ROOTFS" apt-mark showhold | grep -x libavcodec61 >/dev/null &&
  ok "a refused resume (damaged file) leaves FFmpeg held (#92)" || bad "refused resume: $out; holds: $(chroot "$ROOTFS" apt-mark showhold | xargs)"
out=$(migrate 2>&1 || true)
grep -q "didn't finish" <<<"$out" && [ "$(hu status | js 'd["scheduled"] and d["plan"]')" = "$pid" ] &&
  ok "the command resumed the same plan (a damaged file fetched again)" || bad "resume: $(echo "$out" | tail -3)"
[ -e "$ROOTFS$SL/handtop-bridge.sources" ] && ok "the bridge's source stays while the move isn't done" || bad "bridge source gone early"
! chroot "$ROOTFS" apt-mark showhold | grep -x libavcodec61 >/dev/null && ok "holds released again for the install" || bad "still held"

echo "== files changed after the plan keep the user's version (decision 2026-11-25, #64)"
CONF2=/etc/rg35xxh/lowpower.conf; OTHER2=/usr/local/bin/rg35xxh-autosleep
echo "# changed after the plan (migrate-test)" >> "$ROOTFS$CONF2"
echo "# changed after the plan (migrate-test)" >> "$ROOTFS$OTHER2"

echo "== maintenance boot (apply)"
chroot "$ROOTFS" "${ENVV[@]}" /usr/local/sbin/handtop-update apply > "$WORK/migrate-apply.out" 2>&1 || true
mv -fT "$WORK/migrate-apply.out" "$BASE_WORK/migrate-apply.out"
tail -3 "$BASE_WORK/migrate-apply.out"
st=$(chroot "$ROOTFS" "${ENVV[@]}" /usr/local/sbin/handtop-update status)
[ "$(echo "$st" | js 'd["last_result"]["ok"] and d["last_result"]["migrated_from"]')" = "$REL" ] &&
  ok "result: moved from $REL" || bad "result: $(echo "$st" | js 'd["last_result"]')"
for p in handtop handtop-core handtop-desktop handtop-video handtop-keyring handtop-profiles "handtop-modules-h700-$KVER"; do
  [ "$(ver "$p")" = "$V1" ] || bad "$p is '$(ver "$p")', expected $V1"
done
[ "$(ver handtop)" = "$V1" ] && ok "Handtop's packages at $V1"
platform=$(sed -n 's/^platform=//p' "$ROOTFS/etc/handtop/boot-abi")
[ "$platform" = h700 ] && [ "$(ver "handtop-platform-$platform")" = "$V1" ] &&
  ok "installed platform package agrees with boot-abi" || bad "installed platform package disagrees with boot-abi"
[ "$(ver libavcodec61)" = "$FF1" ] && ok "FFmpeg at Handtop's build" || bad "libavcodec61 is $(ver libavcodec61)"
[ "$(chroot "$ROOTFS" apt-mark showhold | xargs)" = nano ] && ok "v0.4.x's FFmpeg holds released, the user's own kept" ||
  bad "holds: $(chroot "$ROOTFS" apt-mark showhold | xargs)"
[ "$(chroot "$ROOTFS" systemctl is-enabled rg35xxh-bootlog.timer 2>/dev/null)" = disabled ] && ok "a service the user disabled stays disabled" ||
  bad "rg35xxh-bootlog.timer: $(chroot "$ROOTFS" systemctl is-enabled rg35xxh-bootlog.timer 2>&1)"
[ "$(chroot "$ROOTFS" systemctl is-enabled handtop-update-boot-check.service 2>/dev/null)" = enabled ] && ok "new units enabled" ||
  bad "boot-check unit not enabled"
[ -z "$(chroot "$ROOTFS" dpkg --audit)" ] && ok "dpkg --audit clean" || bad "dpkg --audit: $(chroot "$ROOTFS" dpkg --audit | head -3)"
# Allowed: the test's own config changes. handtop.sources is the package's, unchanged.
v=$(chroot "$ROOTFS" dpkg --verify handtop-core handtop-desktop handtop-video handtop-keyring handtop-profiles 2>&1 |
    grep -v -e " $CONF\$" -e " $CONF2\$" || true)
[ -z "$v" ] && ok "dpkg --verify clean (but the test's changes; handtop.sources as shipped)" || bad "dpkg --verify: $v"
[ ! -e "$ROOTFS$SL/handtop-bridge.sources" ] && [ ! -e "$ROOTFS$SL/handtop-testing.sources" ] &&
  grep -Fxq "URIs: https://apt.handtop.org" "$ROOTFS$SL/handtop.sources" &&
  grep -qx "Suites: trixie-stable" "$ROOTFS$SL/handtop.sources" && [ ! -e "$ROOTFS$SL/handtop.sources.dpkg-dist" ] &&
  ok "the card follows trixie-stable: bridge source gone, handtop.sources the package's" ||
  bad "sources after the move: $(cd "$ROOTFS$SL" && echo *)"
[ ! -e "$ROOTFS$SD/checked.json" ] && ok "the check made with the bridge's lists no longer counts" || bad "checked.json left"
[ "$(hu status | js 'd["check_again"]')" = True ] && ok "check again after migration" || bad "missing check reminder"
grep -q "changed by the user" "$ROOTFS$CONF" && [ -f "$ROOTFS$CONF.dpkg-dist" ] && ok "changed config kept, package's next to it" || bad "changed config not kept"
grep -q "changed by the user" "$ROOTFS/var/backups/handtop-migrate$OTHER" && ! grep -q "changed by the user" "$ROOTFS$OTHER" &&
  ok "changed Handtop file backed up and replaced" || bad "changed Handtop file: backup or replace missing"
RAM=DDR4; case "$(basename "$IMG")" in *DDR3*) RAM=DDR3;; esac
grep -q "^ram=$RAM$" "$ROOTFS/etc/handtop/model" && grep -q "^kernel_sha256=" "$ROOTFS/etc/handtop/boot-abi" &&
  ok "/etc/handtop/model and boot-abi written" || bad "identity files"
[ -f "$ROOTFS/boot/firmware/recovery.txt" ] && ok "recovery.txt on the boot partition" || bad "no recovery.txt"
if [ "$REL" = v0.4.0 ]; then
  grep -q '^\[rescue\]' "$ROOTFS/boot/firmware/rg35xxh-input.conf" && [ -f "$ROOTFS/boot/firmware/rg35xxh-input.conf.v0.4.0" ] &&
    ok "v0.4.0 input file is the rescue template, old one kept" || bad "v0.4.0 input file not replaced"
fi
mode_notes=$(echo "$st" | js '"\n".join(d["last_result"]["notes"][:6])')
mode_backup="$ROOTFS/var/backups/handtop-migrate/modes.json"
grep -Fq "\"$MODEF\": \"700\"" "$mode_backup" &&
  [ "$(stat -c %a "$ROOTFS$MODEF")" = 755 ] &&
  grep -Fq "Restored Handtop's permissions on 1 file" <<<"$mode_notes" &&
  grep -Fq "Added access on $MODEF (0700 to 0755)" <<<"$mode_notes" &&
  ok "$MODEF permissions restored and reported" || bad "$MODEF permissions: $mode_notes"
grep -Fq "\"$MODECONF\": \"400\"" "$mode_backup" &&
  [ "$(stat -c %a "$ROOTFS$MODECONF")" = 400 ] &&
  chroot "$ROOTFS" visudo -cf "$MODECONF" >/dev/null 2>&1 &&
  grep -Fq "Kept your permissions on $MODECONF" <<<"$mode_notes" &&
  grep -Fq "Sudoers file $MODECONF (mode 0400, expected 0440)" <<<"$mode_notes" &&
  ok "$MODECONF restrictive permissions kept and reported" || bad "$MODECONF permissions: $mode_notes"
[ ! -e "$ROOTFS$OLDH" ] && grep -q "changed by the user" "$ROOTFS$KEEPH" &&
  grep -q "removed [0-9]* unchanged file(s) of v0.4.x's own FFmpeg" "$BASE_WORK/migrate-apply.out" "$ROOTFS"/var/log/handtop-update/*.log 2>/dev/null &&
  ok "old FFmpeg leftovers removed, the user's changed one kept" ||
  bad "old FFmpeg files: $OLDH $([ -e "$ROOTFS$OLDH" ] && echo still there || echo gone), $KEEPH $(grep -c "changed by the user" "$ROOTFS$KEEPH" 2>&1)"
grep -q "changed after the plan" "$ROOTFS$CONF2" && ok "config file changed after the plan: the user's version stays" ||
  bad "$CONF2 replaced"
grep -q "changed after the plan" "$ROOTFS/var/backups/handtop-migrate$OTHER2.changed-after-plan" 2>/dev/null &&
  ! grep -q "changed after the plan" "$ROOTFS$OTHER2" && ok "other file changed after the plan: saved, then Handtop's" ||
  bad "$OTHER2: no .changed-after-plan backup"
grep -q "after the move was planned" <<<"$st" && ok "the result lists them" || bad "not in the result"
for u in handtop-recovery.service handtop-update-boot-check.service; do
  [ "$(chroot "$ROOTFS" systemctl is-enabled "$u" 2>/dev/null)" = enabled ] && ok "$u enabled (#83)" || bad "$u not enabled"
done
lnk=/usr/lib/aarch64-linux-gnu/libavcodec.so
[ ! -L "$ROOTFS$lnk" ] || chroot "$ROOTFS" dpkg -S "$lnk" >/dev/null 2>&1 &&
  ok "v0.4.x's unversioned FFmpeg link gone or a package's (#75)" || bad "$lnk left, no package owns it"
[ ! -L "$ROOTFS/system-update" ] && ok "marker removed" || bad "marker still there"
[ -f "$ROOTFS/usr/local/lib/rg35xxh-update/handtop_update/app.py" ] && ok "Update app installed" || bad "no Update app"
[ "$(cat "$ROOTFS/usr/sbin/policy-rc.d" 2>/dev/null)" = "$(printf '#!/bin/sh\nexit 101')" ] && ok "policy-rc.d as before" || bad "policy-rc.d changed"

echo "== a stale undo record after the move never undoes it (review 2026-11-27 #84)"
mkdir -p "$ROOTFS$SD/migrate-undo/orig"; echo /usr/local/sbin/handtop-update > "$ROOTFS$SD/migrate-undo/ABSENT"
out=$(migrate 2>&1 || true)
grep -q "has Handtop's packages already" <<<"$out" && [ -x "$ROOTFS/usr/local/sbin/handtop-update" ] &&
  [ ! -e "$ROOTFS$SD/migrate-undo" ] && ok "stale record dropped, packaged worker kept" || bad "stale undo record: $(echo "$out" | tail -2)"

echo "== a second run is refused"
out=$(migrate 2>&1 || true)
grep -q "has Handtop's packages already" <<<"$out" && ok "second run refused" || bad "second run: $(echo "$out" | tail -2)"
echo "== the first update after the move: to $VN (test archives in place of the live one)"
printf '%s' "$NSRC" > "$ROOTFS$SL/handtop.sources"
# The package cache for the changed sources first: under arm64 emulation, with other tests running,
# rebuilding it from Debian's full lists can take longer than the worker's limit for apt-mark
# (APT_MARK_TIMEOUT; a card does it natively, and the device test covers that).
chroot "$ROOTFS" apt-get update -qq >/dev/null 2>&1 || true
update_to "$VN" "the first update after the move"
st=$(hu status)
[ "$(ver handtop)" = "$VN" ] && [ "$(ver handtop-core)" = "$VN" ] && ok "Handtop at $VN" || bad "handtop $(ver handtop), core $(ver handtop-core)"
[ "$(echo "$st" | js 'd["previous_release"]')" = "$V1" ] && ok "previous/ is $V1" || bad "previous: $(echo "$st" | js 'd["previous_release"]')"
[ -z "$(chroot "$ROOTFS" dpkg --audit)" ] && ok "dpkg --audit clean after the update" || bad "dpkg --audit after the update"

echo "$REL: $pass passed, $fail failed"
[ "$fail" = 0 ]
