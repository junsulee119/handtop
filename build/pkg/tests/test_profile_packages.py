"""Update worker fixtures for platform identity and rollback relationships."""

from importlib.machinery import SourceFileLoader
from importlib.util import module_from_spec, spec_from_loader
from pathlib import Path
from types import SimpleNamespace

import pytest


TOP = Path(__file__).resolve().parents[3]
LOADER = SourceFileLoader("worker", str(TOP / "overlay/usr/local/sbin/handtop-update"))
WORKER = module_from_spec(spec_from_loader(LOADER.name, LOADER))
LOADER.exec_module(WORKER)


@pytest.mark.parametrize("abi", ["kernel=7.2\n", "platform=\n", "platform=H700\n",
                                 "platform=h700:arm64\n", "platform=h700\nplatform=h700\n"])
def test_reject_missing_invalid_or_duplicate_platform(abi):
    with pytest.raises(WORKER.Drift, match=r"platform=.*boot-abi.*nothing changed"):
        WORKER.platform_from_abi(abi)


def test_card_platform_uses_legacy_record_only_when_absent(tmp_path, monkeypatch):
    path = tmp_path / "boot-abi"
    monkeypatch.setattr(WORKER, "BOOT_ABI", path)
    with pytest.raises(WORKER.Drift, match="can't read platform="):
        WORKER.card_platform()

    legacy = "platform=h700\nkernel=7.2.0\n"
    assert WORKER.card_platform(legacy) == "handtop-platform-h700"
    path.write_bytes(b"platform=h700\r\nkernel=7.2.0\r\n")
    assert WORKER.card_platform(legacy) == "handtop-platform-h700"

    path.write_text("platform=rk3566\n")
    assert WORKER.card_platform() == "handtop-platform-rk3566"
    with pytest.raises(WORKER.Drift, match="doesn't match the identified release"):
        WORKER.card_platform(legacy)
    path.write_bytes(b"platform=\xff\n")
    with pytest.raises(WORKER.Drift, match="can't read platform="):
        WORKER.card_platform(legacy)

    path.unlink()
    path.symlink_to(tmp_path / "absent")
    with pytest.raises(WORKER.Drift, match="can't read platform="):
        WORKER.card_platform(legacy)


def test_wrong_platform_refused_before_first_change(monkeypatch):
    plan = {"kind": "update", "packages": [{"name": "handtop-platform-other-soc:arm64"}]}
    monkeypatch.setattr(WORKER, "card_platform", lambda: "handtop-platform-h700")
    monkeypatch.setattr(WORKER, "plan_changed", lambda _: False)
    with pytest.raises(WORKER.Drift, match="handtop-platform-other-soc.*requires handtop-platform-h700"):
        WORKER.check_plan_platform(plan)
    with pytest.raises(WORKER.Drift, match="handtop-platform-other-soc"):
        WORKER.check_platform([], remove=["handtop-platform-other-soc"])
    WORKER.check_platform([{"name": "handtop-platform-h700:arm64"}])
    monkeypatch.setattr(WORKER, "plan_changed", lambda _: True)
    WORKER.check_plan_platform(plan)


def release(version, with_profiles):
    platform = "handtop-platform-h700"
    if not with_profiles:
        return {"handtop": (version, f"{platform} (= {version})", "", ""),
                platform: (version, "", "", "")}
    return {
        "handtop": (version, f"handtop-platform (= {version}), handtop-profiles (= {version})", "", ""),
        platform: (version, "", f"handtop-platform (= {version})", "handtop-platform"),
        "handtop-profiles": (version, "", "", ""),
    }


@pytest.mark.parametrize("live", [False, True])
@pytest.mark.parametrize("old_version, old_has_profiles", [("0.5.1", False), ("0.6.0", True)])
def test_rollback_trial(live, old_version, old_has_profiles, monkeypatch):
    old = release(old_version, old_has_profiles)
    new = release("0.6.1", True)
    debs = {f"{name}_{fields[0]}.deb": (name, *fields) for state in (old, new) for name, fields in state.items()}
    monkeypatch.setattr(WORKER, "_fields", lambda path: debs[Path(path).name])

    def status(state):
        return "".join("\t".join((name, *fields, "ii ")) + "\n" for name, fields in state.items())

    installed = new if live else old
    monkeypatch.setattr(WORKER, "run", lambda cmd, **_: SimpleNamespace(
        stdout=status(installed) if cmd[0] == "dpkg-query" else ""))

    def packages(state):
        return [{"name": n, "version": f[0], "file": f"{n}_{f[0]}.deb"} for n, f in state.items()]

    kept = {"complete": True, "packages": packages(old)}
    plan = {"packages": packages(old if live else new), "remove": sorted(new.keys() - old.keys()) if live else []}
    assert WORKER.trial_rollback(plan, kept, live=live) is None
    if not old_has_profiles:
        installed["local-dependent"] = ("1", "handtop-profiles", "", "")
        assert WORKER.trial_rollback(plan, kept, live=live) == (
            "after going back, local-dependent would need handtop-profiles")
