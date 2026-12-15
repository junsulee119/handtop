#!/bin/bash
# Check FFmpeg's build inputs against the latest recorded package version.
#   tools/ffmpeg-inputs.sh            check (run by CI)
#   tools/ffmpeg-inputs.sh --update   append a record: a newer package version, or the current version
#                                     under a newer SCHEME (see below)
# Records in build/pkg/ffmpeg-inputs.txt: "version scheme sha256", oldest first. The scheme says which
# files the checksum covers:
#   1  the pins, our patch, build/04c-v4l2-ffmpeg.sh (when it both built and installed), the packaging
#   2  the pins, our patch, build/ffmpeg/build.sh and packages.txt, the packaging; installing and
#      downloading are outside it (build/ffmpeg/install.sh, fetch.sh)
# A version is recorded again under a newer scheme only when the new recipe makes the same packages:
# keep the comparison with the change (docs/video-decode.md, "Packages").
set -euo pipefail
source "$(dirname "$(realpath "$0")")/../build/config.sh"
cd "$TOP"
REC=build/pkg/ffmpeg-inputs.txt
SCHEME=2
version=$FFMPEG_HANDTOP_VERSION
[[ $# -eq 0 || ($# -eq 1 && $1 = --update) ]] || die "usage: $0 [--update]"
version_pattern='[^[:space:]]+[+]handtop[1-9][0-9]*'
[[ $version =~ ^$version_pattern$ ]] || die "invalid Handtop FFmpeg package version: $version"
dpkg --validate-version "$version" || die "invalid FFmpeg package version: $version"

# Lock the directory so another updater can't read stale history across the final rename.
if [[ $# -eq 1 ]]; then
  exec 9<build/pkg
  flock -x -w 10 9 || die "could not lock FFmpeg input history"
fi
mapfile -t history < "$REC"
row="^($version_pattern)[[:blank:]]+([1-9][0-9]*)[[:blank:]]+([0-9a-f]{64})$"
last_version=
last_scheme=
last_sum=
for line in "${history[@]}"; do
  [[ -z $line || $line = \#* ]] && continue
  [[ $line =~ $row ]] || die "$REC contains a malformed record: $line"
  rec_version=${BASH_REMATCH[1]}
  rec_scheme=${BASH_REMATCH[2]}
  rec_sum=${BASH_REMATCH[3]}
  dpkg --validate-version "$rec_version" || die "$REC contains an invalid version: $rec_version"
  (( rec_scheme <= SCHEME )) || die "$REC uses scheme $rec_scheme; this tool knows up to $SCHEME"
  if [[ -n $last_version ]]; then
    if dpkg --compare-versions "$rec_version" eq "$last_version"; then
      [[ $rec_version = "$last_version" ]] && (( rec_scheme > last_scheme )) \
        || die "$REC records $rec_version again without a newer scheme"
    else
      dpkg --compare-versions "$rec_version" gt "$last_version" \
        || die "$REC versions must increase ($last_version -> $rec_version)"
      (( rec_scheme >= last_scheme )) || die "$REC schemes must not go back ($last_scheme -> $rec_scheme)"
    fi
  fi
  last_version=$rec_version
  last_scheme=$rec_scheme
  last_sum=$rec_sum
done
[[ -n $last_version ]] || die "$REC has no FFmpeg input records"

# The source and all reference .debs use the same Debian version pin.
# Hash raw file bytes because a comment-looking line can be data in a heredoc or string.
sum=$(
  {
    printf '%s\0' "$FFMPEG_VERSION" "$FFMPEG_DEBIAN_VERSION" "$KWIBOO_URL" \
      "$KWIBOO_BASE" "$KWIBOO_PIN" "$KWIBOO_COMMITS"
    sha256sum build/patches/ffmpeg-v4l2request-drm.patch build/ffmpeg/build.sh \
      build/ffmpeg/packages.txt build/pkg/build-ffmpeg-debs.py build/pkg/ffmpeg-paths.py
  } | sha256sum
)
sum=${sum%% *}

if dpkg --compare-versions "$version" eq "$last_version"; then
  [[ $version = "$last_version" ]] || die "$version and the recorded $last_version are the same version"
  if (( last_scheme == SCHEME )); then
    [[ $sum = "$last_sum" ]] \
      || die "FFmpeg inputs differ for already recorded version $last_version. Raise FFMPEG_HANDTOP_REV."
    echo "FFmpeg build inputs unchanged ($version)"
    exit 0
  fi
  [[ $# -eq 1 ]] || die "$version is recorded under scheme $last_scheme only. Run tools/ffmpeg-inputs.sh --update to record it under scheme $SCHEME (only with a comparison showing the same packages)."
else
  dpkg --compare-versions "$version" gt "$last_version" \
    || die "FFmpeg package version $version is older than $last_version"
  [[ $# -eq 1 ]] || die "Run tools/ffmpeg-inputs.sh --update to record FFmpeg package version $version."
fi

# Write the new history beside the old one so a failed write cannot leave a partial record.
tmp=$(mktemp "$REC.XXXXXX")
trap 'rm -f -- "$tmp"' EXIT
printf '%s\n' "${history[@]}" "$version $SCHEME $sum" > "$tmp"
chmod --reference="$REC" "$tmp"
mv -fT -- "$tmp" "$REC"
echo "recorded: $version, scheme $SCHEME, inputs $sum"
