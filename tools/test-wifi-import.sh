#!/bin/bash
# Tests rg35xxh-wifi-import without touching the network or system timezone. Uses work/test-wifi/.
set -euo pipefail
source "$(dirname "$(realpath "$0")")/../build/config.sh"
T="$WORK/test-wifi"; [ -e "$T" ] && safe_rm -r "$T"; mkdir -p "$T"
cat > "$T/nmcli" <<'N'
#!/bin/sh
# Fake nmcli: logs each call, keeps connection names in "cons" (one per line).
# FAIL_ADD=1: "connection add" fails, like NetworkManager refusing a short password.
d="$(dirname "$0")"; echo "nmcli $*" >> "$d/calls.log"; touch "$d/cons"
case "$*" in
  "-t -f NAME connection show") cat "$d/cons" ;;
  "connection add "*)
    [ -n "${FAIL_ADD:-}" ] && exit 4
    while [ $# -gt 0 ]; do [ "$1" = con-name ] && { echo "$2" >> "$d/cons"; break; }; shift; done ;;
  "connection delete id "*) grep -vFx "$4" "$d/cons" > "$d/cons.new"; mv "$d/cons.new" "$d/cons" ;;
  "connection modify id "*) grep -Fxq "$4" "$d/cons" || exit 10
    { grep -vFx "$4" "$d/cons"; echo "$6"; } > "$d/cons.new"; mv "$d/cons.new" "$d/cons" ;;
esac
exit 0
N
cat > "$T/timedatectl" <<'N'
#!/bin/sh
d=$(dirname "$0")
[ "$#" = 4 ] && [ "$1" = --no-ask-password ] && [ "$2" = -- ] && [ "$3" = set-timezone ] || exit 2
echo "$4" >> "$d/timezone.log"
case "${FAIL_TIMEZONE:-}" in
  bus) echo "Failed to connect to bus" >&2; exit 1 ;;
  timeout) exec sleep 30 ;;
esac
case "$4" in
  Asia/Seoul|America/Argentina/Buenos_Aires|Europe/Berlin|UTC)
    printf '%s\n' "$4" > "$d/current-zone" ;;
  *) echo "Unknown timezone" >&2; exit 1 ;;
esac
N
chmod +x "$T/nmcli" "$T/timedatectl"
export WIFI_IMPORT_STATE_DIR="$T/state" TIMEDATECTL="$T/timedatectl"
S="$TOP/overlay/usr/local/sbin/rg35xxh-wifi-import"
fail=0
check() { if eval "$2"; then echo "ok    $1"; else echo "FAIL  $1"; fail=1; fi; }

# 1. Windows file (BOM + CRLF), password with spaces and '='
printf '\xEF\xBB\xBF# comment\r\nSSID=My Home 5G\r\nPASSWORD= p@ss w=rd \r\nCOUNTRY=DE\r\n' > "$T/wifi.txt"
WIFI_FILE="$T/wifi.txt" NMCLI="$T/nmcli" IW=true bash "$S" > "$T/out1.txt"
check "adds WPA connection" "grep -q 'connection add type wifi con-name wifi-My Home 5G (importing) ssid My Home 5G wifi-sec.key-mgmt wpa-psk wifi-sec.psk p@ss w=rd connection.autoconnect yes' '$T/calls.log'"
check "password blanked" "grep -qx 'PASSWORD=' '$T/wifi.txt'"
check "secret gone from file" "! grep -q 'p@ss' '$T/wifi.txt'"
check "SSID kept" "grep -qx 'SSID=My Home 5G' '$T/wifi.txt'"
check "marked imported" "grep -q '^# imported ' '$T/wifi.txt'"
check "CR/BOM removed" "! grep -q \$'\\r' '$T/wifi.txt' && ! head -c3 '$T/wifi.txt' | grep -q \$'\\xEF'"

# 2. Second boot: nothing re-imported
: > "$T/calls.log"
WIFI_FILE="$T/wifi.txt" NMCLI="$T/nmcli" IW=true bash "$S" > "$T/out2.txt"
check "no re-import on next boot" "! grep -q 'connection add' '$T/calls.log'"

