"""Checks shared by the profile reader and the repository validator."""

import html
import json
import posixpath
import re
import tomllib
import unicodedata
from pathlib import Path
from urllib.parse import unquote

SCHEMA = 2
FACTS_NAME = "h700-20261001-facts.json"
_ID = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
_GPIO_PINS = {"h700": {"PE6"}}
_IDENTITY_KEYS = {"schema", "id", "name", "platform"}
_OPTIONAL_KEYS = {"sources", "unconfirmed", "boot.check"}


def _is_id(value):
    return isinstance(value, str) and _ID.fullmatch(value) is not None


def _text(value):
    return isinstance(value, str) and bool(value.strip())


def _strings(value):
    return isinstance(value, list) and all(_text(item) for item in value)


def _positive_int(value):
    return type(value) is int and value > 0


def _dtb_name(value):
    return isinstance(value, str) and value.endswith(".dtb") and _is_id(value[:-4])


_STRING = ("expected a nonempty string", _text)
_STRINGS = ("expected an array of strings", _strings)
_RAM = ("expected a nonempty array of RAM types", lambda v: _strings(v) and bool(v))
_BOOL = ("expected a boolean", lambda v: type(v) is bool)
_POSITIVE_INT = ("expected a positive integer", _positive_int)
_ID_FIELD = ("expected a lower-case ID with letters, digits and hyphens", _is_id)
_HEADER = {
    "schema": (f"expected schema 1 or {SCHEMA} (integer)", lambda v: type(v) is int and v in (1, SCHEMA)),
    "id": _ID_FIELD,
    "name": _STRING,
    "sources": None,
    "unconfirmed": None,
}
_PLATFORM_FIELDS = {
    **_HEADER,
    "kernel": {"modules_package": _STRING, "platform_package": _STRING},
    "gamepad": {"device_name": _STRING, "driver": _STRING},
    "power": {"pmic": _STRING},
    "video": {"decoder": _STRING},
    "recovery": {"options": _STRINGS},
    "ram": {"types": _RAM},
}
_LED_FUNCTION = (
    "expected a nonempty LED function without colons or path separators",
    lambda v: _text(v) and not any(char in v for char in (":", "/", "\\", "\0")),
)
_PLATFORM_FIELDS_V2 = {
    **_PLATFORM_FIELDS,
    "display": {"internal_output": _STRING},
    "leds": {"power": _LED_FUNCTION, "status": _LED_FUNCTION},
}
_MODEL_FIELDS = {
    **_HEADER,
    "platform": _ID_FIELD,
    "ram": _RAM,
    "display": {
        "width": _POSITIVE_INT,
        "height": _POSITIVE_INT,
        "rotation": ("expected 0, 90, 180 or 270", lambda v: type(v) is int and v in (0, 90, 180, 270)),
        "size_mm": ("expected two positive integers", lambda v: isinstance(v, list)
                    and len(v) == 2 and all(_positive_int(item) for item in v)),
    },
    "boot": {
        "default": _ID_FIELD,
        "variants": None,
        "check": {
            "kind": ('expected "gpio"', lambda v: v == "gpio"),
            "pin": _STRING,
            "pull": ('expected "up" or "none"', lambda v: v in ("up", "none")),
            "high": _ID_FIELD,
            "low": _ID_FIELD,
        },
    },
    "input": {
        "sticks": ("expected 0, 1 or 2", lambda v: type(v) is int and v in (0, 1, 2)),
        "l3_r3": _BOOL,
        "lid": _BOOL,
        "volume_keys": _BOOL,
    },
    "outputs": {"hdmi": _BOOL, "motor": _BOOL, "leds": _STRINGS},
    "radios": {"wifi": _BOOL, "bluetooth": _BOOL},
    "usb": {"ports": None},
}
_MODEL_FIELDS_V2 = {
    **_MODEL_FIELDS,
    "outputs": {**_MODEL_FIELDS["outputs"], "rgb_leds": _BOOL},
}
_VARIANT_FIELDS = {"dtb": ("expected a .dtb filename", _dtb_name)}
_USB_PORT_FIELDS = {
    "name": _STRING,
    "role": ('expected "host" or "otg"', lambda v: v in ("host", "otg")),
    "host_mode": ('expected "on" or "off"', lambda v: v in ("on", "off")),
}
_SAFE_VALUES = {
    "input.sticks": 0,
    "input.l3_r3": False,
    "input.lid": False,
    "outputs.motor": False,
    "outputs.leds": [],
}


