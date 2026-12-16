"""Checks that can run outside a chroot."""
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess

from run import digest

KEY = "handtop-keyring"
WORKER = "usr/local/sbin/handtop-update"
STATE = "var/lib/handtop-update"
SOURCE = "etc/apt/sources.list.d/handtop.sources"
TESTING = "etc/apt/sources.list.d/handtop-testing.sources"
LISTS = "var/lib/apt/lists"
STOCK_STABLE = "411eac48b832b44bb51f72bb9af4194c7cefe33106750ad3c06b07f87de579b0"
STOCK_TESTING = "815ba5d77208d76c542774f74dd95e971b05f089eed73bf940b34a65763da39e"
SUMMARY = "After installing, open Update and check again for the latest release."


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


def read(path):
    return json.loads(path.read_text())


def save(path, value):
    path.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n")


def fingerprint(directory):
    return {p.name: digest(p) for p in sorted(directory.iterdir())
            if p.is_file() and not p.is_symlink() and p.name != "lock"}


def archive(plan, directory, name):
    pkg, = [p for p in plan["packages"] if p["name"] == name]
    filename = pkg["file"]
    require(filename == Path(filename).name, "unexpected archive name")
    path = directory / filename
    require(pkg["algo"] == "sha256" and digest(path) == pkg["hash"],
            f"archive hash mismatch: {name}")
    return path


def member(deb, name):
    with subprocess.Popen(["dpkg-deb", "--fsys-tarfile", deb], stdout=subprocess.PIPE) as stream:
        data = subprocess.check_output(["tar", "-xOf", "-", "./" + name],
                                       stdin=stream.stdout, timeout=120)
        require(stream.wait(timeout=30) == 0 and data, f"could not extract {name}")
        return data


def worker_version(path, version, known):
    actual = digest(path)
    require(known.get(version) == actual, f"worker bytes do not match handtop-core {version}")
    return {"handtop-core": version, "sha256": actual}


def validate_source(text, url, suite):
    fields = [line for line in text.splitlines() if line and not line.startswith("#")]
    require(sorted(fields) == sorted(["Types: deb", "URIs: " + url, "Suites: trixie-" + suite,
                                    "Components: main", "Signed-By: /usr/share/keyrings/handtop-archive.asc"]),
            f"unexpected {suite} source, expected {url} and Signed-By")


def stock_bytes(path, expected):
    require(not path.is_symlink() and path.is_file() and path.stat().st_nlink == 1,
            f"not a regular, single-link stock source: {path.name}")
    data = path.read_bytes()
    require(hashlib.sha256(data).hexdigest() == expected, f"not the stock {path.name}")
    return data


def expected_testing(old, legacy, official):
    # The shipped stanza changes only the URI. Pin comments, whitespace and final LF too.
    require(hashlib.sha256(old).hexdigest() == STOCK_TESTING, "unknown Testing default")
    validate_source(old.decode(), legacy, "testing")
    return old.replace(legacy.encode(), official.encode())


def signed_summary(lines):
    # Published Packages may fold the control field onto one line.
    text = " ".join(lines)
    require(text == SUMMARY or text.startswith(SUMMARY + " "), "old worker missed next step")
    for term in ("security", "passwd", "wpasupplicant", "known limit", "edited", "keyring"):
        require(term in text.lower(), f"signed summary missing {term}")


def check_status(status, channel, pending, previous, result, plan=None, scheduled=False):
    """Only the new worker has target_version, last_verified and check_again."""
    target = next((p.get("new") for p in plan["packages"] if p["name"] == "handtop"), None) if plan else None
    require(status["channel"] == channel and status["check_again"] is pending,
            f"unexpected channel or reminder: {status}")
    require(status["last_result"] == result and status["last_verified"] == (previous or {}).get("time"),
            "status lost the install result or last verification")
    require(status["target_version"] == target and status["plan"] == (plan or {}).get("id")
            and status["kind"] == (plan or {}).get("kind") and status["scheduled"] is scheduled,
            "status disagrees with the saved plan")


def check_coverage(answer, checked, stable, testing, reason, result, previous):
    """A usable plan and a verified channel are independent facts."""
    verified = reason == "official"
    channel = "stable" if testing in ("missing", "disabled") else "testing"
    expected = dict(stable=stable, testing=testing, channel=channel, reason=reason, verified=verified)
    require(answer.get("ok") is True and checked.get("planned") is True,
            "worker did not finish planning")
    for record in (answer, checked):
        coverage = record.get("coverage", {})
        require(coverage.get("verified") is verified and expected.items() <= coverage.items(),
                f"expected coverage {expected}, found {coverage}")
    require(checked.get("ok") is verified, "checked.json disagrees with coverage")
    if verified:
        when = checked["time"]
        require(type(when) is int and when > 0, "invalid verification time")
        previous = dict(time=when, plan=(result or {}).get("plan"), gen=(result or {}).get("gen"))
    require(checked["last_verified"] == previous, "verification does not match plan and generation")
    return previous


