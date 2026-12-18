#!/bin/bash
# Checks that need no hardware, no root and no image build. Run by CI on every push
# and pull request (.github/workflows/ci.yml); run it locally before a PR the same way:
#   tools/ci-checks.sh
# Needs: bash, dash, shellcheck, python3 with pytest, git, dpkg, flock; for the reporter also
# node 20+, xvfb-run and GTK 3. What each check is for:
# docs/ci.md.
set -uo pipefail
source "$(dirname "$(realpath "$0")")/../build/config.sh"   # TOP, WORK, safe_rm
cd "$TOP" || exit 2
T="$WORK/ci-checks"                 # scratch space, inside work/ like every build output
[ -e "$T" ] && safe_rm -r "$T"
mkdir -p "$T"
fail=0
step() { echo; echo "== $*"; }
bad() { echo "FAIL: $*"; fail=1; }

# Every tracked file, NUL-safe (paths may contain spaces).
mapfile -d '' FILES < <(git ls-files -z)

# ---- shell scripts: by shebang, plus *.sh and files with a "shellcheck shell=" directive
SH=() BASH_=()
for f in "${FILES[@]}"; do
  [ -f "$f" ] && grep -Iq . "$f" || continue      # skip binaries (icons, images)
  first="$(head -n1 "$f")"
  case "$first" in
    '#!/bin/sh'*|'#!/usr/bin/env sh'*) SH+=("$f"); continue ;;
    '#!/bin/bash'*|'#!/usr/bin/env bash'*) BASH_+=("$f"); continue ;;
  esac
  if head -n5 "$f" | grep -q '^# shellcheck shell=sh'; then SH+=("$f")
  elif head -n5 "$f" | grep -q '^# shellcheck shell=bash' || [[ "$f" == *.sh ]]; then BASH_+=("$f")
  fi
done

step "dash -n (${#SH[@]} /bin/sh scripts: they run under dash on the device)"
for f in "${SH[@]}"; do dash -n "$f" || bad "dash -n $f"; done
step "bash -n (${#BASH_[@]} bash scripts)"
for f in "${BASH_[@]}"; do bash -n "$f" || bad "bash -n $f"; done
step "shellcheck, warnings and errors"
shellcheck -S warning "${SH[@]}" "${BASH_[@]}" || bad "shellcheck found warnings or errors"

# ---- Python: *.py plus scripts with a python shebang
PY=()
for f in "${FILES[@]}"; do
  [ -f "$f" ] || continue
  if [[ "$f" == *.py ]] || head -n1 "$f" | grep -qE '^#!.*python'; then PY+=("$f"); fi
done
step "py_compile (${#PY[@]} Python files)"
for f in "${PY[@]}"; do
  PYTHONPYCACHEPREFIX="$T/pycache" python3 -c 'import py_compile, sys; py_compile.compile(sys.argv[1], doraise=True)' "$f" \
    || bad "py_compile $f"
done

# ---- input daemon unit tests, both ways: pytest, and the direct run the image build uses
# (build/08-input.sh). Both must run the same number of tests (audit 2026-10-30, L01).
step "input daemon tests"
(cd src/inputd && python3 -m pytest -q tests) || bad "pytest (input daemon)"
python3 -m pytest -q tests || bad "pytest (tests/: External Controller services)"

# ---- theme system: contract, import / export, renderer (src/theme). Image work needs GdkPixbuf:
# test_gdk.py runs with the system Python where python3-gi + gir1.2-gdkpixbuf-2.0 are installed
# (CI installs them), and is skipped otherwise.
step "theme tests"
python3 -m pytest -q -p no:cacheprovider src/theme/tests || bad "pytest (src/theme)"
# The CI Python may lack the system Cairo bindings used to check actual wallpaper pixels.
if ! python3 -c 'import cairo' 2>/dev/null && /usr/bin/python3 -c 'import cairo, pytest' 2>/dev/null; then
  /usr/bin/python3 -m pytest -q -p no:cacheprovider src/theme/tests/test_wallpaper.py || bad "pytest (wallpaper, Cairo)"
