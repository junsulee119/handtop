#!/bin/bash
# Compare the deployed bytes with the verified publication, then use cold APT state per suite.
#   client-test.sh ROLE STAGE STABLE_MANIFEST TESTING_MANIFEST [BRIDGE_MANIFEST]
#   client-test.sh --local CHECKOUT ...    offline rehearsal only
set -euo pipefail
export LC_ALL=C
TOP=$(cd "$(dirname "$(realpath "$0")")/../.." && pwd)
die() { echo "client-test: $*" >&2; exit 1; }
source "$TOP/tools/apt/delivery.sh"
local_tree=
if [ "${1:-}" = --local ]; then local_tree=$(realpath -e "$2"); shift 2; fi
[ "$#" -ge 4 ] || die "usage: client-test.sh ROLE STAGE STABLE TESTING [BRIDGE]"
archive_init
archive_lock
select_site "$1" "$2"
shift 2
[ "$#" = "${#SUITES[@]}" ] || die "expected one manifest per suite: ${SUITES[*]}"
verify_source
if [ -n "$local_tree" ]; then
	verify_tree "$local_tree" --checkout
	URL="file:$local_tree"
else
	if [ "$ROLE" = official ]; then URL=https://apt.handtop.org; else URL=https://junsulee119.github.io/handtop-apt; fi
	baseline=6efcae645028c86ff4e457a1b2330d72bf88a0b90be576a83271c9282aeca497
	if [ "$STAGE" != current ]; then
		[ "$(sha256sum < "$1" | cut -d' ' -f1)" = "$baseline" ] || die "expected the published v0.6.2 manifest"
		if [ "$STAGE" = seed ]; then cmp "$1" "$2" || die "both seed channels require v0.6.2"; fi
	fi
fi
python3 "$TOP/tools/apt/probe.py" "$TREE" "$URL" "$KEY" "${SUITES[@]}"
gpg --homedir "$G" --batch --dearmor < "$KEY" > "$G/key.gpg"
for suite in "${SUITES[@]}"; do
	sums=$1; shift
	[ -s "$sums" ] || die "no manifest: $sums"
	T="$G/$suite"
	mkdir -p "$T/etc/sources.list.d" "$T/etc/preferences.d" "$T/lists/partial" "$T/cache/archives/partial" "$T/dl"
	cp "$TOP/overlay/etc/apt/preferences.d/handtop.pref" "$T/etc/preferences.d/"
	: > "$T/status"
	cat > "$T/etc/sources.list" <<SRC
deb [arch=arm64 signed-by=$G/key.gpg] $URL $suite main
SRC
	A=(-o Dir::Etc="$T/etc" -o Dir::State="$T" -o Dir::State::status="$T/status" -o Dir::Cache="$T/cache"
	   -o APT::Architecture=arm64 -o Debug::NoLocking=1 -o APT::Update::Error-Mode=any
	   -o Acquire::https::AllowRedirect=false -o Acquire::http::AllowRedirect=false)
	out=$(apt-get "${A[@]}" update 2>&1) || die "$out"
	if grep -Eq '^(W|E):|NO_PUBKEY|not signed|expired|invalid' <<<"$out"; then die "$out"; fi
	n=0
	awk 'NF != 4 || seen[$1]++ {exit 1}' "$sums" || die "incomplete or duplicate manifest rows"
	while read -r pkg ver arch sum || [ -n "$pkg" ]; do
		[[ $pkg =~ ^[a-z0-9][a-z0-9+.-]+$ && $ver =~ ^[0-9][0-9a-zA-Z.+:~-]*$ &&
			$arch =~ ^(arm64|all)$ && $sum =~ ^[0-9a-f]{64}$ ]] || die "bad manifest row for $pkg"
		cand=$(apt-cache "${A[@]}" policy "$pkg" </dev/null | sed -n 's/^  Candidate: //p')
		[ "$cand" = "$ver" ] || die "in $suite a card would install $pkg $cand, expected $ver"
		(cd "$T/dl" && apt-get "${A[@]}" -qq download "$pkg=$ver" </dev/null) ||
			die "$pkg $ver not downloadable from $suite"
		files=("$T/dl/"*.deb)
		[ "${#files[@]}" = 1 ] && [ "$(sha256sum < "${files[0]}" | cut -d' ' -f1)" = "$sum" ] &&
			[ "$(dpkg-deb -f "${files[0]}" Architecture)" = "$arch" ] ||
			die "$pkg $ver from $suite is not the tested package"
		rm -f "${files[0]}"
		n=$((n+1))
	done < "$sums"
	[ "$n" -gt 0 ] || die "empty manifest"
	echo "client-test: $ROLE $suite: $n candidates and download hashes OK"
done
