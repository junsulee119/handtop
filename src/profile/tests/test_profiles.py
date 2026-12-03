import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from handtop_profile import Profile, ProfileError, load, load_files, models, read_identity
from handtop_profile.validate import FACTS_NAME, validate

REPO = Path(__file__).resolve().parents[3]
COMMAND = REPO / "overlay/usr/local/bin/handtop-profile"
CHECK = REPO / "tools/profiles/check.py"
MODEL = "models/rg35xx-h.toml"
PLATFORM = "platforms/h700.toml"
LABWC = Path("overlay/etc/xdg/labwc/rc.xml")
KANSHI = Path("overlay/etc/xdg/kanshi/config")

SCHEMA2_FIELDS = [
    (PLATFORM, "display.internal_output", 'internal_output = "DSI-1"', "nonempty string"),
    (PLATFORM, "leds.power", 'power = "power"', "nonempty LED function"),
    (PLATFORM, "leds.status", 'status = "status"', "nonempty LED function"),
    (MODEL, "outputs.rgb_leds", "rgb_leds = false", "expected a boolean"),
]


@pytest.fixture
def root(tmp_path, monkeypatch):
    ports = tmp_path / "ports"
    shutil.copytree(Path(__file__).with_name("fixtures") / "ports", ports)
    identity = tmp_path / "model"
    identity.write_bytes(b"\xef\xbb\xbfmodel=rg35xx-h\r\nram=DDR3\r\n# comment=ignored\r\nignored\r\n")
    monkeypatch.setenv("HANDTOP_MODEL_FILE", str(identity))
    monkeypatch.setenv("HANDTOP_PROFILE_ROOT", str(ports / "profiles"))
    return ports / "profiles"


def replace(path, old, new):
    content = path.read_text(encoding="utf-8")
    assert content.count(old) == 1, old
    path.write_text(content.replace(old, new), encoding="utf-8")


@pytest.fixture
def schema2(root):
    for profile in (PLATFORM, MODEL):
        replace(root / profile, "schema = 1", "schema = 2")
    replace(root / PLATFORM, "[sources]", '[display]\ninternal_output = "DSI-1"\n\n'
            '[leds]\npower = "power"\nstatus = "status"\n\n[sources]')
    replace(root / MODEL, "\n[radios]", "rgb_leds = false\n\n[radios]")
    for profile, field, _, _ in SCHEMA2_FIELDS:
        replace(root / profile, "[sources]", f'[sources]\n"{field}" = "evidence/h700.md"')
    return root


def problems(root):
    evidence = root.parent / "evidence"
    return validate(root, evidence, evidence / FACTS_NAME)


def rejected(root, capsys, key, message):
    errors = problems(root)
    assert any(f": {key}: " in error and message in error for error in errors), errors
    assert load() is None
    log = capsys.readouterr().err.splitlines()
    assert len(log) == 1 and message in log[0]


def run(script, cwd, *args):
    return subprocess.run(
        [sys.executable, str(script), *args], cwd=cwd, capture_output=True,
        text=True, check=False, timeout=10,
    )


def without_check(path):
    content = path.read_text(encoding="utf-8")
    start = content.index("[boot.check]")
    end = content.index("[input]", start)
    remaining = content[:start] + content[end:]
    path.write_text(
        "".join(line for line in remaining.splitlines(keepends=True)
                if not line.startswith('"boot.check.')),
        encoding="utf-8",
    )