fi
python3 -m pytest -q -p no:cacheprovider src/controls/tests || bad "pytest (src/controls)"
python3 -m pytest -q -p no:cacheprovider src/media/tests || bad "pytest (src/media)"
python3 -m pytest -q -p no:cacheprovider src/update/tests || bad "pytest (src/update)"
python3 -m pytest -q -p no:cacheprovider tools/tests/test_release_data.py || bad "pytest (release data)"
python3 -IB tools/tests/test_ci_expectations.py || bad "candidate suite expectations"
python3 -m pytest -q -p no:cacheprovider tools/tests/test_image_diff.py || bad "pytest (image diff)"
python3 -m pytest -q -p no:cacheprovider src/bootsplash/tests || bad "pytest (src/bootsplash)"
# handtop-seasonal: skips itself without the Wayland development files (wayland-scanner, pkg-config)
python3 -m pytest -q -p no:cacheprovider src/seasonal/tests || bad "pytest (src/seasonal)"

# ---- reporter (src/report): collector, redaction, rendering, queue and sender. The relay (relay/)
# renders the same issue text from the same test vectors, with Node's built-in test runner.
step "reporter tests"
PYTHONPATH=src/report:src/profile python3 -m pytest -q -p no:cacheprovider src/report/tests \
  --ignore=src/report/tests/test_reporter_app.py || bad "pytest (src/report)"
if command -v node >/dev/null; then
  node --test --test-reporter=dot relay/test/*.test.mjs || bad "node:test (relay)"
else
  echo "node missing: relay tests skipped"
fi
# The app's GTK flow test needs a display: the system Python with GTK, under Xvfb (CI installs both).
if command -v xvfb-run >/dev/null && /usr/bin/python3 -c 'import gi; gi.require_version("Gtk", "3.0"); from gi.repository import Gtk' 2>/dev/null; then
  xvfb-run -a /usr/bin/python3 -m unittest discover -s src/report/tests -p test_reporter_app.py \
    || bad "unittest (reporter app)"
else
  echo "xvfb-run or GTK missing for /usr/bin/python3: reporter app test skipped"
fi
# ---- APT Worker: exercise the route without contacting Pages or Cloudflare
step "APT Worker and delivery probes"
python3 -m unittest discover -s tools/apt -p test_probe.py || bad "unittest (APT delivery)"
if command -v node >/dev/null; then
  node --test --test-reporter=dot apt-worker/*.test.mjs || bad "node:test (APT Worker)"
else
  echo "node missing: APT Worker tests skipped"
fi
# handtop-migrate carries handtop-keyring's pin and key for cards that don't have the package yet, and
# a source for the bridge release that matches handtop-keyring's in all but the suite. Once the bridge is
# published (build/pkg/bridge.txt), the script is frozen with it: only bridge-replace changes it.
python3 - <<'MIG' || bad "tools/apt/handtop-migrate: not the bridge's script, or its source, pin or key differs from the overlay"
import hashlib, os, re, sys
raw = open("tools/apt/handtop-migrate", "rb").read()
if os.path.exists("build/pkg/bridge.txt"):
    want = [l.split()[1] for l in open("build/pkg/bridge.txt") if l.startswith("handtop-migrate ")]
    sys.exit(0 if want == [hashlib.sha256(raw).hexdigest()] else 1)
s = raw.decode()
def block(tag):
    m = re.search(r"<<'%s'\n(.*?)^%s$" % (tag, tag), s, re.S | re.M)
    return m.group(1) if m else None
for tag, path in (("PREF", "overlay/etc/apt/preferences.d/handtop.pref"),
                  ("KEY", "overlay/usr/share/keyrings/handtop-archive.asc")):
    if block(tag) != open(path).read():
        sys.exit(1)
fields = lambda t: [l for l in (t or "").splitlines() if l and not l.startswith("#")]
main = fields(open("overlay/etc/apt/sources.list.d/handtop.sources").read())
if "Suites: trixie-stable" not in main or \
        fields(block("SOURCES")) != [l.replace("Suites: trixie-stable", "Suites: trixie-bridge") for l in main]:
    sys.exit(1)
MIG
# Testing follows the installed keyring even after the bridge script is frozen.
python3 - <<'TESTING' || bad "handtop-update's Testing source differs from the packaged Stable source"
import ast
tree = ast.parse(open("overlay/usr/local/sbin/handtop-update").read())
testing, = [ast.literal_eval(n.value) for n in tree.body if isinstance(n, ast.Assign)
            and getattr(n.targets[0], "id", "") == "TESTING_STANZA"]
def fields(text):
    return [line for line in text.splitlines() if line and not line.startswith("#")]
stable = fields(open("overlay/etc/apt/sources.list.d/handtop.sources").read())
assert "Suites: trixie-stable" in stable
assert fields(testing) == [line.replace("Suites: trixie-stable", "Suites: trixie-testing") for line in stable]
TESTING
# handtop-recovery writes boot-files/recovery.txt back after acting on a request: the same text
python3 - <<'REC' || bad "handtop-recovery's TEMPLATE differs from boot-files/recovery.txt"
import ast, sys
tree = ast.parse(open("overlay/usr/local/sbin/handtop-recovery").read())
t = [n.value.value for n in tree.body if isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") == "TEMPLATE"]
sys.exit(0 if t == [open("boot-files/recovery.txt").read()] else 1)
REC
if /usr/bin/python3 -c 'import gi; gi.require_version("GdkPixbuf", "2.0"); import pytest' 2>/dev/null; then
  /usr/bin/python3 -m pytest -q -p no:cacheprovider src/theme/tests/test_gdk.py || bad "pytest (src/theme, GdkPixbuf)"
else
  echo "GdkPixbuf or pytest missing for /usr/bin/python3: image tests skipped"
fi
direct="$(PYTHONDONTWRITEBYTECODE=1 python3 src/inputd/tests/test_core.py)" || bad "direct test run"
echo "$direct" | tail -n1
n_direct="$(echo "$direct" | tail -n1 | sed -n 's#^[0-9]*/\([0-9]*\) passed$#\1#p')"
n_pytest="$(cd src/inputd && python3 -m pytest -q --collect-only tests/test_core.py 2>/dev/null | grep -c '::')"
[ -n "$n_direct" ] && [ "$n_direct" = "$n_pytest" ] \
  || bad "the build's direct run of test_core.py has ${n_direct:-?} tests, pytest finds $n_pytest there"