def failed_check(answer, checked, previous):
    require(answer.get("ok") is False and checked.get("ok") is False
            and not checked.get("planned"), "failed check still permits download")
    require(checked["last_verified"] == previous, "failure changed the last verification")


def stable_only(root):
    require(not os.path.lexists(root / TESTING), "Testing file or link on a Stable-only card")
    apt = root / "etc/apt"
    sources = apt / "sources.list.d"
    for path in [apt / "sources.list", *sources.glob("*.list"), *sources.glob("*.sources")]:
        if path.exists():
            require("trixie-testing" not in path.read_text(), f"Testing reference in {path.name}")
    for directory in (root / LISTS, root / STATE / "lists"):
        require(not list(directory.glob("*_trixie-testing_*")), "unexpected Testing list")


def stem(url, suite):
    return url.removeprefix("https://").replace("/", "_") + "_dists_trixie-" + suite + "_"


def index_files(lists, url, suite):
    prefix = stem(url, suite)
    indexes = sorted(p for p in lists.glob(prefix + "main_binary-*_Packages*")
                     if re.fullmatch(r"main_binary-(arm64|all)_Packages(\.\w+)?",
                                     p.name[len(prefix):]))
    require(any("binary-arm64_" in p.name for p in indexes), f"missing {suite} arm64 index")
    return indexes


def signed_indexes(lists, url, suite):
    # APT verified InRelease during the worker's refresh. Also compare each
    # decompressed native list with the signed SHA256, independent of its codec.
    prefix = stem(url, suite)
    release = (lists / (prefix + "InRelease")).read_text()
    require(f"\nSuite: trixie-{suite}\n" in release and "\nOrigin: Handtop\n" in release,
            f"unexpected {suite} Release")
    packages = {}
    for path in index_files(lists, url, suite):
        arch = path.name.split("_binary-")[1].split("_")[0]
        data = subprocess.check_output(["/usr/lib/apt/apt-helper", "cat-file", path], timeout=60)
        key = hashlib.sha256(data).hexdigest()
        require(re.search(rf"^ {key}\s+{len(data)} main/binary-{arch}/Packages$", release, re.M),
                f"{path.name} disagrees with InRelease")
        for stanza in data.decode().split("\n\n"):
            fields = dict(re.findall(r"^(Package|Version|SHA256): (.+)$", stanza, re.M))
            if fields.get("Package", "").startswith("handtop"):
                ident = (fields["Package"], fields["Version"])
                require(packages.setdefault(ident, fields["SHA256"]) == fields["SHA256"],
                        f"conflicting hashes for {ident}")
    return packages


def stage_stable(root, fixture, legacy):
    """Isolated cache transport, after a real Stable-only refresh and before download.

    Reuse exactly the Packages bytes the separate Testing worker authenticated.
    Keep all the Stable filenames and the original Stable Release for APT's pin
    and source lookup. This deliberately makes a synthetic cache, NOT a signed
    Stable publication. No active Testing stanza, renamed source or apt override.
    """
    stable_only(root)
    packages = signed_indexes(fixture, legacy, "testing")
    lists = root / LISTS
    for dest in index_files(lists, legacy, "stable"):
        src = fixture / dest.name.replace("_trixie-stable_", "_trixie-testing_")
        require(src.is_file(), "missing authenticated Testing list for " + dest.name)
        shutil.copyfile(src, dest)
        require(digest(dest) == digest(src), "incomplete staged index")
    stable_only(root)
    return packages


def validate_cut(root, plan, gen, saved_lists, source, testing):
    state = root / STATE
    marker = (root / "run/keyring.cut").read_text()
    require(re.fullmatch(r"/var/lib/dpkg/updates/[0-9]+", marker), "unexpected cut record")
    journal = (root / marker.lstrip("/")).read_text()
    require(journal.startswith("Package: handtop-keyring\nStatus: install ok installed\n")
            and f"\nVersion: {plan_version(plan, KEY)}\n" in journal, "wrong package at cut")
    require((root / SOURCE).read_bytes() == source, "keyring did not install the expected Stable source")
    if testing is None:
        stable_only(root)
    else:
        require(not (root / TESTING).is_symlink() and (root / TESTING).read_bytes() == testing,
                "Testing changed before resume")
    require(read(state / "plan.json") == plan and fingerprint(state / "lists") == saved_lists,
            "plan or frozen lists changed before resume")
    require(read(state / "plan-changed.json")["plan"] == plan["id"], "transaction did not start")
    for name in ("schedule", "in-progress"):
        record = read(state / (name + ".json"))
        require((record["plan"], record["gen"]) == (plan["id"], gen), f"wrong {name}")
    require(os.readlink(root / "system-update") == "/" + STATE, "lost maintenance marker")
    return journal


def plan_version(plan, name):
    pkg, = [p for p in plan["packages"] if p["name"] == name]
    return pkg["new"]
