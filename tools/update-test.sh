#!/bin/bash
# Test the update worker (handtop-update) and handtop-recovery in a chroot copy of a finished build's
# root filesystem, against a local test archive with a newer build of every Handtop package and of
# Handtop's FFmpeg. Covers: check / download / schedule / apply, v0.5.1-style platform dependencies,
# going back without the profiles package, a wrong-platform refusal, frozen package lists, recovery.txt
# both ways (FFmpeg taken back too, keyring not), damaged downloads, the attempt limit, a power cut
# while installing, a cut after the result was written, a stopped maintenance boot, a foreign
# /system-update, battery readings, the new-image check, the channel switch and the last-known-good
# tool copies. No restart happens (HANDTOP_UPDATE_NO_POWER_ACTION). The maintenance boot itself
# (systemd, console) is tested in QEMU and on the device (docs/services/update.md).
#
#   sudo SRC_WORK=/path/to/finished/work tools/update-test.sh   (in a second checkout or worktree:
#   its own work/ is the scratch copy; SRC_WORK is only read)
set -euo pipefail
source "$(dirname "$(realpath "$0")")/../build/config.sh"
source "$TOP/build/lib/chroot.sh"
SRC_WORK="$(realpath "${SRC_WORK:?SRC_WORK: the work directory of a finished build}")"
[ "$(realpath -m "$WORK")" != "$SRC_WORK" ] || die "WORK must be a scratch directory, not SRC_WORK"
assert_scratch_copy "$SRC_WORK"
[ -d "$SRC_WORK/rootfs/usr" ] || die "no finished rootfs in $SRC_WORK"
ls "$SRC_WORK"/pkg-ffmpeg/*.deb >/dev/null || die "no FFmpeg packages in $SRC_WORK/pkg-ffmpeg"

cleanup() {
  if [ "$BOOT_MOUNT_TRIED" = 1 ] && mountpoint -q "$ROOTFS/boot/firmware"; then
    umount "$ROOTFS/boot/firmware" || true
  fi
  if [ "$CHROOT_STARTED" = 1 ]; then chroot_umount --mounts-only; fi
  assert_no_mounts "$RUN_DIR"
  WORK="$BASE_WORK" safe_rm -r "$RUN_DIR"
}

chroot_test_lock
assert_no_mounts "$SRC_WORK/rootfs"
BASE_WORK=$WORK
RUN_DIR=$(mktemp -d "$BASE_WORK/update-test.XXXXXX")
WORK=$RUN_DIR
ROOTFS="$WORK/rootfs"
ROCKNIX_EX="$WORK/rocknix"
CHROOT_STARTED=0 BOOT_MOUNT_TRIED=0
trap cleanup EXIT
export WORK   # The build steps below source config.sh and need the same scratch directory.
echo "== scratch directory $WORK"
echo "== copy of $SRC_WORK/rootfs"
rsync -aHAXx --delete --numeric-ids "$SRC_WORK/rootfs/" "$ROOTFS/"
ln -sfn "$SRC_WORK/rocknix" "$ROCKNIX_EX"
# What 05 does with the overlay (the rootfs may be older than this checkout).
rsync -a --chown=root:root --chmod=D755,F644 "$TOP/overlay/" "$ROOTFS/"
chmod 755 "$ROOTFS"/usr/local/sbin/* "$ROOTFS"/usr/local/bin/*
chmod 0440 "$ROOTFS"/etc/sudoers.d/rg35xxh-*
# The steps that install from src/ and changed since the finished build (its rootfs may be older):
# without them the packages would lack generated files (build-debs.py refuses that).
"$TOP/build/07d-theme.sh" >/dev/null
"$TOP/build/07f-update-app.sh" >/dev/null
"$TOP/build/07g-profiles.sh" >/dev/null
"$TOP/build/07h-reporter.sh" >/dev/null
"$TOP/build/07i-datetime.sh" >/dev/null
"$TOP/build/07j-doom.sh" >/dev/null

echo "== release 1: the packages 09b builds and installs"
# 09b mounts this private rootfs too. Include any mounts it leaves on failure.
CHROOT_STARTED=1
HANDTOP_FFMPEG_PKGS="$SRC_WORK/pkg-ffmpeg" "$TOP/build/09b-packages.sh"
V1=$(chroot "$ROOTFS" dpkg-query -W -f '${Version}' handtop)
FF1="$FFMPEG_HANDTOP_VERSION"
FF2="${FFMPEG_DEBIAN_VERSION}+handtop$((FFMPEG_HANDTOP_REV + 1))"

echo "== FFmpeg $FF2: the same build repacked under a newer version"
FFD="$WORK/ff2"; [ -e "$FFD" ] && safe_rm -r "$FFD"; mkdir -p "$FFD/x"
for d in "$SRC_WORK"/pkg-ffmpeg/*.deb; do
  x="$FFD/x/$(basename "$d" .deb)"
  dpkg-deb -R "$d" "$x"
  for c in control shlibs; do   # literal string replacement (\Q..\E): versions contain . and +
    if [ -f "$x/DEBIAN/$c" ]; then FF1="$FF1" FF2="$FF2" perl -pi -e 's/\Q$ENV{FF1}\E/$ENV{FF2}/g' "$x/DEBIAN/$c"; fi
  done
  grep -q "^Version: $FF2\$" "$x/DEBIAN/control" || die "repack of $(basename "$d") failed"
  dpkg-deb --root-owner-group -b "$x" "$FFD/" >/dev/null
done
safe_rm -r "$FFD/x"

echo "== release 2: one changed script, newer version, depends on FFmpeg $FF2"
F=/usr/local/sbin/rg35xxh-bootlog
cp -a "$ROOTFS$F" "$WORK/bootlog.orig"
echo "# update-test release 2" >> "$ROOTFS$F"
V2="$V1+t2"
P2="$WORK/pkg2"; [ -e "$P2" ] && safe_rm -r "$P2"
HANDTOP_FFMPEG_VERSION="$FF2" python3 "$TOP/build/pkg/build-debs.py" "$ROOTFS" "$P2" "$V2"
KSHA=$(sed -n 's/^kernel_sha256=//p' "$ROOTFS/etc/handtop/boot-abi")
python3 "$TOP/build/pkg/build-platform-debs.py" "$ROOTFS" "$P2" "$V2" "$KVER" "$KSHA"
cp -a "$WORK/bootlog.orig" "$ROOTFS$F"          # the card still has release 1

echo "== release 1 fixture: v0.5.1's direct platform dependency, without profiles"
# Keep the matching rootfs and archive on the same fixture versions. Only the two metapackages
# need repacking, so the test also works with a finished build from after the profile split.
R="$ROOTFS/srv/handtop-test"; [ -e "$R" ] && safe_rm -r "$R"; mkdir -p "$R"
for p in handtop-platform-h700 handtop; do
  d="$WORK/pkg/${p}_${V1}_all.deb"
  x="$WORK/legacy-$p"
  dpkg-deb -R "$d" "$x"
  case "$p" in
    handtop-platform-h700) sed -i '/^Provides: handtop-platform /d; /^Conflicts: handtop-platform$/d' "$x/DEBIAN/control" ;;
    handtop) sed -i '/^Depends: /{s/, handtop-profiles (= [^)]*)//; s/handtop-platform (/handtop-platform-h700 (/;}' "$x/DEBIAN/control" ;;
  esac
  dpkg-deb --root-owner-group -b "$x" "$d" >/dev/null
  safe_rm -r "$x"
done
safe_rm "$WORK/pkg/handtop-profiles_${V1}_all.deb"
cp "$WORK"/pkg/*.deb "$P2"/*.deb "$SRC_WORK"/pkg-ffmpeg/*.deb "$FFD"/*.deb "$R/"
chroot "$ROOTFS" dpkg -i "/srv/handtop-test/handtop-platform-h700_${V1}_all.deb" "/srv/handtop-test/handtop_${V1}_all.deb"
chroot "$ROOTFS" dpkg --purge handtop-profiles
index() {   # index [exclude-glob]: Packages + Release of the test archive (Origin Handtop)
  local T="$ROOTFS/srv/idx-tmp" f
  [ -e "$T" ] && safe_rm -r "$T"; mkdir -p "$T"
  for f in "$R"/*.deb; do
    # shellcheck disable=SC2254  # the argument is a glob on purpose
    case "$(basename "$f")" in ${1:-__none__}) ;; *) ln -s "../handtop-test/$(basename "$f")" "$T/" ;; esac
  done
  (cd "$ROOTFS/srv" && dpkg-scanpackages -m idx-tmp /dev/null 2>/dev/null | sed 's|^Filename: idx-tmp/|Filename: ./|' > "$R/Packages")
  (cd "$R" && apt-ftparchive -o APT::FTPArchive::Release::Origin=Handtop -o APT::FTPArchive::Release::Label=Handtop \
      -o APT::FTPArchive::Release::Suite=trixie-stable release . > "$WORK/Release" && mv "$WORK/Release" Release)
}
index

# Offline: only the test archive (flat, trusted; copy: so apt fills its cache as with https) as the Handtop source; Debian's sources off.
mkdir -p "$WORK/sources-off"
mv "$ROOTFS"/etc/apt/sources.list "$ROOTFS"/etc/apt/sources.list.d/*.list "$WORK/sources-off/" 2>/dev/null || true
printf 'Types: deb\nURIs: copy:/srv/handtop-test\nSuites: ./\nTrusted: yes\n' > "$ROOTFS/etc/apt/sources.list.d/handtop.sources"
SRCF=/etc/apt/sources.list.d/handtop.sources
edited=$(md5sum < "$ROOTFS$SRCF" | cut -d' ' -f1)

chroot_mount
# The real dpkg settings: no build-time unsafe I/O for these tests.
safe_rm "$ROOTFS/etc/dpkg/dpkg.cfg.d/99build-unsafe-io"
BUILD_POLICY=$(cat "$ROOTFS/usr/sbin/policy-rc.d")
pass=0; fail=0
ok()   { echo "PASS: $*"; pass=$((pass+1)); }
bad()  { echo "FAIL: $*"; fail=$((fail+1)); }
hu()   { chroot "$ROOTFS" env HANDTOP_UPDATE_NO_POWER_ACTION=1 HANDTOP_UPDATE_CHROOT=1 ${HU_ENV:-} /usr/local/sbin/handtop-update "$@"; }
hr()   { chroot "$ROOTFS" env HANDTOP_UPDATE_NO_POWER_ACTION=1 /usr/local/sbin/handtop-recovery; }
ver()  { chroot "$ROOTFS" dpkg-query -W -f '${Version}' "$1" 2>/dev/null || echo none; }
js()   { python3 -c "import json,sys
try:
    d=json.load(sys.stdin); print($1)
except Exception as e:
    print('ERR', e)"; }
S=/var/lib/handtop-update
expect_versions() {   # expect_versions <handtop version> <ffmpeg version>
  local p v
  for p in handtop handtop-core handtop-desktop handtop-video handtop-platform-h700 "handtop-modules-h700-$KVER"; do
    v=$(ver "$p"); [ "$v" = "$1" ] || { bad "$p is $v, expected $1"; return; }
  done
  v=$(ver libavcodec61); [ "$v" = "$2" ] || { bad "libavcodec61 is $v, expected $2"; return; }
  v=$(ver handtop-profiles)
  if [ "$1" = "$V1" ]; then
    [ "$v" = none ] && [ ! -e "$ROOTFS/usr/local/bin/handtop-profile" ] ||
      { bad "handtop-profiles ($v) or its command still on release 1"; return; }
  else
    [ "$v" = "$1" ] && [ -x "$ROOTFS/usr/local/bin/handtop-profile" ] ||
      { bad "handtop-profiles ($v) or its command missing on release 2"; return; }
  fi
  ok "Handtop at $1, FFmpeg at $2, profiles as expected"
}
clean_dpkg() {
  [ -z "$(chroot "$ROOTFS" dpkg --audit)" ] && ok "dpkg --audit clean ($1)" || bad "dpkg --audit not clean ($1)"
  # dpkg --verify exits 0 even when files differ: read what it prints. Only the test's own edit is allowed.
  local v; v=$(chroot "$ROOTFS" dpkg --verify handtop-core handtop-desktop handtop-video handtop-keyring 2>&1 | grep -v " $SRCF\$" || true)
  [ -z "$v" ] && ok "dpkg --verify clean ($1)" || bad "dpkg --verify ($1): $v"
}
no_marker() { [ ! -L "$ROOTFS/system-update" ] && [ ! -e "$ROOTFS/system-update" ]; }
policy_back() { [ "$(cat "$ROOTFS/usr/sbin/policy-rc.d" 2>/dev/null)" = "$BUILD_POLICY" ] && [ ! -e "$ROOTFS/usr/sbin/policy-rc.d.handtop-saved" ]; }
dl() { hu check >/dev/null || true; hu download; }
# The boot partition: recovery reads recovery.txt only from a mounted filesystem.
# The boot partition as a small tmpfs with the build's KERNEL (an update with the modules package checks it).
fat_on()  { mkdir -p "$ROOTFS/boot/firmware"; BOOT_MOUNT_TRIED=1
            mount -t tmpfs -o size=96m handtop-test-fat "$ROOTFS/boot/firmware"
            cp "$ROCKNIX_EX/boot/KERNEL" "$ROOTFS/boot/firmware/KERNEL"; }
fat_off() { umount "$ROOTFS/boot/firmware"; BOOT_MOUNT_TRIED=0; }

echo "== FFmpeg holds released (09b), units"
[ -z "$(chroot "$ROOTFS" apt-mark showhold)" ] && ok "no holds left" || bad "holds: $(chroot "$ROOTFS" apt-mark showhold | xargs)"
for u in handtop-update-apply handtop-update-boot-check handtop-recovery; do
  grep -qx "$u.service" "$ROOTFS/var/lib/handtop/units-enabled" && ok "$u enabled once" || bad "$u not in units-enabled"
done
grep -qx "group:systemd-journal" "$ROOTFS/var/lib/handtop/units-enabled" && ok "systemd-journal group recorded once" \
  || bad "group:systemd-journal not in units-enabled"
chroot "$ROOTFS" id -nG "$USER_NAME" | tr ' ' '\n' | grep -qx systemd-journal && ok "$USER_NAME can read the system journal" \
  || bad "$USER_NAME is not in systemd-journal"
hu download >/dev/null 2>&1 && bad "download without a check" || ok "download needs a check first"

echo "== a local .deb with a missing dependency (#32)"
mkdir -p "$WORK/broken/DEBIAN"
cat > "$WORK/broken/DEBIAN/control" <<'DEB'
Package: local-test-app
Version: 1
Architecture: all
Depends: missing-test-lib
Maintainer: Update test <test@example.invalid>
Description: Test the missing dependency message
DEB
dpkg-deb --root-owner-group -b "$WORK/broken" "$ROOTFS/tmp/local-test-app.deb" >/dev/null
if chroot "$ROOTFS" dpkg -i /tmp/local-test-app.deb; then
  bad "the dummy package unexpectedly configured"
fi
if out=$(hu check); then
  bad "check accepted broken dependencies"
elif [[ "$out" == *"local-test-app needs missing-test-lib"* && "$out" == *"sudo apt --fix-broken install"* &&
        "$out" == *"/var/log/handtop-update/"* ]] && no_marker && [ ! -e "$ROOTFS$S/schedule.json" ]; then
  ok "check explains the missing dependency and schedules nothing"
else
  bad "missing dependency: $out"
fi
[ "$(js 'd["ok"] or d.get("planned", False)' < "$ROOTFS$S/checked.json")" = False ] &&
  ok "failed planning left no successful check" || bad "failed plan counted as a check"
chroot "$ROOTFS" dpkg --purge local-test-app

echo "== check"
out=$(hu check || true); echo "$out" | head -20
[ "$(js 'd["coverage"]["reason"]' <<<"$out")" = custom ] &&
  ok "the local archive is reported as custom" || bad "coverage: $out"
for p in handtop handtop-core handtop-desktop handtop-video handtop-keyring handtop-profiles handtop-platform-h700 "handtop-modules-h700-$KVER"; do
  names=$(echo "$out" | js "[u['name'] for u in d['updates']]"); grep -q "'$p'" <<<"$names" || bad "check misses $p"
done
[ "$(echo "$out" | js "[u['new'] for u in d['updates'] if u['name']=='libavcodec61'][0]")" = "$FF2" ] && ok "check lists Handtop and FFmpeg $FF2" || bad "check: $out"
[ "$(echo "$out" | js 'd["new_image_needed"]')" = "[]" ] && ok "no new image needed" || bad "new image: $(echo "$out" | js 'd["new_image_needed"]')"

echo "== download"
chroot "$ROOTFS" apt-mark auto libavutil59 >/dev/null    # a dependency: must stay automatic
out=$(dl || true); echo "$out"
[ "$(echo "$out" | js 'd["ok"] and d["rollback"]["possible"]')" = True ] && ok "download; going back possible" || bad "download: $out"
[ -f "$ROOTFS$S/previous.next/manifest.json" ] && ok "release 1 staged as previous.next" || bad "nothing staged"
[ ! -e "$ROOTFS$S/previous" ] && ok "previous/ untouched until the install starts" || bad "previous/ changed at download"
grep -q libavcodec61 "$ROOTFS$S/previous.next/manifest.json" && ok "FFmpeg $FF1 kept for going back" || bad "FFmpeg not kept"
grep -q '"handtop-keyring"' "$ROOTFS$S/previous.next/manifest.json" && bad "keyring kept for going back" || ok "keyring not kept (never taken back)"

echo "== the package lists change after the download (release 2 leaves the index): the plan still holds"
index 'handtop*t2*'
chroot "$ROOTFS" apt-get update -qq >/dev/null 2>&1 || true
out=$(hu schedule || true); echo "$out"
[ -L "$ROOTFS/system-update" ] && ok "marker set" || bad "no marker"
out2=$(hu schedule || true)
[ "$(echo "$out2" | js 'd["ok"]')" = True ] && ok "scheduling the same plan again is harmless" || bad "reschedule: $out2"
hu download >/dev/null 2>&1 && bad "download replaced a scheduled plan" || ok "download refused while scheduled"

echo "== apply with tty1 unavailable (HANDTOP_UPDATE_CHROOT)"
fat_on; out=$(hu apply || true); fat_off; echo "$out"
[[ "$out" == *"Preparing the update."*"Checking the downloaded files."*"Checking the release kept for going back."* ]] &&
  grep -Eq 'Handtop: Installing updates \([0-9]+%\): [a-z0-9]' <<<"$out" &&
  ok "preparation and apt progress without tty1" || bad "missing progress without tty1"
# (captured first: with pipefail, grep -q closing the pipe early would fail the pipeline)
autos=$(chroot "$ROOTFS" apt-mark showauto)
grep -qx libavutil59 <<<"$autos" && ok "a dependency stays marked automatic" || bad "libavutil59 became manual"
expect_versions "$V2" "$FF2"
grep -q "update-test release 2" "$ROOTFS$F" && ok "changed file installed" || bad "changed file not installed"
no_marker && ok "marker removed" || bad "marker still there"
policy_back && ok "build's policy-rc.d put back, ours gone" || bad "policy-rc.d: $(cat "$ROOTFS/usr/sbin/policy-rc.d" 2>/dev/null)"
st=$(hu status)
[ "$(echo "$st" | js 'd["last_result"]["ok"] and d["last_result"]["rollback_available"]')" = True ] && ok "result: ok, going back available" || bad "result: $st"
[ "$(js 'd["check_again"]' <<<"$st")" = True ] && ok "check again after installation" || bad "missing check reminder"
[ "$(echo "$st" | js 'd["previous_release"]')" = "$V1" ] && ok "previous/ is release 1 now" || bad "previous: $(echo "$st" | js 'd["previous_release"]')"
[ "$(md5sum < "$ROOTFS$SRCF" | cut -d' ' -f1)" = "$edited" ] && ok "edited handtop.sources kept" || bad "edited handtop.sources replaced"
clean_dpkg "after the update"
index
chroot "$ROOTFS" apt-get update -qq >/dev/null 2>&1 || true

echo "== recovery.txt: joypad=previous, handtop=previous (FFmpeg goes back too, the keyring doesn't)"
fat_on
printf '\xef\xbb\xbfJoypad=Previous\r\nhandtop=previous\r\n' > "$ROOTFS/boot/firmware/recovery.txt"
hr || true
grep -q '^joypad=none' "$ROOTFS/boot/firmware/recovery.txt" && ok "recovery.txt reset" || bad "recovery.txt not reset"
[ ! -e "$ROOTFS$S/recovery-request.json" ] && ok "saved request done" || bad "saved request left"
modpath=$(chroot "$ROOTFS" modinfo -k "$KVER" -n rocknix-singleadc-joypad || true)
[[ "$modpath" == */updates/handtop-recovery/* ]] && ok "joypad override used" || bad "joypad resolves to $modpath"
[ -L "$ROOTFS/system-update" ] && [ "$(hu status | js 'd["kind"]')" = recovery ] && ok "going back scheduled" || bad "no recovery plan"
[ "$(js 'd["remove"]' < "$ROOTFS$S/plan.json")" = "['handtop-profiles']" ] &&
  ok "going back plans to remove handtop-profiles" || bad "recovery's remove set"
hu apply || true
expect_versions "$V1" "$FF1"
[ "$(ver handtop-keyring)" = "$V2" ] && ok "keyring stays at release 2" || bad "keyring is $(ver handtop-keyring)"
[ "$(hu status | js 'd["check_again"]')" = False ] && ok "no install reminder after recovery" || bad "reminder after recovery"
grep -q "update-test release 2" "$ROOTFS$F" && bad "release 2 file still there" || ok "release 1 file back"
[ "$(md5sum < "$ROOTFS$SRCF" | cut -d' ' -f1)" = "$edited" ] && ok "edited handtop.sources kept" || bad "edited handtop.sources replaced"
clean_dpkg "after going back"

echo "== a cut after the request was saved: the next start finishes it (joypad=current)"
printf 'joypad=none\r\nhandtop=none\r\n' > "$ROOTFS/boot/firmware/recovery.txt"
printf '{"joypad": "current", "handtop": "none"}' > "$ROOTFS$S/recovery-request.json"
hr || true
modpath=$(chroot "$ROOTFS" modinfo -k "$KVER" -n rocknix-singleadc-joypad || true)
[[ "$modpath" != */updates/* ]] && ok "joypad=current finished from the saved request" || bad "joypad still $modpath"
printf 'joypad=current\n' > "$ROOTFS/boot/firmware/recovery.txt"
hr || true
modpath=$(chroot "$ROOTFS" modinfo -k "$KVER" -n rocknix-singleadc-joypad || true)
[[ "$modpath" != */updates/* ]] && ok "joypad=current again: re-indexed, still the packaged driver" || bad "joypad $modpath"
echo "== each joypad request alone restarts once (review 2026-11-26 #70: /lib is /usr/lib)"
printf 'joypad=previous\r\n' > "$ROOTFS/boot/firmware/recovery.txt"
out=$(hr 2>&1 || true)
modpath=$(chroot "$ROOTFS" modinfo -k "$KVER" -n rocknix-singleadc-joypad || true)
grep -q "would reboot now" <<<"$out" && [[ "$modpath" == */updates/handtop-recovery/* ]] &&
  ok "joypad=previous alone: override used, restart asked" || bad "joypad=previous alone: $modpath; $(echo "$out" | tail -2)"
printf 'joypad=current\r\n' > "$ROOTFS/boot/firmware/recovery.txt"
out=$(hr 2>&1 || true)
modpath=$(chroot "$ROOTFS" modinfo -k "$KVER" -n rocknix-singleadc-joypad || true)
grep -q "would reboot now" <<<"$out" && [ -n "$modpath" ] && [[ "$modpath" != */updates/* ]] &&
  ok "joypad=current alone: packaged driver, restart asked" || bad "joypad=current alone: $modpath; $(echo "$out" | tail -2)"
echo "== a request edited again on a PC before it was acknowledged: the newer one counts (#71)"
src=$(printf 'joypad=previous\r\n' | sha256sum | cut -d' ' -f1)          # the file the saved request came from
printf '{"joypad": "previous", "handtop": "none", "acked": false, "src": "%s", "id": "t1"}' "$src" > "$ROOTFS$S/recovery-request.json"
printf 'joypad=current\r\n' > "$ROOTFS/boot/firmware/recovery.txt"
hr >/dev/null 2>&1 || true
modpath=$(chroot "$ROOTFS" modinfo -k "$KVER" -n rocknix-singleadc-joypad || true)
[ -n "$modpath" ] && [[ "$modpath" != */updates/* ]] && ok "the newer request (current) was acted on" || bad "acted on the saved one: $modpath"
echo "== ... and set back to none on a PC: the saved request is cancelled (#106)"
printf '{"joypad": "none", "handtop": "previous", "acked": false, "src": "%s", "id": "t2"}' "$src" > "$ROOTFS$S/recovery-request.json"
printf 'joypad=none\r\nhandtop=none\r\n' > "$ROOTFS/boot/firmware/recovery.txt"
out=$(hr 2>&1 || true)
[ ! -e "$ROOTFS$S/recovery-request.json" ] && no_marker && grep -q "cancelled" <<<"$out" &&
  ok "cancelled on the PC: nothing scheduled" || bad "cancel: $(echo "$out" | tail -2)"
echo "== handtop=previous with unfinished dpkg work on another package: refused, nothing scheduled (round 5)"
x="$WORK/ut-pending2"; mkdir -p "$x/DEBIAN"
printf 'Package: ut-pending2\nVersion: 1\nArchitecture: all\nMaintainer: t <t@t>\nDescription: t\n' > "$x/DEBIAN/control"
dpkg-deb --root-owner-group -b "$x" "$ROOTFS/root/ut-pending2.deb" >/dev/null
chroot "$ROOTFS" dpkg --unpack /root/ut-pending2.deb >/dev/null 2>&1
[ -d "$ROOTFS$S/previous" ] && cp -a "$ROOTFS$S/previous" "$ROOTFS$S/previous.old"   # as after a failed update (#110)
kept=$(md5sum < "$ROOTFS$S/previous/manifest.json" 2>/dev/null || echo none)
printf 'handtop=previous\r\n' > "$ROOTFS/boot/firmware/recovery.txt"
out=$(hr 2>&1 || true)
no_marker && grep -q "unfinished work on other packages" <<<"$out" && ok "refused before anything changed" ||
  bad "handtop=previous with unfinished work: $(echo "$out" | tail -2)"
[ -d "$ROOTFS$S/previous.old" ] && [ "$(md5sum < "$ROOTFS$S/previous/manifest.json")" = "$kept" ] &&
  ok "refused: the kept releases weren't swapped (#110)" || bad "a refused request swapped previous / previous.old"
[ -d "$ROOTFS$S/previous.old" ] && safe_rm -r "$ROOTFS$S/previous.old"
chroot "$ROOTFS" dpkg --purge ut-pending2 >/dev/null 2>&1; safe_rm "$ROOTFS/root/ut-pending2.deb"
echo "== the boot partition missing: a request not yet acknowledged waits (review 2026-11-26 #71)"
fat_off
under=$(md5sum < "$ROOTFS/boot/firmware/recovery.txt" 2>/dev/null || echo none)
printf '{"joypad": "current", "handtop": "none", "acked": false}' > "$ROOTFS$S/recovery-request.json"
hr >/dev/null 2>&1 || true
[ "$(md5sum < "$ROOTFS/boot/firmware/recovery.txt" 2>/dev/null || echo none)" = "$under" ] && grep -q '"acked": false' "$ROOTFS$S/recovery-request.json" &&
  ok "nothing written to the folder under the mount point, request kept" || bad "request acknowledged without the FAT"
fat_on
printf 'joypad=current\r\n' > "$ROOTFS/boot/firmware/recovery.txt"
hr >/dev/null 2>&1 || true
[ ! -e "$ROOTFS$S/recovery-request.json" ] && grep -q '^joypad=none' "$ROOTFS/boot/firmware/recovery.txt" &&
  ok "with the FAT back: acknowledged on it and done" || bad "request with the FAT back"
head -c 70000 /dev/zero | tr '\0' 'x' > "$ROOTFS/boot/firmware/recovery.txt"
hr || true; no_marker && ok "oversized recovery.txt ignored" || bad "oversized recovery.txt acted on"
fat_off

echo "== the platform in the downloaded plan differs from boot-abi at apply"
dl >/dev/null
hu schedule >/dev/null
abi="$ROOTFS/etc/handtop/boot-abi"
cp -p "$abi" "$WORK/boot-abi.orig"
sed -i 's/^platform=.*/platform=rk3566/' "$abi"
status_before=$(sha256sum < "$ROOTFS/var/lib/dpkg/status")
kept_before=$(sha256sum < "$ROOTFS$S/previous/manifest.json")
fat_on; hu apply >/dev/null 2>&1 || true; fat_off
cp -p "$WORK/boot-abi.orig" "$abi"
st=$(hu status)
[ "$(echo "$st" | js 'd["last_result"]["ok"]')" = False ] &&
  grep -q 'the plan names handtop-platform-h700 but /etc/handtop/boot-abi requires handtop-platform-rk3566' <<<"$st" &&
  no_marker && [ ! -e "$ROOTFS$S/plan-changed.json" ] &&
  [ "$(sha256sum < "$ROOTFS/var/lib/dpkg/status")" = "$status_before" ] &&
  [ "$(sha256sum < "$ROOTFS$S/previous/manifest.json")" = "$kept_before" ] &&
  ok "wrong platform refused before dpkg or kept release changed" || bad "wrong-platform plan: $st"
