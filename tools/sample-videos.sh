#!/bin/bash
# Regenerate the image's decoder samples on the build host (Debian 13 FFmpeg).
# Handtop's FFmpeg can decode HEVC but does not include the x265 encoder.
set -euo pipefail
out=${1:-"$(dirname "$(realpath "$0")")/../assets/samples/Videos"}
mkdir -p "$out"

clip() {
  local name=$1 source=$2 rate=$3
  local -a input=(-hide_banner -loglevel error -nostdin -y -f lavfi -i "$source")
  # bitexact also removes the random WebM segment UID. Pin encoder parallelism
  # as well as the source, frame count and GOP for repeatable file hashes.
  local -a common=(-frames:v 720 -an -map_metadata -1 -pix_fmt yuv420p -g 96
                   -b:v "$rate" -threads:v 1 -flags:v +bitexact -fflags +bitexact)
  ffmpeg "${input[@]}" "${common[@]}" -c:v libx264 -preset medium "$out/$name - H.264.mp4"
  ffmpeg "${input[@]}" "${common[@]}" -c:v libx265 -preset fast -tag:v hvc1 \
    -x265-params pools=none:frame-threads=1:wpp=0:log-level=error "$out/$name - HEVC.mp4"
  ffmpeg "${input[@]}" "${common[@]}" -c:v libvpx-vp9 -deadline good -cpu-used 3 \
    -row-mt 0 -tile-columns 0 "$out/$name - VP9.webm"
}

clip Fractal 'mandelbrot=s=640x480:r=24:maxiter=256:end_pts=720:end_scale=0.015,format=yuv420p' 260k
clip 'Game of Life' 'life=s=80x60:r=12:seed=545:ratio=0.31:life_color=0x6cf4cf:death_color=0x101633:mold=45,scale=640:480:flags=neighbor,fps=24,format=yuv420p' 170k
