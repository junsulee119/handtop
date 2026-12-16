#!/bin/bash
# See transition/README.md. One lock and one results directory for the round.
set -euo pipefail
source "$(dirname "$(realpath "$0")")/../build/config.sh"
source "$TOP/build/lib/chroot.sh"
if (( $# < 4 || $# > 5 )) || [[ ! "$1" =~ ^(dry-run|testing|stable)$ ]] || [[ $# == 5 && $1 != testing ]]; then
    echo "usage: $0 dry-run|testing|stable IMAGE_DIR LEGACY_HTTPS_URL OFFICIAL_HTTPS_URL [FRESH_DIR]" >&2
    exit 2
fi
[ "$EUID" = 0 ] || die "run as root on a build host with arm64 binfmt"
[ -d "$2" ] || die "missing image directory"
chroot_test_lock
assert_no_mounts "$WORK"
umask 022
out=$(mktemp -d "$WORK/transition-$1.XXXXXX")
# Only stock fixtures and public archive evidence live here. Leave the
# completed log and table readable without another privileged command.
trap 'chmod 0755 "$out"' EXIT
echo "Evidence: $out"
if [ "$1" != stable ]; then
    TMPDIR="$out" aarch64-linux-gnu-gcc -Wall -Wextra -Werror -shared -nostdlib -fPIC \
        "$TOP/tools/transition/cut.c" -o "$out/cut.so"
fi
export WORK
python3 -Bu "$TOP/tools/transition/run.py" "$out" "$@" 2>&1 | tee "$out/round.log"