expect_versions "$V1" "$FF1"

echo "== damaged download, same size"
out=$(dl || true)
deb=$(ls "$ROOTFS$S"/cache/handtop-desktop_*.deb)
printf 'XXXX' | dd of="$deb" bs=1 seek=2000 conv=notrunc status=none
out=$(hu schedule || true)
grep -q damaged <<<"$out" && ok "schedule refuses a damaged file" || bad "schedule: $out"
hu cancel >/dev/null; out=$(dl || true); hu schedule >/dev/null || true
deb=$(ls "$ROOTFS$S"/cache/handtop-desktop_*.deb)
printf 'XXXX' | dd of="$deb" bs=1 seek=2000 conv=notrunc status=none
hu apply || true
expect_versions "$V1" "$FF1"
no_marker && ok "marker removed after the refusal" || bad "marker left"
[ "$(hu status | js 'd["last_result"]["ok"]')" = False ] && ok "refusal recorded" || bad "refusal not recorded"
clean_dpkg "after the refused install"

echo "== attempt limit"
hu cancel >/dev/null || true; dl >/dev/null || true; hu schedule >/dev/null || true
python3 - "$ROOTFS$S/schedule.json" <<'P'
import json, sys; p = sys.argv[1]; d = json.load(open(p)); d["attempts"] = 3; json.dump(d, open(p, "w"))
P
hu apply || true
expect_versions "$V1" "$FF1"
no_marker && ok "gives up after 3 attempts" || bad "still scheduled after 3 attempts"

