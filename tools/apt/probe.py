"""Check freshness and historical pool objects against the local, verified signed tree."""
import hashlib
import sys
from datetime import timedelta
from email.utils import parsedate_to_datetime
from http.client import HTTPSConnection, HTTPException
from pathlib import Path
from urllib.parse import quote, urlsplit

OFFICIAL = "https://apt.handtop.org"
ORIGIN = "https://handtop.github.io/handtop-apt"


def matches(response, expected):
    if isinstance(expected, Path):
        # Historical packages can be large. Compare them a block at a time.
        with expected.open("rb") as local:
            while block := local.read(1 << 20):
                if response.read(len(block)) != block:
                    return False
            return not response.read(1)
    return expected is None or response.read(len(expected) + 1) == expected


def fetch(url, name, expected, method="GET", status=200, headers=None):
    target = urlsplit(url)
    if target.scheme == "file":
        with (Path(target.path) / name).open("rb") as local:
            if not matches(local, expected):
                raise ValueError(f"{name}: stale or different bytes")
        return {}
    if target.scheme != "https":
        raise ValueError("expected HTTPS")
    conn = HTTPSConnection(target.netloc, timeout=60)
    try:
        conn.request(method, target.path + "/" + quote(name, safe="/+"), headers=headers or {})
        r = conn.getresponse()
        if r.status != status:
            raise ValueError(f"{method} {url}/{name}: HTTP {r.status}, expected {status} (no redirects)")
        if not matches(r, expected):
            raise ValueError(f"{url}/{name}: stale or different bytes")
        return r.headers
    finally:
        conn.close()


def main(tree, url, key, *suites):
    root = Path(tree)
    deadlines = []
    for suite in suites:
        dist = f"dists/{suite}"
        for leaf in ("InRelease", "Release", "Release.gpg"):
            name = f"{dist}/{leaf}"
            expected = (root / name).read_bytes()
            if url == OFFICIAL and leaf == "InRelease":
                fetch(ORIGIN, name, expected)
                fetch(url, name, b"", method="HEAD")
            fetch(url, name, expected)
        lines = (root / dist / "Release").read_text().splitlines()
        expiry, = [parsedate_to_datetime(line.split(": ", 1)[1]) for line in lines if line.startswith("Valid-Until: ")]
        deadlines.append(expiry)
        print(f"{suite} Valid-Until {expiry.isoformat()}")
        for arch in ("all", "arm64"):
            prefix = f"{dist}/main/binary-{arch}"
            raw = (root / prefix / "Packages").read_bytes()
            fetch(url, f"{prefix}/Packages", raw)
            for alg in ("SHA256", "SHA512"):
                digest = hashlib.new(alg.lower(), raw).hexdigest()
                fetch(url, f"{prefix}/by-hash/{alg}/{digest}", raw)
    for path in (root / "migrate").iterdir():
        fetch(url, "migrate/" + path.name, path.read_bytes())
    fetch(url, "handtop-archive.asc", Path(key).read_bytes())
    # Include rollback versions that no current release manifest names.
    pool = sorted((root / "pool").rglob("*.deb"))
    if not pool:
        raise ValueError("empty package pool")
    for path in pool:
        headers = fetch(url, path.relative_to(root).as_posix(), path)
    if url == OFFICIAL:
        # Use a validator from a full response, even if the 206 omits it.
        if headers.get("ETag"):
            condition = {"If-None-Match": headers["ETag"]}
        elif headers.get("Last-Modified"):
            condition = {"If-Modified-Since": headers["Last-Modified"]}
        else:
            raise ValueError("no ETag or Last-Modified for conditional GET")
        name = pool[-1].relative_to(root).as_posix()
        with pool[-1].open("rb") as f:
            headers = fetch(url, name, f.read(64), status=206, headers={"Range": "bytes=0-63"})
        if headers.get("Content-Range") != f"bytes 0-63/{pool[-1].stat().st_size}":
            raise ValueError("unexpected Content-Range")
        fetch(url, name, b"", status=304, headers=condition)
        fetch(url, "migrate/does-not-exist", None, status=404)
    print(f"probe: {len(pool)} pool objects OK. Renew by {(min(deadlines) - timedelta(days=7)).isoformat()}")


if __name__ == "__main__":
    try:
        main(*sys.argv[1:])
    except (OSError, HTTPException, ValueError, TypeError) as error:
        sys.exit(f"probe: {error}")
