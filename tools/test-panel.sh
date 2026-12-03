#!/bin/bash
# Tests rg35xxh-panel with a fake boot partition, model file and GPIO (no reboot).
# Uses work/test-panel/.
set -euo pipefail
source "$(dirname "$(realpath "$0")")/../build/config.sh"
T="$WORK/test-panel"; [ -e "$T" ] && safe_rm -r "$T"; mkdir -p "$T/boot"
S="$TOP/overlay/usr/local/sbin/rg35xxh-panel"
fail=0
check() { if eval "$2"; then echo "ok    $1"; else echo "FAIL  $1"; fail=1; fi; }
run() {   # run <PE6> [profile root] -> output in $T/out.txt
  status=0
  HANDTOP_MODEL_FILE="$T/model" HANDTOP_PROFILE_ROOT="${2:-$TOP/ports/profiles}" \
    RG35XXH_PANEL_BOOT="$T/boot" RG35XXH_PANEL_STATE="$T/state" \
    RG35XXH_PANEL_TEST_PE6="$1" RG35XXH_PANEL_DRYRUN=1 python3 "$S" > "$T/out.txt" 2>&1 || status=$?
}
printf 'regular' > "$T/boot/dtb-regular.img"
printf 'rev6'    > "$T/boot/dtb-rev6.img"
cp "$T/boot/dtb-regular.img" "$T/boot/dtb.img"
is() { cmp -s "$T/boot/dtb.img" "$T/boot/dtb-$1.img"; }

printf 'model=rgcubexx\nram=DDR4\n' > "$T/model"
run 0
check "model without boot.check skips the panel check" "[ '$status' = 0 ] && is regular && grep -Fxq 'rg35xxh-panel: model file does not identify an RG35XX H, skipping panel check' '$T/out.txt' && [ \"\$(wc -l < '$T/out.txt')\" = 1 ] && [ ! -e '$T/state' ] && [ ! -e '$T/boot/logs/panel.txt' ]"
printf 'ram=DDR4\n' > "$T/model"
run 0
check "model file without an ID cannot enable the legacy check" "[ '$status' = 0 ] && is regular && grep -q 'has no model= value' '$T/out.txt' && [ ! -e '$T/state' ]"
printf 'model=rg35xx-h\nram=DDR4\n' > "$T/model"

