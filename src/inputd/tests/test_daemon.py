"""Unit tests for failure paths in rg35xxh_inputd.daemon, with python-evdev and GLib replaced
by small fakes: no hardware, no display, nothing is grabbed or vibrated. Run with pytest
(cd src/inputd && python3 -m pytest -q tests)."""
from collections import namedtuple
import copy
from itertools import count
import os
from pathlib import Path
import sys
import types
import zlib

import pytest


def _import_daemon():
    class Codes(types.ModuleType):          # any evdev code name -> a stable int
        def __getattr__(self, name):
            if name.startswith("__"):
                raise AttributeError(name)
            return zlib.crc32(name.encode()) & 0xFFFF
    codes = Codes("evdev.ecodes")
    class CodeLookup(dict):
        def __missing__(self, name):
            return getattr(codes, name)

    class Effect:
        def __init__(self, etype, eid, direction, trigger, replay, effect_type):
            self.id, self.ff_replay, self.u = eid, replay, effect_type

        @classmethod
        def from_buffer_copy(cls, effect):
            return copy.deepcopy(effect)

    codes.ecodes = CodeLookup()
    ff = types.ModuleType("evdev.ff")
    for n in ("Rumble", "Trigger", "EffectType"):
        setattr(ff, n, lambda *a, **k: types.SimpleNamespace(args=a, **k))
    ff.Effect = Effect
    ff.Replay = lambda length, delay: types.SimpleNamespace(length=length, delay=delay)
    evdev = types.ModuleType("evdev")
    evdev.ecodes, evdev.ff = codes, ff
    evdev.UInput = evdev.InputDevice = object
    evdev.list_devices = lambda: []
    evdev.AbsInfo = namedtuple("AbsInfo", "value min max fuzz flat resolution")

    class GLib:
        IO_IN, IO_ERR, IO_HUP = 1, 8, 16
        PRIORITY_DEFAULT, PRIORITY_HIGH = 0, -100
        idle = []

        @staticmethod
        def idle_add(fn, *a):
            GLib.idle.append(fn)
            return 1

        @staticmethod
        def timeout_add(*a):
            return 2

        @staticmethod
        def source_remove(_id):
            pass

        @staticmethod
        def io_add_watch(*a):
            return 3
    repo = types.ModuleType("gi.repository")
    repo.GLib = GLib
    gi = types.ModuleType("gi")
    gi.repository = repo
    fakes = {"evdev": evdev, "evdev.ecodes": codes, "evdev.ff": ff, "gi": gi, "gi.repository": repo}
    saved = {k: sys.modules.get(k) for k in fakes}
    sys.modules.update(fakes)
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
    try:
        from rg35xxh_inputd import daemon
    finally:   # the fakes are for daemon.py only (config.py looks evdev up again later)
        for k, v in saved.items():
            if v is None:
                sys.modules.pop(k, None)
            else:
                sys.modules[k] = v
    return daemon, GLib


daemon, GLib = _import_daemon()
E = daemon.E


class FakeGamepad:
    def __init__(self, name=daemon.GAMEPAD_NAME, path="/dev/input/event1", grab_error=None):
        self.name, self.path, self.grab_error = name, path, grab_error
        self.uploads, self.writes, self.erased, self.closed, self.grabs = [], [], [], False, 0
        self.motor_events = []

    def capabilities(self):
        return {E.EV_FF: [], E.EV_ABS: []}

    def upload_effect(self, eff):
        self.uploads.append(eff)
        return 40 + len(self.uploads)

    def write(self, *a):
        self.writes.append(a)
        self.motor_events.append(a)

    def erase_effect(self, eid):
        self.erased.append(eid)
        self.motor_events.append(("erase", eid))

    def grab(self):
        self.grabs += 1
        if self.grab_error:
            raise self.grab_error

    def close(self):
        self.closed = True

    def ungrab(self):
        pass


def bare_daemon():
    d = daemon.Daemon.__new__(daemon.Daemon)
    d.model = daemon.device_profile.DeviceProfile(True, False, "DSI-1", None)
    d.gamepad = FakeGamepad()
    d.lid = d.lid_closed = d.lid_pending = d.lid_request = d.lid_job = None
    d.bt = None
    d.pad = types.SimpleNamespace(close=lambda: None)
    d.pad_watch = 7
    d.pad_ff = {}
    d.motor_timer = d.motor_refresh_timer = None
    d.motor_last = 0.0
    d.motor_pending_upload, d.motor_pending_play = {}, {}
    d.motor_ext_want = d.motor_ext_applied = 0
    d.motor_ext_ids = {}
    d.motor_game_active = set()
    d.devices = []
    d.dropped = set()
    d.absinfo = {}
    return d


# ---- Virtual Xbox pad and force feedback through the real startup and mode paths (issue #11)
class FakeUInput:
    def __init__(self, caps, name, **kwargs):
        self.caps, self.name = caps, name
        self.fd = 100
        self.events, self.acks = [], []
        self.closed = False

    def write(self, *event):
        self.events.append(event)

    def syn(self):
        self.write(E.EV_SYN, E.SYN_REPORT, 0)

    def close(self):
        self.closed = True

    def begin_upload(self, request):
        return self.request

    def end_upload(self, upload):
        self.acks.append(upload)

    def begin_erase(self, request):
        return self.request

    def end_erase(self, erase):
        self.acks.append(erase)


@pytest.fixture
def pad_env(monkeypatch, tmp_path):
    devices, pads, watches, timers = {}, [], {}, {}
    source_ids, clock = count(10), count()

    def create(caps, name, **kwargs):
        dev = FakeUInput(caps, name, **kwargs)
        if name == "Microsoft X-Box 360 pad":
            pads.append(dev)
        return dev

    def watch(fd, cond, fn, *args):
        source = next(source_ids)
        watches[source] = (fd, cond, fn, args)
        return source

    def schedule(ms, fn, *args):
        source = next(source_ids)
        timers[source] = (fn, args)
        return source

    def remove(source):
        watches.pop(source, None)
        timers.pop(source, None)

    def fire(source):
        fn, args = timers.pop(source)
        fn(*args)

    def start(physical=True):
        gamepad = FakeGamepad()
        info = daemon.evdev.AbsInfo(0, -32768, 32767, 16, 128, 0)
        gamepad.capabilities = lambda: {E.EV_FF: [], E.EV_ABS: [(code, info) for code in daemon.HW_AXES]}
        gamepad.absinfo = lambda _code: info
        builtins = _builtins(gamepad)
        for fd, dev in enumerate(builtins if physical else builtins[1:], 10):
            dev.fd = fd
            devices[dev.path] = dev
        return daemon.Daemon()

    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))
    monkeypatch.setattr(daemon, "HEARTBEAT", str(tmp_path / "heartbeat"))
    monkeypatch.setattr(daemon, "time", types.SimpleNamespace(monotonic=lambda: next(clock), sleep=lambda _: None))
    monkeypatch.setattr(daemon, "spawn", lambda *_: None)
    monkeypatch.setattr(daemon.config, "stamp", lambda: None)
    monkeypatch.setattr(daemon.config, "load_layers", daemon.config.Layered)
    monkeypatch.setattr(daemon.device_profile, "current",
                        lambda: daemon.device_profile.DeviceProfile(True, False, "DSI-1", None))
    for method in ("_ui_start", "_hide_cursor", "_signal_waybar"):
        monkeypatch.setattr(daemon.Daemon, method, lambda self: None)
    monkeypatch.setattr(daemon.GLib, "io_add_watch", watch)
    monkeypatch.setattr(daemon.GLib, "timeout_add", schedule)
    monkeypatch.setattr(daemon.GLib, "source_remove", remove)
    monkeypatch.setattr(daemon, "_input_device_name", lambda path: devices[path].name)
    monkeypatch.setattr(daemon.evdev, "list_devices", lambda: list(devices))
    monkeypatch.setattr(daemon.evdev, "InputDevice", devices.__getitem__)
    monkeypatch.setattr(daemon.evdev, "UInput", create)
    return types.SimpleNamespace(start=start, pads=pads, watches=watches, timers=timers, fire=fire)


def _pad_event(d, monkeypatch, etype, code, value):
    event = d._EV.pack(0, 0, etype, code, value)
    with monkeypatch.context() as patch:
        patch.setattr(daemon.os, "read", lambda fd, size: event)
        assert d._on_pad_fd(d.pad.fd, GLib.IO_IN) is True


def _pad_upload(d, monkeypatch, vid=0, length=200):
    effect = daemon.ff.Effect(E.FF_RUMBLE, vid, 0, daemon.ff.Trigger(0, 0),
                              daemon.ff.Replay(length, 0), daemon.ff.EffectType())
    d.pad.request = types.SimpleNamespace(effect=effect, retval=None)
    _pad_event(d, monkeypatch, E.EV_UINPUT, E.UI_FF_UPLOAD, 21)
    assert d.pad.acks.pop() is d.pad.request
    assert d.pad.request.retval == 0


