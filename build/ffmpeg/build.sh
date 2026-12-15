#!/bin/bash
# Builds Handtop's FFmpeg packages: FFmpeg with the V4L2 request-API decoders (Cedrus VPU), packaged
# under Debian's names as FFMPEG_HANDTOP_VERSION in $WORK/pkg-ffmpeg. build/04c-v4l2-ffmpeg.sh runs it
# only for a version Handtop's archive doesn't have yet (fetch.sh downloads a published one), and
# install.sh puts the packages into the image. The rootfs is the build's sysroot: the build headers
# are installed into it here and purged again at the end.
#
# This file is one of FFmpeg's build inputs (tools/ffmpeg-inputs.sh): a change to it needs a new
# FFMPEG_HANDTOP_REV, recorded in build/pkg/ffmpeg-inputs.txt.
#
# Debian trixie ships vanilla ffmpeg 7.1, which has the mainline `drm` hwaccel
# but none of the stateless V4L2 request-API hwaccels that Cedrus needs, so we
# cross-compile Kwiboo's FFmpeg -- the V4L2 Request API patchset (upstream PR
# 20847, branch "v4l2request-v3") -- and install over the system libs
# (--libdir=triplet dir). This replaces dpkg-owned files; intentional on an
# appliance image. install.sh holds the replaced packages, so an upgrade
# cannot silently undo the VPU path.
#
# Why this tree: Moonlight's working 1080p60 HEVC decode comes from the same
# code. Its binary embeds libavutil/hwcontext_v4l2request.c and the
# h264/hevc/av1_v4l2request hwaccels, i.e. a `v4l2request` hwdevice plus
# per-codec stateless hwaccels. mpv builds its --hwdec values from FFmpeg's
# per-codec hw configs via av_hwdevice_get_type_name(), so
# `--hwdec=v4l2request[-copy]` becomes usable with no mpv patch.
#
# One local patch rides on top (build/patches/ffmpeg-v4l2request-drm.patch):
# the same stateless decoders are also registered under the `drm` device type and
# accept the DRM device a render API hands them, so mpv's existing dmabuf (DRM
# PRIME) interop renders those frames zero-copy via --hwdec=drm. Without it mpv
# has no interop for the v4l2request hwdevice and only the copy path works, which
# caps 1080p below real time. See docs/video-decode.md ("Zero-copy").
#
# Source = Debian's own ffmpeg source package (FFMPEG_DEBIAN_VERSION: upstream FFMPEG_VERSION,
# now 7.1.6, plus any patches Debian carries; 7.1.6-0+deb13u1 carries none) + Kwiboo's
# patchset, applied as one diff (KWIBOO_BASE..KWIBOO_PIN: his branch
# v4l2-request-n7.1.3 minus n7.1.3 itself). Up to v0.3.5 the build used Kwiboo's
# branch as is, i.e. FFmpeg n7.1.3: about 388 upstream commits behind Debian's
# 7.1.5, two CVE fixes among them, while dpkg still showed Debian's version (codebase
# audit 2026-10-30, H01). The same release as Debian keeps its security fixes and
# its soname ABI (libavutil 59.39.100 / libavcodec 61.19.101), which this rootfs'
# mpv 0.40, Chromium and VLC were built against, so nothing else is rebuilt.
# How to bump it: docs/video-decode.md, "Updating FFmpeg".
#
# The build installs into a staging folder; build/pkg/build-ffmpeg-debs.py turns that into
# packages with Debian's names (libavcodec61, ..., ffmpeg, the -dev packages) and version
# FFMPEG_HANDTOP_VERSION (Debian's + "+handtop<rev>"), split and described like Debian's own .debs of
# the same version, and dpkg installs them over Debian's (updates without reflashing, step 3).
#
# Debian's ffmpeg is built against ~60 external libraries; a build with only
# drm/udev/dav1d would drop most of them -- no gnutls, so libavformat has no
# https and mpv cannot play URLs; no x264/lame/opus/vorbis/vpx encoders; no
# libass, so no subtitle rendering. The configure line below therefore enables
# the same set the distro build has for those features, and the runtime side of
# each is installed into the image.
#
# The checks here and in install.sh prove the decoders exist AND are wired into mpv. They cannot
# prove a frame decodes: only a device with /dev/video0 can, see
# tools/check-video-decode.sh. Gating on CONFIG_*_V4L2REQUEST_HWACCEL or on
# `mpv --hwdec=help` alone is not enough -- an earlier image passed those and
# still segfaulted on every HEVC file (docs/video-decode.md).
#
# Not rpi-ffmpeg (jc-kynesim/rpi-ffmpeg@6dbf87a): its hevc_v4l2request is a
# hwaccel bound to AV_HWDEVICE_TYPE_DRM and segfaults against Cedrus on this
# kernel.
set -euo pipefail
source "$(dirname "$(realpath "$0")")/../config.sh"
source "$TOP/build/lib/chroot.sh"
trap chroot_umount EXIT

