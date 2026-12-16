"""Archive transition, old workers' state and Update's local startup. No live APT or devices."""
from contextlib import nullcontext
import hashlib
from importlib import machinery, util
import json
import os
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace
from unittest.mock import Mock

import pytest


ROOT = Path(__file__).resolve().parents[3]
STABLE = (ROOT / "overlay/etc/apt/sources.list.d/handtop.sources").read_text()
LEGACY = "https://junsulee119.github.io/handtop-apt"
OFFICIAL = "https://apt.handtop.org"
OLD_STABLE = b"""\
# Handtop's own packages (updates without reflashing). Signed by the Handtop archive key,
# fingerprint EF04B02F6569FB6FC8EAF9C5F5962C429E9C69FF (README, release notes).
# Shipped by the handtop-keyring package. Don't edit: the Update app's testing channel is a
# separate file (handtop-testing.sources).
Types: deb
URIs: https://junsulee119.github.io/handtop-apt
Suites: trixie-stable
Components: main
Signed-By: /usr/share/keyrings/handtop-archive.asc
"""
OLD_TESTING = b"""\
# Written by 'handtop-update channel testing' (Update app); 'channel stable' removes it.
# Packages from testing stay installed until stable has the same or newer versions.
Types: deb
URIs: https://junsulee119.github.io/handtop-apt
Suites: trixie-testing
Components: main
Signed-By: /usr/share/keyrings/handtop-archive.asc
"""
INSTALLED = {"plan": "old", "gen": "installed", "ok": True, "final": True, "time": 9999999999,
             "message": "update installed; restarting", "rollback_available": True}


@pytest.fixture
def w(tmp_path, monkeypatch):
    loader = machinery.SourceFileLoader("transition", str(ROOT / "overlay/usr/local/sbin/handtop-update"))
    worker = util.module_from_spec(util.spec_from_loader(loader.name, loader))
    if sys.platform == "win32":
        monkeypatch.setitem(sys.modules, "fcntl", SimpleNamespace())
    loader.exec_module(worker)
    for key in ("MAIN_SOURCES", "CHANNEL_SOURCES", "BRIDGE_SOURCES", "CHECKED", "RESULT", "PLAN", "SCHEDULE",
                "CHANGED", "INPROGRESS", "CLEANUP", "PREVIOUS", "BOOT_PENDING", "CACHE", "LISTS", "PREFS", "NEXT",
                "BRIDGE_DROP", "MIGRATE_HOLDS"):
        setattr(worker, key, str(tmp_path / Path(getattr(worker, key)).name))
    if sys.platform == "win32":
        worker.fsync_dir = Mock()
        worker.write_atomic = lambda path, text: Path(path).write_text(text, newline="\n")
    Path(worker.MAIN_SOURCES).write_text(STABLE)
    worker.lock = nullcontext
    worker.our_marker = lambda: None
    worker.installed_any = lambda: {"handtop": "1", "handtop-keyring": "2"}
    worker.joypad_override_active = lambda: False
    worker.out = Mock()
    worker.native_arch = lambda: "arm64"
    worker.plan_transaction = Mock(return_value=([], False, []))
    worker.run = Mock(side_effect=AssertionError("unexpected command"))
    return worker


def answer(w):
    return w.out.call_args.args[0]


def status(w):
    assert w.cmd_status() == 0
    return answer(w)


def target(w, suite="stable", url=OFFICIAL, arches=("arm64", "all")):
    path = {"stable": w.MAIN_SOURCES, "testing": w.CHANNEL_SOURCES, "bridge": w.BRIDGE_SOURCES}[suite]
    result = ""
    for arch in arches:
        index = path + "." + arch
        Path(index).write_text("Package: handtop\n")
        result += f"""Identifier: Packages
Origin: Handtop
Codename: trixie-{suite}
Suite: trixie-{suite}
Release: trixie-{suite}
Architecture: {arch}
Filename: {index}
Component: main
Repo-URI: {url}/
Trusted: yes
Signed-By: /usr/share/keyrings/handtop-archive.asc
Sourcesentry: {path}:1

"""
    return result


