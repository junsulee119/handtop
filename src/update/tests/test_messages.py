"""Worker diagnostics and maintenance progress, without the card or a live apt database."""
from contextlib import nullcontext
from importlib import machinery, util
import os
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace
from unittest.mock import Mock, call

import pytest


@pytest.fixture
def worker(monkeypatch, tmp_path):
    path = Path(__file__).resolve().parents[3] / "overlay/usr/local/sbin/handtop-update"
    loader = machinery.SourceFileLoader("update_messages", str(path))
    module = util.module_from_spec(util.spec_from_loader(loader.name, loader))
    if sys.platform == "win32":
        monkeypatch.setitem(sys.modules, "fcntl", SimpleNamespace())
    loader.exec_module(module)
    module.LOGDIR = str(tmp_path)
    return module


LOCALSEND = """Reading package lists...
Building dependency tree...
You might want to run 'apt --fix-broken install' to correct these.
The following packages have unmet dependencies:
 localsend : Depends: xdg-user-dirs but it is not installed
E: Unmet dependencies. Try 'apt --fix-broken install' with no packages (or specify a solution).
"""
UNPACKED = """The following packages have been unpacked but not yet configured.
They must be configured using dpkg --configure or the configure
menu option in dselect for them to work:
 localsend            Test only
"""


def result(text="", rc=0):
    return SimpleNamespace(stdout=text, returncode=rc)


def message(worker, sim, audit, check):
    worker.run = Mock(side_effect=[result(sim, 100), audit, check])
    with pytest.raises(worker.Fail) as err:
        worker.simulate([], diagnose=True)
    commands = [c.args[0][:2] for c in worker.run.call_args_list]
    assert commands == [["apt-get", "-s"], ["dpkg", "--audit"], ["apt-get", "check"]][:len(commands)]
    assert all(c.kwargs["timeout"] > 0 for c in worker.run.call_args_list)
    return str(err.value)


def test_local_deb_also_shows_up_in_audit(worker, tmp_path):
    sim = LOCALSEND + "more output\n" * 80
    msg = message(worker, sim, result(UNPACKED), result(LOCALSEND, 100))
    assert msg.count("localsend needs xdg-user-dirs") == 1
    assert "sudo apt --fix-broken install" in msg and "remove before confirming" in msg
    assert "dpkg --configure" not in msg and "Reading package lists" not in msg
    log, = tmp_path.glob("simulation-*.log")
    assert str(log) in msg and sim in log.read_text()


def test_check_names_multiple_packages_and_continuations(worker):
    text = """The following packages have unmet dependencies:
 app-one:arm64 : Depends: libfoo1 (>= 1.0) but it is not installed
                 Depends: bar-data but it is not installable
 app-two : PreDepends: baz:any but it is not installed
E: Unmet dependencies.
"""
    msg = message(worker, "failed", result(), result(text, 100))
    for pair in ("app-one:arm64 needs libfoo1", "app-one:arm64 needs bar-data", "app-two needs baz:any"):
        assert pair in msg


def test_unparseable_names(worker):
    msg = message(worker, "E: Unmet dependencies.", result(), result())
    assert "missing something it needs." in msg and "sudo apt --fix-broken install" in msg


def test_interrupted(worker):
    msg = message(worker, "E: dpkg was interrupted", result(UNPACKED), result())
    assert "Package installation was interrupted" in msg and "sudo dpkg --configure -a" in msg
    assert worker.LOGDIR in msg and "--fix-broken" not in msg


@pytest.mark.parametrize("audit,check", [
    (result(UNPACKED, 2), None),
    (OSError("dpkg missing"), None),
    (subprocess.TimeoutExpired("dpkg", 30), None),
    (result(UNPACKED), result("E: Could not get lock", 100)),
    (result(), subprocess.TimeoutExpired("apt-get", 30)),
])
def test_failed_probe_keeps_original_error(worker, audit, check):
    assert message(worker, LOCALSEND, audit, check) == "apt-get -s failed (100): " + LOCALSEND.strip()


def test_other_failure_keeps_tail(worker):
    sim = "x" * 650 + "E: unable to correct problems"
    assert message(worker, sim, result(), result()) == "apt-get -s failed (100): " + sim[-600:]