class _Checks:
    def __init__(self, path, errors):
        self.path = path
        self.errors = errors
        self.claims = {}

    def error(self, key, message):
        self.errors.append(f"{self.path}: {key}: {message}")

    def fields(self, data, rules, prefix=""):
        if not isinstance(data, dict):
            self.error(prefix, "expected a table")
            return
        for field in sorted(data.keys() - rules.keys()):
            self.error(prefix + "." + field if prefix else field, "unknown key")
        for field, rule in rules.items():
            key = prefix + "." + field if prefix else field
            if field not in data:
                if key not in _OPTIONAL_KEYS:
                    self.error(key, "missing required key")
            elif isinstance(rule, dict):
                self.fields(data[field], rule, key)
            elif rule is not None:
                message, accepts = rule
                if not accepts(data[field]):
                    self.error(key, message)
                if key not in _IDENTITY_KEYS:
                    self.claims[key] = data[field]

    def filename(self, data):
        profile_id = data.get("id")
        if _is_id(profile_id) and self.path.name != f"{profile_id}.toml":
            self.error("id", f"filename must be {profile_id}.toml")

    def provenance(self, data, evidence, check_omitted=False):
        tables = {}
        for name in ("sources", "unconfirmed"):
            table = data.get(name, {})
            if not isinstance(table, dict):
                self.error(name, "expected a table")
                table = {}
            tables[name] = table
        sources, unconfirmed = tables["sources"], tables["unconfirmed"]

        for key in self.claims:
            if key not in sources and key not in unconfirmed:
                self.error(key, "missing from [sources] and [unconfirmed]")
            elif key in sources and key in unconfirmed:
                self.error(key, "listed in both [sources] and [unconfirmed]")

        for key, reference in sources.items():
            if key not in self.claims:
                self.error(f"sources.{key}", "does not name a value")
            elif problem := evidence.problem(reference):
                self.error(f"sources.{key}", problem)

        for key, note in unconfirmed.items():
            if not _text(note):
                self.error(f"unconfirmed.{key}", "expected a nonempty reason")
            if key == "boot.check":
                if not check_omitted:
                    self.error(key, "must be omitted when listed in [unconfirmed]")
                continue
            if key not in self.claims:
                self.error(f"unconfirmed.{key}", "does not name a value")
                continue
            if key.startswith("usb.ports[") and key.endswith(".host_mode"):
                safe = "off"
            elif key in _SAFE_VALUES:
                safe = _SAFE_VALUES[key]
            else:
                self.error(f"unconfirmed.{key}", "has no safe default")
                continue
            if type(self.claims[key]) is not type(safe) or self.claims[key] != safe:
                self.error(key, f"must be {json.dumps(safe)} when unconfirmed")


def _check_platform(path, data, evidence, errors):
    checks = _Checks(path, errors)
    schema = data.get("schema")
    checks.fields(data, _PLATFORM_FIELDS_V2 if type(schema) is int and schema == 2 else _PLATFORM_FIELDS)
    checks.filename(data)
    checks.provenance(data, evidence)


def _check_boot(checks, boot, platform_id, unconfirmed, dtbs):
    variants = boot.get("variants")
    check = boot.get("check")
    if "variants" in boot:
        if not isinstance(variants, dict) or not variants:
            checks.error("boot.variants", "expected a nonempty table of variants")
        else:
            for name, variant in variants.items():
                key = f"boot.variants.{name}"
                if not _is_id(name):
                    checks.error(key, "expected a lower-case variant ID")
                checks.fields(variant, _VARIANT_FIELDS, key)
                dtb = checks.claims.get(f"{key}.dtb")
                if dtbs is not None and _dtb_name(dtb) and dtb[:-4] not in dtbs:
                    checks.error(f"{key}.dtb", f"{dtb!r} is absent from the ROCKNIX DTB facts")

            default = boot.get("default")
            if _is_id(default) and default not in variants:
                checks.error("boot.default", f"unknown variant {default!r}")
            if len(variants) > 1 and "check" not in boot:
                if not isinstance(unconfirmed, dict) or "boot.check" not in unconfirmed:
                    checks.error("boot.check", "multiple variants require a check or an [unconfirmed] reason")
            if len(variants) == 1 and "check" in boot:
                checks.error("boot.check", "must be omitted for a single variant")

    if isinstance(check, dict):
        for level in ("high", "low"):
            target = check.get(level)
            if isinstance(variants, dict) and _is_id(target) and target not in variants:
                checks.error(f"boot.check.{level}", f"unknown variant {target!r}")
        pin = check.get("pin")
        if _is_id(platform_id) and _text(pin) and pin not in _GPIO_PINS.get(platform_id, ()):
            checks.error("boot.check.pin", f"{pin!r} is not allowed on {platform_id}")