def _pad_erase(d, monkeypatch, vid=0):
    d.pad.request = types.SimpleNamespace(effect_id=vid, retval=None)
    _pad_event(d, monkeypatch, E.EV_UINPUT, E.UI_FF_ERASE, 22)
    assert d.pad.acks.pop() is d.pad.request
    assert d.pad.request.retval == 0


def _neutral_pad_events(pad):
    return ([(E.EV_KEY, code, 0) for code in pad.caps[E.EV_KEY]]
            + [(E.EV_ABS, code, 0) for code, _ in pad.caps[E.EV_ABS]]
            + [(E.EV_SYN, E.SYN_REPORT, 0)])


def test_virtual_pad_present_in_desktop_and_through_two_mode_cycles(pad_env):
    d = pad_env.start()
    pad, watch = d.pad, d.pad_watch
    assert d.core.mode == "desktop" and pad_env.pads == [pad]
    assert pad_env.watches[watch][2] == d._on_pad_fd
    assert all(info.fuzz == 0 for _, info in pad.caps[E.EV_ABS])  # the kernel must pass through exact zero
    d._run([("pad_key", "BTN_A", 1), ("pad_abs", "ABS_X", 100)])
    assert not pad.events

    for now in (0, 10):
        d._run(d.core.button("start", True, now))
        d._run(d.core.button("start", False, now + 0.1))
        assert d.local_gamepad
        for name in ("b", "l2", "up", "start"):
            d._run(d.core.button(name, True, now + 0.2))
        d._run(d.core.axis("lx", 0.5, now + 0.3))
        assert (E.EV_KEY, E.BTN_A, 1) in pad.events
        assert (E.EV_ABS, E.ABS_Z, 255) in pad.events
        assert (E.EV_ABS, E.ABS_HAT0Y, -1) in pad.events
        assert (E.EV_ABS, E.ABS_X, 16384) in pad.events
        pad.events.clear()
        d._run(d.core.tick(now + 2.0))  # hold Start, including the core's final Start release
        assert d.core.mode == "desktop" and pad.events == _neutral_pad_events(pad)
        assert d.pad is pad and d.pad_watch == watch and not pad.closed
        for name in ("b", "l2", "up", "start"):
            d._run(d.core.button(name, False, now + 2.1))
        pad.events.clear()
    assert pad_env.pads == [pad]


def test_missing_physical_gamepad_keeps_virtual_pad_available(pad_env, monkeypatch, caplog):
    d = pad_env.start(physical=False)
    assert d.gamepad is None and d.pad is pad_env.pads[0]
    assert len(d.devices) == 2 and "not found" in caplog.text
    _pad_upload(d, monkeypatch)
    d._run(d.core.request_gamepad())
    _pad_event(d, monkeypatch, E.EV_FF, 0, 1)
    pad_env.fire(d.motor_timer)
    _pad_erase(d, monkeypatch)
    assert not d.pad_ff and not d.pad_effects


@pytest.mark.parametrize("failure", ["uinput", "watch"])
def test_virtual_pad_creation_failure_retries_on_mode_switch(pad_env, monkeypatch, caplog, failure):
    create, watch = daemon.evdev.UInput, GLib.io_add_watch

    def create_failed(caps, name, **kwargs):
        if name == "Microsoft X-Box 360 pad":
            raise OSError("cannot open uinput")
        return create(caps, name, **kwargs)

    def watch_failed(fd, cond, fn, *args):
        if fn.__name__ == "_on_pad_fd":
            raise RuntimeError("cannot add watch")
        return watch(fd, cond, fn, *args)

    with monkeypatch.context() as patch:
        if failure == "uinput":
            patch.setattr(daemon.evdev, "UInput", create_failed)
        else:
            patch.setattr(GLib, "io_add_watch", watch_failed)
        d = pad_env.start()
    assert "cannot create virtual Xbox pad" in caplog.text
    assert d.pad is None and d.pad_watch is None and d.core.mode == "desktop"
    assert all(pad.closed for pad in pad_env.pads)
    d._run(d.core.button("a", True, 0))
    assert (E.EV_KEY, E.BTN_LEFT, 1) in d.mouse.events
    d._run(d.core.request_gamepad())
    assert d.pad is pad_env.pads[-1] and not d.pad.closed and d.pad_watch


def test_queued_game_vibration_does_not_play_after_gamepad_mode(pad_env, monkeypatch):
    d = pad_env.start()
    d.gamepad.uploads.clear()
    d._run(d.core.request_gamepad())
    _pad_upload(d, monkeypatch)
    _pad_event(d, monkeypatch, E.EV_FF, 0, 1)
    timer = d.motor_timer
    flush, args = pad_env.timers[timer]
    d._run(d.core.request_desktop())
    assert timer not in pad_env.timers
    flush(*args)  # a callback dispatched after the transition must be harmless too
    assert not d.gamepad.uploads and not d.gamepad.writes and not d.pad_ff
    assert not d.motor_pending_upload and not d.motor_pending_play and 0 in d.pad_effects


def test_endless_effect_survives_mode_cycle_and_needs_a_fresh_play(pad_env, monkeypatch):
    d = pad_env.start()
    _pad_upload(d, monkeypatch, length=0)
    definition = d.pad_effects[0]
    assert d.motor_timer is None
    for _ in range(2):
        writes_before = len(d.gamepad.writes)
        d._run(d.core.request_gamepad())
        assert d.motor_timer is None and not d.pad_ff and len(d.gamepad.writes) == writes_before
        _pad_event(d, monkeypatch, E.EV_FF, 0, 1)
        pad_env.fire(d.motor_timer)
        physical = d.pad_ff[0]
        assert d.gamepad.uploads[-1].ff_replay.length == daemon.MOTOR_GAME_MAX_MS
        assert d.gamepad.writes[-1] == (E.EV_FF, physical, 1)
        pad_env.fire(d.motor_refresh_timer)
        assert d.gamepad.writes[-2:] == [(E.EV_FF, physical, 1)] * 2

        timer = d.motor_refresh_timer
        refresh, args = pad_env.timers[timer]
        d._run(d.core.request_desktop())
        assert timer not in pad_env.timers
        assert d.gamepad.motor_events[-2:] == [(E.EV_FF, physical, 0), ("erase", physical)]
        writes_after = list(d.gamepad.writes)
        refresh(*args)
        _pad_event(d, monkeypatch, E.EV_FF, 0, 1)
        assert d.gamepad.writes == writes_after and d.motor_refresh_timer is None and d.motor_timer is None
        assert d.pad_effects[0] is definition and definition.id == 0 and definition.ff_replay.length == 0


def test_motor_refresh_skips_missing_physical_effect(pad_env, monkeypatch):
    d = pad_env.start()
    d._run(d.core.request_gamepad())
    for vid in (0, 1):
        _pad_upload(d, monkeypatch, vid=vid, length=0)
        _pad_event(d, monkeypatch, E.EV_FF, vid, 1)
    pad_env.fire(d.motor_timer)
    assert d.motor_game_active == {0, 1}
    del d.pad_ff[0]
    d.gamepad.writes.clear()
    pad_env.fire(d.motor_refresh_timer)
    assert d.gamepad.writes == [(E.EV_FF, d.pad_ff[1], 1)]


def test_inactive_erase_and_reused_effect_id(pad_env, monkeypatch):
    d = pad_env.start()
    d._run(d.core.request_gamepad())
    _pad_upload(d, monkeypatch, vid=3, length=0)
    _pad_event(d, monkeypatch, E.EV_FF, 3, 1)
    pad_env.fire(d.motor_timer)
    first_id = d.pad_ff[3]
    d._run(d.core.request_desktop())
    motor_events = d.gamepad.motor_events.copy()
    _pad_erase(d, monkeypatch, vid=3)
    assert not d.pad_effects and d.gamepad.motor_events == motor_events
    d._run(d.core.request_gamepad())
    _pad_event(d, monkeypatch, E.EV_FF, 3, 1)
    assert d.motor_timer is None
    _pad_upload(d, monkeypatch, vid=3, length=175)
    _pad_event(d, monkeypatch, E.EV_FF, 3, 1)
    pad_env.fire(d.motor_timer)
    assert d.gamepad.uploads[-1].id == -1 and d.pad_ff[3] != first_id
    assert d.gamepad.uploads[-1].ff_replay.length == 175 and not d.motor_game_active


