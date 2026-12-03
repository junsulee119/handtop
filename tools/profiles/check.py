#!/usr/bin/env python3
"""Validate Handtop profiles, evidence references and static output names."""

import argparse
import shlex
import sys
from pathlib import Path
from xml.etree import ElementTree

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "src/profile"))

from handtop_profile.validate import FACTS_NAME, _read_toml, validate


def _labwc_outputs(path):
    actions = ElementTree.parse(path).getroot().iter("action")
    return {"MoveToOutput": {
        action.get("output", action.findtext("output", "")).strip()
        for action in actions
        if action.get("name", action.findtext("name", "")).strip().casefold() == "movetooutput"
    }}


def _kanshi_outputs(path):
    outputs = {"handheld": set(), "docked": set()}
    profile = "output directives"
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        if not (words := line.split(maxsplit=1)):
            continue
        if words[0] == "profile":
            fields = shlex.split(line, comments=True)
            profile = fields[1] if len(fields) > 2 else "unnamed profile"
        elif words[0] == "}":
            profile = "output directives"
        elif words[0] == "output":
            fields = shlex.split(line, comments=True)
            if len(fields) < 2:
                raise ValueError("output directive needs a name")
            name = fields[1]
            # The shipped H700 profiles can also select HDMI or any output.
            if name != "*" and (profile == "handheld" or not name.startswith("HDMI-A-")):
                outputs.setdefault(profile, set()).add(name)
    return outputs


def _check_outputs(root):
    problems = []
    configs = {
        REPO / "overlay/etc/xdg/labwc/rc.xml": _labwc_outputs,
        REPO / "overlay/etc/xdg/kanshi/config": _kanshi_outputs,
    }
    for platform_path in sorted((root / "platforms").glob("*.toml")):
        platform = _read_toml(platform_path, problems)
        if platform is None or platform["schema"] == 1:
            continue
        expected = platform["display"]["internal_output"]
        for config, read_outputs in configs.items():
            try:
                groups = read_outputs(config)
            except (OSError, ValueError, ElementTree.ParseError) as error:
                problems.append(f"{config}: {error}")
                continue
            for group, names in groups.items():
                if names != {expected}:
                    found = ", ".join(repr(name) for name in sorted(names)) or "none"
                    problems.append(
                        f"{config}: {group}: expected {expected!r} from {platform_path.name}"
                        f" display.internal_output, found {found}"
                    )
    return problems


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--root", type=Path, default=REPO / "ports/profiles")
    args = parser.parse_args()
    evidence = REPO / "ports/evidence"
    problems = validate(args.root, evidence, evidence / FACTS_NAME)
    if not problems:
        problems = _check_outputs(args.root)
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
