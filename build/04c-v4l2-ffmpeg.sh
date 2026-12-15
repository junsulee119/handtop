#!/bin/bash
# FFmpeg with the V4L2 request-API decoders (Cedrus VPU), packaged under Debian's names as
# FFMPEG_HANDTOP_VERSION (build/config.sh) and installed over Debian's. Three parts
# (docs/video-decode.md, "Packages"):
#   build/ffmpeg/build.sh    makes the packages from source; FFmpeg's build inputs (tools/ffmpeg-inputs.sh)
#   build/ffmpeg/fetch.sh    downloads this version's packages from Handtop's archive instead
#   build/ffmpeg/install.sh  installs them into the image, checks them, holds them
# A version is built once. When Handtop's archive already has it, the image gets the archive's
# packages, the same bytes cards get; a second build of a version is not the same bytes (build ID,
# compiler note). Only a version that isn't published yet is built here. When the archive can't be
# read, the build stops: building then could put new bytes under a published version.
#   HANDTOP_FFMPEG_FROM=auto     (default) as above
#   HANDTOP_FFMPEG_FROM=source   always build: offline builds, or trying a change to the build before its
#                                FFMPEG_HANDTOP_REV is raised. Never publish those packages under a
#                                published version (the archive refuses different bytes anyway).
#   HANDTOP_FFMPEG_FROM=archive  always download; stop when the version isn't published
set -euo pipefail
source "$(dirname "$(realpath "$0")")/config.sh"
FF="$TOP/build/ffmpeg"

case "${HANDTOP_FFMPEG_FROM:-auto}" in
  source)
    bash "$FF/build.sh" ;;
  archive)
    rc=0; bash "$FF/fetch.sh" || rc=$?
    [ "$rc" = 0 ] || die "FFmpeg $FFMPEG_HANDTOP_VERSION is not available from Handtop's archive (HANDTOP_FFMPEG_FROM=archive)" ;;
  auto)
    rc=0; bash "$FF/fetch.sh" || rc=$?
    case "$rc" in
      0) ;;
      3) echo "FFmpeg $FFMPEG_HANDTOP_VERSION is not published yet: building it"
         bash "$FF/build.sh" ;;
      *) die "FFmpeg: Handtop's archive can't be read (see above)" ;;
    esac ;;
  *) die "HANDTOP_FFMPEG_FROM must be auto, source or archive" ;;
esac
bash "$FF/install.sh"