echo "== unfinished dpkg work before the first change: refused, nothing run, kept release untouched (#66, #67)"
dl >/dev/null || true; hu schedule >/dev/null || true
x="$WORK/ut-pending"; mkdir -p "$x/DEBIAN"
printf 'Package: ut-pending\nVersion: 1\nArchitecture: all\nMaintainer: t <t@t>\nDescription: t\n' > "$x/DEBIAN/control"
printf '#!/bin/sh\ntouch /root/ut-pending-configured\n' > "$x/DEBIAN/postinst"; chmod 755 "$x/DEBIAN/postinst"
dpkg-deb --root-owner-group -b "$x" "$ROOTFS/root/ut-pending.deb" >/dev/null
chroot "$ROOTFS" dpkg --unpack /root/ut-pending.deb >/dev/null 2>&1
kept=$(md5sum < "$ROOTFS$S/previous/manifest.json" 2>/dev/null || echo none)
fat_on; hu apply >/dev/null 2>&1 || true; fat_off
st=$(hu status)
[ "$(echo "$st" | js 'd["last_result"]["ok"]')" = False ] && grep -q "nothing changed" <<<"$st" &&
  ok "apply refused: unfinished work outside the plan" || bad "apply with unfinished work: $(echo "$st" | js 'd["last_result"]')"