# 3. Existing connection replaced, only after the new one was added; open network
printf 'SSID=OldNet\nPASSWORD=\n' > "$T/wifi2.txt"
: > "$T/calls.log"; echo wifi-OldNet > "$T/cons"
WIFI_FILE="$T/wifi2.txt" NMCLI="$T/nmcli" IW=true bash "$S" > "$T/out3.txt"
check "open network without psk" "grep -q 'connection add type wifi con-name wifi-OldNet (importing) ssid OldNet connection.autoconnect yes' '$T/calls.log' && ! grep -q psk '$T/calls.log'"
check "old connection deleted after the add" "[ \"\$(grep -n 'connection add' '$T/calls.log' | cut -d: -f1)\" -lt \"\$(grep -n 'connection delete id wifi-OldNet\$' '$T/calls.log' | cut -d: -f1)\" ]"
check "new connection renamed" "[ \"\$(cat '$T/cons')\" = wifi-OldNet ] && grep -q 'connection modify id wifi-OldNet (importing) connection.id wifi-OldNet' '$T/calls.log'"

# 3b. NetworkManager refuses the new settings: the old connection stays, the password stays
printf 'SSID=OldNet\nPASSWORD=short\n' > "$T/wifi2b.txt"
: > "$T/calls.log"; echo wifi-OldNet > "$T/cons"
rc=0; WIFI_FILE="$T/wifi2b.txt" NMCLI="$T/nmcli" IW=true FAIL_ADD=1 bash "$S" > "$T/out3b.txt" || rc=$?
check "refused add exits 1" "[ $rc = 1 ]"
check "old connection kept when the add fails" "! grep -q 'connection delete' '$T/calls.log' && [ \"\$(cat '$T/cons')\" = wifi-OldNet ]"
check "password kept for another try" "grep -qx 'PASSWORD=short' '$T/wifi2b.txt'"

# 3c. A temporary profile left by an interrupted run is replaced, not duplicated
printf 'SSID=OldNet\nPASSWORD=longenough\n' > "$T/wifi2c.txt"
: > "$T/calls.log"; printf 'wifi-OldNet\nwifi-OldNet (importing)\n' > "$T/cons"
WIFI_FILE="$T/wifi2c.txt" NMCLI="$T/nmcli" IW=true bash "$S" > "$T/out3c.txt"
check "leftover temporary profile removed" "[ \"\$(cat '$T/cons')\" = wifi-OldNet ]"
: > "$T/cons"

# 4. Empty template: no-op
cp "$TOP/boot-files/wifi.txt" "$T/wifi3.txt"; : > "$T/calls.log"
WIFI_FILE="$T/wifi3.txt" NMCLI="$T/nmcli" IW=true bash "$S" > "$T/out4.txt"
check "empty template does nothing" "! grep -q 'connection' '$T/calls.log' && cmp -s '$T/wifi3.txt' '$TOP/boot-files/wifi.txt'"
# 5. Quoted values are accepted (quotes removed)
printf 'SSID="Cafe Net"\nPASSWORD="pa ss"\n' > "$T/wifi5.txt"; : > "$T/calls.log"
WIFI_FILE="$T/wifi5.txt" NMCLI="$T/nmcli" IW=true bash "$S" > "$T/out5.txt"
check "quotes stripped" "grep -q 'con-name wifi-Cafe Net (importing) ssid Cafe Net wifi-sec.key-mgmt wpa-psk wifi-sec.psk pa ss ' '$T/calls.log'"

# A BOM and CRLF from Windows, with TIMEZONE before the other settings.
marker="$WIFI_IMPORT_STATE_DIR/wifi-timezone"
zone_file="$T/zone-wifi.txt"
zone_import() {
  WIFI_FILE="$zone_file" NMCLI="$T/nmcli" IW=true bash "$S" > "$T/zone-out.txt" 2>&1
}
wifi_attempt() {
  : > "$T/calls.log"
  printf 'SSID=Timezone Test\nTIMEZONE=%s\n' "$1" > "$zone_file"
}
printf '\xEF\xBB\xBFTIMEZONE=Asia/Seoul\r\nSSID=Timezone Test\r\n' > "$zone_file"
zone_import
check "Windows file applies timezone and saves marker" "grep -Fxq Asia/Seoul '$marker' && grep -Fxq Asia/Seoul '$T/current-zone'"
check "Wi-Fi import keeps the TIMEZONE line" "grep -Fxq TIMEZONE=Asia/Seoul '$zone_file'"