def test_only_diagnose_failed_desktop_simulations(worker, tmp_path):
    worker.run = Mock(side_effect=[result(), result(LOCALSEND, 100)])
    assert worker.simulate([], diagnose=True) == []
    with pytest.raises(worker.Fail, match="apt-get -s failed"):
        worker.simulate([], what=["install", "pkg=1"])
    assert worker.run.call_count == 2 and not list(tmp_path.iterdir())


def test_progress_uses_status_fields_and_limits_repeats(worker):
    worker.console = Mock()
    worker.time = SimpleNamespace(monotonic=Mock(side_effect=[0, 1, 1, 2.9, 3]))
    progress = worker.InstallProgress(7, [{"name": "libfoo"}, {"name": "bar:armhf"}])
    for line in ("dlstatus:1:0.0000:Retrieving file", "pmstatus:dpkg-exec:0.0000:Running dpkg",
                 "pmstatus:libfoo:x:broken", "pmstatus:libfoo:101.0:broken", "pmstatus:unplanned:5:trigger",
                 "pmerror:libfoo:10:error", "pmstatus:libfoo:0.0000:Preparing libfoo (arm64)",
                 "pmstatus:libfoo:5:Unpacking", "pmstatus:bar:armhf:15.5000:Installing: bar",
                 "pmstatus:libfoo:arm64:20.0:Configuring", "pmstatus:libfoo:25.0000:Installed"):
        progress.status(line)
    assert worker.console.call_args_list == [
        call("Installing updates (0%): libfoo"), call("Installing updates (15%): bar:armhf"),
        call("Installing updates (25%): libfoo")]


@pytest.mark.skipif(not hasattr(os, "pread"), reason="Linux status fd")
def test_partial_record_does_not_move_writer_offset(worker, tmp_path):
    worker.console = Mock()
    with (tmp_path / "status").open("w+b", buffering=0) as f:
        progress = worker.InstallProgress(f.fileno(), [{"name": "libfoo"}])
        f.write(b"dlstatus:1:0.0:file\npmstatus:libfoo:4")
        pos = f.tell()
        progress.show()
        assert f.tell() == pos and not worker.console.called
        f.write(b"2.0:Setting up libfoo\n")
        progress.show()
        progress.show()
    progress.show()  # bad fd
    worker.console.assert_called_once_with("Installing updates (42%): libfoo")


@pytest.mark.skipif(not hasattr(os, "memfd_create"), reason="Linux status fd")
def test_logged_child_inherits_status_fd(worker, tmp_path):
    script = tmp_path / "child.py"
    script.write_text("import os, sys\n"
                      "fd = int(sys.argv[2].split('=')[1])\n"
                      "os.write(fd, b'pmstatus:foo:50.0:unpacking\\n')\n"
                      "print('raw output')\n")
    worker.console = Mock()
    log = worker.Log("child")
    with os.fdopen(os.memfd_create("test-progress"), "w+b") as f, log.f:
        progress = worker.InstallProgress(f.fileno(), [{"name": "foo"}])
        p = worker.run([sys.executable, str(script)], timeout=10, log=log, progress=progress)
    assert p.stdout.strip() == "raw output"
    worker.console.assert_called_once_with("Installing updates (50%): foo")


def test_no_status_fd_still_runs_the_exact_install(worker):
    worker.os = Mock()
    worker.os.memfd_create.side_effect = OSError
    worker.run = Mock()
    opts = worker.apt_opts(True)
    log = Mock()
    worker.apt_install({"packages": [{"name": "foo", "new": "3"}]}, opts, 92, log)
    assert "Dpkg::Use-Pty=0" in opts
    worker.run.assert_called_once_with(
        ["apt-get", "-q", "-y", "--no-download", "--no-remove", "-o", "Dir::Cache::archives=" + worker.CACHE]
        + opts + ["install", "foo=3"], timeout=92, log=log)


def test_deadline_stops_group_before_more_progress(worker, monkeypatch):
    proc, progress = Mock(), Mock(fd=7)
    proc.wait.side_effect = subprocess.TimeoutExpired("apt-get", 2)
    popen = Mock(return_value=proc)
    monkeypatch.setattr(worker.subprocess, "Popen", popen)
    worker.time = SimpleNamespace(monotonic=Mock(side_effect=[0, 2, 4]))
    worker._stop_group = Mock()
    with pytest.raises(subprocess.TimeoutExpired):
        worker.run(["apt-get", "-q"], timeout=3, log=Mock(), progress=progress)
    assert popen.call_args.kwargs["start_new_session"]
    assert popen.call_args.kwargs["pass_fds"] == (7,)
    assert proc.wait.call_args_list == [call(timeout=2), call(timeout=2)]
    progress.show.assert_called_once_with()
    worker._stop_group.assert_called_once_with(proc)