[ ! -e "$ROOTFS/root/ut-pending-configured" ] && ok "its maintainer script did not run" || bad "dpkg --configure -a ran it"
[ "$(md5sum < "$ROOTFS$S/previous/manifest.json" 2>/dev/null || echo none)" = "$kept" ] &&
  ok "the kept release is the one from before (not replaced by a refused install)" || bad "kept release replaced"
chroot "$ROOTFS" dpkg --purge ut-pending >/dev/null 2>&1; safe_rm "$ROOTFS/root/ut-pending.deb"
[ -e "$ROOTFS/root/ut-pending-configured" ] && safe_rm "$ROOTFS/root/ut-pending-configured"

echo "== a cleanup cut short: finished at the next start, the plan doesn't look kept (#91)"
dl >/dev/null || true
pid=$(hu status | js 'd["plan"]')
printf '{"plan": "%s", "ok": true, "keep_plan": false}' "$pid" > "$ROOTFS$S/cleanup.json"
hu boot-check >/dev/null 2>&1 || true
[ ! -e "$ROOTFS$S/plan.json" ] && [ ! -e "$ROOTFS$S/cleanup.json" ] && ok "boot-check finished the cleanup" || bad "cleanup not finished"

echo "== power cut while installing: some packages unpacked at the new version"
dl >/dev/null || true; hu schedule >/dev/null || true
# A real cut comes after the worker recorded its first change (plan-changed.json).
printf '{"plan": "%s"}' "$(hu status | js 'd["plan"]')" > "$ROOTFS$S/plan-changed.json"
for p in handtop handtop-desktop libavcodec61; do
  chroot "$ROOTFS" dpkg --unpack "$(ls "$ROOTFS$S"/cache/${p}_*.deb | sed "s|^$ROOTFS||")" >/dev/null 2>&1 || true
