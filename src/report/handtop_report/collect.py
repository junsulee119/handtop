"""Read the fixed set of on-device diagnostics used by problem reports."""

import json
import os
import re
import stat
import subprocess
import time
from datetime import datetime
from pathlib import Path

from . import _profile_tools
from .format import AREAS, DEVICE_FIELDS, KINDS, LIMITS, MODEL_ID, _json_size
from .redact import FAILED_UNITS, HANDTOP_UNITS, redact_line

_BOOT_ABI = Path("/etc/handtop/boot-abi")
_BOOT = Path("/boot/firmware")
_COMMAND_TIMEOUT = 3
_SCAN_LINES = 400
_TAIL_BYTES = 64 * 1024
_DTB_BYTES = 1024 * 1024
_HANDTOP_IDS = (
    "rg35xxh-inputd", "rg35xxh-inputd-ui", "rg35xxh-update", "handtop-update",
    "rg35xxh-panel", "rg35xxh-display", "kanshi", "rg35xxh-external-controller",
    "rg35xxh-btpad", "rg35xxh-switchbt", "rg35xxh-usbpad", "rg35xxh-sleep",
    "rg35xxh-autosleep", "systemd-sleep",
)
# System sources read in diagnostic mode (redact.redact_line(strict=False)): the line is kept with its
# identifiers replaced. Network and Bluetooth daemons name networks, devices and sites in free text, so
# only their known messages are kept (strict).
_SYSTEM_IDS = (
    "systemd", "systemd-logind", "systemd-journald", "systemd-udevd", "(udev-worker)",
    "systemd-timesyncd", "alsactl", "pipewire", "pipewire-pulse", "wireplumber", "upowerd",
)
_STRICT_IDS = ("systemd-resolved", "NetworkManager", "wpa_supplicant", "iwd", "bluetoothd")
# Handtop's own units in diagnostic mode. The controller and input services name paired devices and
# input devices, so they stay strict like the network daemons.
_HANDTOP_DIAGNOSTIC = frozenset((
    "handtop-update-apply.service", "handtop-update-boot-check.service", "rg35xxh-panel.service",
    "systemd-suspend.service", "sleep.target", "suspend.target", "rg35xxh-update", "handtop-update",
    "rg35xxh-panel", "rg35xxh-display", "rg35xxh-sleep", "rg35xxh-autosleep", "systemd-sleep",
))
_LOGS = (
    ("labwc.log", "session", False),
    ("session/waybar.log", "session", False),
    ("session/inputd.log", "handtop", True),
    ("session/kanshi.log", "handtop", False),
)
_WALL_STAMP = re.compile(r"(?:rg35xxh-waybar: |\[)?"
                         r"([0-9]{4}-[0-9]{2}-[0-9]{2}[ T][0-9]{2}:[0-9]{2}:[0-9]{2}(?:[.,][0-9]{1,6})?)")
_AGE_STAMP = re.compile(r"([0-9]{2}):([0-9]{2}):([0-9]{2})\.([0-9]{3}) ")


def _probe(read):
    try:
        return read()
    except Exception:
        # Diagnostic sources are independent. Their errors can contain private paths or data.
        return None


def _command(argv, stdin=None):
    try:
        result = subprocess.run(argv, stdin=stdin if stdin is not None else subprocess.DEVNULL,
                                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                encoding="utf-8", errors="replace", check=True, timeout=_COMMAND_TIMEOUT,
                                env={**os.environ, "LC_ALL": "C", "SYSTEMD_COLORS": "0"})
    except (OSError, subprocess.SubprocessError):
        return None
    return result.stdout


def _open_bytes(path):
    flags = (os.O_RDONLY | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_NOFOLLOW", 0)
             | getattr(os, "O_BINARY", 0))
    return os.fdopen(os.open(path, flags), "rb")


def _read_bytes(path, limit):
    try:
        with _open_bytes(path) as file:
            if not stat.S_ISREG(os.fstat(file.fileno()).st_mode):
                return None
            data = file.read(limit + 1)
    except OSError:
        return None
    return data if 0 < len(data) <= limit else None


def _platform():
    raw = _read_bytes(_BOOT_ABI, 4096)
    if raw is None:
        return None
    platforms = []
    for line in raw.decode("utf-8-sig").splitlines():
        key, _, value = line.partition("=")
        if key.strip() == "platform":
            platforms.append(value.strip())
    if len(platforms) == 1 and MODEL_ID.fullmatch(platforms[0]):
        return platforms[0]
    return None


def _panel(profile):
    # panel-switched is a reboot guard and can be absent on a working panel. Like the
    # boot service, identify the tree from the copy on the boot partition.
    variants = profile.get("boot.variants", {})
    active = _read_bytes(_BOOT / "dtb.img", _DTB_BYTES)
    if active is None:
        return None
    matching = [name for name in variants if MODEL_ID.fullmatch(name)
                and _read_bytes(_BOOT / f"dtb-{name}.img", _DTB_BYTES) == active]
    return matching[0] if len(matching) == 1 else None