def _check_usb(checks, usb):
    ports = usb.get("ports")
    if not isinstance(ports, list):
        checks.error("usb.ports", "expected an array of port tables")
    elif not ports:
        checks.claims["usb.ports"] = ports
    else:
        for index, port in enumerate(ports):
            checks.fields(port, _USB_PORT_FIELDS, f"usb.ports[{index}]")


def _check_model(path, data, platform, evidence, dtbs, errors):
    checks = _Checks(path, errors)
    schema = data.get("schema")
    checks.fields(data, _MODEL_FIELDS_V2 if type(schema) is int and schema == 2 else _MODEL_FIELDS)
    checks.filename(data)
    platform_id = data.get("platform")
    if _is_id(platform_id):
        if platform is None:
            checks.error("platform", f"no usable platform profile for {platform_id!r}")
        elif platform.get("id") != platform_id:
            checks.error("platform", f"expected {platform_id!r}, found {platform.get('id')!r}")
        else:
            ram = data.get("ram")
            platform_ram = platform.get("ram")
            types = platform_ram.get("types") if isinstance(platform_ram, dict) else None
            if _strings(ram) and _strings(types):
                extra = sorted(set(ram) - set(types))
                if extra:
                    checks.error("ram", f"unsupported RAM types: {', '.join(extra)}")
    boot = data.get("boot")
    if isinstance(boot, dict):
        _check_boot(checks, boot, platform_id, data.get("unconfirmed"), dtbs)
    usb = data.get("usb")
    if isinstance(usb, dict) and "ports" in usb:
        _check_usb(checks, usb)
    checks.provenance(data, evidence, check_omitted=isinstance(boot, dict) and "check" not in boot)


_ATX = re.compile(r"^ {0,3}#{1,6}(?:[ \t]+(.*)|$)")
_SETEXT = re.compile(r"^ {0,3}(?:=+|-+)[ \t]*$")
_FENCE = re.compile(r"^ {0,3}(?P<marker>~{3,}|`{3,})(?P<rest>.*)$")
_PARAGRAPH = re.compile(r"^ {0,3}(?![#>]|[-+*][ \t]|\d+[.)][ \t])\S")
_INLINE = re.compile(
    r"(?P<ticks>`+)(?P<code>.+?)(?P=ticks)(?!`)"
    r"|!?\[(?P<label>[^\[\]]*)\](?:\((?:[^()]|\([^()]*\))*\)|\[[^\[\]]*\])"
    r"|<(?P<url>https?://[^ >]+)>"
    r"|</?[a-zA-Z][^>]*>"
    r"|(?<![\w\\])(?P<mark>_{1,3})(?=\S)(?P<emphasis>.+?)(?<=\S)(?P=mark)(?!\w)"
)


def _heading_text(title):
    def replace(match):
        if match["code"] is not None:
            return match["code"]
        return _heading_text(match["label"] or match["url"] or match["emphasis"] or "")

    return _INLINE.sub(replace, title)