done
[ -n "$(chroot "$ROOTFS" dpkg --audit)" ] && ok "half-installed state made" || bad "could not make a half-installed state"
fat_on; hu apply || true; fat_off
expect_versions "$V2" "$FF2"
clean_dpkg "after resuming"

echo "== a cut after the result was written: the next maintenance boot only finishes"
fat_on; printf 'handtop=previous\n' > "$ROOTFS/boot/firmware/recovery.txt"; hr >/dev/null || true; fat_off
pid=$(hu status | js 'd["plan"]')
# The result as finish() writes it: for this scheduling (its gen, review #34), not matched by the clock.
python3 - "$ROOTFS$S/last-result.json" "$pid" "$ROOTFS$S/schedule.json" <<'P'
import json, sys, time; json.dump({"plan": sys.argv[2], "ok": True, "final": True, "action": "reboot", "message": "test",
                                  "time": int(time.time()), "gen": json.load(open(sys.argv[3]))["gen"]},
                                 open(sys.argv[1], "w"))
P
out=$(hu apply || true)
expect_versions "$V2" "$FF2"
no_marker && [ ! -e "$ROOTFS$S/plan.json" ] && ok "finished without installing again" || bad "re-ran after a recorded result"
echo "== a result from an earlier scheduling of the same plan doesn't count (gen, not the clock)"
fat_on; printf 'handtop=previous\n' > "$ROOTFS/boot/firmware/recovery.txt"; hr >/dev/null || true; fat_off
pid=$(hu status | js 'd["plan"]')
python3 - "$ROOTFS$S/last-result.json" "$pid" <<'P'
import json, sys, time; json.dump({"plan": sys.argv[2], "ok": True, "final": True, "action": "reboot", "message": "test",
                                  "time": int(time.time()) + 60, "gen": "000000000000"}, open(sys.argv[1], "w"))
