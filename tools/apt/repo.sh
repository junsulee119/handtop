#!/bin/bash
# Handtop's apt repository on the build server (aptly). Project doc: docs/apt-repository.md.
# State lives in $HANDTOP_APT_HOME (default ~/.handtop-apt): aptly/ (database and pool),
# manifests/ (validated payloads and package sets), public/ (published tree), gnupg/ (signing subkey).
#
#   repo.sh init                         create the aptly config and the local repo
#   repo.sh baseline                     rebuild baselines from the published pool
#   repo.sh add <file.deb>...            add packages to the local repo
#   repo.sh snapshot <name>              freeze the local repo as snapshot <name>
#   repo.sh publish <snapshot> <suite>   publish (or switch) <suite> to <snapshot>, unsigned
#   repo.sh bridge-replace <snapshot>    move the published bridge to <snapshot> (rare, see below)
#   repo.sh migrate                      put tools/apt/handtop-migrate and the public key in
#                                        public/migrate/ (moving v0.4.x cards; sign.sh signs it)
#   repo.sh freeze                       record the signed v0.6.3 legacy copy once
#   repo.sh list                         snapshots and published suites
#
# Suites: trixie-testing, trixie-stable, trixie-bridge. Promotion = publishing the same snapshot to
# trixie-stable. trixie-bridge is the fixed release v0.4.x cards move to (docs/migrate.md): published
# once, from packages already in trixie-stable, together with the migration files, and recorded in
# build/pkg/bridge.txt (verify-tree.py and CI check the bridge against it). publish never switches it;
# bridge-replace does, writes a new record, and needs the full bridge test again.
# Signing is a separate step (sign.sh) because it needs the signer's passphrase.
set -euo pipefail
APT_HOME="${HANDTOP_APT_HOME:-$HOME/.handtop-apt}"
BRIDGE=trixie-bridge
CONF="$APT_HOME/aptly.conf"
REPO=handtop
die() { echo "repo.sh: $*" >&2; exit 1; }
a() { aptly -config="$CONF" "$@"; }
TOP=$(cd "$(dirname "$(realpath "$0")")/../.." && pwd)
gate() { python3 "$TOP/tools/apt/repo-gate.py" "$APT_HOME" "$@"; }
RECORD="${HANDTOP_BRIDGE_RECORD:-$TOP/build/pkg/bridge.txt}"
sha() { sha256sum < "$1" | cut -d' ' -f1; }
stage_migrate() {
	mkdir -p "$APT_HOME/public/migrate"
	install -m644 "$TOP/tools/apt/handtop-migrate" "$APT_HOME/public/migrate/handtop-migrate"
	# (Tests: HANDTOP_MIGRATE_KEY is their throwaway key.)
	install -m644 "${HANDTOP_MIGRATE_KEY:-$TOP/overlay/usr/share/keyrings/handtop-archive.asc}" "$APT_HOME/public/migrate/handtop-archive.asc"
	rm -f "$APT_HOME/public/migrate/handtop-migrate.asc"
}

# Keep validation, aptly changes and checks in a single writer's hands.
case "${1:-}" in
init|baseline|add|snapshot|publish|bridge-replace|migrate|freeze)
	mkdir -p "$APT_HOME"
	exec 9>"$APT_HOME/repo.lock"
	flock -w 60 9 || die "another archive command holds $APT_HOME/repo.lock"
	;;
esac

case "${1:-}" in
init)
	mkdir -p "$APT_HOME/aptly" "$APT_HOME/public"
	if [ ! -e "$CONF" ]; then
		cat > "$CONF" <<CONF
{
  "rootDir": "$APT_HOME/aptly",
  "architectures": ["arm64", "all"],
  "gpgDisableSign": true,
  "gpgDisableVerify": true,
  "FileSystemPublishEndpoints": {
    "pages": { "rootDir": "$APT_HOME/public", "linkMethod": "copy" }
  }
}
CONF
	fi
	a repo show "$REPO" >/dev/null 2>&1 || a repo create -comment="Handtop packages" -component=main "$REPO"
	echo "ready: $CONF"
	;;
baseline|add|snapshot)
	gate "$@"
	;;