SRC="$WORK/src/ffmpeg"                # FFMPEG_* and KWIBOO_* are pinned in config.sh
STAGE="$WORK/stage/ffmpeg"            # make install goes here, then into the rootfs
FF_VERSION="${FFMPEG_VERSION}-handtop-v4l2request-${KWIBOO_PIN:0:7}"   # what ffmpeg -version prints

# Security fixes the base must contain: "CVE|file|a line of the fix". The base
# version is what really carries them; these guard against going back to an older
# base by mistake (codebase audit 2026-10-30, H01).
SECURITY_FIXES=(
  "CVE-2026-8461|libavcodec/magicyuv.c|if (1 + interlaced < height)"
  "CVE-2026-38347|libswscale/alphablend.c|int subsample_row = y_subsample &&"
)

# Build-time headers.
DEV_PKGS=(libdrm-dev libudev-dev zlib1g-dev libdav1d-dev
          libgnutls28-dev libx264-dev libmp3lame-dev libopus-dev
          libvorbis-dev libvpx-dev libass-dev libfreetype6-dev libxml2-dev
          libva-dev libvdpau-dev)

# Debian's binary packages of the same version: the reference for how files split into packages,
# their control fields, shlibs / symbols, copyright and changelogs. The same names are ours
# (build/ffmpeg/packages.txt, shared with fetch.sh and install.sh).
mapfile -t REF_PKGS < <(awk '!/^#/ && NF { print $1 }' "$TOP/build/ffmpeg/packages.txt")
[ "${#REF_PKGS[@]}" -gt 0 ] || die "no package names in build/ffmpeg/packages.txt"

chroot_mount
in_chroot "apt-get update -qq && apt-get install -y -qq --no-install-recommends ${DEV_PKGS[*]}"
chroot_umount

DEB="$WORK/download/ffmpeg-debian"   # Debian's source and reference packages
KW="$WORK/src/ffmpeg-kwiboo"
for d in "$SRC" "$STAGE" "$DEB" "$KW" "$WORK/pkg-ffmpeg" "$ROOTFS/tmp/ffdeb"; do
  [ -e "$d" ] && safe_rm -r "$d"
done
mkdir -p "$SRC" "$STAGE" "$DEB/src" "$DEB/ref" "$ROOTFS/tmp/ffdeb"

