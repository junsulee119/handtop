#!/bin/bash
# Installs Handtop's FFmpeg packages ($WORK/pkg-ffmpeg, made by build.sh or downloaded by fetch.sh)
# into the image over Debian's, proves the installed FFmpeg is the V4L2 request-API build and that mpv
# offers its decoders, and holds the packages until Handtop's apt source (with its pin) is in the image
# (09b). Run by build/04c-v4l2-ffmpeg.sh. Not one of FFmpeg's build inputs: it changes the image, not
# the packages.
#
# The checks below prove the decoders exist AND are wired into mpv. They cannot
# prove a frame decodes: only a device with /dev/video0 can, see
# tools/check-video-decode.sh. Gating on CONFIG_*_V4L2REQUEST_HWACCEL or on
# `mpv --hwdec=help` alone is not enough -- an earlier image passed those and
# still segfaulted on every HEVC file (docs/video-decode.md).
set -euo pipefail
source "$(dirname "$(realpath "$0")")/../config.sh"
source "$TOP/build/lib/chroot.sh"
trap chroot_umount EXIT

FF_VERSION="${FFMPEG_VERSION}-handtop-v4l2request-${KWIBOO_PIN:0:7}"   # what ffmpeg -version prints (build.sh sets it)
PKGS="$WORK/pkg-ffmpeg"

# Runtime side of the same features. The replacement libav* link against these,
# so they have to be in the image; installing them explicitly also keeps them
# there (the ones that only Debian's libav* pulled in would otherwise be
# candidates for autoremove).
RUNTIME_PKGS=(libgnutls30t64 libx264-164 libmp3lame0 libopus0 libvorbis0a
               libvpx9 libass9 libfreetype6 libxml2 libunibreak6 libva2 libvdpau1)

# Our packages under Debian's names (build/ffmpeg/packages.txt). The libraries and ffmpeg are held until
# the image has Handtop's apt source (then a pin to Handtop's repository replaces the hold, project doc
# update-system.md): otherwise Debian's next security version would replace them and silently drop the
# VPU path.
mapfile -t ALL_PKGS < <(awk '!/^#/ && NF { print $1 }' "$TOP/build/ffmpeg/packages.txt")
HOLD_PKGS=()
for p in "${ALL_PKGS[@]}"; do [[ $p == *-dev ]] || HOLD_PKGS+=("$p"); done
[ "${#HOLD_PKGS[@]}" -gt 0 ] || die "no package names in build/ffmpeg/packages.txt"