def test_profile_and_identity(root, tmp_path, monkeypatch):
    assert read_identity() == {"model": "rg35xx-h", "ram": "DDR3"}
    identity = tmp_path / "identity-override"
    identity.write_bytes(b" model = rg35xx-h \r\nempty=\r\nodd=a=b\r\n=ignored\r\n")
    assert read_identity(identity) == {"model": "rg35xx-h", "empty": "", "odd": "a=b"}
    assert problems(root) == []
    evidence = root.parent / "evidence"
    facts = json.loads((evidence / FACTS_NAME).read_text(encoding="utf-8"))
    assert validate(root, evidence, facts) == []

    profile = load()
    assert profile.id == "rg35xx-h"
    assert profile.platform_id == "h700"
    assert profile.model["ram"] == ["DDR4", "DDR3"]
    assert profile.get("display.width") == 640
    assert profile.get("platform") == "h700"
    assert profile.get("platform.gamepad.device_name") == "H700 Gamepad"
    assert profile.get("input.lid", "missing") is False
    assert profile.get("display.width.invalid", "missing") == "missing"
    assert profile.get("boot.variants.rev6") == {"dtb": "sun50i-h700-anbernic-rg35xx-h-rev6-panel.dtb"}
    for key in ("sources", "unconfirmed", "platform.sources", "platform.unconfirmed.input.lid"):
        assert profile.get(key, "missing") == "missing"
    assert profile.unconfirmed() == {"usb.ports[1].host_mode": "Host mode on the OTG port needs a test."}

    monkeypatch.setenv("HANDTOP_PROFILE_ROOT", str(tmp_path / "absent"))
    monkeypatch.setenv("HANDTOP_MODEL_FILE", str(tmp_path / "absent"))
    assert load("rg35xx-h", root).model == profile.model
    assert load_files(root / MODEL, root / PLATFORM).platform == profile.platform


def test_schema2_profile(schema2):
    assert problems(schema2) == []
    profile = load()
    assert profile.platform["schema"] == profile.model["schema"] == 2
    assert profile.get("platform.display.internal_output") == "DSI-1"
    assert profile.get("platform.leds") == {"power": "power", "status": "status"}
    assert profile.get("outputs.rgb_leds") is False


@pytest.mark.parametrize("legacy_layer", (PLATFORM, MODEL))
def test_mixed_profile_schemas(schema2, legacy_layer):
    fixture = Path(__file__).with_name("fixtures") / "ports/profiles" / legacy_layer
    shutil.copyfile(fixture, schema2 / legacy_layer)
    assert problems(schema2) == []
    profile = load()
    expected = (1, 2) if legacy_layer == PLATFORM else (2, 1)
    assert (profile.platform["schema"], profile.model["schema"]) == expected


@pytest.mark.parametrize("profile, field, declaration, type_message", SCHEMA2_FIELDS)
@pytest.mark.parametrize("mutation", ("missing", "type", "source", "duplicate source", "missing evidence"))
def test_schema2_key_rules(schema2, capsys, profile, field, declaration, type_message, mutation):
    path = schema2 / profile
    source = f'"{field}" = "evidence/h700.md"\n'
    if mutation == "missing":
        replace(path, declaration + "\n", "")
        rejected(schema2, capsys, field, "missing required key")
    elif mutation == "type":
        replace(path, declaration, f"{declaration.split()[0]} = 123")
        rejected(schema2, capsys, field, type_message)
    elif mutation == "source":
        replace(path, source, "")
        rejected(schema2, capsys, field, "missing from [sources]")
    elif mutation == "duplicate source":
        content = path.read_text(encoding="utf-8")
        if "[unconfirmed]" not in content:
            content += "\n[unconfirmed]\n"
        path.write_text(content, encoding="utf-8")
        replace(path, "[unconfirmed]", f'[unconfirmed]\n"{field}" = "Needs confirmation."')
        rejected(schema2, capsys, field, "listed in both")
    else:
        replace(path, source, source.replace("evidence/h700.md", "evidence/missing.md"))
        rejected(schema2, capsys, f"sources.{field}", "does not exist")


@pytest.mark.parametrize(("profile", "field"), [
    (PLATFORM, "display"), (PLATFORM, "leds"), (MODEL, "outputs.rgb_leds"),
])
def test_schema1_rejects_new_keys(schema2, capsys, profile, field):
    replace(schema2 / profile, "schema = 2", "schema = 1")
    rejected(schema2, capsys, field, "unknown key")


