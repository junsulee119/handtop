#!/usr/bin/env python3
"""Validate Handtop profile files and their evidence references."""

import argparse
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "src/profile"))

from handtop_profile.validate import FACTS_NAME, validate


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--root", type=Path, default=REPO / "ports/profiles")
    args = parser.parse_args()
    evidence = REPO / "ports/evidence"
    problems = validate(args.root, evidence, evidence / FACTS_NAME)
    if problems:
        print("\n".join(problems), file=sys.stderr)
        return 1
    if any(path for kind in ("platforms", "models") for path in (args.root / kind).glob("*.toml")):
        print("Profiles valid.")
    else:
        print(f"No profiles found under {args.root}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