def test_upload_and_erase_acknowledged_on_physical_error(pad_env, monkeypatch):
    d = pad_env.start()
    d._run(d.core.request_gamepad())

    def failed(*args):
        raise OSError("physical gamepad I/O error")

    with monkeypatch.context() as patch:
        patch.setattr(d.gamepad, "upload_effect", failed)
        _pad_upload(d, monkeypatch)
        pad_env.fire(d.motor_timer)
    assert 0 in d.pad_effects and not d.pad_ff
    _pad_event(d, monkeypatch, E.EV_FF, 0, 1)
    pad_env.fire(d.motor_timer)
    assert 0 in d.pad_ff
    monkeypatch.setattr(d.gamepad, "erase_effect", failed)
    _pad_erase(d, monkeypatch)
    assert not d.pad_ff and not d.pad_effects


class FakeExternalSocket:
    def __init__(self, hello):
        self.incoming = hello
        self.sent = []
        self.closed = self.fail_send = False

    def settimeout(self, timeout):
        pass

    def connect(self, path):
        pass

    def fileno(self):
        return 200

    def send(self, data):
        if self.fail_send:
            raise OSError("peer disconnected")
        self.sent.append(daemon.BT_EVENT.unpack(data))

    def recv(self, size):
        return self.incoming

    def close(self):
        self.closed = True


def _external_socket(monkeypatch, hello=b"hello usb"):
    sock = FakeExternalSocket(hello)
    monkeypatch.setattr(daemon, "socket", types.SimpleNamespace(
        AF_UNIX=1, SOCK_SEQPACKET=2, socket=lambda *_: sock))
    return sock


def test_external_socket_lost_mid_batch_drops_remaining_actions(pad_env, monkeypatch):
    d = pad_env.start()
    sock = _external_socket(monkeypatch, b"hello switch-bt")
    d._request_bt()
    assert d.bt is sock and d.core.mode == "gamepad" and not d.local_gamepad
    sock.sent.clear()
    send = sock.send

    def send_one(data):
        send(data)
        sock.fail_send = True

    sock.send = send_one
    commands = []
    d._command = commands.append
    actions = d.core.button("right", True, 0)
    d._run(actions + [("pad_key", "BTN_A", 1), ("cmd", "volume_up")])
    assert sock.sent == [(E.EV_ABS, E.ABS_HAT0X, 1)]
    assert sock.closed and d.bt is None and d.core.mode == "desktop"
    assert not d.pad.events and not commands


@pytest.mark.parametrize("hello", [b"hello bt", b"hello usb", b"hello switch", b"hello switch-bt"])
def test_external_mode_neutralizes_local_pad(pad_env, monkeypatch, hello):
    d = pad_env.start()
    d._run(d.core.request_gamepad())
    d._run(d.core.button("b", True, 0))
    d._run(d.core.axis("lx", 0.5, 0))
    pad = d.pad
    pad.events.clear()
    sock = _external_socket(monkeypatch, hello)
    d._request_bt()
    assert d.bt is sock and not d.local_gamepad
    assert d.pad is pad and pad.events == _neutral_pad_events(pad)
    pad.events.clear()
    d._run(d.core.button("b", False, 1))
    assert sock.sent[-1] == (E.EV_KEY, E.BTN_A, 0)
    assert not pad.events


def test_pc_rumble_plays_in_external_mode_while_virtual_pad_rumble_stays_off(pad_env, monkeypatch):
    d = pad_env.start()
    d._run(d.core.request_gamepad())
    _pad_upload(d, monkeypatch, length=0)
    _pad_event(d, monkeypatch, E.EV_FF, 0, 1)
    pad_env.fire(d.motor_timer)
    physical = d.pad_ff[0]
    refresh, refresh_args = pad_env.timers[d.motor_refresh_timer]
    _pad_upload(d, monkeypatch, vid=1)
    _pad_event(d, monkeypatch, E.EV_FF, 1, 1)
    flush, flush_args = pad_env.timers[d.motor_timer]

    sock = _external_socket(monkeypatch)
    d._request_bt()
    assert d.gamepad.motor_events[-2:] == [(E.EV_FF, physical, 0), ("erase", physical)]
    assert not d.pad_ff and not d.motor_pending_upload and not d.motor_pending_play
    assert d.motor_refresh_timer is None and d.motor_timer is None
    assert set(d.pad_effects) == {0, 1}
    d.gamepad.uploads.clear()
    d.gamepad.writes.clear()
    flush(*flush_args)
    refresh(*refresh_args)
    _pad_upload(d, monkeypatch, vid=1)
    _pad_erase(d, monkeypatch, vid=1)
    _pad_event(d, monkeypatch, E.EV_FF, 0, 1)
    assert d.motor_timer is None and not d.gamepad.writes and not d.gamepad.uploads

    sock.incoming = b"rumble 255 40"
    assert d._on_bt_data(sock.fileno(), GLib.IO_IN) is True
    pad_env.fire(d.motor_timer)
    eid = d.motor_ext_ids[daemon.MOTOR_LEVELS]
    assert [effect.ff_replay.length for effect in d.gamepad.uploads] == [daemon.MOTOR_EFFECT_MS] * daemon.MOTOR_LEVELS
    assert d.gamepad.writes == [(E.EV_FF, eid, 1)]
    pad_env.fire(d.motor_refresh_timer)
    assert d.gamepad.writes == [(E.EV_FF, eid, 1)] * 2
    sock.incoming = b""
    assert d._on_bt_data(sock.fileno(), GLib.IO_IN) is False
    assert d.bt is None and d.motor_refresh_timer is None and not d.motor_ext_ids
    assert eid in d.gamepad.erased


def test_recenter_reopens_physical_gamepad_without_recreating_pad(pad_env, monkeypatch):
    d = pad_env.start()
    original, pad, watch = d.gamepad, d.pad, d.pad_watch
    d._run(d.core.request_gamepad())
    _pad_upload(d, monkeypatch, length=0)
    _pad_event(d, monkeypatch, E.EV_FF, 0, 1)
    pad_env.fire(d.motor_timer)
    physical = d.pad_ff[0]
    definition = d.pad_effects[0]
    reopened = FakeGamepad(path=original.path)
    reopened.fd = original.fd
    reopened.capabilities = original.capabilities
    reopened.absinfo = original.absinfo
    monkeypatch.setattr(daemon.evdev, "InputDevice", lambda path: reopened)

    d._recenter()

    assert original.closed and physical in original.erased
    assert d.gamepad is reopened and d.pad is pad and pad_env.pads == [pad] and not pad.closed
    assert d.pad_watch == watch and d.pad_effects[0] is definition and not d.pad_ff
    _pad_event(d, monkeypatch, E.EV_FF, 0, 1)
    pad_env.fire(d.motor_timer)
    assert reopened.uploads[-1].ff_replay.length == daemon.MOTOR_GAME_MAX_MS
    assert reopened.writes[-1] == (E.EV_FF, d.pad_ff[0], 1)


def test_clean_exit_releases_motor_before_the_pad(pad_env, monkeypatch):
    d = pad_env.start()
    d._run(d.core.request_gamepad())
    _pad_upload(d, monkeypatch)
    _pad_event(d, monkeypatch, E.EV_FF, 0, 1)
    pad_env.fire(d.motor_timer)
    gamepad, pad, watch, physical = d.gamepad, d.pad, d.pad_watch, d.pad_ff[0]
    close = pad.close

    def close_pad():
        gamepad.motor_events.append(("close_pad",))
        close()

    pad.close = close_pad
    d.cleanup()
    assert pad.closed and watch not in pad_env.watches and d.pad is None
    assert gamepad.motor_events[-1] == ("close_pad",) and physical in gamepad.erased
    assert gamepad.motor_events.index((E.EV_FF, physical, 0)) < gamepad.motor_events.index(("erase", physical))
    assert not d.pad_effects


def test_mode_feedback_and_controls_preview_play_in_desktop(pad_env):
    d = pad_env.start()
    d._run(d.core.request_gamepad())
    while d.anim:
        d._anim_step()
    d._run(d.core.request_desktop())
    first_pulse = d.step_ids[(d._magnitude(daemon.SPRING_PULSES[0]), daemon.SPRING_PULSE_MS)]
    timer = max(tid for tid, (fn, _) in pad_env.timers.items() if fn == d._play_effect)
    pad_env.fire(timer)
    assert d.gamepad.writes == [(E.EV_FF, first_pulse, 1)]
    while d.anim:
        d._anim_step()
    Path(daemon.runtime_flag("rg35xxh-haptic-preview")).touch()
    d._haptic_preview()
    assert d.gamepad.writes == [(E.EV_FF, first_pulse, 1)] * 2


# ---- M05: an exception in an input callback ends the daemon instead of leaving it half dead
def test_input_loop_error_ends_the_daemon():
    d = bare_daemon()
    d.ticks = 0
    d.core = types.SimpleNamespace(tick=lambda now: 1 / 0)
    GLib.idle.clear()
    assert d._tick() is False
    assert GLib.idle == [d._quit]


