#!/usr/bin/env python3
"""Checks a Handtop apt tree before (and after) it goes to GitHub Pages (review 2026-11-26 #77).

    verify-tree.py TREE --fpr FINGERPRINT --gnupghome DIR [--suite S ...] [--nonempty S ...]
                   [--migrate FILE] [--bridge RECORD | --legacy RECORD] [--min-valid-days N]

Per suite (default: trixie-stable, trixie-testing, and trixie-bridge with --bridge; all must be there):
  - InRelease and Release.gpg verify (gpg exit status and VALIDSIG) with the archive key's primary
    fingerprint; InRelease carries exactly Release;
  - Origin / Label "Handtop", Suite and Codename = the suite's folder, Date not in the future,
    Valid-Until at least --min-valid-days ahead (default 7);
  - every index form Release lists (Packages, .gz, .bz2, .xz) is there with the listed size and SHA-256,
    and with Acquire-By-Hash its SHA256 and SHA512 by-hash objects; nothing else in the suite's folder but the
    signature files, the listed indexes and by-hash objects whose name is their own checksum (older
    generations stay for apt's cache window), aptly's current-index copies (identical to the index) and
    its <index>.old copies (identical to a by-hash object next to them);
  - every package the indexes list is in pool/ with its Size and SHA256; --nonempty suites list some.
The pool holds only files some index lists. Top level: dists/, pool/, migrate/ and README.md,
handtop-archive.asc, .nojekyll, .gitattributes. --migrate FILE: migrate/ must hold exactly that file
(byte for byte: this checkout's handtop-migrate), its signature by the archive key and the key.
Without --migrate, a migrate/ folder is still checked as a complete signed set.
--bridge RECORD (build/pkg/bridge.txt, once the bridge is published): trixie-bridge's uncompressed
Packages indexes and migrate/handtop-migrate are the recorded ones, byte for byte. Without it, a
published trixie-bridge is refused: the checkout that exports it must carry its record.
--legacy RECORD checks the frozen suites, script and immutable files independently of the bridge.
"""
import argparse
import bz2
import datetime
import email.utils
import gzip
import hashlib
import json
import lzma
import os
import re
import subprocess
import sys
from pathlib import Path

ALGS = {"MD5Sum": "md5", "SHA1": "sha1", "SHA256": "sha256", "SHA512": "sha512"}
TOP_FILES = {"README.md", "handtop-archive.asc", ".nojekyll", ".gitattributes"}
TOP_DIRS = {"dists", "pool", "migrate"}
SIGS = {"Release", "InRelease", "Release.gpg"}
BRIDGE = "trixie-bridge"
errors = []


def bad(msg):
    errors.append(msg)


def digest(path, alg="sha256"):
    h = hashlib.new(alg)
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def signer(gnupghome, *args):
    """The primary fingerprint of a good signature, or None (gpg's exit status counts)."""
    p = subprocess.run(["gpg", "--homedir", gnupghome, "--batch", "--status-fd", "1", "--verify"] + list(args),
                       stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, timeout=60)
    if p.returncode != 0:
        return None
    fprs = [l.split()[-1] for l in p.stdout.splitlines() if l.startswith("[GNUPG:] VALIDSIG ")]
    return fprs[0] if len(fprs) == 1 else None


def cleartext(gnupghome, path):
    p = subprocess.run(["gpg", "--homedir", gnupghome, "--batch", "-q", "--decrypt", path],
                       stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=60)
    return p.stdout if p.returncode == 0 else None


def fields(text):
    out, key = {}, None
    for line in text.splitlines():
        if line.startswith(" ") and key:
            out[key] += "\n" + line[1:]
        elif ":" in line:
            key, _, v = line.partition(":")
            out[key] = v.strip()
    return out


def listed(rel_fields):
    """{alg: {name: (hash, size)}} from Release's checksum blocks."""
    res = {}
    for alg in ALGS:
        for line in rel_fields.get(alg, "").splitlines():
            parts = line.split()
            if len(parts) == 3:
                res.setdefault(alg, {})[parts[2]] = (parts[0], int(parts[1]))
    return res