def commands(w, targets, error="", holds=""):
    def run(args, timeout, **kwargs):
        assert timeout > 0
        if args == ["apt-mark", "showhold"]:
            return SimpleNamespace(stdout=holds, returncode=0)
        if args == ["apt-get", "update", "-q", "--error-on=any"]:
            return SimpleNamespace(stdout=error, returncode=int(bool(error)))
        assert args == ["apt-get", "indextargets", "Identifier: Packages"]
        return SimpleNamespace(stdout=targets, returncode=0)
    w.run = Mock(side_effect=run)


def test_defaults_and_old_worker_testing_after_rollback(w):
    assert hashlib.sha256(OLD_STABLE).hexdigest() == "411eac48b832b44bb51f72bb9af4194c7cefe33106750ad3c06b07f87de579b0"
    assert hashlib.sha256(OLD_TESTING).hexdigest() == w.LEGACY_TESTING_SHA256
    testing = Path(w.CHANNEL_SOURCES)
    testing.write_bytes(OLD_TESTING)
    assert status(w)["channel"] == "testing" and testing.read_bytes() == OLD_TESTING
    commands(w, target(w) + target(w, "testing"))
    refresh = w.run.side_effect

    def observe(args, **kwargs):
        assert testing.read_bytes() == w.TESTING_STANZA.encode()
        return refresh(args, **kwargs)
    w.run.side_effect = observe
    assert w.cmd_check() == 0
    assert answer(w)["coverage"] == dict(channel="testing", verified=True, reason="official",
                                        stable="official", testing="official")
    assert Path(w.MAIN_SOURCES).read_text() == STABLE
    w.write_atomic = Mock()
    w.repair_testing()
    w.write_atomic.assert_not_called()


@pytest.mark.parametrize("content", [None, b"", OLD_TESTING + b"# local\n", OLD_TESTING.replace(b"\n", b"\r\n"),
                                     OLD_TESTING + b"Enabled: no\n", b"Enabled: 0\n" + OLD_TESTING])
def test_only_exact_bytes(w, content):
    file = Path(w.CHANNEL_SOURCES)
    if content is not None:
        file.write_bytes(content)
    w.repair_testing()
    assert (file.read_bytes() if file.exists() else None) == content


@pytest.mark.parametrize("link", ["hardlink_to", "symlink_to"])
def test_even_a_link_to_the_old_default_is_left_alone(w, tmp_path, link):
    real = tmp_path / "original"
    real.write_bytes(OLD_TESTING)
    file = Path(w.CHANNEL_SOURCES)
    try:
        getattr(file, link)(real)
    except OSError:
        pytest.skip("links unavailable")
    w.repair_testing()
    assert file.samefile(real) and real.read_bytes() == OLD_TESTING


@pytest.mark.parametrize("flag", ["PLAN", "SCHEDULE", "INPROGRESS", "CHANGED"])
def test_each_state_file_alone_blocks_repair_even_if_truncated(w, flag):
    testing = Path(w.CHANNEL_SOURCES)
    testing.write_bytes(OLD_TESTING)
    Path(getattr(w, flag)).touch()
    w.repair_testing()
    assert testing.read_bytes() == OLD_TESTING


def test_cannot_inspect_plan_is_not_permission_to_repair(w):
    testing = Path(w.CHANNEL_SOURCES)
    testing.write_bytes(OLD_TESTING)
    w.os = SimpleNamespace(lstat=Mock(side_effect=PermissionError()))
    with pytest.raises(PermissionError):
        w.repair_testing()
    w.os.lstat.assert_called_once_with(w.PLAN)
    assert testing.read_bytes() == OLD_TESTING