publish|bridge-replace)
	if [ "$1" = publish ]; then
		[ $# = 3 ] && [ -n "$2" ] && [ -n "$3" ] || die "usage: repo.sh publish <snapshot> <suite>"
		snap="$2"; suite="$3"
	else
		[ $# = 2 ] && [ -n "$2" ] || die "usage: repo.sh bridge-replace <snapshot>"
		snap="$2"; suite=$BRIDGE
	fi
	case "$suite" in trixie-testing|trixie-stable|"$BRIDGE") ;; *) die "unknown suite $suite" ;; esac
	# Already published? (Asked directly: the list's raw format differs between aptly versions,
	# e.g. 1.5.0 prints "filesystem:pages:. trixie-stable"; review 2026-11-19 #10.)
	exists=0; a publish show "$suite" filesystem:pages: >/dev/null 2>&1 && exists=1
	if [ "$suite" = "$BRIDGE" ]; then
		[ "$1" = bridge-replace ] || [ "$exists" = 0 ] ||
			die "$BRIDGE is published already and publish never switches it: repo.sh bridge-replace <snapshot>"
		[ "$1" = publish ] || [ "$exists" = 1 ] || die "no bridge published yet: repo.sh publish <snapshot> $BRIDGE"
		[ "$1" = bridge-replace ] || [ ! -e "$RECORD" ] || die "$RECORD exists but nothing is published as $BRIDGE"
	fi
	gate publish "$snap" "$suite"
	if [ "$exists" = 1 ]; then
		a publish switch -skip-signing "$suite" filesystem:pages: "$snap"
	else
		a publish snapshot -skip-signing -acquire-by-hash -architectures=arm64,all -distribution="$suite" -component=main \
			-origin=Handtop -label=Handtop "$snap" filesystem:pages:
	fi
	if [ "$suite" = "$BRIDGE" ]; then
		# The migration files come with the bridge, and the record freezes both.
		stage_migrate
		d="$APT_HOME/public/dists/$BRIDGE/main"
		{
			echo "# The bridge release v0.4.x cards move to (docs/migrate.md, docs/apt-repository.md)."
			echo "# Written by tools/apt/repo.sh when it publishes $BRIDGE or replaces it; not edited by hand."
			echo "snapshot $snap"
			echo "handtop-migrate $(sha "$TOP/tools/apt/handtop-migrate")"
			for arch in all arm64; do echo "main/binary-$arch/Packages $(sha "$d/binary-$arch/Packages")"; done
		} > "$RECORD.new"
		mv "$RECORD.new" "$RECORD"
		echo "published $snap as $BRIDGE with the migration files (unsigned); recorded in $RECORD (commit it)"
	else
		echo "published $snap as $suite (unsigned)"
	fi
	echo "run tools/apt/sign.sh next"
	;;
migrate)
	# Once the bridge is published, the migration files are the bridge's: only its script goes there.
	if [ -e "$RECORD" ] && [ "$(sed -n 's/^handtop-migrate //p' "$RECORD")" != "$(sha "$TOP/tools/apt/handtop-migrate")" ]; then
		die "tools/apt/handtop-migrate is not the bridge's (build/pkg/bridge.txt): it changes only with repo.sh bridge-replace"
	fi
	stage_migrate
	echo "public/migrate updated (unsigned): run tools/apt/sign.sh next"
	;;
freeze)
	[ "$#" = 1 ] || die "usage: repo.sh freeze"
	source "$TOP/tools/apt/delivery.sh"
	archive_init
	[ ! -e "$APT_HOME/legacy" ] || die "legacy is already frozen"
	select_site official current
	verify_source
	gate delivery freeze
	# Stage on the same filesystem. Never share hard links with the advancing archive.
	tmp=$(mktemp -d "$APT_HOME/freeze.XXXXXX")
	trap 'rm -rf "$tmp" "$G"' EXIT
	mkdir -p "$tmp/tree/dists"
	cp -aL "$TREE/pool" "$TREE/migrate" "$tmp/tree/"
	cp -aL "$TREE/dists/trixie-stable" "$TREE/dists/trixie-testing" "$tmp/tree/dists/"
	VERIFY=(--nonempty trixie-stable --nonempty trixie-testing)
	verify_tree "$tmp/tree" --write-legacy "$tmp/record"
	# An interruption between record and tree installation may only retry the very same copy.
	if [ -e "$LEGACY_RECORD" ]; then
		cmp -s "$tmp/record" "$LEGACY_RECORD" || die "existing legacy record differs"
	else
		install -m644 "$tmp/record" "$LEGACY_RECORD.new"
		mv "$LEGACY_RECORD.new" "$LEGACY_RECORD"
	fi
	mv -T "$tmp/tree" "$APT_HOME/legacy"
	select_site legacy current
	verify_source
	echo "frozen legacy copy recorded in $LEGACY_RECORD"
	;;
list)
	a snapshot list
	a publish list
	;;
*)
	sed -n '2,21p' "$0"; exit 1 ;;
esac
