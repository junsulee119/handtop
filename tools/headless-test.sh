#!/bin/bash
# Desktop smoke test in the built rootfs at the selected model's resolution.
set -euo pipefail
source "$(dirname "$(realpath "$0")")/../build/config.sh"
source "$TOP/tools/virtual-test.sh"
focused_test_model "$@"
prepare_headless
cat > "$HEADLESS_STAGE/run" <<'S'
#!/bin/bash
set -euo pipefail
out="$HANDTOP_TEST_OUT"
mkdir "$out/session-logs"
rg35xxh-themed swaybg > "$out/session-logs/swaybg.log" 2>&1 &
rg35xxh-themed waybar > "$out/session-logs/waybar.log" 2>&1 &
sleep 90; grim -o "$HANDTOP_INTERNAL_OUTPUT" "$out/1-desktop.png"
foot &
sleep 15; grim -o "$HANDTOP_INTERNAL_OUTPUT" "$out/2-terminal.png"
rg35xxh-power-menu &
menu=$!
sleep 15; grim -o "$HANDTOP_INTERNAL_OUTPUT" "$out/3-power-menu.png"
kill "$menu"; wait "$menu" || true
rg35xxh-drawer &
sleep 45; grim -o "$HANDTOP_INTERNAL_OUTPUT" "$out/4-drawer.png"
S
chmod 755 "$HEADLESS_STAGE/run"
run_headless focused handtop-dark 300 "$WORK/headless.log"
mkdir -p "$WORK/screens"
for shot in 1-desktop 2-terminal 3-power-menu 4-drawer; do
  cp "$HEADLESS_OUT/$shot.png" "$WORK/screens/"
done
cp -r "$HEADLESS_OUT/session-logs" "$WORK/screens/"
ls -la "$WORK/screens"
