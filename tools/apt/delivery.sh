# shellcheck shell=bash
# Shared by repo.sh freeze, sign.sh, export.sh and client-test.sh. Caller holds repo.lock.
archive_init() {
	APT_HOME=$(realpath -e "${HANDTOP_APT_HOME:-$HOME/.handtop-apt}")
	BRIDGE_RECORD="${HANDTOP_BRIDGE_RECORD:-$TOP/build/pkg/bridge.txt}"
	LEGACY_RECORD="${HANDTOP_LEGACY_RECORD:-$TOP/build/pkg/legacy.txt}"
	KEY="$APT_HOME/handtop-archive-public.asc"
	FPR=$(cat "$APT_HOME/FINGERPRINT.txt")
	if [ -z "${HANDTOP_MIGRATE_KEY:-}" ]; then
		[ "$FPR" = EF04B02F6569FB6FC8EAF9C5F5962C429E9C69FF ] || die "unexpected archive fingerprint"
	fi
	cmp -s "$KEY" "${HANDTOP_MIGRATE_KEY:-$TOP/overlay/usr/share/keyrings/handtop-archive.asc}" ||
		die "archive public key differs from the key shipped to cards"
	G=$(mktemp -d)
	trap 'rm -rf "$G"' EXIT
	gpg --homedir "$G" --batch -q --import "$KEY"
}

archive_lock() {
	exec 9>"$APT_HOME/repo.lock"
	flock -w 60 9 || die "another archive command holds the lock"
}

select_site() {
	ROLE=$1
	STAGE=$2
	TREE="$APT_HOME/public"
	SUITES=(trixie-stable trixie-testing)
	VERIFY=(--require-migrate --nonempty trixie-stable --nonempty trixie-testing)
	case "$ROLE/$STAGE" in
		official/seed|official/testing|legacy/testing)
			# Until promotion the *old* bootstrap must still work on both sites.
			local bootstrap=f201db6345f1e7eea331fc60e6cb4923e6432542cafe6a45e2bd234b8d1ec233
			if [ -n "${HANDTOP_MIGRATE_KEY:-}" ]; then bootstrap=$HANDTOP_TEST_BOOTSTRAP; fi
			[ "$(sha256sum < "$TREE/migrate/handtop-migrate" | cut -d' ' -f1)" = "$bootstrap" ] ||
				die "expected the published v0.6.2 bootstrap"
			;;
		official/current)
			[ -s "$BRIDGE_RECORD" ] || die "missing bridge record: $BRIDGE_RECORD"
			SUITES+=(trixie-bridge)
			VERIFY+=(--bridge "$BRIDGE_RECORD" --nonempty trixie-bridge --migrate "$TOP/tools/apt/handtop-migrate")
			;;
		legacy/current)
			[ -s "$LEGACY_RECORD" ] || die "missing frozen record: $LEGACY_RECORD"
			TREE="$APT_HOME/legacy"
			VERIFY+=(--legacy "$LEGACY_RECORD")
			;;
		*) die "expected official seed, official|legacy testing, or official|legacy current" ;;
	esac
}

verify_tree() {
	local tree=$1; shift
	python3 "$TOP/tools/apt/verify-tree.py" "$tree" --fpr "$FPR" --gnupghome "$G" --key "$KEY" "${VERIFY[@]}" "$@"
}

# sign.sh supplies a validity override for the pre-renewal check.
# shellcheck disable=SC2120
verify_source() {
	verify_tree "$TREE" "$@"
	if [ "$TREE" = "$APT_HOME/public" ]; then
		python3 "$TOP/tools/apt/repo-gate.py" "$APT_HOME" delivery "$STAGE" "$BRIDGE_RECORD"
	fi
}

guard_checkout() {
	local role=$1 dest=$2 owner remote push url path unsafe
	case "$role" in
		official) owner=Handtop ;;
		legacy) owner=junsulee119 ;;
		*) die "unknown destination role" ;;
	esac
	[ -d "$dest/.git" ] && [ ! -L "$dest/.git" ] &&
		[ "$(git -C "$dest" rev-parse --show-toplevel)" = "$dest" ] &&
		[ "$(git -C "$dest" symbolic-ref -q HEAD)" = refs/heads/main ] ||
		die "expected a separate Pages checkout on main: $dest"
	case "$dest/" in "$APT_HOME/"*|"$TOP/"*) die "checkout overlaps archive or source" ;; esac
	for path in "$APT_HOME" "$TOP"; do
		case "$path/" in "$dest/"*) die "checkout contains archive or source" ;; esac
	done
	remote=$(git -C "$dest" remote get-url --all origin)
	push=$(git -C "$dest" remote get-url --push --all origin)
	for url in "$remote" "$push"; do
		[[ "$url" =~ ^(https://github\.com/|git@github\.com:)$owner/handtop-apt(\.git)?$ ]] ||
			die "expected $owner/handtop-apt as the only fetch and push destination for origin"
	done
	# rsync excludes the checkout metadata. Never follow a link when writing the generated files.
	unsafe=$(find "$dest" -mindepth 1 -path "$dest/.git" -prune -o \( -type l -o -name .git \) -print -quit)
	[ -z "$unsafe" ] ||
		die "symlink or nested checkout in $dest"
	if [ -e "$dest/.gitattributes" ]; then
		grep -Fxq '* -text' "$dest/.gitattributes" || die "expected * -text in .gitattributes"
	fi
}

export_site() {
	local dest=$1
	guard_checkout "$ROLE" "$dest"
	verify_source
	rsync -rcL --delete --exclude=/.git --exclude=/.gitattributes --exclude=/README.md --exclude=/.nojekyll \
		--exclude=/handtop-archive.asc "$TREE/" "$dest/"
	if [ ! -e "$dest/.gitattributes" ]; then echo '* -text' > "$dest/.gitattributes"; fi
	install -m644 /dev/null "$dest/.nojekyll"
	install -m644 "$KEY" "$dest/handtop-archive.asc"
	cat > "$G/README.md" <<README
# Handtop apt repository

Packages for [Handtop](https://github.com/Handtop/handtop), published with GitHub Pages.
Use the Update app on the handheld.

- Suites: ${SUITES[*]}.
- Signing key fingerprint: \`$FPR\` (\`handtop-archive.asc\`).
README
	install -m644 "$G/README.md" "$dest/README.md"
	verify_tree "$dest" --checkout
	echo "$ROLE $STAGE exported and verified in $dest"
}