@pytest.mark.parametrize(("declaration", "value", "field", "message"), [
    ('internal_output = "DSI-1"', '""', "display.internal_output", "nonempty string"),
    ('power = "power"', '"green:power"', "leds.power", "LED function"),
    ('status = "status"', '"leds/status"', "leds.status", "LED function"),
])
def test_schema2_rejects_empty_output_and_non_function_led_names(
    schema2, capsys, declaration, value, field, message,
):
    replace(schema2 / PLATFORM, declaration, f"{declaration.split()[0]} = {value}")
    rejected(schema2, capsys, field, message)


@pytest.mark.parametrize(("model", "rgb_leds"), [
    ("rg35xx-h", False), ("rg35xx-sp", False), ("rg40xx-v", True), ("rgcubexx", True),
])
def test_shipped_schema2_profiles(model, rgb_leds):
    profile = load(model, REPO / "ports/profiles")
    assert profile.platform["schema"] == profile.model["schema"] == 2
    assert profile.get("platform.display.internal_output") == "DSI-1"
    assert profile.get("platform.leds") == {"power": "power", "status": "status"}
    assert profile.get("outputs.rgb_leds") is rgb_leds


def test_read_only_retries(root):
    original = load().model
    replace(root / MODEL, 'pull = "up"', 'pull = "none"')
    assert load().get("boot.check.pull") == "none"
    replace(root / MODEL, 'pull = "none"', 'pull = "up"')
    assert load().model == original


def test_unconfirmed_prefix():
    profile = Profile({"id": "model", "unconfirmed": {"input.lid": "model reason"}},
                      {"id": "platform", "unconfirmed": {"input.lid": "platform reason"}})
    assert profile.unconfirmed() == {"input.lid": "model reason", "platform.input.lid": "platform reason"}