def test_device_input_error_ends_the_daemon():
    d = bare_daemon()
    dev = FakeGamepad()
    dev.read = lambda: [types.SimpleNamespace(type=E.EV_KEY, code=next(iter(daemon.HW_BUTTONS)), value=1)]
    d.core = types.SimpleNamespace(button=lambda *a: (_ for _ in ()).throw(KeyError("boom")))
    GLib.idle.clear()
    assert d._on_device(3, GLib.IO_IN, dev) is False
    assert GLib.idle == [d._quit]


def test_device_read_oserror_keeps_running():
    d = bare_daemon()
    dev = FakeGamepad()

    def read():
        raise OSError(5, "EIO")
    dev.read = read
    GLib.idle.clear()
    assert d._on_device(3, GLib.IO_IN, dev) is True
    assert GLib.idle == []


# ---- M06: events dropped by the kernel are recovered from the device's state
class Core:
    def __init__(self, held=()):
        self.held = dict.fromkeys(held, 0.0)
        self.calls = []

    def button(self, name, pressed, t):
        self.calls.append((name, pressed))
        if pressed:
            self.held[name] = t
        else:
            self.held.pop(name, None)
        return []

    def axis(self, name, value, t):
        self.calls.append((name, round(value, 2)))
        return []


def _ev(t, code, value=0):
    return types.SimpleNamespace(type=t, code=code, value=value)


def _dropped_gamepad(events, active=(), axes=None):
    dev = FakeGamepad()
    dev.read = lambda: list(events)
    dev.active_keys = lambda: list(active)
    keys = list(daemon.HW_BUTTONS)
    dev.capabilities = lambda: {E.EV_KEY: keys, E.EV_ABS: []}
    dev.absinfo = lambda code: types.SimpleNamespace(value=(axes or {}).get(code, 0))
    return dev


A = next(c for c, n in daemon.HW_BUTTONS.items() if n == "a")
B = next(c for c, n in daemon.HW_BUTTONS.items() if n == "b")


def test_release_lost_in_a_queue_overflow_is_recovered():
    d = bare_daemon()
    d.core = Core(held=["a"])
    d._run = lambda actions: None
    # A was released while the queue overflowed: the kernel sends SYN_DROPPED, maybe stale
    # events, then SYN_REPORT; the device now reports A up.
    dev = _dropped_gamepad([_ev(E.EV_SYN, E.SYN_DROPPED), _ev(E.EV_KEY, B, 1),
                            _ev(E.EV_SYN, E.SYN_REPORT)], active=[])
    d.gamepad = dev
    assert d._on_device(3, GLib.IO_IN, dev) is True
    assert ("a", False) in d.core.calls and "a" not in d.core.held
    assert ("b", True) not in d.core.calls            # the stale event inside the gap is skipped
    assert d.dropped == set()


def test_resync_presses_held_buttons_and_reads_the_sticks():
    d = bare_daemon()
    d.core = Core()
    d._run = lambda actions: None
    d.absinfo = {E.ABS_X: types.SimpleNamespace(min=-100, max=100)}
    d.axis_offset, d.hw = {}, {}
    dev = _dropped_gamepad([_ev(E.EV_SYN, E.SYN_DROPPED), _ev(E.EV_SYN, E.SYN_REPORT)],
                           active=[B], axes={E.ABS_X: 50})
    d.gamepad = dev
    d._on_device(3, GLib.IO_IN, dev)
    assert d.core.calls == [("b", True), ("lx", 0.5)]


def test_events_after_the_gap_are_handled_normally():
    d = bare_daemon()
    d.core = Core()
    d._run = lambda actions: None
    dev = _dropped_gamepad([_ev(E.EV_SYN, E.SYN_DROPPED), _ev(E.EV_SYN, E.SYN_REPORT),
                            _ev(E.EV_KEY, A, 1), _ev(E.EV_SYN, E.SYN_REPORT)])
    d.gamepad = None                                   # not the gamepad: no stick read
    d._on_device(3, GLib.IO_IN, dev)
    assert d.core.calls == [("a", True)]


# ---- M07: a device that cannot be grabbed is not used
def _open_with(monkeypatch, devs):
    by_path = {x.path: x for x in devs}
    monkeypatch.setattr(daemon.evdev, "list_devices", lambda: list(by_path))
    monkeypatch.setattr(daemon, "_input_device_name", lambda p: by_path[p].name)
    monkeypatch.setattr(daemon.time, "sleep", lambda s: None)
    d = bare_daemon()
    d.gamepad = None
    d.setup_calls = 0
    d.opened = []

    def open_device(path):
        d.opened.append(path)
        return by_path[path]

    monkeypatch.setattr(daemon.evdev, "InputDevice", open_device)
    d._setup_gamepad = lambda: setattr(d, "setup_calls", d.setup_calls + 1)
    d._watch = lambda dev: None
    return d


def test_gamepad_that_cannot_be_grabbed_ends_start_up(monkeypatch):
    pad = FakeGamepad(grab_error=OSError(16, "EBUSY"))
    vol = FakeGamepad("gpio-keys-volume", "/dev/input/event2")
    pwr = FakeGamepad("axp20x-pek", "/dev/input/event0")
    d = _open_with(monkeypatch, [pad, vol, pwr])
    with pytest.raises(RuntimeError):
        d._open_devices(wait=1.0)
    assert pad.grabs == daemon.GRAB_TRIES and pad.closed
    assert d.gamepad is None and d.setup_calls == 0
    assert all(x.closed for x in (vol, pwr) if x not in d.devices)


def test_other_device_that_cannot_be_grabbed_is_left_out(monkeypatch):
    pad = FakeGamepad()
    vol = FakeGamepad("gpio-keys-volume", "/dev/input/event2", grab_error=OSError(16, "EBUSY"))
    pwr = FakeGamepad("axp20x-pek", "/dev/input/event0")
    d = _open_with(monkeypatch, [pad, vol, pwr])
    d._open_devices(wait=1.0)
    assert vol.closed and vol not in d.devices
    assert d.gamepad is pad and d.setup_calls == 1 and pwr in d.devices


def test_busy_gamepad_released_in_time_is_used(monkeypatch):
    pad = FakeGamepad()
    calls = {"n": 0}

    def flaky():
        calls["n"] += 1
        if calls["n"] < 3:
            raise OSError(16, "EBUSY")
    pad.grab = flaky
    vol = FakeGamepad("gpio-keys-volume", "/dev/input/event2")
    pwr = FakeGamepad("axp20x-pek", "/dev/input/event0")
    d = _open_with(monkeypatch, [pad, vol, pwr])
    d._open_devices(wait=1.0)
    assert d.gamepad is pad and not pad.closed and calls["n"] == 3


def _builtins(pad):
    return [pad, FakeGamepad("gpio-keys-volume", "/dev/input/event2"),
            FakeGamepad("axp20x-pek", "/dev/input/event0")]


def test_joypad_without_ev_abs_maps_buttons_and_skips_stick_work(monkeypatch, tmp_path):
    pad = FakeGamepad()
    pad.capabilities = lambda: {E.EV_KEY: [A], E.EV_FF: []}
    pad.active_keys = lambda: []
    pad.read = lambda: [_ev(E.EV_KEY, A, 1), _ev(E.EV_ABS, E.ABS_X, 100),
                        _ev(E.EV_SYN, E.SYN_DROPPED), _ev(E.EV_SYN, E.SYN_REPORT)]
    d = _open_with(monkeypatch, _builtins(pad))
    d.core = daemon.Core()
    d._setup_gamepad = daemon.Daemon._setup_gamepad.__get__(d)
    d._open_devices()
    assert d.gamepad is pad and d.core.axes == d.absinfo == {}
    assert pad.uploads  # lack of axes does not discard independent rumble capabilities
    opened = d.opened.copy()
    assert d._recenter() is True
    assert d.opened == opened and pad.grabs == 1
    actions = []
    d._run = actions.extend
    assert d._on_device(3, GLib.IO_IN, pad) is True
    assert actions == [("mouse", "left", True), ("mouse", "left", False)]
    assert d.core.request_gamepad() == [("mode", "gamepad")]
    assert d.core.button("right", True, 1.0) == [("pad_abs", "ABS_HAT0X", 1),
                                                 ("pad_abs", "ABS_HAT0Y", 0)]
    d.core.request_desktop()
    d.ticks = 9
    d.stick_feed = d.osk_visible = False
    for method in ("_layout_reload", "_config_reload", "_haptic_requests", "_haptic_preview",
                   "_rec_check", "_focus_check"):
        monkeypatch.setattr(d, method, lambda *args: None)
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))
    (tmp_path / daemon.STICK_WANT).touch()

    def unexpected(*args):
        pytest.fail("an axes-less gamepad should skip stick processing")

    d.core._stick_velocity = d._stick_feed_check = unexpected
    assert d._tick_body() is True
    assert not (tmp_path / daemon.STICK_FEED).exists()


