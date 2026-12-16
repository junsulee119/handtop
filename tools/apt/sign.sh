#!/bin/bash
# No arguments: sign the advancing publication. renew: sign and export both sites.
set -euo pipefail
TOP=$(cd "$(dirname "$(realpath "$0")")/../.." && pwd)
die() { echo "sign.sh: $*" >&2; exit 1; }
source "$TOP/tools/apt/delivery.sh"
archive_init
archive_lock
export GNUPGHOME="$APT_HOME/gnupg"
days=30
if [ "${HANDTOP_APT_TEST_PASS+x}" ]; then
	days="${HANDTOP_APT_VALID_DAYS:-30}"
elif [ -z "${HANDTOP_MIGRATE_KEY:-}" ]; then
	export TMPDIR=/dev/shm
fi
if [ "$#" != 0 ]; then
	[ "$#" = 3 ] && [ "$1" = renew ] || die "usage: sign.sh [renew OFFICIAL_CHECKOUT LEGACY_CHECKOUT]"
	declare -A checkout
	checkout[official]=$(realpath -e "$2")
	checkout[legacy]=$(realpath -e "$3")
	# Preflight both before changing either. Allow an overdue renewal, still require good signatures.
	for role in official legacy; do
		guard_checkout "$role" "${checkout[$role]}"
		select_site "$role" current
		verify_source --min-valid-days -36500
	done
fi
[ -d "$APT_HOME/public/dists" ] || die "nothing published"
if [ "${HANDTOP_APT_TEST_PASS+x}" ]; then
	P="$HANDTOP_APT_TEST_PASS"
else
	read -r -s -p "Passphrase for the Handtop archive key: " P
	echo
fi
sign() {
	gpg --batch --yes --pinentry-mode loopback --passphrase-fd 3 --local-user "$FPR" \
		--digest-algo SHA512 "$@" 3<<<"$P"
}
now=$(date +%s)
stamp() { LC_ALL=C date -u -d "@$1" '+%a, %d %b %Y %H:%M:%S UTC'; }
until=$(stamp "$((now + days * 86400))")
sign_tree() {
	local tree=$1 rel d m file
	for rel in "$tree"/dists/*/Release; do
		d=$(dirname "$rel")
		awk -v now="$(stamp "$now")" -v until="$until" '
			/^Date:/ { print "Date: " now; print "Valid-Until: " until; next }
			/^Valid-Until:/ { next }
			{ print }' "$rel" > "$G/Release"
		sign --clearsign -o "$G/InRelease" "$G/Release"
		sign --detach-sign --armor -o "$G/Release.gpg" "$G/Release"
		gpg --homedir "$G" --batch --verify "$G/InRelease"
		gpg --homedir "$G" --batch --verify "$G/Release.gpg" "$G/Release"
		for file in Release Release.gpg InRelease; do
			install -m644 "$G/$file" "$APT_HOME/$file.new"
			mv -f "$APT_HOME/$file.new" "$d/$file"
		done
		echo "signed $(basename "$tree")/$(basename "$d"): valid until $until"
	done
	# Keep the previous signed bootstrap intact during Testing. Staging a new one removes its signature.
	m="$tree/migrate/handtop-migrate"
	if [ -f "$m" ]; then
		if [ ! -f "$m.asc" ]; then
			sign --detach-sign --armor -o "$G/migrate.asc" "$m"
			install -m644 "$G/migrate.asc" "$APT_HOME/migrate.asc.new"
			mv -f "$APT_HOME/migrate.asc.new" "$m.asc"
		fi
		gpg --homedir "$G" --batch --verify "$m.asc" "$m"
	fi
}

sign_tree "$APT_HOME/public"
if [ "$#" != 0 ]; then sign_tree "$APT_HOME/legacy"; fi
unset P
if [ "$#" != 0 ]; then
	for role in official legacy; do
		select_site "$role" current
		export_site "${checkout[$role]}"
	done
	# Hash the complete exports without staging changes in either checkout.
	for role in official legacy; do
		(
			export GIT_INDEX_FILE="$G/$role.index"
			git -C "${checkout[$role]}" add -Af -- .
			tree_id=$(git -C "${checkout[$role]}" write-tree)
			printf '%s current tree %s\n' "$role" "$tree_id"
		)
	done
	echo "Review both exports, then transfer and push from the PC. Match each tree ID before committing."
	echo "Verify official live before publishing legacy."
fi