def test_downloaded_plan_defers_testing_repair_until_after_cancel(w):
    testing = Path(w.CHANNEL_SOURCES)
    testing.write_bytes(OLD_TESTING)
    plan = {"kind": "update", "id": "saved", "packages": []}
    w.write_json(w.PLAN, plan)
    w.remove_marker = Mock()
    assert not status(w)["scheduled"]
    assert w.cmd_channel("testing") == 0 and not answer(w)["cancelled_update"]
    assert testing.read_bytes() == OLD_TESTING and w.read_json(w.PLAN) == plan
    commands(w, target(w) + target(w, "testing", LEGACY))
    assert w.cmd_check() == 0 and answer(w)["coverage"]["reason"] == "mixed"
    assert testing.read_bytes() == OLD_TESTING and w.read_json(w.PLAN) == plan
    assert w.cmd_cancel() == 0 and not Path(w.PLAN).exists()
    assert testing.read_bytes() == OLD_TESTING
    commands(w, target(w) + target(w, "testing"))
    assert w.cmd_check() == 0 and answer(w)["coverage"]["verified"]
    assert testing.read_bytes() == w.TESTING_STANZA.encode()


def test_same_channel_repairs_without_a_plan_and_actual_switch_cancels(w):
    testing = Path(w.CHANNEL_SOURCES)
    testing.write_bytes(OLD_TESTING)
    w.remove_marker = Mock()
    w.cmd_channel("testing")
    assert testing.read_bytes() == w.TESTING_STANZA.encode() and not answer(w)["cancelled_update"]
    w.write_json(w.PLAN, {"kind": "update", "id": "saved", "packages": []})
    w.cmd_channel("stable")
    assert not testing.exists() and answer(w)["cancelled_update"] and not Path(w.PLAN).exists()
    w.cmd_channel("testing")
    assert testing.read_bytes() == w.TESTING_STANZA.encode()


def test_disabled_testing_and_continuation(w):
    testing = Path(w.CHANNEL_SOURCES)
    testing.write_bytes(b"Enabled: No\r\n" + OLD_TESTING)
    assert status(w)["channel"] == "stable"
    commands(w, target(w))
    assert w.cmd_check() == 0 and answer(w)["coverage"]["verified"]
    assert answer(w)["coverage"]["testing"] == "disabled"
    testing.write_bytes(testing.read_bytes() + b"\n# local\nTypes:\n deb\nSuites: trixie-testing\n")
    assert status(w)["channel"] == "testing"
    assert w.cmd_check() == 0 and answer(w)["coverage"]["reason"] == "missing"


@pytest.mark.parametrize("case", ["missing", "disabled", "legacy", "mixed", "custom", "bridge", "migration",
                                  "incomplete", "wrong-key", "untrusted", "absent-file", "wrong-suite"])
def test_incomplete_coverage_never_verifies(w, case):
    targets = target(w)
    expected = case
    if case in ("missing", "disabled"):
        Path(w.MAIN_SOURCES).unlink()
        if case == "disabled":
            Path(w.MAIN_SOURCES).write_text("Enabled: no\n" + STABLE)
        targets = "Origin: Debian\nSuite: stable\n\n"
    elif case == "legacy":
        Path(w.MAIN_SOURCES).write_bytes(OLD_STABLE)
        targets = target(w, url=LEGACY)
    elif case == "mixed":
        targets += target(w, "testing", LEGACY)
    elif case == "custom":
        targets = target(w, url="https://user:secret@private.example/a?token")
    elif case in ("bridge", "migration"):
        targets += target(w, "bridge")
        if case == "migration":
            w.write_json(w.PLAN, {"kind": "migrate", "id": "kept", "packages": []})
    elif case == "incomplete":
        targets = target(w, arches=("arm64",))
    elif case == "absent-file":
        os.unlink(w.MAIN_SOURCES + ".arm64")
        expected = "incomplete"
    else:
        before, after = {"wrong-key": ("handtop-archive.asc", "another.asc"), "untrusted": ("yes", "no"),
                         "wrong-suite": ("Suite: trixie-stable", "Suite: other")}[case]
        targets = targets.replace(before, after)
        expected = "custom"
    commands(w, targets, holds="handtop-keyring")
    assert w.cmd_check() == 0
    result = answer(w)
    assert result["coverage"]["reason"] == expected and not result["coverage"]["verified"]
    assert "handtop-keyring" in result["warnings"][0] and "private" not in json.dumps(result)
    assert not w.read_json(w.CHECKED)["ok"] and "secret" not in Path(w.CHECKED).read_text()