run 1
check "regular board, regular dtb: nothing" "is regular && grep -q 'matches' '$T/out.txt' && [ ! -e '$T/boot/logs/panel.txt' ]"
run 0
check "rev6 board: switched to rev6" "is rev6 && grep -q 'switching to dtb-rev6.img' '$T/out.txt'"
check "switch logged on the boot partition" "grep -q 'switching to dtb-rev6.img' '$T/boot/logs/panel.txt'"
check "log has CRLF line ends" "grep -q \$'\\r\$' '$T/boot/logs/panel.txt'"
check "switch remembered" "grep -qx rev6 '$T/state'"
check "no temporary file left" "[ ! -e '$T/boot/dtb.img.new' ]"
run 0
check "next boot matches, memory cleared" "is rev6 && [ ! -e '$T/state' ]"
run 1
check "card moved to a regular board: back to regular" "is regular"
run 0
check "pin flips right after a switch: not switched again (no restart loop)" "is regular && grep -q 'not switching again' '$T/out.txt' && grep -q 'not switching again' '$T/boot/logs/panel.txt'"
run 1
check "matches again: loop guard released" "is regular && [ ! -e '$T/state' ]"
run 0
check "a later rev6 reading switches again" "is rev6"
printf '\xEF\xBB\xBF# comment\r\nregular  # forced\r\n' > "$T/boot/panel.txt"
run 0
check "panel.txt regular overrides the pin" "is regular && grep -q 'panel.txt says regular' '$T/out.txt' && [ ! -e '$T/state' ]"
printf 'rev6\n' > "$T/boot/panel.txt"
run ""
check "panel.txt rev6 works without a pin reading" "is rev6"
printf 'bogus\n' > "$T/boot/panel.txt"
run 1
check "unknown panel.txt value falls back to auto" "is regular && grep -q 'unknown value' '$T/out.txt' && grep -qx regular '$T/state'"
run 0
check "unknown panel.txt value uses the automatic loop guard" "is regular && grep -q 'not switching again' '$T/out.txt'"
run 1
check "auto fallback clears the loop guard on a match" "is regular && [ ! -e '$T/state' ]"
printf 'auto\n' > "$T/boot/panel.txt"
printf 'custom' > "$T/boot/dtb.img"
run 0
check "hand-changed dtb.img left alone" "[ \"\$(cat '$T/boot/dtb.img')\" = custom ] && grep -q 'left alone' '$T/out.txt'"
cp "$T/boot/dtb-regular.img" "$T/boot/dtb.img"
run x
check "unreadable pin: nothing changed" "is regular"
printf 'stale' > "$T/boot/dtb.img.new"
run 0
check "leftover dtb.img.new from a power cut: switch still works" "is rev6 && [ ! -e '$T/boot/dtb.img.new' ]"
run 0
: > "$T/boot/dtb-regular.img"
run 1
check "empty source file: dtb.img unchanged" "is rev6"
printf 'regular' > "$T/boot/dtb-regular.img"; cp "$T/boot/dtb-regular.img" "$T/boot/dtb.img"
safe_rm "$T/boot/dtb-rev6.img"
run 0
check "rev6 file missing: nothing changed" "is regular && grep -q missing '$T/out.txt'"
printf 'rev6' > "$T/boot/dtb-rev6.img"
safe_rm "$T/model"
run 0
check "migrated card without a model file still switches" "[ '$status' = 0 ] && is rev6 && grep -q 'switching to dtb-rev6.img' '$T/out.txt'"

cp "$T/boot/dtb-regular.img" "$T/boot/dtb.img"
safe_rm "$T/state"
printf 'model=rg35xx-h\nram=DDR4\n' > "$T/model"
run 0 "$T/absent-profiles"
check "unusable profile keeps the legacy H check" "[ '$status' = 0 ] && is rev6 && grep -q '^handtop-profile:' '$T/out.txt' && grep -qx rev6 '$T/state'"

safe_rm "$T/state" "$T/boot/dtb-rev6.img"
printf 'v2' > "$T/boot/dtb-v2.img"
for model in rg40xx-v rg35xx-sp; do
  printf 'model=%s\nram=DDR4\n' "$model" > "$T/model"
  cp "$T/boot/dtb-regular.img" "$T/boot/dtb.img"
  printf 'auto\n' > "$T/boot/panel.txt"
  run 0
  check "$model: PE6 low switches to v2" "[ '$status' = 0 ] && is v2 && grep -q 'switching to dtb-v2.img' '$T/out.txt' && grep -qx v2 '$T/state'"
  run 1
  check "$model: PE6 high cannot switch back on the next boot" "is v2 && grep -q 'not switching again' '$T/out.txt'"
  run 0
  check "$model: a match clears the try-once state" "is v2 && [ ! -e '$T/state' ]"
  run 1
  check "$model: PE6 high switches back to regular" "is regular && grep -qx regular '$T/state'"
  printf '\xEF\xBB\xBF# comment\r\nV2 # forced\r\n' > "$T/boot/panel.txt"
  run x
  check "$model: Windows-edited v2 override bypasses GPIO and the loop guard" "is v2 && grep -q 'panel.txt says v2' '$T/out.txt' && [ ! -e '$T/state' ]"
done

printf 'auto\n' > "$T/boot/panel.txt"
exec {boot_lock}<"$T/boot"
flock -n "$boot_lock"
run 1
check "a concurrent check leaves the boot files alone" "[ '$status' = 0 ] && is v2 && grep -q 'could not open or lock the boot partition' '$T/out.txt' && [ ! -e '$T/state' ]"
flock -u "$boot_lock"
exec {boot_lock}<&-