: > "$T/timezone.log"
zone_import
check "same timezone is skipped on the next boot" "[ ! -s '$T/timezone.log' ]"
"$TIMEDATECTL" --no-ask-password -- set-timezone Europe/Berlin   # a later manual change
: > "$T/timezone.log"
zone_import
check "same file value preserves the manual timezone" "[ ! -s '$T/timezone.log' ] && grep -Fxq Europe/Berlin '$T/current-zone'"

sed -i 's@^TIMEZONE=.*@TIMEZONE=America/Argentina/Buenos_Aires@' "$zone_file"
: > "$T/calls.log"
zone_import
check "a new nested zone applies with imported SSID" "grep -Fxq America/Argentina/Buenos_Aires '$marker' && grep -Fxq America/Argentina/Buenos_Aires '$T/current-zone' && [ ! -s '$T/calls.log' ]"

printf 'TIMEZONE=UTC\n' > "$zone_file"
zone_import
check "UTC applies without an SSID" "grep -Fxq UTC '$marker' && grep -Fxq UTC '$T/current-zone' && [ ! -s '$T/calls.log' ]"
: > "$T/timezone.log"
printf 'TIMEZONE=\n' > "$zone_file"
zone_import
check "empty timezone just clears the marker" "[ ! -e '$marker' ] && [ ! -s '$T/timezone.log' ] && grep -Fxq UTC '$T/current-zone'"
printf 'TIMEZONE=UTC\n' > "$zone_file"
zone_import
check "restoring the removed value reapplies it" "grep -Fxq UTC '$T/timezone.log' && grep -Fxq UTC '$marker'"

wifi_attempt "Moon/Sea_of_Tranquility"
zone_import
check "unknown timezone is logged and Wi-Fi still imports" "grep -Fq 'could not apply TIMEZONE' '$T/zone-out.txt' && grep -Fq 'connection add' '$T/calls.log'"
check "a refused timezone leaves the marker and timezone alone" "grep -Fxq UTC '$marker' && grep -Fxq UTC '$T/current-zone'"

wifi_attempt "Asia/Seoul"
FAIL_TIMEZONE=bus zone_import
check "D-Bus failure leaves marker and Wi-Fi still imports" "grep -Fq 'could not apply TIMEZONE' '$T/zone-out.txt' && grep -Fxq UTC '$marker' && grep -Fq 'connection add' '$T/calls.log'"

wifi_attempt "Asia/Seoul"
TIMEDATECTL="$T/missing" zone_import
check "missing timedatectl leaves marker and Wi-Fi still imports" "grep -Fq 'could not apply TIMEZONE' '$T/zone-out.txt' && grep -Fxq UTC '$marker' && grep -Fq 'connection add' '$T/calls.log'"

wifi_attempt "Asia/Seoul"
TIMEZONE_TIMEOUT=0.1s FAIL_TIMEZONE=timeout zone_import
check "a timed-out request leaves marker and Wi-Fi still imports" "grep -Fq 'could not apply TIMEZONE' '$T/zone-out.txt' && grep -Fxq UTC '$marker' && grep -Fq 'connection add' '$T/calls.log'"

mv "$marker" "$T/old-marker"
mkdir "$marker"       # can't be read as a marker, even when running the tests as root
wifi_attempt "Asia/Seoul"
: > "$T/timezone.log"
zone_import
check "unreadable marker preserves manual choice and Wi-Fi imports" "grep -Fq 'cannot read timezone marker' '$T/zone-out.txt' && [ ! -s '$T/timezone.log' ] && grep -Fq 'connection add' '$T/calls.log'"
safe_rm -r "$T"
exit $fail
