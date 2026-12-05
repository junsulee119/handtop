#!/bin/bash
# Extract the platform hardware layer once. ROCKNIX H700 20261001 ships both SPLs in
# SYSTEM:/usr/share/bootloader. Use the other image to verify its kernel and raw SPL.
set -euo pipefail
source "$(dirname "$0")/config.sh"
lock_work

TMP="$WORK/tmp-extract"
STAGE="$TMP/rocknix"
RAW="$TMP/rocknix.img"
assert_no_mounts "$TMP" "$ROCKNIX_EX"
safe_rm -r "$TMP"
mkdir -p "$STAGE"/{boot,bootloader,modules,firmware,quirks,system}
trap 'safe_rm -r "$TMP"' EXIT
export MTOOLS_SKIP_CHECK=1

primary="${ROCKNIX_RAM_TYPES[0]}"
for ram in "${ROCKNIX_RAM_TYPES[@]}"; do
  image="$ROCKNIX_DL/$(rocknix_image_name "$ram")"
  [ -s "$image" ] || die "$image is missing; run 01-fetch-rocknix.sh first"
  echo "Decompressing $ram image..."
  gunzip -c "$image" | dd of="$RAW" bs=1M iflag=fullblock conv=sparse status=none
  start=$(sfdisk -d "$RAW" | awk -F'[=,]' '/img1[[:space:]]*:/ {print $2+0}')
  [ -n "$start" ] || die "no boot partition in $image"
  FAT="$RAW@@$((start * 512))"

  if [ "$ram" = "$primary" ]; then
    mcopy -s -n -i "$FAT" ::/KERNEL ::/extlinux ::/device_trees ::/overlays "$STAGE/boot/"
    mcopy -n -i "$FAT" ::/SYSTEM "$TMP/SYSTEM"

    echo "Extracting shared files from SYSTEM squashfs..."
    unsquashfs -q -n -d "$TMP/sys" "$TMP/SYSTEM" \
      usr/share/bootloader \
      usr/lib/kernel-overlays/base/lib \
      "$ROCKNIX_QUIRKS_PATH" \
      usr/share/alsa usr/lib/udev/rules.d etc/asound.conf \
      usr/config/SDL-GameControllerDB \
      usr/lib/autostart/common/050-audio usr/lib/autostart/common/020-rumble \
      usr/lib/autostart/common/055-hdmi-check usr/bin/rocknix-fake-suspend >/dev/null

    for type in "${ROCKNIX_RAM_TYPES[@]}"; do
      name="$(bootloader_name "$type")"
      cp "$TMP/sys/usr/share/bootloader/$name" "$STAGE/bootloader/"
    done
    if [ -f "$TMP/sys/usr/share/bootloader/bl31.bin" ]; then
      cp "$TMP/sys/usr/share/bootloader/bl31.bin" "$STAGE/bootloader/"
    fi
    cp -a "$TMP/sys/usr/lib/kernel-overlays/base/lib/modules/." "$STAGE/modules/"
    cp -a "$TMP/sys/usr/lib/kernel-overlays/base/lib/firmware/." "$STAGE/firmware/"
    cp -a "$TMP/sys/$ROCKNIX_QUIRKS_PATH/." "$STAGE/quirks/"
    for p in usr/share/alsa usr/lib/udev/rules.d etc/asound.conf usr/config/SDL-GameControllerDB \
             usr/lib/autostart/common usr/bin/rocknix-fake-suspend; do
      if [ -e "$TMP/sys/$p" ]; then
        mkdir -p "$STAGE/system/$(dirname "$p")"
        cp -a "$TMP/sys/$p" "$STAGE/system/$p"
      fi
    done
  else
    mcopy -n -i "$FAT" ::/KERNEL "$TMP/KERNEL-$ram"
    cmp -s "$STAGE/boot/KERNEL" "$TMP/KERNEL-$ram" \
      || die "ROCKNIX $ram KERNEL differs from $primary; a shared rootfs needs one kernel"
    echo "ROCKNIX $ram KERNEL matches $primary."
  fi

  loader="$STAGE/bootloader/$(bootloader_name "$ram")"
  [ -s "$loader" ] || die "$ram bootloader is empty"
  cmp -s -n "$(stat -c %s "$loader")" -i "0:$((BOOTLOADER_OFFSET_KIB * 1024))" "$loader" "$RAW" \
    || die "$ram bootloader differs from the bytes at ${BOOTLOADER_OFFSET_KIB} KiB in $image"
  echo "ROCKNIX $ram bootloader matches the image at ${BOOTLOADER_OFFSET_KIB} KiB."
done

[ -d "$STAGE/modules/$KVER" ] || die "ROCKNIX modules are missing for $KVER"
safe_rm -r "$ROCKNIX_EX"
mv -T "$STAGE" "$ROCKNIX_EX"
echo "Done: $ROCKNIX_EX (kernel modules $KVER)"