def test_debian_results_still_downloadable(w):
    commands(w, "Origin: Debian\nSuite: stable\n")
    w.plan_transaction.return_value = ([dict(name="openssl", origin="Debian", new="2")], False, [])
    w.archive_info = Mock(return_value={"openssl": {"size": 1048576}})
    assert w.cmd_check() == 0
    assert answer(w)["debian"] == 1 and answer(w)["download_mb"] == 1
    assert not w.read_json(w.CHECKED)["ok"]
    w.require_clean_dpkg = Mock(side_effect=w.Fail("reached download"))
    with pytest.raises(w.Fail, match="reached download"):
        w.cmd_download()


@pytest.mark.parametrize("override", ["Trusted: yes", "Check-Valid-Until: no", "Allow-Insecure: yes"])
def test_local_trust_override_is_not_verified(w, override):
    Path(w.MAIN_SOURCES).write_text(STABLE + override + "\n")
    commands(w, target(w))
    assert w.cmd_check() == 0 and answer(w)["coverage"]["reason"] == "custom"


def test_legacy_check_still_readable_but_not_proof_of_coverage(w):
    w.write_json(w.RESULT, INSTALLED)
    w.write_json(w.CHECKED, {"ok": True, "time": 9999999999})
    assert status(w)["check_again"]
    w.require_clean_dpkg = Mock(side_effect=w.Fail("reached download"))
    with pytest.raises(w.Fail, match="reached download"):
        w.cmd_download()
    w.write_json(w.CHECKED, {"ok": True, "last_verified": "broken"})
    assert status(w)["check_again"]


@pytest.mark.skipif(sys.platform == "win32", reason="requires bash")
def test_suite_override_keeps_the_signed_source(tmp_path):
    script = (ROOT / "tools/apt/handtop-migrate").read_text()
    # Exercise the self-contained source writer alone, without bootstrapping a card.
    block = script.split('rm -f "$SRC" "$TSRC" "$STATE/bridge-drop.json"', 1)[1]
    block = block[block.index("\n"):block.index('put "$PREF"')]
    dest = tmp_path / "bridge.sources"
    for suite in ("trixie-bridge", "trixie-testing"):
        env = {"PATH": os.environ["PATH"], "T": str(tmp_path), "BSRC": str(dest)}
        if suite == "trixie-testing":
            env["HANDTOP_MIGRATE_SUITE"] = suite
        subprocess.run(["bash", "-euc", 'put() { cat > "$1"; }\n' + block], env=env, check=True, timeout=10)
        if suite == "trixie-bridge":
            bridge = dest.read_text()
            assert "Suites: trixie-bridge\n" in bridge and "Signed-By: " in bridge and "Trusted:" not in bridge
        else:
            assert dest.read_text() == bridge.replace("Suites: trixie-bridge", "Suites: trixie-testing")