def test_stick_gamepad_keeps_all_four_reports(monkeypatch):
    pad = FakeGamepad()
    pad.capabilities = lambda: {E.EV_ABS: [(code, None) for code in daemon.HW_AXES]}
    d = _open_with(monkeypatch, _builtins(pad))
    d.core = daemon.Core()
    d._setup_gamepad = daemon.Daemon._setup_gamepad.__get__(d)
    d._open_devices()
    assert d.core.request_gamepad() == [("mode", "gamepad"), ("pad_abs", "ABS_X", 0),
                                        ("pad_abs", "ABS_Y", 0), ("pad_abs", "ABS_RX", 0),
                                        ("pad_abs", "ABS_RY", 0)]


class FakeLid(FakeGamepad):
    def __init__(self, shut=False):
        super().__init__(daemon.LID_DEVICE, "/dev/input/event3")
        self.shut = shut
        self.events = []

    def capabilities(self):
        return {E.EV_SW: [E.SW_LID]}

    def read(self):
        return self.events


def test_lid_state_uses_eviocgsw_on_the_owned_fd(monkeypatch):
    d = bare_daemon()
    d.lid = types.SimpleNamespace(fd=17)
    calls = []
    monkeypatch.setattr(daemon.E, "SW_LID", 0)
    fcntl = types.SimpleNamespace(ioctl=lambda *args: calls.append(args) or b"\x01")
    monkeypatch.setitem(sys.modules, "fcntl", fcntl)
    assert d._read_lid() is True
    assert calls == [(17, 0x8001451B, b"\0")]


@pytest.mark.parametrize("has_lid, has_switch", [(False, True), (True, True), (True, False)])
def test_only_profile_lids_with_sw_lid_are_watched(monkeypatch, has_lid, has_switch):
    lid = FakeLid(shut=True)
    if not has_switch:
        lid.capabilities = lambda: {}
    d = _open_with(monkeypatch, _builtins(FakeGamepad()) + [lid])
    d.model = d.model._replace(has_lid=has_lid)
    d._read_lid = lambda: lid.shut
    watched = []
    d._watch = watched.append
    d._open_devices()
    assert (lid.path in d.opened) == has_lid
    enabled = has_lid and has_switch
    assert (d.lid is lid) == (lid in watched) == enabled
    assert lid.grabs == int(enabled)
    assert d.lid_closed is (True if enabled else None)
    assert d.lid_request is None                  # a daemon starting closed takes no action


@pytest.fixture
def lid_daemon(monkeypatch, tmp_path):
    d = bare_daemon()
    d.lid = FakeLid()
    d.lid_closed = d.lid.shut
    d.core = daemon.Core()
    d._read_lid = lambda: d.lid.shut
    d._idle_nudge = lambda: None
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))
    monkeypatch.setattr(daemon, "LOWPOWER_STATE", str(tmp_path / "lowpower"))
    commands = []

    def popen(argv, **kw):
        assert argv[:4] == ("timeout", "--foreground", "--kill-after=1s", "10s")
        commands.append(argv[4:])
        child = types.SimpleNamespace(returncode=None)
        child.poll = lambda: child.returncode
        child.terminate = lambda: setattr(child, "returncode", 143)
        return child

    monkeypatch.setattr(daemon.subprocess, "Popen", popen)

    def edge(closed, at, events=None):
        monkeypatch.setattr(daemon.time, "monotonic", lambda: at)
        d.lid.shut = closed
        d.lid.events = events if events is not None else [_ev(E.EV_SW, E.SW_LID, int(closed))]
        assert d._on_device(3, GLib.IO_IN, d.lid) is True

    return d, edge, commands


def test_lid_debounces_edges_and_reopen_cancels_pending_sleep(lid_daemon):
    d, edge, commands = lid_daemon
    edge(True, 0.0)
    edge(False, 0.02)
    edge(True, 0.04)
    edge(True, 0.08)
    d._lid_tick(0.16)
    assert commands == []
    d._lid_tick(0.2)
    assert commands == [("rg35xxh-sleep",)]
    child = d.lid_job[1]
    edge(True, 0.24)
    d._lid_tick(0.4)
    assert len(commands) == 1
    edge(False, 0.42)
    d._lid_tick(0.6)
    assert child.returncode == 143 and not d.lid_closed
    d._lid_tick(0.61)
    assert d.lid_job is None and len(commands) == 1


def test_lid_screen_on_is_serialized_after_screen_off(lid_daemon, tmp_path):
    d, edge, commands = lid_daemon
    d.core.s["lid_action"] = "screen_off"
    edge(True, 0.0)
    d._lid_tick(0.2)
    child = d.lid_job[1]
    edge(False, 0.3)
    d._lid_tick(0.5)
    assert commands == [("rg35xxh-screen-off", "--music")]
    d.core.s["lid_action"] = "sleep"   # opening still restores what the close did
    (tmp_path / "rg35xxh-screen-off").write_text("music\n")
    child.returncode = 0
    d._lid_tick(0.6)
    assert commands[-1] == ("rg35xxh-screen-on",) and len(commands) == 2


@pytest.mark.parametrize("mode, bt", [("gamepad", None), ("desktop", object())])
def test_lid_edges_in_controller_modes_are_never_replayed(lid_daemon, mode, bt, tmp_path):
    d, edge, commands = lid_daemon
    d.core.mode, d.bt = mode, bt
    edge(True, 0.0)
    d.core.mode, d.bt = "desktop", None
    d._lid_tick(0.2)
    assert d.lid_closed and commands == []
    d.core.mode, d.bt = mode, bt
    (tmp_path / "rg35xxh-screen-off").touch()
    edge(False, 0.3)
    d._lid_tick(0.5)
    d.core.mode, d.bt = "desktop", None
    d._lid_tick(0.6)
    assert not d.lid_closed and commands == []


def test_lid_recovers_switch_state_after_queue_overflow(lid_daemon):
    d, edge, commands = lid_daemon
    edge(True, 0.0, [_ev(E.EV_SYN, E.SYN_DROPPED), _ev(E.EV_SW, E.SW_LID, 0),
                     _ev(E.EV_SYN, E.SYN_REPORT)])
    d._lid_tick(0.2)
    assert d.lid_closed and commands == [("rg35xxh-sleep",)]


def test_lid_close_does_not_suspend_from_screen_off(lid_daemon, tmp_path):
    d, edge, commands = lid_daemon
    (tmp_path / "lowpower").mkdir()
    edge(True, 0.0)
    d._lid_tick(0.2)
    assert d.lid_closed and commands == []


def test_failed_lid_command_is_logged_without_retry(lid_daemon, caplog):
    d, edge, commands = lid_daemon
    edge(True, 0.0)
    d._lid_tick(0.2)
    d.lid_job[1].returncode = 124
    d._lid_tick(0.4)
    assert "rg35xxh-sleep exited with status 124" in caplog.text
    edge(True, 0.5)
    d._lid_tick(1.0)
    assert d.lid_job is None and commands == [("rg35xxh-sleep",)]


def test_lost_lid_closes_after_the_motor_is_released(monkeypatch, tmp_path):
    d = bare_daemon()
    lid = FakeLid()
    d.lid = lid
    d.devices = [lid]
    d.pad = None
    steps = []
    d._release_effects = lambda: steps.append("stop motor")
    lid.ungrab = lambda: steps.append("ungrab lid")
    lid.close = lambda: steps.append("close lid")
    monkeypatch.setattr(daemon, "HEARTBEAT", str(tmp_path / "alive"))
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))
    GLib.idle.clear()
    assert d._on_device(3, GLib.IO_HUP, lid) is False
    assert GLib.idle == [d._quit]
    d.cleanup()
    assert steps == ["stop motor", "ungrab lid", "close lid"]


@pytest.fixture
def model_reader(monkeypatch):
    reader = daemon.device_profile
    reader.current.cache_clear()
    monkeypatch.setattr(sys, "path", sys.path.copy())
    yield reader
    reader.current.cache_clear()


def test_missing_profile_helper_logs_once_and_keeps_rg35xx_h_values(model_reader, monkeypatch, caplog):
    monkeypatch.setitem(sys.modules, "handtop_profile", None)
    monkeypatch.delenv("HANDTOP_INTERNAL_OUTPUT", raising=False)
    model = model_reader.current()
    assert model == model_reader.DeviceProfile(True, False, "DSI-1", "/sys/class/leds/red:status")
    assert model_reader.current() is model
    assert caplog.text.count("device profile helper unavailable") == 1