@pytest.mark.parametrize("error", [FileNotFoundError, BlockingIOError, OSError])
def test_console_unavailable(worker, error):
    worker.os = Mock(O_WRONLY=1, O_NONBLOCK=2, O_NOCTTY=4)
    worker.os.get_blocking.return_value = True
    worker.CHROOT_TEST = False
    if error is FileNotFoundError:
        worker.os.open.side_effect = error
    else:
        worker.os.open.return_value = 9
        worker.os.write.side_effect = [None, error]
    worker.console("still running")
    worker.os.open.assert_called_once_with("/dev/tty1", 7)
    if error is not FileNotFoundError:
        worker.os.close.assert_called_once_with(9)
    assert worker.os.write.call_args_list[0] == call(1, b"Handtop: still running\n")
    assert worker.os.set_blocking.call_args_list == [call(1, False), call(1, True)]


def test_full_journal_does_not_hide_console(worker):
    worker.os = Mock(O_WRONLY=1, O_NONBLOCK=2, O_NOCTTY=4)
    worker.os.open.return_value = 9
    worker.os.write.side_effect = [BlockingIOError, None]
    worker.console("preparing")
    worker.os.write.assert_called_with(9, b"\r\nHandtop: preparing\r\n")
    worker.os.close.assert_called_once_with(9)


def test_preparation_requires_our_marker_and_precedes_lock(worker):
    events = []
    worker.console = events.append
    worker.our_marker = Mock(side_effect=[False, None, True, False])
    worker.Log = Mock(return_value=Mock())

    def lock(**kwargs):
        events.append(kwargs)
        return nullcontext()

    worker.lock = lock
    assert worker.cmd_apply() == worker.cmd_apply() == 0 and not events
    assert worker.cmd_apply() == 0
    assert events == ["Preparing the update. This can take a few minutes. Don't switch off.",
                      {"wait": 60, "announce": True}]


def test_only_announce_real_lock_contention_once(worker, tmp_path):
    worker.LOCK = tmp_path / "lock"
    worker.console = Mock()
    worker.fcntl = Mock(LOCK_EX=1, LOCK_NB=2)
    worker.fcntl.flock.side_effect = [None, BlockingIOError, BlockingIOError, None, BlockingIOError, None]
    worker.time = Mock()
    worker.time.time.return_value = 0
    with worker.lock(wait=60, announce=True):
        worker.console.assert_not_called()
    with worker.lock(wait=60, announce=True), worker.lock(wait=60):
        worker.console.assert_called_once_with("Waiting for another update operation to finish.")


@pytest.mark.parametrize("delayed", [False, True])
def test_battery_and_verification_lines(worker, delayed):
    events = []
    worker.console = events.append
    worker.our_marker = lambda: True
    worker.lock = lambda **kw: nullcontext()
    worker.Log = Mock(return_value=Mock())
    worker.finish_cleanup = lambda: False
    worker.repair_previous = Mock()
    worker.read_json = Mock(side_effect=[dict(kind="update", id="1", packages=[], rollback={"needed": True}),
                                         dict(plan="1", attempts=0), None])
    worker.write_json = Mock()
    worker.check_plan_platform = Mock()
    worker.power_ok = Mock(side_effect=(["the battery level can't be read"] * 2 if delayed else []) + [None])
    worker.time = Mock()
    worker.time.time.return_value = 100
    worker.free_space = lambda path: (1000, 100000)
    worker.verify_files = lambda *args: events.append("verify")

    def kept(plan):
        events.append("kept")
        raise worker.Fail("damaged")

    worker.check_kept_release = kept
    worker.finish = Mock()
    assert worker.cmd_apply() == 1
    assert events[1:] == (["Reading the battery level."] if delayed else []) + [
        "Checking the downloaded files.", "verify", "Checking the release kept for going back.", "kept"]
    assert worker.finish.call_args.args[1:3] == (False, "update not installed: damaged")
