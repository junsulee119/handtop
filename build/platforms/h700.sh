# H700 build values. Sourced by build/config.sh.
# shellcheck shell=bash
# shellcheck disable=SC2034  # these values are also used by the scripts that source config.sh
ROCKNIX_VERSION="20261001"
ROCKNIX_RAM_TYPES=(DDR4 DDR3)       # The first image supplies the shared kernel, DTBs and SYSTEM.
ROCKNIX_RELEASE_URL="https://github.com/ROCKNIX/distribution/releases/download/${ROCKNIX_VERSION}"

rocknix_image_name() { printf 'ROCKNIX-H700.aarch64-%s-%s.img.gz\n' "$ROCKNIX_VERSION" "$1"; }
ROCKNIX_IMAGE="$(rocknix_image_name "$RAM_TYPE")"
ROCKNIX_URL="$ROCKNIX_RELEASE_URL/$ROCKNIX_IMAGE"
ROCKNIX_QUIRKS_PATH="usr/lib/autostart/quirks/platforms/H700"

bootloader_name() { printf 'H700_%s_u-boot-sunxi-with-spl.bin\n' "$1"; }
BOOTLOADER_OFFSET_KIB=8
VIDEO_ENGINE_OVERLAY="$TOP/build/dts/rg35xxh-video-engine.dtso"

KVER="7.2.0"                       # ROCKNIX kernel version (must match modules/)
# Hardware video decoder module (06b-cedrus.sh): same kernel source + compiler as ROCKNIX
LINUX_VERSION="7.2"
LINUX_URL="https://cdn.kernel.org/pub/linux/kernel/v7.x/linux-${LINUX_VERSION}.tar.xz"
LINUX_SHA256="f9fef3d14c0df53819026f4be74459835c2a0b0dcbf5b5bbd9ea19f0829402b3"
# Kernel compiler: Arm's GCC release ROCKNIX uses, in the build for this host (x86_64 or arm64;
# both checksums from Arm's .sha256asc files). Same compiler version either way.
KTOOLCHAIN_VERSION="15.2.rel1"
KTOOLCHAIN_SHA256_X86_64="9a685b335bd709d683a8c782253c37e8c36c10e6924e59e39d4769b02132eb43"
KTOOLCHAIN_SHA256_AARCH64="97e3f600c00413088bb21109475443f9a1c57b4f75336a6e820acd43b065f875"
KTOOLCHAIN_HOST="$(uname -m)"
case "$KTOOLCHAIN_HOST" in
  x86_64)  KTOOLCHAIN_SHA256="$KTOOLCHAIN_SHA256_X86_64" ;;
  aarch64) KTOOLCHAIN_SHA256="$KTOOLCHAIN_SHA256_AARCH64" ;;
  *)       KTOOLCHAIN_SHA256="" ;;   # 06b-cedrus.sh stops with a message
esac
KTOOLCHAIN_URL="https://developer.arm.com/-/media/Files/downloads/gnu/${KTOOLCHAIN_VERSION}/binrel/arm-gnu-toolchain-${KTOOLCHAIN_VERSION}-${KTOOLCHAIN_HOST}-aarch64-none-linux-gnu.tar.xz"
# Cedrus VP9 series in build/kernel/libreelec/: the LibreELEC.tv commit its files were copied
# from. The patches are in this repo, so the build never fetches it; it only tells the weekly
# upstream check (git-path, build/upstreams.conf) where to look for newer changes.
LIBREELEC_CEDRUS_COMMIT="43711f2a265bc688675498fceaa91b3cfdf17c09"
# Gamepad / motor driver rebuilt with our fix (06d-joypad.sh): the rocknix-joypad version ROCKNIX
# $ROCKNIX_VERSION ships (its package.mk: PKG_VERSION / PKG_SHA256)
JOYPAD_COMMIT="d02ed13aae08113f6f9e0e9d699cb29bb3450fa2"
JOYPAD_URL="https://github.com/ROCKNIX/rocknix-joypad/archive/${JOYPAD_COMMIT}.tar.gz"
JOYPAD_SHA256="89ade1769d6eb7b4f37265f26407a422cdbcf517487f80eb1c29964904ca138e"
CMA_SIZE="256M"                    # contiguous memory for the decoder (no IOMMU, see docs/video-decode.md)

# Image layout
DISK_ID="0x52473335"               # MBR disk id ("RG35"); root=PARTUUID=52473335-02
BOOT_START_MIB=16                  # U-Boot lives in the first 16 MiB (SPL at 8 KiB)
BOOT_SIZE_MIB=256