def test_unusable_profile_keeps_defaults_and_skips_lid_and_led(model_reader, monkeypatch):
    monkeypatch.setenv("HANDTOP_INTERNAL_OUTPUT", "HEADLESS-1")
    fake = types.SimpleNamespace(load=lambda: None, display=object())
    monkeypatch.setitem(sys.modules, "handtop_profile", fake)
    assert model_reader.current() == model_reader.DeviceProfile(True, False, "HEADLESS-1", None)


@pytest.mark.parametrize("sticks", [2, 1, 0])
def test_model_defaults_with_the_shipped_system_config(model_reader, monkeypatch, tmp_path, sticks):
    has_sticks = sticks > 0
    fake = types.SimpleNamespace(
        load=lambda: {"input.lid": not has_sticks},
        display=types.SimpleNamespace(has_sticks=lambda: has_sticks, stick_count=lambda: sticks,
                                      internal_output=lambda: "HEADLESS-1",
                                      led_path=lambda function: "/test/status" if function == "status" else None),
    )
    monkeypatch.setitem(sys.modules, "handtop_profile", fake)
    assert model_reader.current() == model_reader.DeviceProfile(has_sticks, not has_sticks, "HEADLESS-1",
                                                               "/test/status", sticks)
    system = Path(__file__).resolve().parents[3] / "overlay/etc/rg35xxh/input.conf"
    layers = [("system", system)]
    cfg = daemon.config.load_layers(layers, now=0)
    core = daemon.Core(cfg.settings, cfg.bindings)
    if sticks == 2:
        assert list(core.bind.items()) == list(daemon.Core().bind.items())
        assert core.s == daemon.Core().s
    elif sticks == 1:
        # the stick points; Y + stick (or D-pad) scrolls; L3 keeps copy; R3 doesn't exist
        assert core.bind == dict(daemon.Core().bind, y="scroll_modifier", r3="none")
        assert core.bind["l3"] == "copy"
    else:
        assert core.bind == dict(daemon.Core().bind, y="scroll_modifier", l3="none", r3="none")
        assert daemon.config.minimal_problems(bindings={"right": "none"})
        profile, boot = tmp_path / "default.conf", tmp_path / "boot.conf"
        profile.write_text("[desktop]\ny = none\nl3 = copy\n")
        boot.write_text("[desktop]\ny = paste\n")
        layers += [("profile", profile), ("boot", boot)]
        cfg = daemon.config.load_layers(layers, now=0)
        assert {name: cfg.bindings[name] for name in ("y", "l3", "r3")} == {
            "y": "paste", "l3": "copy", "r3": "none",
        }


def test_profile_without_stick_count_keeps_two_sticks(model_reader, monkeypatch):
    """An older profile helper (has_sticks only): two sticks or none, as before."""
    fake = types.SimpleNamespace(
        load=lambda: {"input.lid": False},
        display=types.SimpleNamespace(has_sticks=lambda: True, internal_output=lambda: "DSI-1",
                                      led_path=lambda function: None),
    )
    monkeypatch.setitem(sys.modules, "handtop_profile", fake)
    assert model_reader.current().sticks == 2


@pytest.mark.parametrize(("sticks", "read"), [
    (2, {E.ABS_X: "lx", E.ABS_Y: "ly", E.ABS_RX: "rx", E.ABS_RY: "ry"}),
    (1, {E.ABS_X: "lx", E.ABS_Y: "ly"}),
    (0, {}),
])
def test_setup_gamepad_reads_only_the_sticks_the_model_has(sticks, read):
    """The RG40XX V declares four axes but has one stick: the right pair is never read."""
    d = bare_daemon()
    d.core = types.SimpleNamespace(axes={}, s={"haptic_strength": 1.0})
    d.model = d.model._replace(has_sticks=sticks > 0, sticks=sticks)
    info = types.SimpleNamespace(min=-100, max=100)
    d.gamepad = types.SimpleNamespace(capabilities=lambda: {
        E.EV_ABS: [(code, info) for code in (E.ABS_X, E.ABS_Y, E.ABS_RX, E.ABS_RY)]})
    d._setup_gamepad()
    assert set(d.absinfo) == set(read)
    assert set(d.core.axes) == set(read.values())


def test_external_wake_uses_the_profile_output(monkeypatch, tmp_path):
    d = bare_daemon()
    d.model = d.model._replace(internal_output="HEADLESS-1")
    d.ext, d.bt_watch = "usb", None
    d.gamepad = None
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))
    dark = tmp_path / daemon.EXT_DARK
    dark.touch()
    commands = []
    monkeypatch.setattr(daemon, "spawn", lambda *argv: commands.append(argv))
    d._bt_close()
    assert commands == [("wlopm", "--on", "HEADLESS-1")]
    assert not dark.exists()


def test_shutdown_blinks_only_the_resolved_status_led(monkeypatch, tmp_path, caplog):
    d = bare_daemon()
    d._haptic = lambda: None
    monkeypatch.setattr(daemon, "spawn", lambda *argv: None)
    d._shutdown()
    assert "status LED" not in caplog.text
    d.model = d.model._replace(status_led=str(tmp_path))
    d._shutdown()
    assert (tmp_path / "trigger").read_text() == "timer"


# ---- 2026-11-06: an empty pointer layout (wlr-randr glitch) must not drop the speed to x1

def _layout_daemon(monkeypatch, tmp_path):
    path = tmp_path / "rg35xxh-pointer-layout"
    monkeypatch.setattr(daemon, "runtime_flag", lambda name: str(path))
    d = daemon.Daemon.__new__(daemon.Daemon)
    d.layout = daemon.PointerLayout()
    d.layout_mtime = None
    d.core = types.SimpleNamespace(s={"display_speed_scale": True}, pointer_scale=1.0)
    return d, path


def _write(path, text, mtime):
    path.write_text(text)
    os.utime(path, (mtime, mtime))


def test_empty_layout_keeps_the_monitor_speed(monkeypatch, tmp_path):
    d, path = _layout_daemon(monkeypatch, tmp_path)
    _write(path, '[{"name": "HDMI-A-1", "x": 0, "y": 0, "w": 1920, "h": 1080, "scale": 2.754}]', 1000)
    d._layout_reload()
    big = d.core.pointer_scale
    assert big > 2
    _write(path, "[]", 1001)
    d._layout_reload()
    assert d.core.pointer_scale == big


def test_missing_layout_file_means_handheld_speed(monkeypatch, tmp_path):
    d, path = _layout_daemon(monkeypatch, tmp_path)
    _write(path, '[{"name": "HDMI-A-1", "x": 0, "y": 0, "w": 1920, "h": 1080, "scale": 2.754}]', 1000)
    d._layout_reload()
    path.unlink()
    d._layout_reload()
    assert d.core.pointer_scale == 1.0


def test_spawn_leaves_no_zombie():
    """A program started with spawn() is waited for once it exits (2026-11-11: a finished
    wlogout stayed a zombie and the taskbar's power button stopped opening the menu)."""
    import time
    p = daemon.spawn("true")
    assert p is not None
    for _ in range(100):
        if p.returncode is not None:
            break
        time.sleep(0.02)
    assert p.returncode == 0
    with pytest.raises(ChildProcessError):
        os.waitpid(p.pid, os.WNOHANG)                # already reaped: nothing left to wait for


def test_spawn_missing_program():
    assert daemon.spawn("/nonexistent/rg35xxh-nothing") is None


def _config_daemon(monkeypatch, tmp_path):
    from rg35xxh_inputd import config
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path / "run"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "cfg"))
    (tmp_path / "run").mkdir()
    (tmp_path / "cfg" / "rg35xxh" / "controls").mkdir(parents=True)
    monkeypatch.setattr(config, "SYSTEM", str(tmp_path / "system.conf"))
    monkeypatch.setattr(config, "BOOT", str(tmp_path / "boot.conf"))
    d = daemon.Daemon.__new__(daemon.Daemon)
    d.core = daemon.Core()
    d.layout = daemon.PointerLayout()
    d.hw = {}
    d.gamepad = None
    d.anim = None
    d.haptic_scale = d.core.s["haptic_strength"]
    d.cfg_stamp = config.stamp()
    d.ran = []
    d._run = d.ran.extend
    return d, config


def test_profile_change_is_applied_without_restart(monkeypatch, tmp_path):
    d, config = _config_daemon(monkeypatch, tmp_path)
    with open(config.profile_path("default"), "w") as f:
        f.write("[settings]\npointer_max_speed = 700\n[desktop]\ny = copy\n[hardware]\ninvert_ry = yes\n")
    d._config_reload()
    assert d.core.s["pointer_max_speed"] == 700 and d.core.bind["y"] == "copy"
    assert d.hw["invert_ry"] is True


