#!/bin/bash
# Focused Waybar test at the selected model's resolution; log and screenshot in work/screens/.
set -euo pipefail
source "$(dirname "$(realpath "$0")")/../build/config.sh"
source "$TOP/tools/virtual-test.sh"
focused_test_model "$@"
prepare_headless
cat > "$HEADLESS_STAGE/run" <<'S'
#!/bin/bash
set -euo pipefail
out="$HANDTOP_TEST_OUT"
waybar -l debug > "$out/waybar.log" 2>&1 &
sleep 90
grim -o "$HANDTOP_INTERNAL_OUTPUT" "$out/5-bar.png"
pgrep -a waybar > "$out/ps.txt"
S
chmod 755 "$HEADLESS_STAGE/run"
run_headless focused "" 200 "$WORK/waybar-test-labwc.log"
mkdir -p "$WORK/screens"
cp "$HEADLESS_OUT/5-bar.png" "$HEADLESS_OUT/waybar.log" "$HEADLESS_OUT/ps.txt" "$WORK/screens/"
echo "waybar processes:"; cat "$WORK/screens/ps.txt"
