#!/bin/bash
# Imports, publishes, signs and exports fake releases in throwaway aptly homes.
# Run as the build server's own user (needs aptly and gpg).
#   bash tools/apt/repo-test.sh
set -euo pipefail
HERE=$(dirname "$(realpath "$0")")
T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
export HANDTOP_APT_HOME="$T/apt"
export HANDTOP_BRIDGE_RECORD="$T/bridge.txt"    # never the checkout's own record
export HANDTOP_LEGACY_RECORD="$T/legacy.txt"
export LC_ALL=C
pass=0; fail=0
ok()  { echo "PASS: $*"; pass=$((pass+1)); }
bad() { echo "FAIL: $*"; fail=$((fail+1)); }
deb() {  # deb <version> [paths, one per line] [arch] [name] [extra control fields]
  local d p out arch="${3:-arm64}" name="${4:-handtop-repotest}"
  d=$(mktemp -d "$T/build.XXXXXX")
  mkdir -p "$d/DEBIAN" "$d/usr/share/doc/$name"
  while IFS= read -r p; do
    [ -n "$p" ] || continue
    [[ "$p" == /* ]] || p="/usr/share/doc/$name/$p"
    mkdir -p "$d$(dirname "$p")"
    echo x > "$d$p"
  done <<<"${2:-}"
  printf 'Package: %s\nVersion: %s\nArchitecture: %s\nMaintainer: test <t@t>\nDescription: test\n' \
    "$name" "$1" "$arch" > "$d/DEBIAN/control"
  [ -z "${5:-}" ] || printf '%s\n' "$5" >> "$d/DEBIAN/control"
  echo "$1" > "$d/usr/share/doc/$name/version"
  out="$T/${name}_${1}_${arch}.deb"
  dpkg-deb --root-owner-group -b "$d" "$out" >/dev/null
  echo "$out"
}
version_in() { sed -n 's/^Version: //p' "$HANDTOP_APT_HOME/public/dists/$1/main/binary-arm64/Packages"; }
R() { bash "$HERE/repo.sh" "$@"; }
A() { aptly -config="$HANDTOP_APT_HOME/aptly.conf" "$@"; }
refuses() {
  local title="$1" diagnostic="$2" out; shift 2
  if out=$("$@" 2>&1); then
    bad "$title (accepted)"
  elif grep -Fq -- "$diagnostic" <<<"$out"; then
    ok "$title"
  else
    bad "$title: $out"
  fi
}
R init >/dev/null
d1=$(deb 1.0)
out=$(R add "$d1")
grep -Fq "new package, no published baseline" <<<"$out" && ok "a new package reports no baseline" || bad "no message on first add"
R snapshot s1 >/dev/null
R publish s1 trixie-testing >/dev/null && ok "first publish to testing" || bad "first publish to testing"
R publish s1 trixie-stable >/dev/null && ok "first publish to stable" || bad "first publish to stable"
d2=$(deb 2.0 'extra detail.txt')
R add "$d2" >/dev/null; R snapshot v0.6.2 >/dev/null
R publish v0.6.2 trixie-testing >/dev/null && ok "second publish to testing (switch)" || bad "second publish to testing"
[ "$(version_in trixie-testing | sort -V | tail -1)" = 2.0 ] && ok "testing has 2.0" || bad "testing: $(version_in trixie-testing | xargs)"
[ "$(version_in trixie-stable | xargs)" = 1.0 ] && ok "stable still 1.0" || bad "stable: $(version_in trixie-stable | xargs)"
R publish v0.6.2 trixie-stable >/dev/null && ok "promote to stable (switch)" || bad "promote to stable"
[ "$(version_in trixie-stable | sort -V | tail -1)" = 2.0 ] && ok "stable has 2.0" || bad "stable: $(version_in trixie-stable | xargs)"
refuses "a dropped path with spaces is refused and named in full" "/usr/share/doc/handtop-repotest/extra detail.txt" R add "$(deb 3.0)"
refuses "a previously validated snapshot cannot remove published versions" "would lose published" R publish s1 trixie-stable

m="$HANDTOP_APT_HOME/manifests"
m1="$m/$(sha256sum < "$d1" | cut -d' ' -f1).json"
m2="$m/$(sha256sum < "$d2" | cut -d' ' -f1).json"
mv "$m2" "$T/saved.json"
d21=$(deb 2.1 'extra detail.txt')
refuses "a missing published baseline fails even with an older one present" "missing baseline for handtop-repotest 2.0 arm64" R add "$d21"
cp "$m1" "$m2"
refuses "an older manifest at the expected filename fails" "stale baseline for handtop-repotest 2.0 arm64" R add "$d21"
changed=$(deb 2.0 changed)
pool2=$(find "$HANDTOP_APT_HOME/public/pool" -name "${d2##*/}" -print -quit)
cp "$pool2" "$T/published.deb"
cp "$changed" "$pool2"
refuses "baseline refuses changed bytes at the published pool path" "expected published handtop-repotest 2.0 arm64" R baseline
cp "$T/published.deb" "$pool2"
R baseline >/dev/null
cmp -s "$m2" "$T/saved.json" && ok "baseline rebuilds the manifest from the exact published deb" ||
  bad "the rebuilt baseline differs"
refuses "different bytes at a published identity are refused" "already exists with different bytes" R add "$changed"

# Feed aptly one valid and one malformed file after validation, so the real aptly 1.5.0
# error path saves one member before it returns. It must never reach the release repository.
mkdir "$T/bin"
export REPOTEST_APTLY REPOTEST_BROKEN="$T/broken.deb"
REPOTEST_APTLY=$(command -v aptly)
echo broken > "$REPOTEST_BROKEN"
cat > "$T/bin/aptly" <<'SH'
#!/bin/bash
set -euo pipefail
if [ "$2" = repo ] && [ "$3" = add ]; then
  rc=0
  "$REPOTEST_APTLY" "${@:1:5}" "$REPOTEST_BROKEN" || rc=$?
  if [ "$rc" -ne 0 ] && "$REPOTEST_APTLY" "$1" repo search "$4" >/dev/null; then
    echo "aptly saved a member in staging before failing" >&2
  fi
  exit "$rc"
fi
exec "$REPOTEST_APTLY" "$@"
SH
chmod +x "$T/bin/aptly"
newdeb=$(deb 1.0 '' arm64 handtop-repotest-new)
PATH="$T/bin:$PATH" refuses "aptly reports a genuinely partial staging import" "aptly saved a member in staging before failing" \
  R add "$d21" "$newdeb"
R snapshot after-failure >/dev/null
[ "$(A snapshot search after-failure)" = "$(A snapshot search v0.6.2)" ] &&
  ok "the snapshot after a failed batch has exactly the previous package set" || bad "partial batch reached a snapshot"
R add "$d21" "$newdeb" >/dev/null && ok "the complete batch can be retried" || bad "retry of complete batch failed"
printf 'handtop-repotest /usr/share/doc/handtop-repotest/extra detail.txt\n' > "$T/removed.txt"
export HANDTOP_REMOVED_FILES="$T/removed.txt"
R add "$(deb 3.0)" >/dev/null 2>&1 && ok "a declared path with spaces can be dropped" ||
  bad "declared drop refused"

# Signing and export (review 2026-11-26 #77): a throwaway key (no passphrase) signs the published
# suites with sign.sh; export.sh copies them into a fake handtop-apt checkout and verifies it there.
R snapshot v0.6.3 >/dev/null; R publish v0.6.3 trixie-testing >/dev/null
export GNUPGHOME="$HANDTOP_APT_HOME/gnupg"; mkdir -m 700 "$GNUPGHOME"
gpg --batch -q --passphrase '' --quick-gen-key "repo-test <t@t>" ed25519 sign 1d 2>/dev/null
gpg --batch --with-colons --list-keys 2>/dev/null | awk -F: '$1 == "fpr" {print $10; exit}' > "$HANDTOP_APT_HOME/FINGERPRINT.txt"
gpg --batch --armor --export > "$HANDTOP_APT_HOME/handtop-archive-public.asc"
export HANDTOP_MIGRATE_KEY="$HANDTOP_APT_HOME/handtop-archive-public.asc"
unset GNUPGHOME
export HANDTOP_APT_TEST_PASS=''
R migrate >/dev/null
P="$HANDTOP_APT_HOME/public"
echo '# old signed bootstrap' > "$P/migrate/handtop-migrate"
HANDTOP_TEST_BOOTSTRAP=$(sha256sum < "$P/migrate/handtop-migrate" | cut -d' ' -f1)
export HANDTOP_TEST_BOOTSTRAP
HANDTOP_APT_TEST_PASS='' bash "$HERE/sign.sh" >/dev/null 2>&1 && ok "sign.sh signs both suites" || bad "sign.sh failed"
C="$T/checkout"; git init -q -b main "$C"; git -C "$C" remote add origin https://github.com/Handtop/handtop-apt.git
echo '* -text' > "$C/.gitattributes"
stage=testing
X() { bash "$HERE/export.sh" official "$stage" "$C" 2>&1; }
out=$(X) && ok "export: signed, complete tree" || bad "export: $out"
[ "$(cat "$C/.gitattributes" 2>/dev/null)" = '* -text' ] && ok "export keeps .gitattributes" || bad ".gitattributes gone"
deb=$(find "$HANDTOP_APT_HOME/public/pool" -name '*3.0*.deb' | head -1)
cp "$deb" "$T/keep.deb"; echo x >> "$deb"
out=$(X) && bad "a changed pool package was exported" || { grep -q "doesn't match its index entry" <<<"$out" && ok "export refuses a changed pool package"; }
cp "$T/keep.deb" "$deb"
mv "$P/migrate/handtop-migrate.asc" "$T/old.asc"
refuses "Testing needs the old signed migration files" "migrate/ holds" X
mv "$T/old.asc" "$P/migrate/handtop-migrate.asc"
R add "$(deb 3.1)" >/dev/null 2>&1; R snapshot s4 >/dev/null
HANDTOP_APT_VALID_DAYS=3 HANDTOP_APT_TEST_PASS='' bash "$HERE/sign.sh" >/dev/null 2>&1
out=$(X) && bad "a Release expiring in 3 days was exported" || { grep -q "less than 7 days" <<<"$out" && ok "export refuses a nearly expired Release"; }

# The bridge: published once, only from packages already in stable, with the migration files, and
# recorded; every export afterwards carries both; only bridge-replace moves it.
P="$HANDTOP_APT_HOME/public"
refuses "the bridge carries only packages published in stable" "carries only packages published in trixie-stable" \
  R publish s4 trixie-bridge
[ ! -e "$HANDTOP_BRIDGE_RECORD" ] && [ ! -d "$P/dists/trixie-bridge" ] && ok "a refused bridge leaves no record or suite" ||
  bad "a refused bridge left something"
stage=current
R publish v0.6.2 trixie-bridge >/dev/null && ok "bridge published from stable's packages" || bad "bridge publish"
[ "$(version_in trixie-bridge | sort -V | tail -1)" = 2.0 ] && ok "the bridge has 2.0" || bad "bridge: $(version_in trixie-bridge | xargs)"
grep -qx "snapshot v0.6.2" "$HANDTOP_BRIDGE_RECORD" &&
  grep -qx "main/binary-arm64/Packages $(sha256sum < "$P/dists/trixie-bridge/main/binary-arm64/Packages" | cut -d' ' -f1)" "$HANDTOP_BRIDGE_RECORD" &&
  grep -qx "handtop-migrate $(sha256sum < "$HERE/handtop-migrate" | cut -d' ' -f1)" "$HANDTOP_BRIDGE_RECORD" &&
  ok "the bridge is recorded (snapshot, indexes, script)" || bad "record: $(cat "$HANDTOP_BRIDGE_RECORD" 2>&1)"
cmp -s "$P/migrate/handtop-migrate" "$HERE/handtop-migrate" && ok "the migration files come with the bridge" || bad "no migration files"
refuses "publish never switches the bridge" "publish never switches it" R publish v0.6.2 trixie-bridge
HANDTOP_APT_TEST_PASS='' bash "$HERE/sign.sh" >/dev/null 2>&1
out=$(X) && [ -f "$C/dists/trixie-bridge/InRelease" ] && [ -f "$C/migrate/handtop-migrate.asc" ] &&
  ok "an export carries the bridge and the migration files in current mode" || bad "export with the bridge: $out"
grep -q "trixie-bridge" "$C/README.md" && ok "the README names the bridge" || bad "README without the bridge"
out=$(HANDTOP_BRIDGE_RECORD="$T/none" X) && bad "a published bridge was exported without its record" ||
  { grep -q "missing bridge record" <<<"$out" && ok "an export without the record refuses the published bridge" || bad "an export without the record refuses the published bridge: $out"; }
mv "$P/migrate" "$T/migrate.saved"
out=$(X) && bad "exported the bridge without the migration files" ||
  { grep -q "migrate/ missing" <<<"$out" && ok "after the bridge, every export needs the migration files" || bad "after the bridge, every export needs the migration files: $out"; }
mv "$T/migrate.saved" "$P/migrate"
cp "$HANDTOP_BRIDGE_RECORD" "$T/bridge.saved"
sed -i "s/^\(main\/binary-arm64\/Packages\) .*/\1 $(printf x | sha256sum | cut -d' ' -f1)/" "$HANDTOP_BRIDGE_RECORD"
out=$(X) && bad "a bridge that differs from its record was exported" ||
  { grep -q "not the recorded bridge" <<<"$out" && ok "export refuses a bridge that differs from its record" || bad "export refuses a bridge that differs from its record: $out"; }
cp "$T/bridge.saved" "$HANDTOP_BRIDGE_RECORD"
sed -i "s/^handtop-migrate .*/handtop-migrate $(printf x | sha256sum | cut -d' ' -f1)/" "$HANDTOP_BRIDGE_RECORD"
refuses "repo.sh migrate stages only the bridge's script" "is not the bridge's" R migrate
out=$(X) && bad "a script other than the bridge's was exported" ||
  { grep -q "not the bridge's script" <<<"$out" && ok "export refuses a script other than the bridge's" || bad "export refuses a script other than the bridge's: $out"; }
cp "$T/bridge.saved" "$HANDTOP_BRIDGE_RECORD"
# Only compressed indexes left, Release changed to match and signed again: still not the recorded bridge.
BD="$P/dists/trixie-bridge"; cp -a "$BD" "$T/bridge-dist.saved"
rm "$BD/main/binary-arm64/Packages"; sed -i '/ main\/binary-arm64\/Packages$/d' "$BD/Release"
HANDTOP_APT_TEST_PASS='' bash "$HERE/sign.sh" >/dev/null 2>&1
out=$(X) && bad "a bridge with only compressed indexes was exported" ||
  { grep -q "binary-arm64/Packages is missing or not the recorded bridge" <<<"$out" && ok "export refuses a bridge without its recorded uncompressed index" || bad "compressed-only: $out"; }
rm -rf "$BD"; cp -a "$T/bridge-dist.saved" "$BD"
refuses "bridge-replace also takes only packages published in stable" "carries only packages published in trixie-stable" \
  R bridge-replace s4
R publish s4 trixie-testing >/dev/null
R publish s4 trixie-stable >/dev/null
R bridge-replace s4 >/dev/null && grep -qx "snapshot s4" "$HANDTOP_BRIDGE_RECORD" &&
  [ "$(version_in trixie-bridge | sort -V | tail -1)" = 3.1 ] && ! cmp -s "$HANDTOP_BRIDGE_RECORD" "$T/bridge.saved" &&
  ok "bridge-replace moves the bridge and writes a new record" || bad "bridge-replace"
HANDTOP_APT_TEST_PASS='' bash "$HERE/sign.sh" >/dev/null 2>&1
out=$(X) && ok "the replaced bridge exports" || bad "export after bridge-replace: $out"

# A separate archive lets the suites name different published predecessors and architectures.
export HANDTOP_APT_HOME="$T/history"
R init >/dev/null
history=handtop-repotest-history
initial=$(deb '1:1.0~old' '' arm64 "$history")
A repo create unchecked >/dev/null; A repo add unchecked "$initial" >/dev/null
A snapshot create unchecked from repo unchecked >/dev/null
refuses "publish refuses an unvalidated snapshot" "package set was not validated" R publish unchecked trixie-testing
A repo add handtop "$initial" >/dev/null
refuses "snapshot refuses an unvalidated local repository" "package set was not validated" R snapshot h0
other_arch=$(deb '1:1.1+other' arch-only all "$history")
refuses "add refuses an incomplete batch for an older unvalidated repository" "re-add their exact .debs" R add "$other_arch"
R add "$initial" "$other_arch" >/dev/null
R snapshot h1 >/dev/null; R publish h1 trixie-stable >/dev/null
R add "$(deb '1:1.1' settings arm64 "$history")" >/dev/null
R snapshot h2 >/dev/null; R publish h2 trixie-testing >/dev/null
refuses "the highest lower version is selected across both suites" "published $history 1:1.1 arm64" R add "$(deb '1:1.2' '' arm64 "$history")"
R add "$(deb '1:1.4' $'settings\nlater' arm64 "$history")" >/dev/null
R add "$(deb '1:1.2' settings arm64 "$history")" >/dev/null &&
  ok "the other architecture and an unpublished higher version are ignored" || bad "wrong baseline selected"
R snapshot h3 >/dev/null; R publish h3 trixie-testing >/dev/null
R add "$(deb '1:1.3' settings arm64 "$history")" >/dev/null &&
  ok "a published higher version is ignored for a backfill" || bad "backfill compared to a higher version"

donor=handtop-repotest-donor
recipient=handtop-repotest-recipient
shared='/usr/share/repotest/split file'
R add "$(deb 1.0 "$shared" arm64 "$donor")" >/dev/null
R snapshot h4 >/dev/null; R publish h4 trixie-testing >/dev/null
refuses "a different package cannot take over a file without transfer metadata" "needs versioned Breaks and Replaces" \
  R add "$(deb 1.0 "$shared" arm64 "$recipient")"
printf -v relationships 'Breaks: %s (<< 1.0)\nReplaces: %s (<< 2.0)' "$donor" "$donor"
refuses "Breaks must cover the actual old owner version" "needs versioned Breaks and Replaces" \
  R add "$(deb 1.0 "$shared" arm64 "$recipient" "$relationships")"
printf '%s %s\n' "$donor" "$shared" >> "$HANDTOP_REMOVED_FILES"
printf -v relationships 'Breaks: %s (<< 2.0)\nReplaces: %s (<< 2.0)' "$donor" "$donor"
R add "$(deb 2.0 '' arm64 "$donor")" "$(deb 1.0 "$shared" arm64 "$recipient" "$relationships")" >/dev/null &&
  ok "a declared transfer with versioned Breaks and Replaces is accepted" || bad "a valid transfer was refused"

# One advancing archive, two independent Pages clones. Nothing here contacts a remote.
export HANDTOP_APT_HOME="$T/sites" HANDTOP_BRIDGE_RECORD="$T/sites-bridge.txt"
R init >/dev/null
P="$HANDTOP_APT_HOME/public"
L="$HANDTOP_APT_HOME/legacy"
O="$T/official"; D="$T/legacy"
git init -q -b main "$O"
git init -q -b main "$D"
git -C "$O" remote add origin git@github.com:Handtop/handtop-apt.git
git -C "$D" remote add origin https://github.com/junsulee119/handtop-apt.git
export GNUPGHOME="$HANDTOP_APT_HOME/gnupg"
mkdir -m700 "$GNUPGHOME"
HANDTOP_APT_TEST_PASS=$(head -c 32 /dev/urandom | sha256sum | cut -d' ' -f1)
test_key() { gpg --batch -q --pinentry-mode loopback --passphrase-fd 3 "$@" 3<<<"$HANDTOP_APT_TEST_PASS"; }
test_key --quick-gen-key "archive-test <t@t>" ed25519 cert 1d
fpr=$(gpg --batch --with-colons --list-keys 2>/dev/null | awk -F: '$1 == "fpr" {print $10; exit}')
test_key --quick-add-key "$fpr" ed25519 sign 1d
echo "$fpr" > "$HANDTOP_APT_HOME/FINGERPRINT.txt"
export HANDTOP_MIGRATE_KEY="$HANDTOP_APT_HOME/handtop-archive-public.asc"
gpg --batch --armor --export > "$HANDTOP_MIGRATE_KEY"
unset GNUPGHOME
hash() { sha256sum < "$1" | cut -d' ' -f1; }
release() {
  local arm all
  arm=$(deb "$1" '' arm64 handtop-repotest-core)
  all=$(deb "$1" '' all handtop-repotest-meta)
  printf 'handtop-repotest-core %s arm64 %s\nhandtop-repotest-meta %s all %s\n' \
    "$1" "$(hash "$arm")" "$1" "$(hash "$all")" > "$T/$1"
  R add "$arm" "$all" >/dev/null
  R snapshot "v$1" >/dev/null
  R publish "v$1" trixie-testing >/dev/null
}
sign_public() { bash "$HERE/sign.sh" > "$T/sign.log" 2>&1 || { cat "$T/sign.log"; return 1; }; }
deliver() { bash "$HERE/export.sh" "$@"; }
client() { bash "$HERE/client-test.sh" --local "$@"; }
renew() { bash "$HERE/sign.sh" renew "$@"; }
check_sites() {
  client "$O" official current "$T/$1" "$T/$2" "$T/0.6.3"
  client "$D" legacy current "$T/0.6.3" "$T/0.6.3"
}
release 0.6.1
R publish v0.6.1 trixie-stable >/dev/null
release 0.6.2
R publish v0.6.2 trixie-stable >/dev/null
R migrate >/dev/null
echo '# old signed bootstrap' > "$P/migrate/handtop-migrate"
sign_public
cp -a "$P/migrate" "$T/old-migrate"
echo untouched > "$D/marker"
refuses "swapped destination before delete" "expected Handtop/handtop-apt" deliver official seed "$D"
[ -f "$D/marker" ] || bad "wrong destination was modified"
git -C "$O" remote set-url --push origin https://github.com/junsulee119/handtop-apt
refuses "swapped push URL" "expected Handtop/handtop-apt" deliver official seed "$O"
git -C "$O" config --unset remote.origin.pushurl
ln -s "$T/old-migrate" "$O/migrate"
refuses "symlinks cannot redirect an export" "symlink or nested" deliver official seed "$O"
unlink "$O/migrate"
deliver official seed "$O"
client "$O" official seed "$T/0.6.2" "$T/0.6.2"
grep -q 'github.com/Handtop/handtop)' "$O/README.md" && ok "seed includes history and the project link" || bad "README"
refuses "an empty manifest is refused" "no manifest" client "$O" official seed /dev/null "$T/0.6.2"
release 0.6.3
sign_public
refuses "cannot seed from the Testing candidate" "seed requires" deliver official seed "$O"
deliver official testing "$O"
client "$O" official testing "$T/0.6.2" "$T/0.6.3"
deliver legacy testing "$D"
client "$D" legacy testing "$T/0.6.2" "$T/0.6.3"
diff -r "$O/dists" "$D/dists"
diff -r "$T/old-migrate" "$D/migrate"
diff -r "$T/old-migrate" "$O/migrate"
ok "identical Testing, previous Stable and signed bootstrap"
refuses "a higher candidate wins even with the older download available" "a card would install handtop-repotest-core 0.6.3" \
  client "$O" official testing "$T/0.6.2" "$T/0.6.2"
sed "1s/ [0-9a-f]\{64\}$/ $(printf x | sha256sum | cut -d' ' -f1)/" "$T/0.6.3" > "$T/wrong"
refuses "a wrong download hash is refused" "is not the tested package" \
  client "$D" legacy testing "$T/0.6.2" "$T/wrong"
R publish v0.6.3 trixie-stable >/dev/null
R publish v0.6.3 trixie-bridge >/dev/null
sign_public
deliver official current "$O"
client "$O" official current "$T/0.6.3" "$T/0.6.3" "$T/0.6.3"
refuses "no legacy fallback to the advancing tree" "missing frozen record" deliver legacy current "$D"
R freeze
refuses "the copy is made only once" "already frozen" R freeze
grep -qx 'snapshot v0.6.3' "$HANDTOP_LEGACY_RECORD"
[ "$(grep -c '/Packages ' "$HANDTOP_LEGACY_RECORD")" = 4 ]
diff -r "$P/migrate" "$L/migrate"
deliver legacy current "$D"
client "$D" legacy current "$T/0.6.3" "$T/0.6.3"
[ ! -e "$D/dists/trixie-bridge" ] && ! grep -q bridge "$D/README.md" &&
  ok "frozen record, four indexes, signed migration and no legacy bridge" || bad "legacy has a bridge"
refuses "bridge record never adds a legacy manifest" "expected one manifest per suite" \
  client "$D" legacy current "$T/0.6.3" "$T/0.6.3" "$T/0.6.3"
old=$(find "$L/pool" -name '*0.6.1*arm64.deb' -print -quit)
mv "$old" "$T/rollback.deb"
refuses "missing legacy rollback package" "is not in the pool" deliver legacy current "$D"
[ -f "$P/${old#"$L/"}" ] || bad "official lost its rollback package"
cp "$T/rollback.deb" "$old"
echo changed >> "$old"
refuses "renewal refuses a modified frozen pool" "doesn't match its index entry" renew "$O" "$D"
mv "$T/rollback.deb" "$old"
cp "$HANDTOP_LEGACY_RECORD" "$T/good-record"
sed -i "s@^trixie-testing/main/binary-all/Packages .*@trixie-testing/main/binary-all/Packages $(hash "$old")@" "$HANDTOP_LEGACY_RECORD"
refuses "signed content still has to match the frozen indexes" "differs from the frozen legacy record" deliver legacy current "$D"
cp "$T/good-record" "$HANDTOP_LEGACY_RECORD"
cp -a "$L" "$T/frozen"
cp "$L/migrate/handtop-migrate" "$T/installer"
echo '# tampered' >> "$L/migrate/handtop-migrate"
refuses "modified frozen bootstrap" "signature missing" deliver legacy current "$D"
mv "$T/installer" "$L/migrate/handtop-migrate"
cp "$P/dists/trixie-stable/Release" "$T/stable-release"
refuses "no accidental legacy bridge publication after cutover" "expected the published v0.6.2 bootstrap" deliver legacy testing "$D"
cmp "$P/dists/trixie-stable/Release" "$T/stable-release"

# Synthetic future release. Only the official clone receives it.
release 0.6.4
sign_public
deliver official current "$O"
client "$O" official current "$T/0.6.3" "$T/0.6.4" "$T/0.6.3"
R publish v0.6.4 trixie-stable >/dev/null
HANDTOP_APT_VALID_DAYS=-1 sign_public
refuses "expired publication cannot be exported" "less than 7 days" deliver official current "$O"
sign_public
deliver official current "$O"
check_sites 0.6.4 0.6.4
diff -r "$L" "$T/frozen"
ok "higher official candidates with legacy and bridge capped"
before=$(hash "$P/dists/trixie-stable/InRelease")
refuses "renewal checks both destinations before signing" "expected junsulee119/handtop-apt" renew "$O" "$O"
[ "$before" = "$(hash "$P/dists/trixie-stable/InRelease")" ] || bad "preflight changed the archive"
# Leave a partial index in each checkout to catch accidental use of the transfer indexes.
for site in "$O" "$D"; do git -C "$site" add -f -- README.md; done
# Give the signer one line only. A second passphrase read would hit EOF.
gpgconf --homedir "$HANDTOP_APT_HOME/gnupg" --kill gpg-agent
if ! printf '%s\n' "$HANDTOP_APT_TEST_PASS" | env -u HANDTOP_APT_TEST_PASS bash "$HERE/sign.sh" renew "$O" "$D" > "$T/renew.log" 2>&1; then
  cat "$T/renew.log"; exit 1
fi
for site in "$O" "$D"; do
  [ "$(git -C "$site" ls-files)" = README.md ] || bad "renewal changed the index in $site"
  git -C "$site" add -Af -- .
  tree_id=$(git -C "$site" write-tree)
  grep -Fxq "$(basename "$site") current tree $tree_id" "$T/renew.log" || bad "wrong renewal tree ID for $site"
done
if grep -Fq 'transfer and push from the PC' "$T/renew.log" && ! grep -Eq 'git .*\b(commit|push)\b' "$T/renew.log"; then
  ok "renewal directs publication to the PC without server commit or push commands"
else
  bad "unexpected renewal instructions"
fi
[ "$before" != "$(hash "$P/dists/trixie-stable/InRelease")" ]
for dist in "$D"/dists/* "$O"/dists/*; do
  start=$(date -d "$(sed -n 's/^Date: //p' "$dist/Release")" +%s)
  end=$(date -d "$(sed -n 's/^Valid-Until: //p' "$dist/Release")" +%s)
  [ "$((end-start))" = 2592000 ] || bad "wrong validity in $dist"
done
cmp "$T/good-record" "$HANDTOP_LEGACY_RECORD"
check_sites 0.6.4 0.6.4
ok "one passphrase, two matching export tree IDs, five fresh 30-day suites and all candidates checked"
# A partial rsync on the second delivery must be detected, even if it exits successfully.
mkdir "$T/interrupted"
export REPOTEST_RSYNC
REPOTEST_RSYNC=$(command -v rsync)
cat > "$T/interrupted/rsync" <<'SH'
#!/bin/bash
set -eu
"$REPOTEST_RSYNC" "$@"
rm "${!#}dists/trixie-testing/InRelease"
SH
chmod +x "$T/interrupted/rsync"
before=$(hash "$O/dists/trixie-stable/InRelease")
PATH="$T/interrupted:$PATH" refuses "incomplete delivery" "InRelease missing" deliver legacy current "$D"
deliver legacy current "$D"
client "$D" legacy current "$T/0.6.3" "$T/0.6.3"
[ "$before" = "$(hash "$O/dists/trixie-stable/InRelease")" ]
ok "retry only the failed delivery without re-signing"

echo "repo-test: $pass passed, $fail failed"
[ "$fail" = 0 ]