def _version():
    data = _command(["dpkg-query", "-W", "-f", "${db:Status-Abbrev}\t${Version}", "handtop"])
    if data is None:
        return None
    status, _, version = data.rstrip("\r\n").partition("\t")
    if status[1:] == "i " and re.fullmatch(r"[0-9][a-zA-Z0-9.+:~\-]{0,127}", version):
        return version
    return None


def device_info() -> dict:
    """Return the report's device fields, leaving missing or unreadable readings unknown."""
    device = dict.fromkeys(DEVICE_FIELDS)
    profiles = _probe(_profile_tools)
    if profiles is not None:
        identity = _probe(lambda: profiles.read_identity())
        if isinstance(identity, dict):
            model, ram = identity.get("model"), identity.get("ram")
            if isinstance(model, str) and MODEL_ID.fullmatch(model):
                device["model"] = model
            if isinstance(ram, str) and re.fullmatch(r"ddr[0-9]{1,2}", ram, re.IGNORECASE):
                device["ram"] = ram.lower()
            # Written by the image build since the reporter exists; older cards stay unknown.
            image = identity.get("image")
            if isinstance(image, str) and re.fullmatch(r"20[0-9]{6}", image):
                device["image"] = image

    platform = device["platform"] = _probe(_platform)
    model = device["model"]
    if profiles is not None and model is not None and platform is not None:
        def load_profile():
            # load_files has the same validation as load, without logging a malformed file.
            root = Path(os.environ.get("HANDTOP_PROFILE_ROOT", profiles.DEFAULT_ROOT))
            return profiles.load_files(root / "models" / f"{model}.toml",
                                       root / "platforms" / f"{platform}.toml")
        profile = _probe(load_profile)
        if profile is not None:
            device["variant"] = _probe(lambda: _panel(profile))
    device["handtop"] = _probe(_version)
    return device


def failed_units() -> list[str]:
    output = _command(["systemctl", "--failed", "--no-legend", "--plain", "--no-pager"])
    if output is None:
        return []
    units = set()
    for line in output.split("\n"):
        # Generated mount names and custom units can carry paths, device IDs or user names.
        fields = line.split(None, 1)
        if fields and fields[0] in FAILED_UNITS:
            units.add(fields[0])
    return sorted(units)


def _handtop_match(row):
    return (row.get("_SYSTEMD_UNIT") in HANDTOP_UNITS or row.get("UNIT") in HANDTOP_UNITS
            or row.get("SYSLOG_IDENTIFIER") in _HANDTOP_IDS)


def _journal(source):
    args = ["journalctl", "--boot", "--quiet", "--no-pager", "--output=json",
            "--output-fields=MESSAGE,_TRANSPORT,_SYSTEMD_UNIT,UNIT,SYSLOG_IDENTIFIER,_COMM",
            f"--lines={_SCAN_LINES}"]
    if source == "kernel":
        args.extend(("--dmesg", "--priority=warning"))
    elif source == "journal":
        args.append("--priority=warning")
    else:
        # Explicit alternatives select service output and manager messages for those units.
        matches = ([f"_SYSTEMD_UNIT={unit}" for unit in HANDTOP_UNITS]
                   + [f"UNIT={unit}" for unit in HANDTOP_UNITS]
                   + [f"SYSLOG_IDENTIFIER={name}" for name in _HANDTOP_IDS])
        args.append(matches[0])
        for match in matches[1:]:
            args.extend(("+", match))
    output = _command(args)
    if output is None:
        return
    for record in output.split("\n"):
        if not record:
            continue
        try:
            row = json.loads(record)
            wall = int(row["__REALTIME_TIMESTAMP"])
            monotonic = int(row["__MONOTONIC_TIMESTAMP"])
        except (KeyError, TypeError, ValueError, RecursionError):
            continue
        strict = False
        if source == "journal":
            # WirePlumber logs through the journal API without a syslog identifier.
            identifier = row.get("SYSLOG_IDENTIFIER") or row.get("_COMM")
            if (row.get("_TRANSPORT") == "kernel" or _handtop_match(row)
                    or identifier not in _SYSTEM_IDS + _STRICT_IDS):
                continue
            strict = identifier in _STRICT_IDS
        elif source == "kernel" and row.get("_TRANSPORT") != "kernel":
            continue
        elif source == "handtop":
            if not _handtop_match(row):
                continue
            strict = not ({row.get("_SYSTEMD_UNIT"), row.get("UNIT"), row.get("SYSLOG_IDENTIFIER")}
                          & _HANDTOP_DIAGNOSTIC)
        safe = redact_line(row.get("MESSAGE"), strict=strict)
        if safe is not None and len(safe) <= LIMITS["line"]:
            yield monotonic, wall, {"source": source, "line": safe}


