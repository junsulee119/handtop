#!/bin/bash
# Visual test of the stand-alone keyboard window at the selected model's resolution.
set -euo pipefail
source "$(dirname "$(realpath "$0")")/../build/config.sh"
source "$TOP/tools/virtual-test.sh"
focused_test_model "$@"
prepare_headless
cat > "$HEADLESS_STAGE/osk.py" <<'PY'
import os
import sys
sys.path.insert(0, "/usr/local/lib/rg35xxh-inputd")
from gi.repository import GLib
from rg35xxh_inputd.osk import OnScreenKeyboard
typed = []
k = OnScreenKeyboard(lambda mods, key: typed.append("+".join(mods + [key])))
k.toggle()
steps = [lambda: k.move(1, 0), lambda: k.move(1, 0), lambda: k.move(0, 1),   # h -> j -> k, down -> ','
         lambda: k.press_selected(),                                         # type ','
         lambda: k.move(0, -2), lambda: k.press_selected(),                  # up 2 -> 'i'? type it
         lambda: (k.move(-20, 0), k.move(0, 1))[0],                          # navigate to '⇧' row start
         lambda: k.press_selected()]                                         # latch Shift
def step():
    if steps:
        steps.pop(0)()
        return True
    with open(os.path.join(os.environ["HANDTOP_TEST_OUT"], "typed.txt"), "w") as out:
        out.write("\n".join(typed) + "\n")
    return False
GLib.timeout_add(1500, step)
GLib.MainLoop().run()
PY
cat > "$HEADLESS_STAGE/run" <<'S'
#!/bin/bash
set -euo pipefail
out="$HANDTOP_TEST_OUT"
foot &
python3 /tmp/handtop-test/osk.py > "$out/osk.log" 2>&1 &
sleep 45; grim -o "$HANDTOP_INTERNAL_OUTPUT" "$out/6-osk.png"
S
chmod 755 "$HEADLESS_STAGE/run"
run_headless focused "" 150 "$WORK/osk-test-labwc.log"
mkdir -p "$WORK/screens"
cp "$HEADLESS_OUT/6-osk.png" "$WORK/screens/"
echo "--- typed:"; cat "$HEADLESS_OUT/typed.txt"
echo "--- log:"; tail -n 5 "$HEADLESS_OUT/osk.log"