def test_expired_trial_is_deleted_and_undone(monkeypatch, tmp_path):
    d, config = _config_daemon(monkeypatch, tmp_path)
    with open(config.trial_path(), "w") as f:
        f.write(f"[trial]\nexpires = {config.trial_clock() + 60}\n[desktop]\na = none\n")
    d._config_reload()
    assert d.core.bind["a"] == "none"
    later = config.trial_clock() + 61             # the countdown runs out; the file is untouched
    monkeypatch.setattr(config, "trial_clock", lambda: later)
    d._config_reload()

    assert d.core.bind["a"] == "click_left"
    assert not os.path.exists(config.trial_path())


def test_boot_file_beats_the_profile(monkeypatch, tmp_path):
    d, config = _config_daemon(monkeypatch, tmp_path)
    with open(config.profile_path("default"), "w") as f:
        f.write("[desktop]\na = none\n")
    with open(config.BOOT, "w") as f:
        f.write("[desktop]\na = click_left\n")
    d._config_reload()
    assert d.core.bind["a"] == "click_left"


def test_active_profile_pointer_switches_profile(monkeypatch, tmp_path):
    d, config = _config_daemon(monkeypatch, tmp_path)
    with open(config.profile_path("games"), "w") as f:
        f.write("[settings]\nscroll_speed = 20\n")
    with open(config.active_file(), "w") as f:
        f.write("games\n")
    d._config_reload()
    assert d.core.s["scroll_speed"] == 20
    with open(config.active_file(), "w") as f:
        f.write("../etc/passwd\n")              # not a profile name: back to "default"
    d._config_reload()
    assert d.core.s["scroll_speed"] == daemon.Core().s["scroll_speed"]


def test_haptic_preview_waits_for_the_new_strength_and_skips_gamepad_mode(monkeypatch, tmp_path):
    d, config = _config_daemon(monkeypatch, tmp_path)
    played = []
    d.step_ids = {}
    d._preview_step = lambda: played.append(d.core.s["haptic_strength"]) or False
    monkeypatch.setattr(daemon.GLib, "timeout_add", lambda *a: 1, raising=False)
    d.core.s["haptic_strength"] = 0.5                  # changed, pulses not re-uploaded yet
    open(daemon.runtime_flag("rg35xxh-haptic-preview"), "w").close()
    d._haptic_preview()
    assert played == [] and d.preview_pending
    d.haptic_scale = 0.5                               # re-uploaded
    d._haptic_preview()
    assert played == [0.5] and not d.preview_pending
    d.preview = None
    d.core.mode = "gamepad"
    open(daemon.runtime_flag("rg35xxh-haptic-preview"), "w").close()
    d._haptic_preview()
    assert played == [0.5] and not d.preview_pending


def test_stick_feed_only_while_the_app_asks(monkeypatch, tmp_path):
    import json
    import time
    monkeypatch.setattr(daemon, "runtime_flag", lambda name: str(tmp_path / name))
    d = daemon.Daemon.__new__(daemon.Daemon)
    d.core = daemon.Core()
    d.absinfo = {E.ABS_X: None}
    d.stick_feed = False
    d._stick_feed_check()
    assert not d.stick_feed
    (tmp_path / daemon.STICK_WANT).touch()
    d._stick_feed_check()
    assert d.stick_feed
    d.core.axes["lx"] = 0.5
    d._stick_feed_write()
    data = json.loads((tmp_path / daemon.STICK_FEED).read_text())
    assert data["lx"] == 0.5 and data["deadzone"] == 0.12 and data["mode"] == "desktop"
    old = time.time() - 5                               # the app stopped refreshing it
    os.utime(tmp_path / daemon.STICK_WANT, (old, old))
    d._stick_feed_check()
    assert not d.stick_feed and not (tmp_path / daemon.STICK_FEED).exists()


def _macro_daemon(monkeypatch, tmp_path):
    from rg35xxh_inputd import macros
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    d = daemon.Daemon.__new__(daemon.Daemon)
    d.bt = None
    d.core = daemon.Core()
    d.macro = None
    d.rec_state = None
    d.keyboard = object()
    d.notes = []
    d._notify = lambda key, title, body, ms: d.notes.append((key, title, ms))
    d.ran, d.typed, timers = [], [], []
    d._run = d.ran.extend
    d._type_combo = lambda mods, key: d.typed.append((tuple(mods), key))
    monkeypatch.setattr(daemon.GLib, "timeout_add", lambda ms, fn, *a: timers.append((ms, fn)) or len(timers),
                        raising=False)
    monkeypatch.setattr(daemon.GLib, "source_remove", lambda tid: None, raising=False)
    return d, macros, timers


def test_macro_plays_steps_waits_and_text(monkeypatch, tmp_path):
    d, macros, timers = _macro_daemon(monkeypatch, tmp_path)
    macros.save("m", [("key", "KEY_A"), ("wait", 0.5), ("text", "Hi"), ("down", "KEY_LEFTSHIFT")])
    d._macro_toggle("m")
    assert d.ran == [("key", "KEY_A", True), ("key", "KEY_A", False)]
    assert timers[-1][0] == 500                     # the wait
    timers[-1][1]()                                 # after the wait: the text, then the held key
    assert d.typed == [(("KEY_LEFTSHIFT",), "KEY_H"), ((), "KEY_I")]
    assert d.macro is None                          # ended ...
    assert d.notes == [("macro", "Running macro m", 0), ("macro", "Macro m finished", 2500)]
    assert d.ran[-1] == ("key", "KEY_LEFTSHIFT", False)   # ... letting go of what it held


def test_macro_same_button_again_stops_it(monkeypatch, tmp_path):
    d, macros, timers = _macro_daemon(monkeypatch, tmp_path)
    macros.save("m", [("press", "left"), ("wait", 5)])
    d._macro_toggle("m")
    assert d.macro is not None
    d._macro_toggle("m")
    assert d.macro is None and d.ran[-1] == ("mouse", "left", False)
    assert d.notes[-1] == ("macro", "Macro m stopped", 2500)


def test_recording_armed_toggled_and_saved(monkeypatch, tmp_path):
    import json
    import time as _t
    d, macros, _ = _macro_daemon(monkeypatch, tmp_path)
    monkeypatch.setattr(daemon, "runtime_flag", lambda name: str(tmp_path / name))
    monkeypatch.setattr(daemon, "spawn", lambda *a: None)
    d.rec, d.rec_req, d.rec_mtime = None, None, None
    del d._run                                       # the real _run, to see what it records
    d.mouse = type("M", (), {"write": lambda *a: None, "syn": lambda *a: None})()
    d.keyboard = type("K", (), {"write": lambda *a: None, "syn": lambda *a: None})()
    d.layout = daemon.PointerLayout()
    d.osk_visible = False
    req = tmp_path / "rg35xxh-macro-rec.json"
    req.write_text(json.dumps({"cmd": "arm", "name": "Rec 1", "pointer": False}))
    d._rec_check()
    assert d.rec_state == "armed"
    d._rec_toggle()
    assert d.rec_state == "recording"
    d._run([("mouse", "left", True), ("mouse", "left", False), ("rel", 5, 5)])
    d._rec_toggle()
    assert d.rec_state == "paused"
    d._run([("mouse", "right", True), ("mouse", "right", False)])   # paused: not recorded
    _t.sleep(0.01)
    req.write_text(json.dumps({"cmd": "stop"}))
    os.utime(req, ns=(_t.time_ns(), _t.time_ns() + 10**6))
    d._rec_check()
    assert d.rec_state is None
    assert macros.load("Rec 1")[0] == [("click", "left")]          # the move: pointer was off
    assert json.loads((tmp_path / "rg35xxh-macro-rec.status").read_text())["state"] == "saved"


# ---- Controls audit 2026-11-17 (controls-audit-2026-11-17/REPORT.md)
class FakeOut:
    def __init__(self):
        self.events = []

    def write(self, etype, code, value):
        self.events.append((code, value))

    def syn(self):
        pass


def _out_daemon(monkeypatch, tmp_path):
    d, macros, timers = _macro_daemon(monkeypatch, tmp_path)
    del d._run, d._type_combo                       # the real ones, down to the virtual devices
    d.keyboard, d.mouse = FakeOut(), FakeOut()
    d.layout = daemon.PointerLayout()
    d.osk_visible = False
    d.bt = None
    return d, macros, timers


def test_macro_tap_keeps_a_key_a_button_holds(monkeypatch, tmp_path):   # M10
    d, macros, timers = _out_daemon(monkeypatch, tmp_path)
    ctrl, c = daemon.E.KEY_LEFTCTRL, daemon.E.KEY_C
    d.core = daemon.Core(bindings={"l2": "key:KEY_LEFTCTRL"})
    d._run(d.core.button("l2", True, 0))
    macros.save("Copy", [("combo", "KEY_LEFTCTRL+KEY_C"), ("wait", 1)])
    d._macro_toggle("Copy")
    assert d.keyboard.events == [(ctrl, 1), (c, 1), (c, 0)]      # Ctrl stays down for L2
    d._run(d.core.button("l2", False, 0.5))
    assert d.keyboard.events[-1] == (ctrl, 0)