P
out=$(hu apply || true)
expect_versions "$V1" "$FF1"
no_marker && ok "an older scheduling's result (even with a later clock) didn't stop the install" || bad "marker left"
fat_on; printf 'handtop=none\n' > "$ROOTFS/boot/firmware/recovery.txt"; fat_off

echo "== the maintenance boot was stopped (time-out): the next normal boot reports it"
printf '{"plan": "x", "attempt": 1, "started": 0}' > "$ROOTFS$S/in-progress.json"
mv "$ROOTFS/usr/sbin/policy-rc.d" "$ROOTFS/usr/sbin/policy-rc.d.handtop-saved"
printf '#!/bin/sh\n# handtop-update: no service starts during the maintenance boot\nexit 101\n' > "$ROOTFS/usr/sbin/policy-rc.d"
hu boot-check || true
[ "$(hu status | js 'd["last_result"].get("interrupted")')" = True ] && ok "interruption reported" || bad "not reported"
policy_back && ok "stale policy-rc.d removed, build's put back" || bad "policy-rc.d after boot-check"
[ -x "$ROOTFS$S/lkg/handtop-update" ] && [ -x "$ROOTFS$S/lkg/handtop-recovery" ] && ok "working copies kept" || bad "no lkg copies"

echo "== back to release 1 for the next tests"
fat_on; printf 'handtop=previous\n' > "$ROOTFS/boot/firmware/recovery.txt"
hr >/dev/null || true; fat_off; hu apply >/dev/null || true
expect_versions "$V1" "$FF1"

