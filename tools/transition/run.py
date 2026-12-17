"""One row per disposable card, even if a previous card failed."""
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time
from urllib.parse import urlsplit

VERSIONS = ("0.5.0", "0.5.1", "0.6.0", "0.6.1", "0.6.2")
HERE = Path(__file__).resolve().parent


def matrix(mode):
    if mode == "stable":
        return [("stable", VERSIONS[0])]
    # Run the promotion blockers first. The live cut supplies the isolated cut's indexes.
    version = "0.6.1" if mode == "dry-run" else "0.6.2"
    cases = [("cut-testing", version), ("cut-stable-isolated", version)]
    if mode == "dry-run":
        return cases
    cases.extend(("testing", v) for v in VERSIONS)
    cases.extend((name, "0.6.2") for name in ("edited", "held", "rollback", "coverage"))
    cases.append(("fresh", "0.6.3"))
    return cases


def select(cases, names):
    """HANDTOP_TRANSITION_CASES: a comma list of case or case@image names, in any order. Runs only
    those, in the round's order. Empty: the whole round."""
    wanted = [n.strip() for n in names.split(",") if n.strip()]
    if not wanted:
        if names.strip():
            raise ValueError("empty case selection: " + repr(names))
        return cases
    known = {c for c, _ in cases} | {f"{c}@{v}" for c, v in cases}
    unknown = [n for n in wanted if n not in known]
    if unknown:
        raise ValueError("unknown case: " + ", ".join(unknown))
    chosen = [(c, v) for c, v in cases if c in wanted or f"{c}@{v}" in wanted]
    if any(c == "cut-stable-isolated" for c, _ in chosen) and not any(c == "cut-testing" for c, _ in chosen):
        raise ValueError("cut-stable-isolated needs cut-testing's authenticated snapshot from the same round")
    return chosen


def endpoint(url):
    u = urlsplit(url)
    if (u.scheme != "https" or not u.hostname or u.hostname != u.netloc
            or not re.fullmatch(r"[a-z0-9.-]+", u.hostname)
            or not re.fullmatch(r"(/[a-zA-Z0-9.-]+)*/?", u.path)
            or u.query or u.fragment):
        raise ValueError("expected a public HTTPS archive URL")
    return url.rstrip("/")


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def image(directory, version):
    suffix = "-rg35xx-h" if version in ("0.6.2", "0.6.3") else ""
    candidates = list(directory.glob("handtop-" + "[0-9]" * 8 + f"-v{version}{suffix}.img.xz"))
    if len(candidates) != 1:
        raise ValueError(f"expected exactly one stock H image for {version}")
    img = candidates[0]
    sidecar = img.with_name(img.name + ".sha256")
    if img.is_symlink() or sidecar.is_symlink():
        raise ValueError("expected regular files")
    actual = digest(img)
    if sidecar.read_text().strip() not in (actual + "  " + img.name, actual + " *" + img.name):
        raise ValueError(f"checksum or filename mismatch for {img.name}")
    return img, actual


def main(out, mode, images, legacy, official, fresh=None):
    legacy, official = endpoint(legacy), endpoint(official)
    if legacy == official:
        raise ValueError("the transition requires distinct endpoints")
    target = "0.6.2" if mode == "dry-run" else "0.6.3"
    rows = []
    full = matrix(mode)
    cases = select(full, os.environ.get("HANDTOP_TRANSITION_CASES", ""))
    partial = cases != full
    if partial:
        names = ", ".join(f"{c}@{v}" for c, v in cases)
        print(f"PARTIAL ROUND: {names} only. The other cases keep their earlier results.", flush=True)
        (out / "selection.txt").write_text(names + "\n")
    for i, (case, version) in enumerate(cases, 1):
        folder = out / f"{case}-{version}"
        folder.mkdir()
        start = time.monotonic()
        print(f"\n[{i}/{len(cases)}] {case}  {version} -> {target}", flush=True)
        result = "FAIL"
        try:
            directory = Path(fresh) if fresh and case == "fresh" else images
            img, sha = image(directory, version)
            (folder / "image.sha256").write_text(f"{sha}  {img.name}\n")
            subprocess.run(["bash", HERE / "card.sh", img, folder, case, version,
                            target, legacy, official], check=True)
            result = "PASS"
        except (ValueError, OSError, subprocess.CalledProcessError) as e:
            print(f"{case} failed: {e}")
        state = folder / "row.json"
        try:
            row = json.loads(state.read_text()) if state.exists() else {}
        except (ValueError, OSError) as e:
            print(f"Incomplete case record: {e}")
            row, result = {}, "FAIL"
        required = {"worker", "installed", "check"}
        if case != "fresh":
            required.update(("candidate", "hashes"))
        if case.startswith("cut-"):
            required.update(("resume", "resume_worker"))
            if row.get("resume") != "finished":
                result = "FAIL"
        if required.difference(row) or row.get("installed") != target:
            result = "FAIL"
        row.update(case=case, image=version, result=result, seconds=round(time.monotonic() - start))
        rows.append(row)
        (out / "results.json").write_text(json.dumps(rows, indent=2) + "\n")
        print(result, case, f"({row['seconds']}s)")
    fields = ("case", "image", "worker", "candidate", "resume_worker", "resume", "installed",
              "check", "notes", "result", "seconds")
    lines = [" | ".join(fields), " | ".join("---" for _ in fields)]
    lines += [" | ".join(str(r.get(k, "-")) for k in fields) for r in rows]
    table = "\n".join(lines) + "\n"
    if partial:
        table = f"Partial round: {', '.join(f'{c}@{v}' for c, v in cases)}\n\n" + table
    print("\n" + table)
    (out / "results.md").write_text(table)
    if any(r["result"] != "PASS" for r in rows):
        print("STOP: incomplete evidence or failed case. Do not promote.")
        return 1
    if mode == "dry-run":
        print("Rehearsal only. Both releases use the legacy address.")
    if partial:
        print("Selected cases passed. Combine with the earlier round's results for the full matrix.")
    return 0


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1]), sys.argv[2], Path(sys.argv[3]), *sys.argv[4:]))