# Exactly this version's packages, whichever way they came.
ls "$PKGS"/*.deb >/dev/null 2>&1 || die "no FFmpeg packages in $PKGS"
got=$(for d in "$PKGS"/*.deb; do dpkg-deb -f "$d" Package Version | xargs; done | sort)
want=$(for p in "${ALL_PKGS[@]}"; do echo "Package: $p Version: $FFMPEG_HANDTOP_VERSION"; done | sort)
[ "$got" = "$want" ] || die "$PKGS does not hold exactly the FFmpeg packages of $FFMPEG_HANDTOP_VERSION: $(echo "$got" | xargs)"

# A reused rootfs still has the files earlier builds copied in without a package: headers in the
# old /usr/include location, examples, BUILDINFO. The packages put everything else in place.
for d in libavcodec libavdevice libavfilter libavformat libavutil libpostproc libswresample libswscale; do
  [ -d "$ROOTFS/usr/include/$d" ] && safe_rm -r "$ROOTFS/usr/include/$d"
done
for d in usr/share/ffmpeg/examples usr/share/doc/handtop-ffmpeg; do
  [ -e "$ROOTFS/$d" ] && safe_rm -r "$ROOTFS/$d"
done

chroot_mount
in_chroot "apt-get update -qq && apt-get install -y -qq --no-install-recommends ${RUNTIME_PKGS[*]}"
in_chroot "apt-mark unhold ${HOLD_PKGS[*]} >/dev/null"
mkdir -p "$ROOTFS/tmp/ffpkg"
cp "$PKGS"/*.deb "$ROOTFS/tmp/ffpkg/"
in_chroot "dpkg -i /tmp/ffpkg/*.deb"
safe_rm -r "$ROOTFS/tmp/ffpkg"
for p in "${HOLD_PKGS[@]}"; do
  [ "$(in_chroot "dpkg-query -W -f='\${Version}' $p")" = "$FFMPEG_HANDTOP_VERSION" ] || die "$p is not $FFMPEG_HANDTOP_VERSION after installing"
done
in_chroot "ldconfig"
[[ "$(in_chroot "command -v ffmpeg")" == "/usr/bin/ffmpeg" ]] || die "ffmpeg in PATH is not /usr/bin/ffmpeg"
[[ "$(in_chroot "ffmpeg -version")" == *"$FF_VERSION"* ]] || die "patched ffmpeg is not the installed one"
in_chroot "ffmpeg -hide_banner -hwaccels" | grep -w v4l2request >/dev/null || die "installed ffmpeg has no v4l2request hwaccel"
in_chroot "ffmpeg -hide_banner -hwaccels" | grep -w vaapi >/dev/null || die "installed ffmpeg has no vaapi hwaccel"
in_chroot "ffmpeg -hide_banner -decoders" | grep -w libdav1d >/dev/null || die "installed ffmpeg has no dav1d decoder"

# (grep without -q below: -q stops reading at the first match, the long ffmpeg list then dies of
# SIGPIPE, and with pipefail the check fails although the match was found.)
# The distro build has these; without them the replacement is a downgrade
# (no https in libavformat, no common encoders, no subtitle rendering).
in_chroot "ffmpeg -hide_banner -protocols" | grep -w https >/dev/null || die "installed ffmpeg has no https protocol (gnutls)"
for enc in libx264 libmp3lame libopus libvorbis libvpx; do
  in_chroot "ffmpeg -hide_banner -encoders" | grep -w "$enc" >/dev/null || die "installed ffmpeg has no $enc encoder"
done
in_chroot "ffmpeg -hide_banner -filters" | grep -w ass >/dev/null || die "installed ffmpeg has no ass filter (libass)"

# -init_hw_device alone just prints the usage screen; give it something to do.
# An unregistered type fails with "unknown device type" (exit 234).
in_chroot "ffmpeg -hide_banner -v error -init_hw_device v4l2request -f lavfi -i nullsrc=s=16x16:r=1:d=1 -f null -" >/dev/null \
  || die "cannot create the v4l2request hwdevice"
[[ "$(in_chroot "mpv --hwdec=help")" == *"v4l2request"* ]] || die "mpv does not offer the v4l2request hwdec"
# mpv builds its --hwdec list from libavcodec's hwconfigs, and libavcodec was
# replaced a moment ago: refresh the loader cache and allow for a stale read
# before failing. Dump diagnostics if it really is missing.
drm_ok=0
for _ in 1 2 3; do
  in_chroot "ldconfig"
  if in_chroot "mpv --hwdec=help" | grep -w drm >/dev/null; then drm_ok=1; break; fi
  sleep 1
done
if [ "$drm_ok" != 1 ]; then
  ls -la "$ROOTFS/usr/lib/aarch64-linux-gnu/libavcodec.so.61"* >&2
  in_chroot "ldconfig -p | grep libavcodec" >&2
  in_chroot "mpv --hwdec=help" >&2 | head -20
  die "mpv does not offer the drm hwdec (DRM-registration patch missing?)"
fi

# Hold our packages until Handtop's apt source (with its pin) is in the image.
hold=""
for p in "${HOLD_PKGS[@]}"; do
  in_chroot "dpkg -s $p >/dev/null 2>&1" && hold="$hold $p"
done
[ -n "$hold" ] || die "none of the libav packages are installed, cannot hold them"
in_chroot "apt-mark hold $hold"
for p in $hold; do
  in_chroot "apt-mark showhold" | grep -w "$p" >/dev/null || die "apt-mark hold did not take for $p"
done

in_chroot "apt-get autoremove -y -qq --purge && apt-get clean"
safe_rm -r "$ROOTFS"/var/lib/apt/lists/*
mkdir -p "$ROOTFS/var/lib/apt/lists/partial"
echo "ffmpeg $FF_VERSION installed to /usr."