@pytest.mark.parametrize(("origin", "old", "new", "key", "message"), [
    (PLATFORM, "schema = 1", "schema = 3", "schema", "expected schema 1 or 2"),
    (PLATFORM, "schema = 1", "schema = 2.0", "schema", "expected schema 1 or 2"),
    (MODEL, "schema = 1", "schema = true", "schema", "expected schema 1 or 2"),
    (MODEL, 'id = "rg35xx-h"', 'id = "RG35XX-H"', "id", "lower-case ID"),
    (MODEL, 'id = "rg35xx-h"', 'id = "rg35xx-pro"', "id", "filename must be"),
    (PLATFORM, 'id = "h700"', 'id = "other"', "id", "filename must be"),
    (MODEL, 'name = "Fixture RG35XX H"', 'name = ""', "name", "nonempty string"),
    (PLATFORM, '[kernel]', 'extra = "wrong"\n[kernel]', "extra", "unknown key"),
    (PLATFORM, '[kernel]', '[kernel]\nmodules = "wrong"', "kernel.modules", "unknown key"),
    (PLATFORM, 'pmic = "axp717"\n', '', "power.pmic", "missing required key"),
    (PLATFORM, 'decoder = "cedrus"', 'decoder = 1', "video.decoder", "nonempty string"),
    (PLATFORM, 'options = ["joypad", "handtop"]', 'options = [true]', "recovery.options", "array of strings"),
    (PLATFORM, 'types = ["DDR4", "DDR3"]', 'types = []', "ram.types", "nonempty array"),
    (MODEL, 'platform = "h700"', 'platform = []', "platform", "lower-case ID"),
    (MODEL, 'platform = "h700"', 'platform = "absent"', "platform", "no usable platform"),
    (MODEL, 'ram = ["DDR4", "DDR3"]', 'ram = ["DDR4", "DDR5"]', "ram", "unsupported RAM types: DDR5"),
    (MODEL, 'ram = ["DDR4", "DDR3"]', 'ram = [4]', "ram", "nonempty array"),
    (MODEL, '[display]', '[display]\nwidht = 640', "display.widht", "unknown key"),
    (MODEL, 'width = 640\n', '', "display.width", "missing required key"),
    (MODEL, 'width = 640', 'width = true', "display.width", "positive integer"),
    (MODEL, 'height = 480', 'height = 0', "display.height", "positive integer"),
    (MODEL, 'rotation = 0', 'rotation = 360', "display.rotation", "0, 90, 180 or 270"),
    (MODEL, 'rotation = 0', 'rotation = 0.0', "display.rotation", "0, 90, 180 or 270"),
    (MODEL, 'size_mm = [70, 53]', 'size_mm = [70]', "display.size_mm", "two positive integers"),
    (MODEL, 'size_mm = [70, 53]', 'size_mm = [70, -1]', "display.size_mm", "two positive integers"),
    (MODEL, 'sticks = 2', 'sticks = 3', "input.sticks", "0, 1 or 2"),
    (MODEL, 'l3_r3 = true', 'l3_r3 = 1', "input.l3_r3", "expected a boolean"),
    (MODEL, 'leds = ["power", "status"]', 'leds = ["power", 1]', "outputs.leds", "array of strings"),
    (MODEL, '[radios]', '[radios]\nwlan = 1', "radios.wlan", "unknown key"),
    (MODEL, 'default = "regular"', 'default = "other"', "boot.default", "unknown variant"),
    (MODEL, '[boot.variants.regular]', '[boot.variants."../regular"]',
     "boot.variants.../regular", "lower-case variant ID"),
    (MODEL, '[boot.variants.regular]', '[boot.variants.regular]\nrotation = 90',
     "boot.variants.regular.rotation", "unknown key"),
    (MODEL, 'dtb = "sun50i-h700-anbernic-rg35xx-h.dtb"', 'dtb = "../rg35xx-h.dtb"',
     "boot.variants.regular.dtb", ".dtb filename"),
    (MODEL, 'dtb = "sun50i-h700-anbernic-rg35xx-h.dtb"', 'dtb = "absent.dtb"',
     "boot.variants.regular.dtb", "absent from the ROCKNIX DTB facts"),
    (MODEL, 'kind = "gpio"', 'kind = "script"', "boot.check.kind", 'expected "gpio"'),
    (MODEL, 'pin = "PE6"', 'pin = "PE7"', "boot.check.pin", "not allowed on h700"),
    (MODEL, 'pull = "up"', 'pull = "down"', "boot.check.pull", 'expected "up" or "none"'),
    (MODEL, 'high = "regular"', 'high = "other"', "boot.check.high", "unknown variant"),
    (MODEL, 'low = "rev6"', 'low = "other"', "boot.check.low", "unknown variant"),
    (MODEL, '{ name = "left", role = "host", host_mode = "on" }', '1',
     "usb.ports[0]", "expected a table"),
    (MODEL, 'name = "left"', 'port = "left"', "usb.ports[0].port", "unknown key"),
    (MODEL, 'role = "host"', 'role = "device"', "usb.ports[0].role", 'expected "host" or "otg"'),
    (MODEL, 'host_mode = "on"', 'host_mode = true', "usb.ports[0].host_mode", 'expected "on" or "off"'),
    (MODEL, '"display.width" = "evidence/rg35xx-h.md#from-the-device-tree"\n', '',
     "display.width", "missing from [sources] and [unconfirmed]"),
    (MODEL, '[unconfirmed]', '[unconfirmed]\n"input.lid" = "needs test"',
     "input.lid", "listed in both"),
    (MODEL, '[sources]', '[sources]\nid = "evidence/h700.md"',
     "sources.id", "does not name a value"),
    (MODEL, '"usb.ports[0].name"', '"usb.ports[*].name"', "sources.usb.ports[*].name", "does not name a value"),
    (MODEL, '"usb.ports[0].role"', '"usb.ports[00].role"', "sources.usb.ports[00].role", "does not name a value"),
    (MODEL, '"usb.ports[0].name"', '"usb.ports.0.name"', "sources.usb.ports.0.name", "does not name a value"),
    (MODEL, '"usb.ports[1].host_mode"', '"usb.ports[2].host_mode"',
     "unconfirmed.usb.ports[2].host_mode", "does not name a value"),
    (PLATFORM, '"recovery.options" = "evidence/h700.md"', '"recovery.options" = false',
     "sources.recovery.options", "expected a source path"),
    (PLATFORM, '"recovery.options" = "evidence/h700.md"', '"recovery.options" = "../outside.md"',
     "sources.recovery.options", "file path under ports"),
    (PLATFORM, '"recovery.options" = "evidence/h700.md"', '"recovery.options" = "https://example.com/"',
     "sources.recovery.options", "file path under ports"),
    (PLATFORM, '"recovery.options" = "evidence/h700.md"', '"recovery.options" = "evidence/absent.md"',
     "sources.recovery.options", "does not exist"),
    (PLATFORM, '#ram-type"', '#absent"', "sources.ram.types", "no heading #absent"),
    (MODEL, '"Host mode on the OTG port needs a test."', 'true',
     "unconfirmed.usb.ports[1].host_mode", "expected a nonempty reason"),
    (MODEL, '[unconfirmed]', '[unconfirmed]\n"display.width" = "needs test"',
     "unconfirmed.display.width", "no safe default"),
    (MODEL, 'host_mode = "off"', 'host_mode = "on"', "usb.ports[1].host_mode", 'must be "off"'),
    (MODEL, '[unconfirmed]', '[unconfirmed]\n"boot.check" = "needs test"',
     "boot.check", "must be omitted when listed"),
], ids=lambda value: str(value).replace("\n", "")[:48])
def test_rule_violations(root, capsys, origin, old, new, key, message):
    replace(root / origin, old, new)
    rejected(root, capsys, key, message)