echo "== a broken handtop-recovery: handtop-run uses the working copy"
cp -a "$ROOTFS/usr/local/sbin/handtop-recovery" "$WORK/hr.orig"
echo "this is not python" > "$ROOTFS/usr/local/sbin/handtop-recovery"
err=$(chroot "$ROOTFS" /usr/local/sbin/handtop-run handtop-recovery 2>&1 >/dev/null || true)
grep -q "last copy that worked" <<<"$err" && ok "fallback to the last working copy" || bad "no fallback: $err"
cp -a "$WORK/hr.orig" "$ROOTFS/usr/local/sbin/handtop-recovery"

echo "== someone else's /system-update"
ln -s /var/lib/other-updater "$ROOTFS/system-update"
dl >/dev/null || true
out=$(hu schedule || true); grep -q "another offline update" <<<"$out" && ok "schedule refuses" || bad "schedule: $out"
hu apply >/dev/null 2>&1 || true
[ "$(readlink "$ROOTFS/system-update")" = /var/lib/other-updater ] && ok "apply leaves it alone" || bad "foreign marker touched"
rm "$ROOTFS/system-update"; hu cancel >/dev/null || true

echo "== battery readings (fake sysfs)"
FS="$ROOTFS/tmp/fakesys/class/power_supply"; mkdir -p "$FS/battery" "$FS/axp20x-usb"
echo 0 > "$FS/axp20x-usb/online"
dl >/dev/null || true
for c in 30 abc 50; do
  echo "$c" > "$FS/battery/capacity"
  out=$(HU_ENV=HANDTOP_UPDATE_SYSFS=/tmp/fakesys hu schedule || true)
  case "$c" in
    50) [ "$(echo "$out" | js 'd["ok"]')" = True ] && ok "battery 50%: scheduled" || bad "battery 50%: $out" ;;
    *)  [ "$(echo "$out" | js 'd["ok"]')" = False ] && ok "battery '$c': refused" || bad "battery '$c': $out" ;;
  esac