# Debian's source package and its binary packages of that version, fetched by apt in the rootfs,
# which checks them against trixie-security's signed indexes. The source needs a deb-src line for
# the moment; it is removed right after.
src_list="$ROOTFS/etc/apt/sources.list.d/zz-handtop-ffmpeg-src.list"
grep -h '^deb .*-security' "$ROOTFS/etc/apt/sources.list" | sed 's/^deb /deb-src /' > "$src_list"
[ -s "$src_list" ] || die "no -security line in the rootfs' sources.list"
refs=""
for p in "${REF_PKGS[@]}"; do refs="$refs $p=$FFMPEG_DEBIAN_VERSION"; done
chroot_mount
fetched=1
in_chroot "apt-get update -qq && cd /tmp/ffdeb && apt-get source -qq --download-only ffmpeg=$FFMPEG_DEBIAN_VERSION && apt-get download -qq$refs" || fetched=0
safe_rm "$src_list"
in_chroot "apt-get update -qq"
chroot_umount
[ "$fetched" = 1 ] || die "Debian's ffmpeg $FFMPEG_DEBIAN_VERSION could not be fetched (superseded in trixie-security? bump FFMPEG_DEBIAN_VERSION, docs/video-decode.md)"
mv "$ROOTFS"/tmp/ffdeb/*.deb "$DEB/ref/"
mv "$ROOTFS"/tmp/ffdeb/ffmpeg_* "$DEB/src/"
safe_rm -r "$ROOTFS/tmp/ffdeb"

orig="$DEB/src/ffmpeg_$FFMPEG_VERSION.orig.tar.xz"
debian_tar=$(find "$DEB/src" -maxdepth 1 -name 'ffmpeg_*.debian.tar.xz' | head -n1)
[ -f "$orig" ] && [ -f "$debian_tar" ] || die "Debian's ffmpeg source is not orig.tar.xz + debian.tar.xz"
tar -C "$SRC" --strip-components=1 -xf "$orig"
tar -C "$SRC" -xf "$debian_tar"
[ "$(cat "$SRC/RELEASE")" = "$FFMPEG_VERSION" ] || die "Debian's source is not FFmpeg $FFMPEG_VERSION"
debian_patches=0
if [ -f "$SRC/debian/patches/series" ]; then
  while read -r p _; do
    case "$p" in ""|\#*) continue ;; esac
    patch -d "$SRC" -p1 --forward -s < "$SRC/debian/patches/$p" || die "Debian's patch $p does not apply"
    debian_patches=$((debian_patches + 1))
  done < "$SRC/debian/patches/series"
fi
git init -q "$SRC"     # its own repository, so git apply below works on it and not on Handtop's

# Kwiboo's branch, deep enough to reach its base (KWIBOO_COMMITS + 1), only to take the diff.
git init -q "$KW"
(cd "$KW" && git remote add kwiboo "$KWIBOO_URL" \
  && git fetch -q --depth $((KWIBOO_COMMITS + 1)) kwiboo "$KWIBOO_PIN")
[ "$(cd "$KW" && git rev-list --count "$KWIBOO_BASE..$KWIBOO_PIN")" = "$KWIBOO_COMMITS" ] \
  || die "Kwiboo's branch is not $KWIBOO_COMMITS commits on top of $KWIBOO_BASE"
# git apply is all or nothing: one hunk that doesn't fit and nothing is changed.
(cd "$KW" && git diff --binary "$KWIBOO_BASE" "$KWIBOO_PIN") | (cd "$SRC" && git apply) \
  || die "Kwiboo's patchset does not apply onto Debian's ffmpeg $FFMPEG_DEBIAN_VERSION"
[ -f "$SRC/libavutil/hwcontext_v4l2request.c" ] || die "Kwiboo's patchset is missing after applying it"
for fix in "${SECURITY_FIXES[@]}"; do
  IFS='|' read -r cve file line <<< "$fix"
  grep -qF "$line" "$SRC/$file" || die "FFmpeg $FFMPEG_VERSION lacks the fix for $cve ($file)"
done
# version.sh takes the version from this file; without it ffmpeg -version would show
# only a commit hash.
echo "$FF_VERSION" > "$SRC/VERSION"

# Local patch: register the decoders under the DRM device type as well, and
# accept the DRM device a render API's dmabuf interop hands over.
FF_PATCH="$TOP/build/patches/ffmpeg-v4l2request-drm.patch"
[ -f "$FF_PATCH" ] || die "missing patch: $FF_PATCH"
(cd "$SRC" && git apply "$FF_PATCH") || die "failed to apply $FF_PATCH"
grep -q "HWACCEL_DRM_V4L2REQUEST" "$SRC/libavcodec/hwconfig.h" || die "DRM-registration patch did not apply"

# Keep --sysroot for the cross compiler. Omit it from the diagnostic configuration string
# so the shipped binaries don't expose the build host's path.
(cd "$SRC" && git apply <<'PATCH'
diff --git a/configure b/configure
--- a/configure
+++ b/configure
@@ -4242,6 +4242,7 @@
 for v in "$@"; do
+    case "$v" in --sysroot=*) continue ;; esac
     r=${v#*=}
     l=${v%"$r"}
     r=$(sh_quote "$r")
     FFMPEG_CONFIGURATION="${FFMPEG_CONFIGURATION# } ${l}${r}"
 done
PATCH
) || die "could not remove FFmpeg's diagnostic sysroot path"

export PKG_CONFIG_SYSROOT_DIR="$ROOTFS"
export PKG_CONFIG_LIBDIR="$ROOTFS/usr/lib/aarch64-linux-gnu/pkgconfig:$ROOTFS/usr/share/pkgconfig"
(cd "$SRC" && ./configure --arch=aarch64 --target-os=linux --enable-cross-compile --cross-prefix=aarch64-linux-gnu- --sysroot="$ROOTFS" --pkg-config=pkg-config --prefix=/usr --libdir=/usr/lib/aarch64-linux-gnu --incdir=/usr/include/aarch64-linux-gnu --enable-shared --disable-static --disable-doc --disable-debug --enable-gpl --enable-neon --enable-libdrm --enable-libudev --enable-libdav1d --enable-v4l2-request --enable-vaapi --enable-gnutls --enable-libx264 --enable-libmp3lame --enable-libopus --enable-libvorbis --enable-libvpx --enable-libass --enable-libfreetype --enable-libxml2 --enable-vdpau > "$WORK/ffmpeg-config.log" 2>&1)
(cd "$SRC" && make -j"$(nproc)" > "$WORK/ffmpeg-build.log" 2>&1)

(cd "$SRC" && make DESTDIR="$STAGE" install >> "$WORK/ffmpeg-build.log" 2>&1)
# Keep target library and include directories when removing the cross-build sysroot prefix.
python3 "$TOP/build/pkg/ffmpeg-paths.py" rewrite-pc "$ROOTFS" \
  "$STAGE"/usr/lib/aarch64-linux-gnu/pkgconfig/*.pc

file "$STAGE/usr/bin/ffmpeg" | grep -q "ARM aarch64" || die "ffmpeg is not arm64"
grep -q "#define CONFIG_V4L2_REQUEST 1" "$SRC/config.h" || die "v4l2_request not compiled in"
for c in H264 HEVC AV1 VP8 VP9 MPEG2; do
  grep -q "#define CONFIG_${c}_V4L2REQUEST_HWACCEL 1" "$SRC/config_components.h" \
    || die "${c}_v4l2request hwaccel not compiled in"
done

# VA-API is the other half: the driver 04e ships is reached through libva, and
# VLC 3 decodes with libavcodec's vaapi hwaccels through it (H.264 and HEVC are
# the ones that matter on this SoC). A build without them leaves VLC and
# Chromium on the CPU with no error, so gate on both paths.
grep -q "#define CONFIG_VAAPI 1" "$SRC/config.h" || die "vaapi not compiled in"
for c in H264 HEVC; do
  grep -q "#define CONFIG_${c}_VAAPI_HWACCEL 1" "$SRC/config_components.h" \
    || die "${c}_vaapi hwaccel not compiled in"
done

# AV1 has no Cedrus VPU decoder, so playback relies on software: this build must
# carry dav1d, because the native av1 decoder fails to pick a pixel format once
# av1 advertises the drm/v4l2request hw devices (renders black). See
# docs/video-decode.md.
grep -q "#define CONFIG_LIBDAV1D 1" "$SRC/config.h" || die "dav1d not compiled in"
# VDPAU only so that libavcodec exports the same functions as Debian's (av_vdpau_*): our package
# replaces Debian's, and a program using them must not fail to start. No VDPAU driver here.
grep -q "#define CONFIG_VDPAU 1" "$SRC/config.h" || die "vdpau not compiled in"

# Where these files came from (shipped in libavutil59).
mkdir -p "$STAGE/usr/share/doc/handtop-ffmpeg"
  # The text is in the packages: it names the build step that runs this script, as it did when
  # 7:7.1.6-0+deb13u1+handtop1 was published (a change here changes the packages' bytes).
{
  echo "FFmpeg $FF_VERSION, built by Handtop's build/04c-v4l2-ffmpeg.sh."
  echo "Packaged under Debian's names as $FFMPEG_HANDTOP_VERSION."
  echo "base:      Debian's ffmpeg source package $FFMPEG_DEBIAN_VERSION (FFmpeg $FFMPEG_VERSION, $debian_patches Debian patches)"
  echo "patchset:  $KWIBOO_URL $KWIBOO_BASE..$KWIBOO_PIN ($KWIBOO_COMMITS commits)"
  echo "patch:     build/patches/ffmpeg-v4l2request-drm.patch sha256 $(sha256sum "$FF_PATCH" | cut -d' ' -f1)"
  echo "Debian source and reference package SHA-256:"
  (cd "$DEB" && export LC_ALL=C && sha256sum src/ffmpeg_* ref/*.deb)
} > "$STAGE/usr/share/doc/handtop-ffmpeg/BUILDINFO"
chmod -R u=rwX,go=rX "$STAGE"
python3 "$TOP/build/pkg/build-ffmpeg-debs.py" "$STAGE" "$DEB/ref" "$ROOTFS" "$WORK/pkg-ffmpeg" "$FFMPEG_HANDTOP_VERSION"
# Reject build sysroot paths in the finished packages before installing them.
python3 "$TOP/build/pkg/ffmpeg-paths.py" check-debs "$ROOTFS" "$WORK"/pkg-ffmpeg/*.deb

# The build headers go again; install.sh's autoremove takes what they pulled in.
chroot_mount
in_chroot "apt-get purge -y -qq ${DEV_PKGS[*]}"
chroot_umount
echo "FFmpeg $FFMPEG_HANDTOP_VERSION built: $WORK/pkg-ffmpeg"