def test_copy_while_ctrl_is_held_keeps_it_held(monkeypatch, tmp_path):   # M10, typed combos
    d, _, _ = _out_daemon(monkeypatch, tmp_path)
    monkeypatch.setattr(d, "_focused_is_terminal", lambda: False)
    d._run([("key", "KEY_LEFTCTRL", True), ("clipboard", "copy")])
    assert (daemon.E.KEY_LEFTCTRL, 0) not in d.keyboard.events
    d._release_owned()
    assert d.keyboard.events[-1] == (daemon.E.KEY_LEFTCTRL, 0) and not d.owners


def test_unknown_key_is_logged_not_raised(monkeypatch, tmp_path):   # M08, last line of defence
    d, _, _ = _out_daemon(monkeypatch, tmp_path)
    d._run([("key", "not_a_key", True), ("key", "KEY_A", True)])
    assert d.keyboard.events == [(daemon.E.KEY_A, 1)]


def test_macro_step_error_stops_it_and_lets_go(monkeypatch, tmp_path):   # M11
    d, macros, timers = _macro_daemon(monkeypatch, tmp_path)
    macros.save("Broken", [("down", "KEY_LEFTSHIFT"), ("wait", 0.1), ("text", "A")])
    d._macro_toggle("Broken")

    def fail(*_):
        raise OSError("synthetic output failure")
    d._type_combo = fail
    assert timers[-1][1]() is False                 # no exception escapes into GLib
    assert d.macro is None and d.ran[-1] == ("key", "KEY_LEFTSHIFT", False)
    assert d.notes[-1] == ("macro", "Macro Broken stopped", 2500)


def test_macro_volume_steps_do_not_block_and_are_added_up(monkeypatch, tmp_path):   # H03
    d, macros, timers = _macro_daemon(monkeypatch, tmp_path)
    del d._run
    d.bt, d.osk_visible = None, False
    d._osd = lambda *_: None
    started, calls = [], []
    monkeypatch.setattr(daemon.threading, "Thread", lambda target, **kw: types.SimpleNamespace(
        start=lambda: started.append(target)))
    monkeypatch.setattr(daemon.subprocess, "run", lambda argv, **kw: calls.append(argv) or
                        types.SimpleNamespace(stdout="Volume: 0.50", returncode=0))
    monkeypatch.setattr(daemon.Daemon, "_vol_net", 0)
    monkeypatch.setattr(daemon.Daemon, "_vol_busy", False)
    macros.save("Audio", [("do", "volume_up")] * 20)
    d._macro_toggle("Audio")
    assert calls == [] and len(started) == 1        # the input loop ran no wpctl itself
    started[0]()                                    # the worker thread
    assert calls[0][-1] == "100%+" and len(calls) == 2    # one set-volume, one get-volume
    assert daemon.Daemon._vol_busy is False


def test_broken_active_file_falls_back_to_default_and_rescue_still_works(monkeypatch, tmp_path):   # H02
    from rg35xxh_inputd import config
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))
    os.makedirs(config.controls_dir())
    monkeypatch.setattr(config, "SYSTEM", str(tmp_path / "system.conf"))
    monkeypatch.setattr(config, "BOOT", str(tmp_path / "boot.conf"))
    (tmp_path / "boot.conf").write_text("[rescue]\nuse_app_settings = no\n")
    for junk in (b"\xff\xfeG\x00a\x00m\x00e\x00s\x00", b"x" * 100000, b"\n\n", b""):
        with open(config.active_file(), "wb") as f:
            f.write(junk)
        assert config.active_profile() == "default"
        assert config.load_layers().app_settings is False
        config.stamp()


def test_screen_off_flag_music(monkeypatch, tmp_path):
    flag = tmp_path / "rg35xxh-screen-off"
    monkeypatch.setattr(daemon, "runtime_flag", lambda name: str(tmp_path / name))
    d = object.__new__(daemon.Daemon)
    assert d._screen_off_flag() == (False, False)
    flag.write_bytes(b"")                       # rg35xxh-screen-off (plain)
    assert d._screen_off_flag() == (True, False)
    flag.write_bytes(b"music\n")                # rg35xxh-screen-off --music
    assert d._screen_off_flag() == (True, True)
    flag.write_bytes(b"something else\n")
    assert d._screen_off_flag() == (True, False)


def test_idle_nudge_moves_there_and_back():
    d = object.__new__(daemon.Daemon)
    writes = []
    d.mouse = types.SimpleNamespace(write=lambda *a: writes.append(a[1:]),
                                    syn=lambda: writes.append("syn"))
    d._idle_nudge()
    assert writes == [(daemon.E.REL_X, 1), "syn", (daemon.E.REL_X, -1), "syn"]


# ---------------------------------------------------------------- auto-switch per app
def _auto_daemon(monkeypatch, tmp_path):
    d, config = _config_daemon(monkeypatch, tmp_path)
    d.focus, d.focus_watch, d.focus_app, d.auto_profile = None, None, None, None
    d.links, d.links_stamp = {}, None
    d.bt, d.macro, d.trial_until = None, None, None
    d.notes = []
    d._notify = lambda key, title, body, ms: d.notes.append(body)
    for name, speed in (("games", 20), ("reading", 3)):
        with open(config.profile_path(name), "w") as f:
            f.write(f"[settings]\nscroll_speed = {speed}\n")
    with open(config.apps_file(), "w") as f:
        f.write('{"retroarch": "games", "Thunar": "reading", "old": "gone", "../x": "games", "bad": "../etc"}')
    return d, config


def test_linked_app_in_front_uses_its_profile_and_back(monkeypatch, tmp_path):
    d, config = _auto_daemon(monkeypatch, tmp_path)
    default_speed = d.core.s["scroll_speed"]
    d.focus_app = "retroarch"
    d._auto_check()
    assert d.auto_profile == "games" and d.core.s["scroll_speed"] == 20
    assert d.notes == ["Profile: games"]
    d.focus_app = "thunar"                       # a link made from the app menu: case is ignored
    d._auto_check()
    assert d.core.s["scroll_speed"] == 3
    d.focus_app = "foot"                         # not linked: the hand-picked profile again
    d._auto_check()
    assert d.auto_profile is None and d.core.s["scroll_speed"] == default_speed
    assert d.notes == ["Profile: games", "Profile: reading", "Profile: Default"]
    import json
    with open(os.path.join(str(tmp_path / "run"), d.WINDOWS_FILE)) as f:
        assert json.load(f)["auto"] is None


def test_link_to_the_hand_picked_profile_switches_quietly(monkeypatch, tmp_path):
    d, config = _auto_daemon(monkeypatch, tmp_path)
    with open(config.active_file(), "w") as f:
        f.write("games\n")
    d._config_reload()
    d.focus_app = "retroarch"
    d._auto_check()
    assert d.auto_profile == "games" and d.notes == []


def test_link_to_a_missing_profile_is_no_link(monkeypatch, tmp_path):
    d, config = _auto_daemon(monkeypatch, tmp_path)
    d.focus_app = "old"
    d._auto_check()
    assert d.auto_profile is None and d.notes == []
    assert "bad" not in config.read_links()        # not a profile name: dropped when read


def test_switch_waits_for_buttons_macros_and_external_controller(monkeypatch, tmp_path):
    d, config = _auto_daemon(monkeypatch, tmp_path)
    d.focus_app = "retroarch"
    d.core.held["a"] = 0.0                       # a drag in progress
    d._auto_check()
    assert d.auto_profile is None
    del d.core.held["a"]
    d.macro = {"name": "m"}
    d._auto_check()
    assert d.auto_profile is None
    d.macro = None
    d.bt = object()                              # External Controller session: frozen
    d._auto_check()
    assert d.auto_profile is None
    d.bt = None                                  # the session ended: the switch happens now
    d._auto_check()
    assert d.auto_profile == "games"


def test_links_file_is_reread_only_when_it_changes_and_garbage_means_none(monkeypatch, tmp_path):
    d, config = _auto_daemon(monkeypatch, tmp_path)
    d.focus_app = "retroarch"
    d._auto_check()
    assert d.auto_profile == "games"
    with open(config.apps_file(), "wb") as f:
        f.write(b"\xff not json")
    d._auto_check()
    assert d.auto_profile is None
    with open(config.apps_file(), "w") as f:
        f.write('["a list"]')
    assert config.read_links() == {}


def test_terminal_check_uses_the_focus_watcher_when_connected(monkeypatch, tmp_path):
    d, config = _auto_daemon(monkeypatch, tmp_path)
    d.focus = object()
    d.focus_app = "foot"
    assert d._focused_is_terminal()
    d.focus_app = "Thunar"
    assert not d._focused_is_terminal()