step "Date & time tests"
python3 -m pytest -q -p no:cacheprovider src/datetime/tests || bad "pytest (src/datetime)"

step "Doom hub"
python3 -m pytest -q -p no:cacheprovider src/doom/tests || bad "pytest (src/doom)"

# ---- device profiles: reader fixtures and repository evidence
step "device profile tests and validation"
python3 -m pytest -q -p no:cacheprovider src/profile/tests || bad "pytest (src/profile)"
bash tools/test-panel.sh >/dev/null || bad "tools/test-panel.sh"
bash tools/test-hwinit.sh >/dev/null || bad "tools/test-hwinit.sh"
for model in rg35xx-h rg35xx-sp rg40xx-v rgcubexx; do
  bash tools/virtual-test.sh --model "$model" --all-themes --list >/dev/null 2>&1 || bad "virtual-test plan ($model)"
done
python3 tools/profiles/check.py || bad "profile validation"

# ---- FFmpeg version history and package-path fixtures
step "FFmpeg build guards"
bash tools/ffmpeg-inputs.sh || bad "FFmpeg input record"
python3 -m pytest -q -p no:cacheprovider build/pkg/tests/test_ffmpeg_build.py || bad "pytest (FFmpeg build guards)"

# ---- Wi-Fi import, from a copy whose path has a space (audit 2026-10-30, L03)
step "Wi-Fi import test (path with a space)"
copy="$T/with space/handtop"
mkdir -p "$copy"
git ls-files -z | tar --null -T - -cf - | tar -C "$copy" -xf -
bash "$copy/tools/test-wifi-import.sh" || bad "tools/test-wifi-import.sh"
safe_rm -r "$T"

echo
if [ "$fail" = 0 ]; then echo "All checks passed."; else echo "Some checks FAILED (see above)."; fi
exit "$fail"