@pytest.mark.parametrize("address", [LEGACY, OFFICIAL, "https://handtop.github.io/handtop-apt"])
def test_competing_addresses_and_disabled_files(tmp_path, address):
    script = (ROOT / "tools/apt/handtop-migrate").read_text()
    probe = script.split("<<'PY'\n", 1)[1].split("\nPY\n", 1)[0]
    for name, text, match in [
        ("custom.list", f"deb [arch=arm64] {address} trixie-testing main\n", True),
        ("custom.sources", f"Types: deb\nURIs:\n {address}/\nSuites: trixie-testing\n", True),
        ("custom.sources", f"Enabled: no\nURIs: {address}\n", False),
        ("custom.list", f"# deb {address} trixie-testing main\n", False),
        ("custom.list", "deb https://apt.handtop.org.example.invalid trixie-stable main\n", False),
    ]:
        source = tmp_path / name
        source.write_text(text)
        output = subprocess.check_output([sys.executable, "-c", probe, source], text=True, timeout=10)
        assert (output.strip() == "yes") == match


@pytest.mark.parametrize("failure", ["offline", "planning", "timeout", "size", "repair"])
def test_failed_attempt_invalidates_older_check(w, failure):
    w.write_json(w.CHECKED, {"ok": True, "time": 9999999999})
    w.write_json(w.RESULT, INSTALLED)
    commands(w, target(w))
    if failure == "offline":
        commands(w, "", error="Err:1 https://admin:secret@private.example/path?key")
        assert w.cmd_check() == 1 and "secret" not in json.dumps(answer(w))
    else:
        if failure == "repair":
            w.repair_testing = Mock(side_effect=OSError("disk full"))
        elif failure == "size":
            w.plan_transaction.return_value = ([dict(name="app", origin="Debian")], False, [])
            w.archive_info = Mock(side_effect=w.Fail("size"))
        elif failure == "timeout":
            w.source_coverage = Mock(side_effect=subprocess.TimeoutExpired("apt-get", 1))
        else:
            w.plan_transaction.side_effect = w.Fail("broken dependency")
        with pytest.raises((w.Fail, OSError, subprocess.TimeoutExpired)):
            w.cmd_check()
    assert not w.read_json(w.CHECKED)["ok"] and status(w)["check_again"]
    with pytest.raises(w.Fail, match="check for updates first"):
        w.cmd_download()


@pytest.mark.parametrize("installed", [INSTALLED, dict(INSTALLED, migrated_from="v0.4.0")])
def test_hint_bound_to_install_not_clock(w, installed):
    installed = dict(installed)
    if "migrated_from" in installed:
        del installed["rollback_available"]
    assert not status(w)["check_again"]
    w.write_json(w.RESULT, installed)
    w.write_json(w.CHECKED, {"ok": True, "time": 99999999999})  # old worker, no verification
    assert status(w)["check_again"]
    commands(w, "")
    assert w.cmd_check() == 0 and status(w)["check_again"]
    commands(w, target(w))
    assert w.cmd_check() == 0 and answer(w)["updates"] == []
    assert w.read_json(w.CHECKED)["ok"] and status(w)["last_verified"] and not status(w)["check_again"]
    commands(w, "", error="Err:1 offline")
    assert w.cmd_check() == 1 and not status(w)["check_again"]
    w.write_json(w.RESULT, dict(installed, gen="different"))
    assert status(w)["check_again"]


def test_priority_and_old_plan(w):
    for result in (dict(INSTALLED, ok=False), dict(INSTALLED, final=False), {"ok": True, "message": "update installed"},
                   {"ok": True, "message": "back to the previous Handtop release"}):
        w.write_json(w.RESULT, result)
        assert not status(w)["check_again"]
    w.write_json(w.RESULT, INSTALLED)
    for kind in ("migrate", "recovery", "update"):
        w.write_json(w.PLAN, {"id": "kept", "kind": kind, "packages": [{"name": "openssl", "new": "2"}]})
        assert not status(w)["check_again"] and not status(w)["target_version"]
    w.write_json(w.PLAN, {"id": "kept", "kind": "update", "packages": [{"name": "handtop", "new": "2"}]})
    assert status(w)["target_version"] == "2"
    w.our_marker = lambda: True
    w.write_json(w.SCHEDULE, {"plan": "kept", "gen": "new"})
    assert status(w)["scheduled"] and status(w)["target_version"] == "2"
