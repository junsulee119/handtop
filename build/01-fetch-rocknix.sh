#!/bin/bash
# Download and verify the platform's ROCKNIX images. The other RAM type's image lets us
# check that it boots the same kernel and that its SPL matches the one in the shared SYSTEM.
set -euo pipefail
source "$(dirname "$0")/config.sh"
lock_work

mkdir -p "$ROCKNIX_DL"
cd "$ROCKNIX_DL"

for ram in "${ROCKNIX_RAM_TYPES[@]}"; do
  image="$(rocknix_image_name "$ram")"
  url="$ROCKNIX_RELEASE_URL/$image"
  curl -fsSL -o "$image.sha256.part" "$url.sha256"
  expected="$(awk 'NR == 1 {print $1}' "$image.sha256.part")"
  [[ "$expected" =~ ^[0-9a-f]{64}$ ]] || die "invalid SHA-256 for $image"

  candidate="$image"
  if [ ! -f "$image" ]; then
    echo "Downloading $image ..."
    candidate="$image.part"
    curl -fL --retry 3 -o "$candidate" "$url"
  fi
  actual="$(sha256sum < "$candidate")"
  actual="${actual%% *}"
  [ "$expected" = "$actual" ] || die "checksum mismatch for $candidate: expected $expected, got $actual"
  [ "$candidate" = "$image" ] || mv -T "$candidate" "$image"
  mv -T "$image.sha256.part" "$image.sha256"
  echo "OK: $image ($actual)"
done
