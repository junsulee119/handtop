import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from handtop_profile import display

REPO = Path(__file__).resolve().parents[3]


@pytest.fixture(autouse=True)
def device(tmp_path, monkeypatch):
    identity = tmp_path / "model"
    identity.write_bytes(b"model=rg35xx-h\r\nram=DDR4\r\n")
    monkeypatch.setenv("HANDTOP_MODEL_FILE", str(identity))
    monkeypatch.setenv("HANDTOP_PROFILE_ROOT", str(REPO / "ports/profiles"))
    monkeypatch.delenv("HANDTOP_INTERNAL_OUTPUT", raising=False)
    monkeypatch.setenv("HANDTOP_SYSFS_ROOT", str(tmp_path / "sys"))
    monkeypatch.setattr(display, "_fallback_logged", False)
    return identity


@pytest.fixture
def profile_root(tmp_path, monkeypatch):
    root = tmp_path / "profiles"
    shutil.copytree(REPO / "ports/profiles", root)
    monkeypatch.setenv("HANDTOP_PROFILE_ROOT", str(root))
    return root


def mode(width, height, **flags):
    return {"width": width, "height": height, **flags}


def output(name, *modes, enabled=True):
    return {"name": name, "enabled": enabled, "modes": list(modes)}


def test_rg35xx_h_defaults(tmp_path, capsys):
    leds = tmp_path / "sys/class/leds"
    leds.mkdir(parents=True)
    for name in ("green:power", "red:status"):
        (leds / name).mkdir()
    assert display.internal_output() == "DSI-1"
    assert display.has_sticks() is True
    assert display.internal_size([output("DSI-1", mode(640, 480, current=True))]) == (640, 480)
    assert display.led_path("power") == str(leds / "green:power")
    assert display.led_path("status") == str(leds / "red:status")
    assert capsys.readouterr().err == ""


def test_internal_output_uses_platform_name(profile_root, capsys):
    path = profile_root / "platforms/h700.toml"
    content = path.read_text(encoding="utf-8").replace('internal_output = "DSI-1"',
                                                       'internal_output = "eDP-2"')
    path.write_text(content, encoding="utf-8")
    assert display.internal_output() == "eDP-2"
    assert display.internal_size([output("eDP-2", mode(800, 600, current=True))]) == (800, 600)
    assert capsys.readouterr().err == ""


def test_output_override_works_without_profile(device, monkeypatch, capsys):
    device.unlink()
    monkeypatch.setenv("HANDTOP_INTERNAL_OUTPUT", "HEADLESS-1")
    outputs = [output("DSI-1", mode(640, 480, current=True)),
               output("HEADLESS-1", mode(720, 720, current=True))]
    assert display.internal_output() == "HEADLESS-1"
    assert display.internal_size(outputs) == (720, 720)
    assert capsys.readouterr().err == ""


@pytest.mark.parametrize("enabled", (True, False))
def test_current_mode_wins_over_profile_and_preferred(enabled, monkeypatch, capsys):
    def unexpected_query(*args, **kwargs):
        pytest.fail("A supplied list must bypass wlr-randr")

    monkeypatch.setattr(display.subprocess, "run", unexpected_query)
    outputs = [
        output("HDMI-A-1", mode(1920, 1080, current=True)),
        output("DSI-1", mode(640, 480, preferred=True), mode(800, 600, current=True),
               enabled=enabled),
    ]
    assert display.internal_size(outputs) == (800, 600)
    assert capsys.readouterr().err == ""


def test_internal_size_reads_live_json(monkeypatch, capsys):
    def run(command, **options):
        assert command == ["wlr-randr", "--json"]
        assert options["timeout"] > 0 and options["check"] and options["capture_output"]
        return subprocess.CompletedProcess(
            command, 0, stdout=json.dumps([output("DSI-1", mode(800, 600, current=True))]).encode(),
        )

    monkeypatch.setattr(display.subprocess, "run", run)
    assert display.internal_size() == (800, 600)
    assert capsys.readouterr().err == ""


@pytest.mark.parametrize("failure", [
    FileNotFoundError("wlr-randr"), subprocess.TimeoutExpired("wlr-randr", 5),
    subprocess.CalledProcessError(1, "wlr-randr"), b"{", b"\xff", b"{}",
])
def test_internal_size_falls_back_when_query_fails(failure, device, monkeypatch, capsys):
    device.write_text("model=rgcubexx\n", encoding="utf-8")
    monkeypatch.setenv("HANDTOP_INTERNAL_OUTPUT", "HEADLESS-1")

    def run(command, **options):
        if isinstance(failure, Exception):
            raise failure
        return subprocess.CompletedProcess(command, 0, stdout=failure)

    monkeypatch.setattr(display.subprocess, "run", run)
    assert display.internal_size() == (720, 720)
    assert display.internal_size() == (720, 720)
    (line,) = capsys.readouterr().err.splitlines()
    assert "HEADLESS-1" in line and "720x720" in line


