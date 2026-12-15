#!/bin/bash
# Downloads Handtop's FFmpeg packages of FFMPEG_HANDTOP_VERSION (build/ffmpeg/packages.txt) from
# Handtop's archive into $WORK/pkg-ffmpeg: the bytes cards already have. A second build of a published
# version is not the same bytes (build ID, compiler note), and the archive refuses those.
# apt on the build host checks the packages against the archive's signed index, with the key the image
# ships (overlay/usr/share/keyrings/handtop-archive.asc) and a state directory of its own: the host's
# apt sources and state are neither used nor changed. Both suites are read, so a version that so far is
# only in testing is found too. Run by build/04c-v4l2-ffmpeg.sh.
#   exit 0   downloaded
#   exit 3   the archive answered and doesn't have this version (04c then builds it)
#   exit 1   anything else: no network, bad signature, expired index, only some of the packages
#   HANDTOP_APT_URL   another copy of the archive (default: the URI in the image's handtop.sources)
set -euo pipefail
source "$(dirname "$(realpath "$0")")/../config.sh"
assert_build_paths
NOT_PUBLISHED=3

SOURCES="$TOP/overlay/etc/apt/sources.list.d/handtop.sources"
KEY="$TOP/overlay/usr/share/keyrings/handtop-archive.asc"
URL="${HANDTOP_APT_URL:-$(awk '$1 == "URIs:" { print $2; exit }' "$SOURCES")}"
[ -n "$URL" ] || die "no archive URL in $SOURCES"
[ -s "$KEY" ] || die "no archive key: $KEY"
mapfile -t PKGS < <(awk '!/^#/ && NF { print $1 }' "$TOP/build/ffmpeg/packages.txt")
[ "${#PKGS[@]}" -gt 0 ] || die "no package names in build/ffmpeg/packages.txt"
V="$FFMPEG_HANDTOP_VERSION"
OUT="$WORK/pkg-ffmpeg"

T="$WORK/ffmpeg-fetch"
[ -e "$T" ] && safe_rm -r "$T"
cleanup() { if [ -e "$T" ]; then safe_rm -r "$T"; fi; }
trap cleanup EXIT
mkdir -p "$T/etc/sources.list.d" "$T/etc/preferences.d" "$T/state/lists/partial" \
  "$T/cache/archives/partial" "$T/dl"
# As root, apt downloads as _apt: that user must be able to write where the files go.
if [ "$(id -u)" = 0 ] && id _apt >/dev/null 2>&1; then chown _apt "$T/dl"; fi
cat > "$T/etc/sources.list.d/handtop.sources" <<SRC
Types: deb
URIs: $URL
Suites: trixie-stable trixie-testing
Components: main
Architectures: arm64
Signed-By: $KEY
SRC
: > "$T/etc/sources.list"
A=(-o Dir::Etc="$T/etc" -o Dir::Etc::SourceList="$T/etc/sources.list"
   -o Dir::Etc::SourceParts="$T/etc/sources.list.d" -o Dir::Etc::PreferencesParts="$T/etc/preferences.d"
   -o Dir::State="$T/state" -o Dir::Cache="$T/cache" -o APT::Architecture=arm64
   -o Debug::NoLocking=1)

out=$(apt-get "${A[@]}" update 2>&1) && rc=0 || rc=$?
if [ "$rc" != 0 ] || grep -Eq '^(W|E):|NO_PUBKEY|not signed|expired|invalid' <<< "$out"; then
  echo "$out" >&2
  die "can't read Handtop's archive ($URL), see apt's messages above (an expired index needs the archive re-signed). The build stops rather than build FFmpeg $V again"
fi

have=0
for p in "${PKGS[@]}"; do
  # (apt-cache show exits 0 for a version it doesn't have, so look for the record itself.)
  rec=$(apt-cache "${A[@]}" show "$p=$V" 2>/dev/null || true)
  grep -qxF "Version: $V" <<< "$rec" && have=$((have + 1))
done
if [ "$have" = 0 ]; then
  echo "FFmpeg $V is not in Handtop's archive ($URL)"
  exit "$NOT_PUBLISHED"
fi
[ "$have" = "${#PKGS[@]}" ] || die "Handtop's archive has only $have of the ${#PKGS[@]} FFmpeg packages of $V"

(cd "$T/dl" && apt-get "${A[@]}" -qq download "${PKGS[@]/%/=$V}" </dev/null) \
  || die "can't download FFmpeg $V from Handtop's archive ($URL)"
[ -e "$OUT" ] && safe_rm -r "$OUT"
mkdir -p "$OUT"
for d in "$T"/dl/*.deb; do
  read -r pkg ver arch <<< "$(dpkg-deb -f "$d" Package Version Architecture | cut -d' ' -f2 | xargs)"
  [ "$ver" = "$V" ] && [ "$arch" = arm64 ] || die "$(basename "$d") is not $V for arm64"
  mv "$d" "$OUT/${pkg}_${ver#*:}_${arch}.deb"
done
got=$(for d in "$OUT"/*.deb; do dpkg-deb -f "$d" Package; done | sort | xargs)
want=$(printf '%s\n' "${PKGS[@]}" | sort | xargs)
[ "$got" = "$want" ] || die "downloaded FFmpeg packages are not the expected set: $got"
echo "FFmpeg $V: ${#PKGS[@]} packages from Handtop's archive ($URL) in $OUT"
