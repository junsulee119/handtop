#!/bin/bash
# Assemble one flashable image per selected model and RAM type.
# The platform root partition is built once. Each image gets its own copy and model file.
set -euo pipefail
source "$(dirname "$(realpath "$0")")/config.sh"
[[ $# -eq 0 || ($# -eq 1 && $1 == --list) ]] || die "usage: $0 [--list]"

profile=("$TOP/overlay/usr/local/bin/handtop-profile" --root "$TOP/ports/profiles")
[ -x "${profile[0]}" ] || die "the handtop-profile command is missing or not executable"

profile_get() { "${profile[@]}" --model "$1" get "$2"; }

contains() {
  local value="$1" item
  shift
  for item; do
    [ "$item" != "$value" ] || return 0
  done
  return 1
}

if git -C "$TOP" tag --points-at HEAD 2>/dev/null | grep -Fqx "v$RELEASE_VERSION"; then   # any of HEAD's tags
  version="v$RELEASE_VERSION"
elif [ "${HANDTOP_RELEASE:-0}" = 1 ]; then
  die "HANDTOP_RELEASE=1 but HEAD is not tagged v$RELEASE_VERSION"
else
  version="$(git -C "$TOP" rev-parse --short HEAD 2>/dev/null || echo "v$RELEASE_VERSION")"
fi
dated_version="$(date +%Y%m%d)-$version"

image_name() {
  local model="$1" ram="$2" name
  name="$IMAGE_NAME-$dated_version-$model"
  [ "$ram" = DDR4 ] || name="$name-$ram"
  printf '%s.img\n' "$name"
}

available_models=$("${profile[@]}" models --platform "$PLATFORM")
[ -n "$available_models" ] || die "no model profiles for $PLATFORM"
mapfile -t models <<< "$available_models"
read -r -a model_filter <<< "${MODELS:-}"
read -r -a ram_filter <<< "${RAM_TYPES:-}"
for model in "${model_filter[@]}"; do
  contains "$model" "${models[@]}" || die "model '$model' is not on $PLATFORM"
done
for ram in "${ram_filter[@]}"; do
  contains "$ram" "${ROCKNIX_RAM_TYPES[@]}" || die "RAM type '$ram' is not on $PLATFORM"
done

targets=()
for model in "${models[@]}"; do
  if [ "${#model_filter[@]}" -ne 0 ] && ! contains "$model" "${model_filter[@]}"; then
    continue
  fi
  profile_rams="$(profile_get "$model" ram)"
  while IFS= read -r ram; do
    contains "$ram" "${ROCKNIX_RAM_TYPES[@]}" || die "no build bootloader for $model RAM type '$ram'"
    if [ "${#ram_filter[@]}" -eq 0 ] || contains "$ram" "${ram_filter[@]}"; then
      targets+=("$model $ram")
    fi
  done <<< "$profile_rams"
done
[ "${#targets[@]}" -gt 0 ] || die "no model and RAM combinations match MODELS and RAM_TYPES"

if [ "${1:-}" = --list ]; then
  for target in "${targets[@]}"; do
    read -r model ram <<< "$target"
    printf '%s.xz\n' "$(image_name "$model" "$ram")"
  done
  exit 0
fi

[ "$EUID" = 0 ] || die "run $0 as root to finish the root filesystem"
lock_work
assert_rootfs
OUT="$WORK/out"
P="$WORK/image-parts"
assert_no_mounts "$ROOTFS" "$P"
[ -s "$ROCKNIX_EX/boot/KERNEL" ] || die "run 02-extract-rocknix.sh first"
for target in "${targets[@]}"; do
  read -r model ram <<< "$target"
  loader="$ROCKNIX_EX/bootloader/$(bootloader_name "$ram")"
  [ -s "$loader" ] || die "missing bootloader for $ram; run 02-extract-rocknix.sh first"
  [ "$((BOOTLOADER_OFFSET_KIB * 1024 + $(stat -c %s "$loader")))" -le "$((BOOT_START_MIB * 1024 * 1024))" ] \
    || die "$ram bootloader overlaps the boot partition"
done
safe_rm -r "$P"
mkdir -p "$P" "$OUT"
trap 'safe_rm -r "$P"' EXIT

# Old work directories can already contain a model file from the single-image build.
mkdir -p "$ROOTFS/etc/handtop"
safe_rm "$ROOTFS/etc/handtop/model"
[ ! -L "$ROOTFS/etc/machine-id" ] || safe_rm "$ROOTFS/etc/machine-id"
: > "$ROOTFS/etc/machine-id"   # systemd generates one on first boot
for key in "$ROOTFS"/etc/ssh/ssh_host_*; do
  if [[ -e "$key" || -L "$key" ]]; then safe_rm "$key"; fi
done

# NetworkManager writes the active connection's DNS settings on the device.
# Drop the build resolver even when reusing a rootfs made by an older build.
safe_rm "$ROOTFS/etc/resolv.conf"
install -m 0644 /dev/null "$ROOTFS/etc/resolv.conf"
# debootstrap records paths on the host. Never ship its build log.
safe_rm "$ROOTFS/var/log/bootstrap.log"

# Start from /etc/skel because tests in the build rootfs can leave state behind.
home="$ROOTFS/home/$USER_NAME"
if [[ -e "$home" || -L "$home" ]]; then safe_rm -r "$home"; fi
cp -a "$ROOTFS/etc/skel" "$home"
mkdir -p "$home"/.cache "$home"/.config "$home"/.local/share "$home"/.local/state
chroot "$ROOTFS" chown -R "$USER_NAME:$USER_NAME" "/home/$USER_NAME"
chmod 700 "$home"

# Only here, after replacing the test home with /etc/skel. Run the same
# updater as the user unit. Never replay provisioning when building packages.
chroot "$ROOTFS" runuser -u "$USER_NAME" -- env -i HOME="/home/$USER_NAME" \
  LC_ALL=C XDG_CONFIG_DIRS=/etc/xdg/handtop:/etc/xdg /usr/bin/xdg-user-dirs-update
[ -s "$home/.config/user-dirs.dirs" ] || die "missing user-dirs.dirs"
for folder in Downloads Music Pictures Videos; do
  [ -d "$home/$folder" ] && [ ! -L "$home/$folder" ] || die "missing home folder: $folder"
done
for folder in Music Pictures Videos; do
  install -m644 "$TOP/assets/samples/$folder/"* "$home/$folder/"
done
for theme in pocket signal; do
  install -m644 "$TOP/src/theme/themes/handtop-$theme/images/wallpaper.png" "$home/Pictures/${theme^}.png"
done
chroot "$ROOTFS" chown -R "$USER_NAME:$USER_NAME" "/home/$USER_NAME"

ROOT_USED_MIB=$(du -smx "$ROOTFS" | cut -f1)
ROOT_SIZE_MIB=$(( (ROOT_USED_MIB * 125 / 100 + 300 + 63) / 64 * 64 ))   # +25 % +300 MiB headroom
TOTAL_MIB=$(( BOOT_START_MIB + BOOT_SIZE_MIB + ROOT_SIZE_MIB + 1 ))
echo "rootfs ${ROOT_USED_MIB} MiB -> root partition ${ROOT_SIZE_MIB} MiB, image ${TOTAL_MIB} MiB"
mkfs.ext4 -q -F -L "$ROOT_LABEL" -d "$ROOTFS" -E root_owner=0:0 "$P/root.ext4" "${ROOT_SIZE_MIB}M"

# debugfs can exit successfully on a failed lookup. Require a real, empty file.
resolver_stat=$(LC_ALL=C debugfs -R 'stat /etc/resolv.conf' "$P/root.ext4" 2>/dev/null)
grep -Eq 'Type:[[:space:]]+regular([[:space:]]|$)' <<< "$resolver_stat" &&
  grep -Eq '^User:.*[[:space:]]Size:[[:space:]]+0[[:space:]]*$' <<< "$resolver_stat" ||
  die "image resolver must be an empty regular file"
bootstrap_stat=$(LC_ALL=C debugfs -R 'stat /var/log/bootstrap.log' "$P/root.ext4" 2>&1)
grep -Fq 'File not found' <<< "$bootstrap_stat" || die "check for the build log failed"

# ROCKNIX's built-in initramfs needs /root for the kernel to mount root= itself (docs/boot-method.md).
# shellcheck disable=SC2174  # only root/ goes into the cpio, so only it needs 0700
mkdir -m 0700 -p "$P/rootfix/root"
(cd "$P/rootfix" && echo root | cpio -o -H newc -R 0:0 --quiet) > "$P/rootfix.cpio"
dtc -q -@ -I dts -O dtb -o "$P/video-engine.dtbo" "$VIDEO_ENGINE_OVERLAY"
PARTUUID_ROOT="$(printf '%08x' "$DISK_ID")-02"

build_boot_partition() {
  local model="$1" bootdir="$P/boot" default variants variant dtb boot_keys
  default="$(profile_get "$model" boot.default)"
  variants="$(profile_get "$model" boot.variants)"

  safe_rm -r "$bootdir"
  safe_rm "$P/boot.vfat"
  mkdir -p "$bootdir/extlinux" "$bootdir/device_trees" "$bootdir/logs"
  cp "$ROCKNIX_EX/boot/KERNEL" "$P/rootfix.cpio" "$bootdir/"
  while IFS= read -r variant; do
    dtb="$(profile_get "$model" "boot.variants.$variant.dtb")"
    cp "$ROCKNIX_EX/boot/device_trees/$dtb" "$bootdir/device_trees/"
    fdtoverlay -i "$bootdir/device_trees/$dtb" -o "$bootdir/dtb-$variant.img" "$P/video-engine.dtbo"
    if [ "$variant" = "$default" ]; then
      cp "$bootdir/device_trees/$dtb" "$bootdir/dtb-rocknix.img"
    fi
  done <<< "$variants"
  cp "$bootdir/dtb-$default.img" "$bootdir/dtb.img"

  cat > "$bootdir/extlinux/extlinux.conf" <<X
LABEL rg35xxh
  LINUX /KERNEL
  INITRD /rootfix.cpio
  FDT /dtb.img
  APPEND root=PARTUUID=$PARTUUID_ROOT rootwait rootfstype=ext4 ro rdinit=/nonexistent console=ttyS0,115200 console=tty0 loglevel=4 cma=$CMA_SIZE
X
  cp "$TOP/boot-files/wifi.txt" "$TOP/boot-files/recovery.txt" "$TOP/boot-files/README.txt" \
    "$TOP/boot-files/REPORTING.txt" "$bootdir/"
  # Controls rescue file: the defaults, all commented out (nothing locked in the Controls app).
  python3 "$TOP/tools/boot-input-conf.py" "$TOP/overlay/etc/rg35xxh/input.conf" | sed 's/$/\r/' > "$bootdir/rg35xxh-input.conf"
  grep -q '^\[rescue\]' "$bootdir/rg35xxh-input.conf" || die "rg35xxh-input.conf: template failed"
  boot_keys="$(profile_get "$model" boot)"
  if grep -Fxq check <<< "$boot_keys"; then
    sed 's/$/\r/' "$TOP/boot-files/panel.txt" > "$bootdir/panel.txt"
  fi
  mkfs.vfat -F 32 -n "$BOOT_LABEL" -C "$P/boot.vfat" $(( BOOT_SIZE_MIB * 1024 )) >/dev/null
  MTOOLS_SKIP_CHECK=1 mcopy -s -i "$P/boot.vfat" "$bootdir"/* ::/
}

assemble_image() {
  local model="$1" ram="$2" name root="$P/image.ext4" image
  name="$(image_name "$model" "$ram")"
  image="$P/$name"
  echo "Assembling $name ($model, $ram)..."

  cp --reflink=auto --sparse=always "$P/root.ext4" "$root"
  # image= is the build date the reporter shows (docs/apps/reporter.md).
  printf 'model=%s\nram=%s\nimage=%s\n' "$model" "$ram" "${dated_version%%-*}" > "$P/model"
  chmod 0644 "$P/model"
  chown 0:0 "$P/model"
  (cd "$P" && debugfs -w -R 'write model /etc/handtop/model' "$root") >/dev/null
  # debugfs can exit zero after a failed write, so check what the copy actually contains.
  debugfs -R 'cat /etc/handtop/model' "$root" | cmp -s "$P/model" - \
    || die "could not write /etc/handtop/model for $name"
  e2fsck -fn "$root" > "$P/fsck.log" || {
    cat "$P/fsck.log" >&2
    die "root filesystem check failed for $name"
  }

  truncate -s "${TOTAL_MIB}M" "$image"
  sfdisk -q "$image" <<S
label: dos
label-id: $DISK_ID
start=$(( BOOT_START_MIB * 2048 )), size=$(( BOOT_SIZE_MIB * 2048 )), type=c, bootable
start=$(( (BOOT_START_MIB + BOOT_SIZE_MIB) * 2048 )), size=$(( ROOT_SIZE_MIB * 2048 )), type=83
S
  dd if="$ROCKNIX_EX/bootloader/$(bootloader_name "$ram")" of="$image" \
    bs=1024 seek="$BOOTLOADER_OFFSET_KIB" conv=notrunc status=none
  dd if="$P/boot.vfat" of="$image" bs=1M seek="$BOOT_START_MIB" conv=notrunc,sparse status=none
  dd if="$root" of="$image" bs=1M seek=$(( BOOT_START_MIB + BOOT_SIZE_MIB )) conv=notrunc,sparse status=none

  sfdisk -l "$image" | tail -3
  xz -T0 -6 -k "$image"
  (cd "$P" && sha256sum "$name.xz" > "$name.xz.sha256")
  # Put the checksum in place last so an interrupted replacement cannot leave a stale pair.
  safe_rm "$OUT/$name.xz.sha256"
  # The raw image is about 3 GB per model and RAM type and nothing after the build reads it, so
  # only the .xz is kept unless asked (eight raw images would not fit next to a build's work/).
  if [ "${KEEP_RAW_IMAGES:-0}" = 1 ]; then
    mv -T "$image" "$OUT/$name"
  else
    safe_rm "$image"
    if [[ -e "$OUT/$name" || -L "$OUT/$name" ]]; then safe_rm "$OUT/$name"; fi   # from an older build
  fi
  mv -T "$image.xz" "$OUT/$name.xz"
  mv -T "$image.xz.sha256" "$OUT/$name.xz.sha256"
}

previous_model=
for target in "${targets[@]}"; do
  read -r model ram <<< "$target"
  if [ "$model" != "$previous_model" ]; then
    build_boot_partition "$model"
    previous_model="$model"
  fi
  assemble_image "$model" "$ram"
done
ls -la "$OUT"
