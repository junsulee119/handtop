#!/bin/bash
# Tests the boot LED setup with a fake profile command and a fake sysfs.
set -euo pipefail
source "$(dirname "$(realpath "$0")")/../build/config.sh"
mkdir -p "$WORK"
T="$(mktemp -d "$WORK/test-hwinit.XXXXXX")"
trap 'safe_rm -r "$T"' EXIT
SYS="$T/sys"
S="$TOP/overlay/usr/local/sbin/rg35xxh-hwinit"
mkdir -p "$T/bin" "$SYS/devices/platform" "$SYS/class/leds"

cat > "$T/bin/handtop-profile" <<'EOF'
#!/bin/sh
[ "$#" = 2 ] && [ "$1" = get ] || exit 2
case "$HWINIT_TEST_PROFILE:$2" in
  missing:*) echo 'handtop-profile: no usable profile' >&2; exit 3 ;;
  *:id) echo "$HWINIT_TEST_PROFILE" ;;
  rg35xx-h:platform.leds.power|rg40xx-v:platform.leds.power) echo power ;;
  rg35xx-h:platform.leds.status|rg40xx-v:platform.leds.status|status-only:platform.leds.status) echo status ;;
  rg40xx-v:outputs.rgb_leds) echo true ;;
  rg35xx-h:outputs.rgb_leds) echo false ;;
  *) echo 'handtop-profile: no such key' >&2; exit 3 ;;
esac
EOF
printf '#!/bin/sh\nexit 0\n' > "$T/bin/rfkill"
cp "$T/bin/rfkill" "$T/bin/amixer"
chmod +x "$T/bin/"*

led() {
  mkdir -p "$SYS/class/leds/$1"
  printf '9\n' > "$SYS/class/leds/$1/brightness"
}

expect() {
  local value
  value=$(cat "$SYS/class/leds/$1/brightness")
  if [ "$value" != "$2" ]; then
    printf 'FAIL  %s: expected %s, got %s\n' "$1" "$2" "$value" >&2
    exit 1
  fi
}

run() {
  local profile=$1
  shift
  HWINIT_TEST_PROFILE="$profile" RG35XXH_HWINIT_SYSFS="$SYS" PATH="$T/bin:$PATH" \
    dash "$@" "$S" > "$T/out.txt" 2>&1
}

led green:power
led red:status
led rgb:kbd_backlight
run rg35xx-h -x
# With no governor or rumble nodes present, the two traced numeric writes are the LEDs.
writes=$(sed -n 's/^+ echo \([01]\)$/\1/p' "$T/out.txt")
[ "$writes" = $'1\n0' ]
expect green:power 1
expect red:status 0
expect rgb:kbd_backlight 9
echo "ok    H profile powers green on then red off and leaves RGB alone"

led green:power
led red:status
led amber:power
run missing
expect green:power 1
expect red:status 0
expect amber:power 9
expect rgb:kbd_backlight 9
[ "$(wc -l < "$T/out.txt")" = 1 ]
grep -Fqx 'rg35xxh-hwinit: profile unavailable, using RG35XX H LED defaults' "$T/out.txt"
echo "ok    missing profile keeps the exact legacy paths and logs once"

safe_rm -r "$SYS/class/leds/green:power" "$SYS/class/leds/red:status"
led blue:status
led white:kbd_backlight
led orange:backlight
run rg40xx-v
expect amber:power 1
expect blue:status 0
expect rgb:kbd_backlight 0
expect white:kbd_backlight 0
expect orange:backlight 9
echo "ok    profile selects power and status by function and switches off RGB"

led green:power
led red:status
led amber:power
led blue:status
led rgb:kbd_backlight
run status-only
expect green:power 9
expect amber:power 9
expect red:status 0
expect blue:status 0
expect rgb:kbd_backlight 9
[ ! -s "$T/out.txt" ]
echo "ok    missing LED keys on a usable profile leave those functions alone"

led red:status
led blue:status
run schema1
expect green:power 9
expect red:status 9
expect amber:power 9
expect blue:status 9
expect rgb:kbd_backlight 9
[ ! -s "$T/out.txt" ]
echo "ok    a usable profile without LED keys writes no LEDs"