@pytest.mark.parametrize("outputs", [
    [], {}, [None, {"name": "DSI-1", "modes": None}],
    [output("HDMI-A-1", mode(1920, 1080, current=True))],
    [output("DSI-1", mode(800, 600, preferred=True), enabled=False)],
    [output("DSI-1", [], mode(True, 720, current=True), mode(720, -1, current=True),
            mode("720", 720, current=True), mode(720, 720, current="true"))],
])
def test_internal_size_falls_back_without_a_usable_mode(outputs, device, capsys):
    device.write_text("model=rgcubexx\n", encoding="utf-8")
    assert display.internal_size(outputs) == (720, 720)
    assert "using 720x720" in capsys.readouterr().err


@pytest.mark.parametrize(("model", "sticks"), [
    ("rg35xx-h", 2), ("rg35xx-sp", 0), ("rg40xx-v", 1), ("rgcubexx", 2),
])
def test_stick_count_reads_model(device, capsys, model, sticks):
    device.write_text(f"model={model}\n", encoding="utf-8")
    assert display.stick_count() == sticks
    assert display.has_sticks() is (sticks > 0)
    assert capsys.readouterr().err == ""


def test_led_path_uses_function_and_exact_suffix(device, tmp_path, capsys):
    device.write_text("model=rgcubexx\n", encoding="utf-8")
    leds = tmp_path / "sys/class/leds"
    leds.mkdir(parents=True)
    for name in ("amber:power", "0:status-extra", "front:blue:status", "rgb:kbd_backlight"):
        (leds / name).mkdir()
    assert display.led_path("power") == str(leds / "amber:power")
    assert display.led_path("status") == str(leds / "front:blue:status")
    assert capsys.readouterr().err == ""
    assert display.led_path("kbd_backlight") is None
    assert "absent from the platform profile" in capsys.readouterr().err


def test_led_path_uses_configured_function_value(profile_root, tmp_path, capsys):
    path = profile_root / "platforms/h700.toml"
    path.write_text(path.read_text(encoding="utf-8").replace('power = "power"', 'power = "charge"'),
                    encoding="utf-8")
    led = tmp_path / "sys/class/leds/green:charge"
    led.mkdir(parents=True)
    assert display.led_path("charge") == str(led)
    assert capsys.readouterr().err == ""
    assert display.led_path("power") is None


def test_led_path_defaults_to_sysfs_and_handles_read_error(monkeypatch, capsys):
    monkeypatch.delenv("HANDTOP_SYSFS_ROOT")

    def iterdir(path):
        assert path == Path("/sys/class/leds")
        raise PermissionError("fixture sysfs denied")

    monkeypatch.setattr(Path, "iterdir", iterdir)
    assert display.led_path("status") is None
    assert "fixture sysfs denied" in capsys.readouterr().err


def test_led_path_retries_when_device_appears(tmp_path, capsys):
    assert display.led_path("status") is None
    assert "cannot read" in capsys.readouterr().err
    led = tmp_path / "sys/class/leds/red:status"
    led.parent.mkdir(parents=True)
    assert display.led_path("status") is None
    assert capsys.readouterr().err == ""
    led.mkdir()
    assert display.led_path("status") == str(led)


def test_legacy_profile_keeps_dimensions_and_has_no_led_functions(tmp_path, monkeypatch, capsys):
    root = Path(__file__).with_name("fixtures") / "ports/profiles"
    monkeypatch.setenv("HANDTOP_PROFILE_ROOT", str(root))
    (tmp_path / "sys/class/leds/green:power").mkdir(parents=True)
    assert display.internal_output() == "DSI-1"
    assert display.internal_size([]) == (640, 480)
    assert display.has_sticks() is True
    assert display.led_path("power") is None
    (line,) = capsys.readouterr().err.splitlines()
    assert "no internal output" in line


def test_corrupt_profile_uses_defaults(profile_root, capsys):
    (profile_root / "models/rg35xx-h.toml").write_text("schema = [", encoding="utf-8")
    assert display.internal_size([]) == (640, 480)
    assert display.has_sticks() is True
    assert display.stick_count() == 2
    assert display.led_path("power") is None
    (line,) = capsys.readouterr().err.splitlines()
    assert "rg35xx-h.toml" in line and "profile unavailable" in line


@pytest.mark.parametrize("identity", (None, "model=unknown\n"))
def test_missing_or_unusable_profile_falls_back_and_logs_once(identity, device, tmp_path, capsys):
    if identity is None:
        device.unlink()
    else:
        device.write_text(identity, encoding="utf-8")
    (tmp_path / "sys/class/leds/red:status").mkdir(parents=True)
    for _ in range(2):
        assert display.internal_output() == "DSI-1"
        assert display.internal_size([output("DSI-1", mode(800, 600, current=True))]) == (800, 600)
        assert display.internal_size([]) == (640, 480)
        assert display.has_sticks() is True
        assert display.led_path("status") is None
    (line,) = capsys.readouterr().err.splitlines()
    assert "profile unavailable" in line
    device.write_text("model=rg35xx-sp\n", encoding="utf-8")
    assert display.has_sticks() is False
    assert capsys.readouterr().err == ""