@pytest.mark.parametrize(("key", "before", "safe"), [
    ("input.sticks", "sticks = 2", "sticks = 0"),
    ("input.l3_r3", "l3_r3 = true", "l3_r3 = false"),
    ("input.lid", "lid = true", "lid = false"),
    ("outputs.motor", "motor = true", "motor = false"),
    ("outputs.leds", 'leds = ["power", "status"]', "leds = []"),
])
def test_each_safe_value(root, capsys, key, before, safe):
    if key == "input.lid":
        replace(root / MODEL, safe, before)
    replace(root / MODEL, f'"{key}" = "evidence/rg35xx-h.md#from-the-device-tree"\n', "")
    replace(root / MODEL, "[unconfirmed]", f'[unconfirmed]\n"{key}" = "needs test"')
    rejected(root, capsys, key, "when unconfirmed")
    replace(root / MODEL, before, safe)
    assert problems(root) == []
    assert load().unconfirmed()[key] == "needs test"


def test_optional_boot_check(root, capsys):
    without_check(root / MODEL)
    rejected(root, capsys, "boot.check", "multiple variants require a check")
    replace(root / MODEL, "[unconfirmed]", '[unconfirmed]\n"boot.check" = "needs a panel test"')
    assert problems(root) == []
    profile = load()
    assert profile.get("boot.check") is None
    assert profile.get("boot.default") == "regular"
    assert profile.unconfirmed()["boot.check"] == "needs a panel test"


def test_one_variant_needs_no_check(root, capsys):
    replace(root / MODEL,
            '[boot.variants.rev6]\ndtb = "sun50i-h700-anbernic-rg35xx-h-rev6-panel.dtb"\n\n', "")
    replace(root / MODEL, '"boot.variants.rev6.dtb" = "evidence/rg35xx-h.md#from-the-device-tree"\n', "")
    replace(root / MODEL, 'low = "rev6"', 'low = "regular"')
    rejected(root, capsys, "boot.check", "must be omitted for a single variant")
    without_check(root / MODEL)
    assert problems(root) == []
    assert load().get("boot.check") is None


def test_heading_links(root, capsys):
    page = root.parent / "evidence/anchors.md"
    page.write_text(
        "## This'll be an _Example_ about [letter](https://example.com) Θ! ###\n"
        "## Use `_a_`  now!\n"
        "### Repeated heading\n"
        "### Repeated heading-1\n"
        "### Repeated heading\n"
        "Setext title\n============\n"
        "~~~markdown\n## Fake heading\n<!-- literal in the fence\n~~~\n"
        "<!--\n## Commented-out heading\n-->\n"
        "## After the fence\n",
        encoding="utf-8",
    )
    good = ("thisll-be-an-example-about-letter-%CE%B8", "use-_a_--now",
            "repeated-heading-2", "setext-title", "after-the-fence")
    original = '"recovery.options" = "evidence/h700.md"'
    for anchor in good:
        link = f'"recovery.options" = "evidence/anchors.md#{anchor}"'
        replace(root / PLATFORM, original, link)
        assert problems(root) == []
        original = link
    replace(root / PLATFORM, original, '"recovery.options" = "evidence/anchors.md#fake-heading"')
    rejected(root, capsys, "sources.recovery.options", "no heading #fake-heading")