def read_index(path):
    opener = {".gz": gzip.open, ".bz2": bz2.open, ".xz": lzma.open}.get(os.path.splitext(path)[1], open)
    with opener(path, "rb") as f:
        return f.read().decode("utf-8")


def contents(name):
    """Contents-* (apt-file's, never fetched by apt update; aptly lists empty ones it doesn't write)."""
    return os.path.basename(base(name)).startswith("Contents-")


def base(name):
    return re.sub(r"\.(gz|bz2|xz)$", "", name)


def check_suite(tree, suite, a, now, pool_refs):
    d = os.path.join(tree, "dists", suite)
    for f in SIGS:
        if not os.path.isfile(os.path.join(d, f)):
            bad("%s: %s missing" % (suite, f))
            return
    rel = os.path.join(d, "Release")
    if signer(a.gnupghome, os.path.join(d, "InRelease")) != a.fpr:
        bad("%s/InRelease: not a good signature by %s" % (suite, a.fpr))
    if signer(a.gnupghome, os.path.join(d, "Release.gpg"), rel) != a.fpr:
        bad("%s/Release.gpg: not a good signature by %s" % (suite, a.fpr))
    if cleartext(a.gnupghome, os.path.join(d, "InRelease")) != open(rel, "rb").read():
        bad("%s/InRelease doesn't carry Release (signed before the last publish?)" % suite)
    f = fields(open(rel).read())
    for k, want in (("Origin", "Handtop"), ("Label", "Handtop"), ("Suite", suite), ("Codename", suite)):
        if f.get(k) != want:
            bad("%s/Release: %s is %r, expected %r" % (suite, k, f.get(k), want))
    try:
        date = email.utils.parsedate_to_datetime(f["Date"])
        until = email.utils.parsedate_to_datetime(f["Valid-Until"])
    except (KeyError, TypeError, ValueError):
        bad("%s/Release: Date or Valid-Until missing or unreadable" % suite)
    else:
        if date > now + datetime.timedelta(minutes=10):
            bad("%s/Release: Date %s is in the future" % (suite, f["Date"]))
        if until < now + datetime.timedelta(days=a.min_valid_days):
            bad("%s/Release: Valid-Until %s is less than %d days away: sign again" % (suite, f["Valid-Until"], a.min_valid_days))
    lst = listed(f)
    sha = lst.get("SHA256", {})
    if not sha:
        bad("%s/Release: no SHA256 list" % suite)
    present = {}
    for name, (h, size) in sha.items():
        p = os.path.join(d, name)
        if os.path.isfile(p):
            present.setdefault(base(name), []).append(name)
            if os.path.getsize(p) != size or digest(p) != h:
                bad("%s/%s: size or SHA-256 differs from Release" % (suite, name))
        elif not contents(name):
            # apt may fetch any form Release lists (it picks by its own compression order): a listed
            # but missing form is a failed update on some cards (#120).
            bad("%s/%s: listed in Release but not published" % (suite, name))
    # Every architecture and component the Release names has its Packages index (#77).
    for comp in f.get("Components", "").split():
        for arch in f.get("Architectures", "").split():
            if "%s/binary-%s/Packages" % (comp, arch) not in present:
                bad("%s: %s/binary-%s/Packages is missing" % (suite, comp, arch))
    # Acquire-By-Hash: each published index's current object is there under its SHA256 name.
    for arch in ("arm64", "all"):                  # what Handtop's cards ask for, whatever Release says
        if "main/binary-%s/Packages" % arch not in present:
            bad("%s: main/binary-%s/Packages is missing" % (suite, arch))
    if set(f.get("Architectures", "").split()) != {"all", "arm64"} or f.get("Components") != "main":
        bad("%s: expected main for arm64 and all" % suite)
    if f.get("Acquire-By-Hash", "").lower() != "yes":
        bad("%s: Acquire-By-Hash missing or disabled" % suite)
    else:
        # apt asks for the strongest hash's object first (SHA512): every strong one must be there (#109)
        # Every form has a SHA512 entry too (apt prefers it; one left out of the list and out of
        # by-hash would pass unnoticed otherwise: #120).
        for name in sha:
            if name not in lst.get("SHA512", {}) and not (contents(name) and not os.path.isfile(os.path.join(d, name))):
                bad("%s/Release: %s has no SHA512 entry" % (suite, name))
        for alg in ("SHA256", "SHA512"):
            if alg not in lst:
                continue
            for name, (h, size) in lst[alg].items():   # every listed form (#120)
                if contents(name) and not os.path.isfile(os.path.join(d, name)):
                    continue
                bh = os.path.join(d, os.path.dirname(name), "by-hash", alg, h)
                if not os.path.isfile(bh):
                    bad("%s: %s by-hash object of %s is missing" % (suite, alg, name))
                elif os.path.getsize(bh) != size:
                    bad("%s: %s by-hash object of %s has the wrong size" % (suite, alg, name))
    # Nothing unlisted in the suite's folder.
    for root, dirs, files in os.walk(d):
        for fn in files:
            p = os.path.join(root, fn)
            r = os.path.relpath(p, d)
            if r in SIGS or r in sha:
                continue
            parts = r.split(os.sep)
            if len(parts) >= 3 and parts[-3] == "by-hash" and parts[-2] in ALGS:
                alg = parts[-2]
                if re.fullmatch(r"[0-9a-f]+", fn):
                    if digest(p, ALGS[alg]) != fn:
                        bad("%s/%s: by-hash object doesn't match its name" % (suite, r))
                    continue
                if fn.endswith(".old") and os.path.isfile(os.path.join(root, digest(p, ALGS[alg]))):
                    continue                     # aptly's link to the previous generation's object
                twin = os.path.join(*parts[:-3], fn) if len(parts) > 3 else fn
                if twin in sha and os.path.isfile(os.path.join(d, twin)) and \
                        digest(p) == digest(os.path.join(d, twin)):
                    continue                     # aptly's copy of the current index
                bad("%s/%s: by-hash entry that isn't the current %s" % (suite, r, twin))
                continue
            bad("%s/%s: not listed in Release" % (suite, r))
    # Every package the indexes list is in the pool with its size and checksum.
    count = 0
    for b, names in present.items():
        if os.path.basename(b) != "Packages":
            continue
        forms = {n: read_index(os.path.join(d, n)) for n in names}
        if len(set(forms.values())) > 1:          # every compressed form is the same index (#77)
            bad("%s: the forms of %s differ" % (suite, b))
        text = forms[sorted(names, key=len)[0]]
        for stanza in text.split("\n\n"):
            s = fields(stanza)
            if not s.get("Filename"):
                continue
            count += 1
            if not s["Filename"].startswith("pool/main/") or ".." in s["Filename"].split("/"):
                bad("%s: unsafe pool path" % suite)
                continue
            p = os.path.join(tree, s["Filename"])
            pool_refs.add(os.path.normpath(s["Filename"]))
            if not os.path.isfile(p):
                bad("%s: %s (%s %s) is not in the pool" % (suite, s["Filename"], s.get("Package"), s.get("Version")))
            elif os.path.getsize(p) != int(s.get("Size", -1)) or digest(p) != s.get("SHA256"):
                bad("%s: %s doesn't match its index entry" % (suite, s["Filename"]))
    if suite in a.nonempty and count == 0:
        bad("%s: no packages listed (expected some)" % suite)


