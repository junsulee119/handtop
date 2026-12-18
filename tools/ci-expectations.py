"""Check the reviewed suite expectations or print one proposed entry from a local log."""
import argparse
import hashlib
import json
from pathlib import Path
import re


RECORD = Path(__file__).absolute().with_suffix(".json")
REQUIRED = {"update-h700", "jump-v0.6.3", "migration-v0.4.0", "migration-v0.4.1"}
VERSION = r"[0-9]+\.[0-9]+\.[0-9]+(?:\+[0-9]{12}\.g[0-9a-f]{7,40})?"


def unique(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("duplicate JSON key")
    return obj


def load(path=RECORD):
    if path.resolve() != path or not path.is_file() or path.stat().st_size > 65536:
        raise ValueError("expected a small regular file")
    return validate(path.read_text(encoding="utf-8"))


def validate(text):
    obj = json.loads(text, object_pairs_hook=unique)
    if (type(obj) is not dict or set(obj) != {"schema", "checks"}
            or type(obj["schema"]) is not int or obj["schema"] != 1):
        raise ValueError("invalid expectations schema")
    checks = obj["checks"]
    if type(checks) is not dict or not REQUIRED <= checks.keys():
        raise ValueError("missing suite expectations")
    for name, entry in checks.items():
        if name not in REQUIRED and not re.fullmatch(r"update-[a-z0-9]+(?:-[a-z0-9]+)*", name):
            raise ValueError("unknown suite")
        if (type(entry) is not dict or set(entry) != {"count", "sha256"}
                or type(entry["count"]) is not int or not 1 <= entry["count"] <= 4096
                or type(entry["sha256"]) is not str or not re.fullmatch("[0-9a-f]{64}", entry["sha256"])):
            raise ValueError(f"invalid count or digest for {name}")
    return checks


def propose(case, version, text):
    """Use the same ordered PASS lines and version substitutions as the ARM64 checks."""
    if not re.fullmatch(VERSION, version):
        raise ValueError("expected the candidate package version")
    lines = text.splitlines(keepends=True)
    if any(re.match(r"^(FAIL|SKIP|SKIPPED)\b", line) for line in lines):
        raise ValueError("failed or skipped check")
    passed = [line for line in lines if line.startswith("PASS:")]
    if not 1 <= len(passed) <= 4096 or any(
            not re.fullmatch(r"PASS: [^\r\n]+\n", line) or "@candidate" in line for line in passed):
        raise ValueError("missing or malformed PASS lines")
    suite, origin = case.split("-", 1)
    ordered = "".join(passed)
    if suite == "update":
        label = "update-test"
        versions = {s.rstrip("\n").split(",")[0] for s in passed if s.startswith("PASS: Handtop at ")}
        target = f"PASS: Handtop at {version}"
        if versions != {target, target + "+t2"}:
            raise ValueError("wrong Update versions")
        ordered = ordered.replace("Handtop at " + version, "Handtop at @candidate")
    else:
        if suite == "jump":
            label = rf"handtop-[0-9]{{8}}-{re.escape(origin)}-rg35xx-h\.img\.xz to {re.escape(version)}"
            target = f"PASS: Handtop's packages at {version} (forward again)\n"
        else:
            label = re.escape(origin)
            target = f"PASS: Handtop at {version}\n"
        if target not in passed:
            raise ValueError("wrong upgrade target")
        ordered = ordered.replace(version, "@candidate")
    if not re.fullmatch(rf"{label}: {len(passed)} passed, 0 failed\n", lines[-1]):
        raise ValueError("missing or mismatched suite summary")
    return {"count": len(passed), "sha256": hashlib.sha256(ordered.encode()).hexdigest()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--propose", nargs=3, metavar=("CASE", "VERSION", "LOG"))
    args = parser.parse_args()
    try:
        checks = load()
        if args.propose:
            case, version, log = args.propose
            if case not in checks:
                raise ValueError("unknown case")
            entry = propose(case, version, Path(log).read_text(encoding="utf-8"))
            print(json.dumps({case: entry}, indent=2))
    except (OSError, ValueError, RecursionError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