def _boot_time():
    try:
        return time.time() - time.clock_gettime(time.CLOCK_BOOTTIME)
    except (AttributeError, OSError):
        return None


def _wall_time(line):
    match = _WALL_STAMP.match(line)
    if match:
        try:
            return datetime.fromisoformat(match[1].replace(",", ".")).timestamp()
        except (OSError, OverflowError, ValueError):
            pass
    return None


def _elapsed_time(line):
    match = _AGE_STAMP.match(line)
    if match:
        hours, minutes, seconds, millis = map(int, match.groups())
        return hours * 3600 + minutes * 60 + seconds + millis / 1000
    return None


def _file_events(name, source, appended, boot_time):
    try:
        home = Path.home().resolve()
        path = home / ".local" / "state" / name
        if path.resolve(strict=True) != path:
            return
        with _open_bytes(path) as file:
            meta = os.fstat(file.fileno())
            if not stat.S_ISREG(meta.st_mode) or meta.st_mtime < boot_time:
                return
            offset = max(0, meta.st_size - _TAIL_BYTES)
            file.seek(offset)
            data = _command(["head", "-c", str(meta.st_size - offset)], stdin=file)
    except (OSError, RuntimeError):
        return
    if data is None:
        return
    lines = data.split("\n")
    # A byte-capped tail can start in the middle of a private field.
    if offset:
        lines = lines[1:]
    lines = [line.removesuffix("\r") for line in lines[-_SCAN_LINES:]]
    elapsed = [_elapsed_time(line) if name == "labwc.log" else None for line in lines]
    end = next((stamp for stamp in reversed(elapsed) if stamp is not None), None)
    for line, delta in zip(lines, elapsed):
        stamp = _wall_time(line)
        if stamp is None:
            if appended:
                continue
            stamp = meta.st_mtime if delta is None else meta.st_mtime - (end - delta)
        if stamp < boot_time:
            continue
        safe = redact_line(line)
        if safe is not None and len(safe) <= LIMITS["line"]:
            yield round(stamp * 1_000_000), {"source": source, "line": safe}


def recent_events(limit=200) -> list[dict]:
    """Read current-boot diagnostics, returning the newest safe lines in order."""
    limit = min(max(0, limit), LIMITS["events"])
    if not limit:
        return []

    journal = sorted((row for source in ("journal", "kernel", "handtop") for row in _journal(source)),
                     key=lambda row: row[0])
    events = []
    if journal:
        latest_monotonic, latest_wall, _ = journal[-1]
        # Use one wall-clock anchor for the journal so an NTP correction cannot reorder it.
        offset = latest_wall - latest_monotonic
        events.extend((offset + monotonic, event) for monotonic, _, event in journal)
    boot_time = _boot_time()
    if boot_time is not None:
        for name, source, appended in _LOGS:
            events.extend(_file_events(name, source, appended, boot_time))
    events.sort(key=lambda row: row[0])
    # A message repeated during the boot (audio retries, a flapping driver) is shown once, at its
    # latest time, with how often it came, so it can't crowd out the other lines.
    counts = {}
    for _, event in events:
        key = (event["source"], event["line"])
        counts[key] = counts.get(key, 0) + 1
    seen, unique = set(), []
    for stamp, event in reversed(events):
        key = (event["source"], event["line"])
        if key in seen:
            continue
        seen.add(key)
        if counts[key] > 1:
            line = f"{event['line']} (repeated {counts[key]} times)"
            if len(line) <= LIMITS["line"]:
                event = {**event, "line": line}
        unique.append((stamp, event))
    unique.reverse()
    return [event for _, event in unique[-limit:]]


def draft(kind, area) -> dict:
    """Build a draft without assigning a report ID or creation time."""
    if kind not in KINDS or not isinstance(area, str) or area not in AREAS:
        raise ValueError("unknown report kind or area")
    device = device_info()
    report = {"format": 1, "kind": kind, "area": area, "title": "", "text": "", "device": device}
    if kind == "problem":
        report["failed_units"] = failed_units()
        report["events"] = []
        overhead = _json_size({**report, "report_id": "0" * 36, "created": "0001-01-01T00:00:00.000000Z"})
        # Reserve four bytes per character so a full-length title and description still fit.
        remaining = LIMITS["body"] - overhead - 4 * (LIMITS["title"] + LIMITS["text"])
        newest = []
        for event in reversed(recent_events()):
            remaining -= _json_size(event) + bool(newest)
            if remaining < 0:
                break
            newest.append(event)
        report["events"] = list(reversed(newest))
        report["title"] = f"{AREAS[area]} problem on {device['model'] or 'unknown model'}"
    return report
