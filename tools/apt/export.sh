#!/bin/bash
# Export a signed tree into a dedicated Pages clone. See docs/apt-repository.md.
set -euo pipefail
TOP=$(cd "$(dirname "$(realpath "$0")")/../.." && pwd)
die() { echo "export.sh: $*" >&2; exit 1; }
[ "$#" = 3 ] || die "usage: export.sh ROLE STAGE CHECKOUT"
source "$TOP/tools/apt/delivery.sh"
archive_init
archive_lock
select_site "$1" "$2"
DEST=$(realpath -e "$3")
export_site "$DEST"
