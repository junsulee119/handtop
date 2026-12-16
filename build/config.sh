# Shared build configuration. Sourced by build scripts.
# shellcheck shell=bash
# shellcheck disable=SC2034  # every variable here is read by the scripts that source this file
TOP="$(cd "$(dirname "$(realpath "${BASH_SOURCE[0]}")")/.." && pwd)"   # absolute, independent of $HOME/sudo
WORK="${WORK:-$TOP/work}"

RELEASE_VERSION="0.6.3"            # used in the image name when not building from a git checkout
RAM_TYPE="${RAM_TYPE:-DDR4}"       # only picks ROCKNIX_IMAGE / ROCKNIX_URL; 10-image.sh builds every RAM type (MODELS, RAM_TYPES)

ROCKNIX_DL="$WORK/download"        # downloaded image + checksum
ROCKNIX_EX="$WORK/rocknix"         # extracted hardware layer

DEBIAN_SUITE="trixie"
DEBIAN_MIRROR="https://deb.debian.org/debian"

ROOTFS="$WORK/rootfs"              # Debian root filesystem being built

# FFmpeg with the V4L2 request-API hwaccels (04c-v4l2-ffmpeg.sh) = FFmpeg release + Kwiboo's
# patchset (the one Moonlight embeds), applied as a diff.
# - Base: the FFmpeg release Debian ships (trixie: 7.1.6), so the security fixes Debian has are
#   in ours too and the libav ABI matches the one mpv, Chromium and VLC were built against.
#   The source is Debian's own source package of that version (fetched and verified by apt in the
#   rootfs, Debian's patches applied); our packages carry Debian's names and version + "+handtop<rev>".
#   When Debian moves on (deb13u2, 7.1.6, ...), bump FFMPEG_VERSION / FFMPEG_DEBIAN_VERSION:
#   docs/video-decode.md, "Updating FFmpeg". A superseded version disappears from trixie-security,
#   so an old pin stops the build with a message saying so.
# - Patchset: branch v4l2-request-n7.1.3 is KWIBOO_COMMITS commits on top of n7.1.3
#   (KWIBOO_BASE); the build applies diff KWIBOO_BASE..KWIBOO_PIN onto the base.
FFMPEG_VERSION="7.1.6"
FFMPEG_DEBIAN_VERSION="7:7.1.6-0+deb13u1"   # Debian's ffmpeg source package the build starts from
# Raise FFMPEG_HANDTOP_REV whenever our FFmpeg build changes but Debian's version doesn't (our patch,
# the patchset pin, build/ffmpeg/build.sh, the packaging): apt only installs a new build under a new version. CI checks
# it against build/pkg/ffmpeg-inputs.txt (tools/ffmpeg-inputs.sh). Back to 1 when Debian's changes.
FFMPEG_HANDTOP_REV="1"
FFMPEG_HANDTOP_VERSION="${FFMPEG_DEBIAN_VERSION}+handtop${FFMPEG_HANDTOP_REV}"   # newer than Debian's for apt
KWIBOO_URL="https://github.com/Kwiboo/FFmpeg"
KWIBOO_BASE="f46e514491172d15bd74b4abb1814cd2f05a763e"     # tag n7.1.3
KWIBOO_PIN="fad85d9c76611c09b561167ab405c667a0dcdeb7"      # head of v4l2-request-n7.1.3
KWIBOO_COMMITS=14

# Target system identity
HOSTNAME_TARGET="rg35xxh"
USER_NAME="rg"
USER_DEFAULT_PASSWORD="rg35xxh"    # documented default; SSH stays off until the user sets their own (Apps -> Enable SSH)
LOCALE="en_US.UTF-8"
TIMEZONE="Etc/UTC"                 # change on the device: sudo timedatectl set-timezone <Area/City>

ROOT_LABEL="rg35xxh-root"
BOOT_LABEL="RG35XXHBOOT"           # FAT label, max 11 chars

# Optional extra CA for TLS-inspecting proxies (used only during the build, never shipped).
BUILD_EXTRA_CA="${BUILD_EXTRA_CA:-}"

# nwg-drawer (not packaged in trixie; cross-compiled from source)
NWG_DRAWER_VERSION="v0.7.5"
GO_VERSION="1.27.5"                # pinned Go release, downloaded by 00-host-deps.sh (SHA-256 checked)
GO_SHA256_AMD64="174b28eaedab04ef98bf14ee72d24122d14f66fcde618c76028b61d9f88fff91"
GO_SHA256_ARM64="6646f0fca41f88090aef3ebbfc2b93a80b33c329f16f8a140302809eea0ebbdb"
GO_DEFAULT="$WORK/tools/go/bin/go"
GO_TOOLCHAIN="${GO_TOOLCHAIN:-$GO_DEFAULT}"   # or set to your own Go >= 1.25

source "$TOP/build/lib/safety.sh"

IMAGE_NAME="handtop"

PLATFORM="${PLATFORM:-h700}"
[[ $PLATFORM =~ ^[a-z0-9]+(-[a-z0-9]+)*$ ]] || die "unknown build platform '$PLATFORM'"
# The FFmpeg input check can source the shared pins from a copy without the platform build.
platform_config="$TOP/build/platforms/$PLATFORM.sh"
if [ -f "$platform_config" ]; then
  # shellcheck source=build/platforms/h700.sh
  source "$platform_config"
elif [ "$PLATFORM" != h700 ] || [ -d "$TOP/build/platforms" ] || [ -f "$TOP/build/build-rootfs.sh" ]; then
  die "missing build settings for platform '$PLATFORM'"
fi

# Fetch, extraction and image assembly share paths inside WORK.
lock_work() {
  local work_fd
  assert_build_paths
  mkdir -p "$WORK"
  exec {work_fd}<"$WORK"
  flock -n "$work_fd" || die "another build or test is using $WORK"
}

# Several read-only users of the finished rootfs at once (the virtual tests, one per model). A build or a
# test that changes WORK still needs lock_work, which fails while any of them run, and the other way round.
lock_work_shared() {
  local work_fd
  assert_build_paths
  mkdir -p "$WORK"
  exec {work_fd}<"$WORK"
  flock -s -n "$work_fd" || die "a build or test that changes $WORK is running"
}