def test_source_path_symlink_outside_ports(root, tmp_path, capsys):
    outside = tmp_path / "outside.md"
    outside.write_text("## Outside", encoding="utf-8")
    try:
        (root.parent / "evidence/link.md").symlink_to(outside)
    except OSError as error:
        pytest.skip(f"symlinks unavailable: {error}")
    replace(root / PLATFORM, '"recovery.options" = "evidence/h700.md"',
            '"recovery.options" = "evidence/link.md#outside"')
    rejected(root, capsys, "sources.recovery.options", "resolves outside ports/")


def test_sources_may_point_elsewhere_in_ports(root):
    (root.parent / "P2-spec.md").write_text("# Specification\n", encoding="utf-8")
    replace(root / PLATFORM, '"recovery.options" = "evidence/h700.md"',
            '"recovery.options" = "P2-spec.md#specification"')
    assert problems(root) == []


@pytest.mark.parametrize("target", [PLATFORM, MODEL])
@pytest.mark.parametrize("broken", [None, b"", b"unclosed = [", b"\xff"])
def test_file_failures(root, capsys, target, broken):
    path = root / target
    if broken is None:
        path.unlink()
    else:
        path.write_bytes(broken)
    if broken is None and target == MODEL:
        assert load() is None
        assert str(path.name) in capsys.readouterr().err
    elif broken is None:
        rejected(root, capsys, "platform", "no usable platform")
    else:
        key = "schema" if broken == b"" else "<file>"
        rejected(root, capsys, key, "")
    with pytest.raises(ProfileError):
        load_files(root / MODEL, root / PLATFORM)


def test_load_files_reports_both_files(root):
    replace(root / PLATFORM, 'pmic = "axp717"', 'pmic = false')
    replace(root / MODEL, "height = 480", 'height = "short"')
    with pytest.raises(ProfileError) as caught:
        load_files(root / MODEL, root / PLATFORM)
    assert "h700.toml: power.pmic:" in str(caught.value)
    assert "rg35xx-h.toml: display.height:" in str(caught.value)


@pytest.mark.parametrize(("content", "diagnostic"), [
    (None, "not a regular file"),
    ("[]", "expected a JSON object keyed by DTB stem"),
    ("{", "Expecting property name"),
])
def test_bad_facts(root, capsys, content, diagnostic):
    facts = root.parent / "evidence" / FACTS_NAME
    if content is None:
        facts.unlink()
    else:
        facts.write_text(content, encoding="utf-8")
    rejected(root, capsys, "<facts>", diagnostic)


def test_installed_layout(root, tmp_path, capsys):
    installed = tmp_path / "usr/local/share/handtop/profiles"
    shutil.copytree(root, installed)
    assert load(root=installed).id == "rg35xx-h"
    replace(installed / MODEL, 'pin = "PE6"', 'pin = "PE7"')
    assert load(root=installed) is None
    assert "not allowed on h700" in capsys.readouterr().err


@pytest.mark.parametrize(("content", "diagnostic"), [
    (None, "cannot read"),
    (b"\xff", "cannot read"),
    (b"", "no model= value"),
    (b"ram=DDR4\r\n", "no model= value"),
    (b"model=rg-missing\r\n", "rg-missing.toml"),
    (b"model=../../rg35xx-h\r\n", "invalid model ID"),
])
def test_identity_failure(root, tmp_path, monkeypatch, capsys, content, diagnostic):
    identity = tmp_path / "other-model"
    if content is not None:
        identity.write_bytes(content)
    monkeypatch.setenv("HANDTOP_MODEL_FILE", str(identity))
    assert load() is None
    log = capsys.readouterr()
    assert log.out == ""
    assert len(log.err.splitlines()) == 1 and diagnostic in log.err