done
hu cancel >/dev/null || true

echo "== a different KERNEL: Handtop's part waits for a new image, Debian's would still come"
cp -a "$ROOTFS/etc/handtop/boot-abi" "$WORK/boot-abi.orig"
sed -i 's/^kernel_sha256=.*/kernel_sha256=0000/' "$ROOTFS/etc/handtop/boot-abi"
out=$(hu check || true)
[ "$(echo "$out" | js 'd["handtop_held"] and len(d["new_image_needed"]) > 0')" = True ] && ok "new image needed; Handtop held back" || bad "new image: $out"
[ "$(echo "$out" | js 'len([u for u in d["updates"] if u["name"].startswith("handtop")])')" = 0 ] && ok "no Handtop package planned" || bad "Handtop still planned"
cp -a "$WORK/boot-abi.orig" "$ROOTFS/etc/handtop/boot-abi"

echo "== channel switching cancels a downloaded update"
dl >/dev/null || true
out=$(hu channel testing || true)
[ "$(echo "$out" | js 'd["cancelled_update"]')" = True ] && [ ! -e "$ROOTFS$S/plan.json" ] && ok "testing: downloaded update cancelled" || bad "channel: $out"
grep -q "^Suites: trixie-testing" "$ROOTFS/etc/apt/sources.list.d/handtop-testing.sources" && ok "testing: own sources file" || bad "no testing sources file"
grep -Fxq "URIs: https://apt.handtop.org" "$ROOTFS/etc/apt/sources.list.d/handtop-testing.sources" &&
  ok "Testing follows official Stable" || bad "wrong Testing archive"
[ "$(md5sum < "$ROOTFS$SRCF" | cut -d' ' -f1)" = "$edited" ] && ok "handtop.sources untouched" || bad "handtop.sources changed"
hu channel stable >/dev/null || true
[ ! -e "$ROOTFS/etc/apt/sources.list.d/handtop-testing.sources" ] && ok "stable: file removed" || bad "testing file left"

echo "== then a normal update still works (install and power off)"
dl >/dev/null || true; hu schedule poweroff >/dev/null || true
[ "$(hu status | js 'd["after"]')" = poweroff ] && ok "power off chosen" || bad "after: $(hu status | js 'd["after"]')"
fat_on; out=$(hu apply || true); fat_off; echo "$out" | tail -3
grep -q "would poweroff" <<<"$out" && ok "powers off after the install" || bad "did not power off"
expect_versions "$V2" "$FF2"
clean_dpkg "final"

echo "== another updater's /etc/system-update: not ours, not touched"
ln -s /var/cache/other-updater "$ROOTFS/etc/system-update"
[ "$(hu status | js 'd["foreign_offline_update"]')" = True ] && ok "foreign marker in /etc seen" || bad "foreign /etc marker not seen"
hu apply >/dev/null 2>&1 || true
[ ! -e "$ROOTFS/system-update" ] && [ -L "$ROOTFS/etc/system-update" ] && ok "apply leaves it alone" || bad "apply touched the markers"
safe_rm "$ROOTFS/etc/system-update"

echo "== diversions of Debian's config files: install, Debian update, remove, purge (tools/divert-test.sh)"
if out=$(bash "$TOP/tools/divert-test.sh" "$ROOTFS" 2>&1); then ok "$(echo "$out" | tail -1)"; else bad "$(echo "$out" | grep -e ^FAIL -e passed)"; fi

echo; echo "update-test: $pass passed, $fail failed"
[ "$fail" = 0 ]