def check_migrate(tree, a):
    m = os.path.join(tree, "migrate")
    want = {"handtop-migrate", "handtop-migrate.asc", "handtop-archive.asc"}
    if not os.path.isdir(m):
        if a.migrate or a.require_migrate or a.legacy:
            bad("migrate/ missing (repo.sh migrate, then sign.sh)")
        return
    have = set(os.listdir(m))
    if have != want:
        bad("migrate/ holds %s, expected exactly %s" % (sorted(have), sorted(want)))
        return
    if a.key and open(os.path.join(m, "handtop-archive.asc"), "rb").read() != open(a.key, "rb").read():
        bad("migrate/handtop-archive.asc is not the archive's public key")
    if signer(a.gnupghome, os.path.join(m, "handtop-migrate.asc"), os.path.join(m, "handtop-migrate")) != a.fpr:
        bad("migrate/handtop-migrate: signature missing, stale or not by the archive key (sign.sh)")
    if a.migrate and open(os.path.join(m, "handtop-migrate"), "rb").read() != open(a.migrate, "rb").read():
        bad("migrate/handtop-migrate is not %s (an older signed script?)" % a.migrate)


def check_bridge(tree, a):
    rec, ok = {}, True
    for line in open(a.bridge):
        parts = line.split()
        if parts and not parts[0].startswith("#"):
            ok = ok and len(parts) == 2 and parts[0] not in rec
            rec[parts[0]] = parts[-1]
    want = ["main/binary-all/Packages", "main/binary-arm64/Packages", "handtop-migrate", "snapshot"]
    if not ok or sorted(rec) != sorted(want) or not all(re.fullmatch(r"[0-9a-f]{64}", rec[k]) for k in want[:3]):
        bad("%s: not a bridge record (expected %s)" % (a.bridge, ", ".join(want)))
        return
    for k in want[:2]:     # both uncompressed indexes, there and as recorded (check_suite ties the other forms to them)
        p = os.path.join(tree, "dists", BRIDGE, k)
        if not os.path.isfile(p) or digest(p) != rec[k]:
            bad("%s/%s is missing or not the recorded bridge (%s): the bridge only changes with repo.sh bridge-replace"
                % (BRIDGE, k, a.bridge))
    m = os.path.join(tree, "migrate", "handtop-migrate")
    if not os.path.isfile(m):
        bad("migrate/handtop-migrate missing: the bridge needs it (repo.sh migrate, then sign.sh)")
    elif digest(m) != rec["handtop-migrate"]:
        bad("migrate/handtop-migrate is not the bridge's script (%s)" % a.bridge)