def test_unreadable_files(root, tmp_path, monkeypatch, capsys):
    read_text = Path.read_text
    open_file = Path.open

    def no_identity(self, *args, **kwargs):
        if self == tmp_path / "model":
            raise PermissionError("unreadable identity")
        return read_text(self, *args, **kwargs)

    def no_platform(self, *args, **kwargs):
        if self == root / PLATFORM:
            raise PermissionError("unreadable platform")
        return open_file(self, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", no_identity)
    monkeypatch.setattr(Path, "open", no_platform)
    assert read_identity() is None
    assert load() is None
    assert "cannot read" in capsys.readouterr().err
    assert load("rg35xx-h") is None
    assert "unreadable platform" in capsys.readouterr().err


def test_system_log_fallback(root, monkeypatch):
    messages = []

    class Syslog:
        LOG_ERR = 3

        def syslog(self, priority, text):
            messages.append((priority, text))

    monkeypatch.setitem(sys.modules, "syslog", Syslog())
    monkeypatch.setattr(sys, "stderr", None)
    assert load("absent") is None
    assert len(messages) == 1 and "absent.toml" in messages[0][1]


def test_models_sorted_and_filtered(root):
    cube = root / "models/rgcubexx.toml"
    shutil.copyfile(root / MODEL, cube)
    without_check(cube)
    replace(cube, 'id = "rg35xx-h"', 'id = "rgcubexx"')
    replace(cube, '"sun50i-h700-anbernic-rg35xx-h.dtb"', '"sun50i-h700-anbernic-rgcubexx.dtb"')
    replace(cube, '[boot.variants.rev6]\ndtb = "sun50i-h700-anbernic-rg35xx-h-rev6-panel.dtb"\n\n', "")
    replace(cube, '"boot.variants.rev6.dtb" = "evidence/rg35xx-h.md#from-the-device-tree"\n', "")
    assert models() == ["rg35xx-h", "rgcubexx"]
    assert models(platform="h700") == ["rg35xx-h", "rgcubexx"]
    assert models(platform="unknown") == []
    cube.write_text("schema = 99\n", encoding="utf-8")
    assert models() == ["rg35xx-h"]


@pytest.mark.parametrize(("args", "expected"), [
    (("model",), "rg35xx-h\n"),
    (("get", "display.width"), "640\n"),
    (("get", "input.lid"), "false\n"),
    (("get", "platform.gamepad.device_name"), "H700 Gamepad\n"),
    (("get", "boot.variants"), "regular\nrev6\n"),
    (("get", "ram"), "DDR4\nDDR3\n"),
    (("models", "--platform", "h700"), "rg35xx-h\n"),
])
def test_cli_output(root, tmp_path, args, expected):
    result = run(COMMAND, tmp_path, *args)
    assert (result.returncode, result.stdout, result.stderr) == (0, expected, "")


def test_cli_array_of_tables(root, tmp_path):
    result = run(COMMAND, tmp_path, "get", "usb.ports")
    assert result.returncode == 0 and result.stderr == ""
    assert [json.loads(line) for line in result.stdout.splitlines()] == [
        {"name": "left", "role": "host", "host_mode": "on"},
        {"name": "right", "role": "otg", "host_mode": "off"},
    ]


@pytest.mark.parametrize(("args", "status"), [
    ((), 2),
    (("get",), 2),
    (("--model", "rg35xx-h", "models"), 2),
    (("model", "--platform", "h700"), 2),
    (("get", "unconfirmed"), 3),
    (("get", "platform.sources"), 3),
    (("get", "absent"), 3),
    (("--model", "absent", "model"), 3),
    (("models", "--platform", "absent"), 3),
])
def test_cli_errors(root, tmp_path, args, status):
    result = run(COMMAND, tmp_path, *args)
    assert result.returncode == status and result.stdout == "" and result.stderr


def test_cli_overrides(root, tmp_path, monkeypatch):
    monkeypatch.setenv("HANDTOP_PROFILE_ROOT", str(tmp_path / "absent"))
    monkeypatch.setenv("HANDTOP_MODEL_FILE", str(tmp_path / "absent"))
    result = run(COMMAND, tmp_path, "--root", str(root), "--model", "rg35xx-h", "get", "boot.default")
    assert (result.returncode, result.stdout, result.stderr) == (0, "regular\n", "")


def test_validator_command(root, tmp_path):
    empty = run(CHECK, tmp_path, "--root", str(tmp_path / "absent"))
    assert empty.returncode == 0 and "No profiles found" in empty.stdout and empty.stderr == ""
    valid = run(CHECK, tmp_path, "--root", str(root))
    assert valid.returncode == 0 and "Profiles valid." in valid.stdout and valid.stderr == ""

    replace(root / MODEL, 'dtb = "sun50i-h700-anbernic-rg35xx-h.dtb"', 'dtb = "absent.dtb"')
    invalid = run(CHECK, tmp_path, "--root", str(root))
    assert invalid.returncode == 1
    assert "rg35xx-h.toml: boot.variants.regular.dtb: 'absent.dtb' is absent" in invalid.stderr


@pytest.fixture
def validator_repo(schema2, tmp_path):
    repo = tmp_path / "validator"
    for relative in (LABWC, KANSHI, CHECK.relative_to(REPO)):
        dest = repo / relative
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(REPO / relative, dest)
    shutil.copytree(REPO / "src/profile/handtop_profile", repo / "src/profile/handtop_profile",
                    ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copytree(schema2.parent, repo / "ports")
    return repo


def test_config_check_uses_the_profile_name(validator_repo, monkeypatch):
    monkeypatch.setenv("HANDTOP_INTERNAL_OUTPUT", "HEADLESS-1")
    repo = validator_repo
    platform = repo / "ports/profiles" / PLATFORM
    replace(platform, 'internal_output = "DSI-1"', 'internal_output = "eDP-2"')
    labwc = repo / LABWC
    labwc.write_text(labwc.read_text(encoding="utf-8").replace('output="DSI-1"', 'output="eDP-2"'),
                     encoding="utf-8")
    kanshi = repo / KANSHI
    kanshi.write_text(kanshi.read_text(encoding="utf-8").replace("output DSI-1", 'output "eDP-2"'),
                      encoding="utf-8")
    result = run(repo / CHECK.relative_to(REPO), repo)
    assert (result.returncode, result.stdout, result.stderr) == (0, "Profiles valid.\n", "")


@pytest.mark.parametrize(("config", "old", "new", "diagnostic"), [
    (LABWC, 'output="DSI-1" /></windowRule>\n    <!-- Small',
     'output="DP-2" /></windowRule>\n    <!-- Small', "MoveToOutput"),
    (KANSHI, "output DSI-1 enable scale 1 position 0,0",
     'output "LVDS-1" enable scale 1 position 0,0', "handheld"),
    (KANSHI, "output DSI-1 enable scale 1 position 1920,0",
     "output HDMI-A-2 enable scale 1 position 1920,0", "docked"),
    (KANSHI, "output * enable scale 1", "output DSI-8 enable scale 1", "fallback"),
])
def test_config_check_rejects_a_single_wrong_directive(validator_repo, config, old, new, diagnostic):
    repo = validator_repo
    replace(repo / config, old, new)
    result = run(repo / CHECK.relative_to(REPO), repo)
    assert result.returncode == 1
    assert str(config) in result.stderr
    assert diagnostic in result.stderr and "expected 'DSI-1'" in result.stderr


@pytest.mark.parametrize("config", (LABWC, KANSHI))
def test_config_check_reports_unreadable_config(validator_repo, config):
    repo = validator_repo
    (repo / config).unlink()
    result = run(repo / CHECK.relative_to(REPO), repo)
    assert result.returncode == 1 and str(config) in result.stderr