def _heading_anchors(markdown):
    used = set()
    fence = previous = None
    in_comment = False
    for line in markdown.splitlines():
        boundary = _FENCE.match(line)
        if fence:
            if boundary and boundary["marker"].startswith(fence) and not boundary["rest"].strip():
                fence = None
            continue
        if in_comment:
            _, closer, line = line.partition("-->")
            if not closer:
                continue
            in_comment = False
        boundary = _FENCE.match(line)
        if boundary:
            fence, previous = boundary["marker"], None
            continue

        line = re.sub(r"<!--.*?-->", "", line)
        if "<!--" in line:
            line = line.partition("<!--")[0]
            in_comment = True

        heading = _ATX.fullmatch(line)
        if heading:
            title = re.sub(r"(?:^|[ \t]+)#+[ \t]*$", "", heading[1] or "")
        elif previous is not None and _SETEXT.fullmatch(line):
            title = previous
        else:
            previous = line if _PARAGRAPH.match(line) else None
            continue

        previous = None
        text = html.unescape(_heading_text(title)).strip().lower().replace(" ", "-")
        base = "".join(c for c in text if c in "-_" or c.isalnum()
                       or unicodedata.category(c).startswith("M"))
        slug = base
        number = 1
        while slug in used:
            slug = f"{base}-{number}"
            number += 1
        used.add(slug)
    return used


class _Evidence:
    def __init__(self, evidence_dir):
        self.ports = None if evidence_dir is None else Path(evidence_dir).parent
        self.anchors = {}

    def problem(self, reference):
        if not _text(reference):
            return "expected a source path"
        page, separator, fragment = reference.partition("#")
        relative = posixpath.normpath(page)
        if (not page or page.startswith("/") or any(c in page for c in "\\:\0")
                or relative in (".", "..") or relative.startswith("../")):
            return "expected a file path under ports/"
        if separator and (not fragment or "#" in fragment):
            return "expected a heading anchor after #"
        if self.ports is None:
            return None

        try:
            ports = self.ports.resolve()
            path = (ports / relative).resolve()
            if not path.is_relative_to(ports):
                return f"{page!r} resolves outside ports/"
            if not path.is_file():
                return f"source file {page!r} does not exist"
            if separator:
                if path not in self.anchors:
                    self.anchors[path] = _heading_anchors(path.read_text(encoding="utf-8-sig"))
                if unquote(fragment) not in self.anchors[path]:
                    return f"no heading #{fragment} in {page!r}"
        except (OSError, ValueError, RuntimeError) as error:
            return f"cannot check source {reference!r}: {error}"
        return None


def _read_toml(path, errors):
    try:
        if not path.is_file():
            raise OSError("not a regular file or does not exist")
        with path.open("rb") as stream:
            return tomllib.load(stream)
    except (OSError, ValueError, RecursionError) as error:
        errors.append(f"{path}: <file>: {error}")
        return None


def _read_facts(facts, errors):
    if facts is None:
        return None
    label = "<facts>" if isinstance(facts, dict) else facts
    try:
        data = facts
        if not isinstance(facts, dict):
            path = Path(facts)
            if not path.is_file():
                raise OSError("not a regular file or does not exist")
            data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError("expected a JSON object keyed by DTB stem")
        return data.keys()
    except (OSError, ValueError, RecursionError) as error:
        errors.append(f"{label}: <facts>: {error}")
        return None


def _profile_paths(directory, errors):
    try:
        return sorted(path for path in directory.iterdir() if path.suffix.lower() == ".toml")
    except FileNotFoundError:
        return []
    except OSError as error:
        errors.append(f"{directory}: <directory>: {error}")
        return []


def validate(root, evidence_dir=None, facts=None) -> list[str]:
    """Return diagnostics for a profile tree.

    Source paths are relative to the parent of evidence_dir. When supplied,
    facts is the decoded DTB inventory or its JSON file path.
    """
    root = Path(root)
    errors = []
    platform_paths = _profile_paths(root / "platforms", errors)
    model_paths = _profile_paths(root / "models", errors)
    if not platform_paths and not model_paths:
        return errors

    evidence = _Evidence(evidence_dir)
    dtbs = _read_facts(facts, errors)
    platforms = {}
    for path in platform_paths:
        data = _read_toml(path, errors)
        if data is not None:
            platforms[path.stem] = data
            _check_platform(path, data, evidence, errors)
    for path in model_paths:
        data = _read_toml(path, errors)
        if data is not None:
            platform_id = data.get("platform")
            platform = platforms.get(platform_id) if _is_id(platform_id) else None
            _check_model(path, data, platform, evidence, dtbs, errors)
    return errors
