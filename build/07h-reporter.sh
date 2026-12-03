#!/bin/bash
# Install the reporter's code (src/report, docs/apps/reporter.md, docs/services/report-queue.md) into
# the rootfs after running its unit tests. The launchers, .desktop file, user timer and relay.conf come
# with the overlay. The app's GTK flow test needs a display and runs in CI instead (tools/ci-checks.sh).
set -euo pipefail
source "$(dirname "$(realpath "$0")")/config.sh"
assert_rootfs
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH="$TOP/src/report:$TOP/src/profile" \
  python3 -m pytest -q -p no:cacheprovider "$TOP/src/report/tests" \
  --ignore="$TOP/src/report/tests/test_reporter_app.py"
DEST="$ROOTFS/usr/local/lib/handtop-report"
[ ! -e "$DEST" ] || safe_rm -r "$DEST"
install -d -m755 -o root -g root "$DEST"
rsync -a --chown=root:root --chmod=D755,F644 --exclude __pycache__ --exclude '*.pyc' \
  "$TOP/src/report/handtop_report" "$DEST/"
echo "Reporter installed."