def legacy_entries(tree):
    """Cover even old by-hash objects and the undated parts of Release."""
    entries = {"snapshot": "v0.6.3", "handtop-migrate": digest(tree / "migrate/handtop-migrate")}
    inventory = {}
    for suite in ("trixie-stable", "trixie-testing"):
        for arch in ("all", "arm64"):
            index = f"{suite}/main/binary-{arch}/Packages"
            entries[index] = digest(tree / "dists" / index)
    for root in ("dists", "pool", "migrate"):
        for path in (tree / root).rglob("*"):
            if not path.is_file():
                continue
            name = path.relative_to(tree).as_posix()
            if root == "dists" and len(name.split("/")) == 3:
                if path.name in ("InRelease", "Release.gpg"):
                    continue
                if path.name == "Release":
                    raw = re.sub(rb"^(Date|Valid-Until):.*\n", b"", path.read_bytes(), flags=re.M)
                    inventory[name] = hashlib.sha256(raw).hexdigest()
                    continue
            if name != "migrate/handtop-migrate.asc":
                inventory[name] = digest(path)
    entries["inventory"] = hashlib.sha256(json.dumps(inventory, sort_keys=True).encode()).hexdigest()
    return entries


def check_legacy(tree, record):
    expected = {}
    for line in Path(record).read_text().splitlines():
        parts = line.split()
        if not parts or parts[0].startswith("#"):
            continue
        if len(parts) != 2 or parts[0] in expected:
            bad(f"{record}: malformed legacy record")
            return
        expected[parts[0]] = parts[1]
    actual = legacy_entries(Path(tree))
    for name in sorted(actual.keys() | expected.keys()):
        if expected.get(name) != actual.get(name):
            bad(f"{name}: differs from the frozen legacy record {record}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("tree")
    ap.add_argument("--fpr", required=True)
    ap.add_argument("--gnupghome", required=True)
    ap.add_argument("--key", help="the archive's public key file (compared with migrate/)")
    ap.add_argument("--suite", action="append")
    ap.add_argument("--nonempty", action="append", default=[])
    ap.add_argument("--migrate")
    ap.add_argument("--require-migrate", action="store_true")
    ap.add_argument("--checkout", action="store_true")
    records = ap.add_mutually_exclusive_group()
    records.add_argument("--bridge", help="the bridge record (build/pkg/bridge.txt)")
    records.add_argument("--legacy", help="the frozen legacy record (build/pkg/legacy.txt)")
    records.add_argument("--write-legacy", help="record a verified copy at cutover")
    ap.add_argument("--min-valid-days", type=int, default=7)
    a = ap.parse_args()
    if a.legacy or a.write_legacy:
        if a.suite:
            ap.error("legacy always has exactly Stable and Testing")
        a.require_migrate = True
    suites = list(a.suite or ["trixie-stable", "trixie-testing"])
    if a.bridge and BRIDGE not in suites:
        suites.append(BRIDGE)
    now = datetime.datetime.now(datetime.timezone.utc)
    tree = a.tree
    if a.checkout:
        if not a.key:
            ap.error("--checkout needs --key")
        for name in TOP_FILES:
            if not (Path(tree) / name).is_file():
                bad(f"checkout missing {name}")
        if not errors and (Path(tree) / "handtop-archive.asc").read_bytes() != Path(a.key).read_bytes():
            bad("checkout public key differs")
    # Only the checkout itself can have Git metadata. Never export a link outside the verified tree.
    for folder in TOP_DIRS:
        for entry in (Path(tree) / folder).rglob("*"):
            if entry.name == ".git" or (entry.is_symlink() and (
                    entry.is_dir() or not entry.resolve(strict=True).is_relative_to(Path(tree).resolve() / folder))):
                sys.exit(f"verify-tree: unsafe entry: {entry}")
    for e in os.listdir(tree):
        if e == ".git" and a.checkout:
            continue
        p = os.path.join(tree, e)
        if os.path.islink(p) or not ((os.path.isdir(p) and e in TOP_DIRS) or (os.path.isfile(p) and e in TOP_FILES)):
            bad("unexpected top-level entry: %s" % e)
    dd = os.path.join(tree, "dists")
    have = set(os.listdir(dd)) if os.path.isdir(dd) else set()
    for s in sorted(have - set(suites)):
        bad("dists/%s: not an expected suite%s" % (s, " (no bridge record given: build/pkg/bridge.txt)" if s == BRIDGE else ""))
    refs = set()
    for s in suites:
        if s not in have:
            bad("dists/%s missing" % s)
        else:
            check_suite(tree, s, a, now, refs)
    for root, dirs, files in os.walk(os.path.join(tree, "pool")):
        for fn in files:
            r = os.path.relpath(os.path.join(root, fn), tree)
            if os.path.normpath(r) not in refs:
                bad("%s: in the pool but in no index" % r)
    check_migrate(tree, a)
    if a.bridge:
        check_bridge(tree, a)
    if a.legacy and not errors:
        check_legacy(tree, a.legacy)
    if errors:
        for e in errors:
            print("verify-tree: " + e, file=sys.stderr)
        sys.exit(1)
    if a.write_legacy:
        with open(a.write_legacy, "x") as f:
            print("# Frozen Stable and Testing. SHA-256, excluding dates and signatures.", file=f)
            for name, value in legacy_entries(Path(tree)).items():
                print(name, value, file=f)
    print("verify-tree: %s OK (%s)" % (tree, ", ".join(suites)))


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, TypeError, RuntimeError, subprocess.SubprocessError, EOFError, lzma.LZMAError) as error:
        sys.exit(f"verify-tree: {error}")