# Exercise the GPIO request itself so the fake pin value cannot hide a bias change.
python3 - "$S" "$T/model" <<'PY'
from contextlib import redirect_stdout
import io
import os
from pathlib import Path
import runpy
import struct
import sys
from types import SimpleNamespace
from unittest.mock import patch

panel = runpy.run_path(sys.argv[1])
read_pe6 = panel["read_pe6"]


def gpio_read(pull, samples, expected_value, expected_flags):
    flags = []
    values = iter(samples)
    reply_fds = iter((20, 21))

    def ioctl(fd, operation, data):
        if operation == panel["GPIO_GET_CHIPINFO"]:
            assert fd == 10
            label = panel["GPIO_LABEL"].encode()
            data[32:32 + len(label)] = label
        elif operation == panel["GPIO_V2_GET_LINE"]:
            assert fd == 10
            assert struct.unpack_from("<I", data)[0] == 134
            flags.append(struct.unpack_from("<Q", data, 288)[0])
            struct.pack_into("<i", data, 588, next(reply_fds))
        else:
            assert fd == 20 and operation == panel["GPIO_V2_LINE_GET_VALUES"]
            value = next(values)
            if isinstance(value, OSError):
                raise value
            struct.pack_into("<Q", data, 0, value)

    with (
        patch.dict(os.environ, clear=True),
        patch("glob.glob", return_value=["/dev/gpiochip0"]),
        patch("os.open", return_value=10),
        patch("os.close") as close_fd,
        patch("fcntl.ioctl", side_effect=ioctl),
        patch("time.sleep"),
        redirect_stdout(io.StringIO()),
    ):
        assert read_pe6(pull) == expected_value
    assert flags == expected_flags, flags
    assert [call.args[0] for call in close_fd.call_args_list] == (
        [20, 21, 10] if len(expected_flags) == 2 else [20, 10]
    )


h_flags = [(1 << 2) | (1 << 8), (1 << 2) | (1 << 10)]
gpio_read("up", [1] * 5, 1, h_flags)
gpio_read("up", [OSError("read failed")], None, h_flags)
print("ok    H requests its pull-up and disables it on success or read failure")

gpio_read("none", [0] * 5, 0, [1 << 2])
gpio_read("none", [OSError("read failed")], None, [1 << 2])
gpio_read("none", [0, 1, 0, 1, 0], None, [1 << 2])
print("ok    pull none requests input alone, including failure and unstable read paths")

bad_profile = SimpleNamespace(platform_id="h700", get=lambda key: {"pin": "PE5"})
fake_reader = SimpleNamespace(load=lambda: bad_profile)
with (
    patch.dict(sys.modules, {"handtop_profile": fake_reader}),
    patch("os.open", side_effect=AssertionError("opened a boot file or GPIO with an unsupported pin")),
    redirect_stdout(io.StringIO()) as output,
):
    assert panel["main"]() == 0
    assert "unsupported panel check pin 'PE5'" in output.getvalue()
print("ok    an unsupported pin is refused before opening the boot directory or GPIO")

model = Path(sys.argv[2])
model.write_text("model=rg35xx-h\n")
with (
    patch.dict(sys.modules, {"handtop_profile": None}),
    patch.dict(panel["panel_profile"].__globals__, {"MODEL_FILE": str(model)}),
    redirect_stdout(io.StringIO()) as output,
):
    assert panel["panel_profile"]() == (panel["LEGACY_CHECK"], ("regular", "rev6"))
    assert output.getvalue().splitlines() == [
        "rg35xxh-panel: profile reader unavailable, using the legacy panel guard",
    ]
print("ok    missing reader logs once and keeps the legacy H panel settings")
PY

[ "$fail" = 0 ] && echo "all panel tests passed" || { echo "panel tests FAILED"; exit 1; }
