import json
import os
import subprocess
import tempfile
import time
import unittest
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from handtop_profile import read_identity
from handtop_report import collect
from handtop_report.format import DEVICE_FIELDS, LIMITS, validate

_BOOT = datetime(2026, 12, 3, 10).timestamp()


def _row(line, seconds, identifier="systemd", unit=None, transport="stdout", wall=None, comm=None,
         priority=None):
    return json.dumps({
        "PRIORITY": priority,
        "_COMM": comm,
        "__MONOTONIC_TIMESTAMP": str(seconds * 1_000_000),
        "__REALTIME_TIMESTAMP": str(round((_BOOT + (seconds if wall is None else wall)) * 1_000_000)),
        "SYSLOG_IDENTIFIER": identifier,
        "_SYSTEMD_UNIT": unit,
        "_TRANSPORT": transport,
        "MESSAGE": line,
    })


def utc(seconds):
    # Report times are UTC; the test boot time is local, so the expected clock depends on the host.
    return time.strftime("%H:%M:%S", time.gmtime(_BOOT + seconds))


def pairs(events):
    return [(event["source"], event["line"]) for event in events]


class CollectorTests(unittest.TestCase):
    def setUp(self):
        self.tmp = self.enterContext(tempfile.TemporaryDirectory())
        self.root = Path(self.tmp)
        self.model = self.root / "model"
        self.abi = self.root / "boot-abi"
        self.firmware = self.root / "firmware"
        self.firmware.mkdir()
        self.responses = {"journal": [], "kernel": [], "handtop": [], "version": "", "units": ""}
        self.commands = []

        self.enterContext(patch.dict(os.environ, {"HANDTOP_MODEL_FILE": str(self.model),
                                                  "HANDTOP_PROFILE_ROOT": str(self.root)}))
        self.enterContext(patch.object(collect, "_BOOT_ABI", self.abi))
        self.enterContext(patch.object(collect, "_BOOT", self.firmware))
        self.enterContext(patch.object(collect, "_boot_time", return_value=_BOOT))
        self.enterContext(patch.object(collect.Path, "home", return_value=self.root))
        self.enterContext(patch.object(collect.subprocess, "run", side_effect=self.run_command))

        self.profile = SimpleNamespace(
            get=lambda key, default: {"regular": {}, "rev6": {}} if key == "boot.variants" else default,
        )
        self.profiles = SimpleNamespace(read_identity=read_identity, load_files=self.load_profile,
                                        DEFAULT_ROOT=self.tmp)
        self.enterContext(patch.object(collect, "_profile_tools", return_value=self.profiles))

    def run_command(self, args, **kwargs):
        self.commands.append(args)
        self.assertEqual(kwargs["timeout"], collect._COMMAND_TIMEOUT)
        self.assertEqual(kwargs["stderr"], subprocess.DEVNULL)
        self.assertTrue(kwargs["check"])
        if args[0] == "head":
            output = kwargs["stdin"].read(int(args[2])).decode("utf-8", errors="replace")
        elif args[0] == "journalctl":
            boots = [arg for arg in args if arg.startswith("--boot=")]
            self.assertIn(boots, (["--boot=0"], ["--boot=-1"]))
            # The previous boot answers from the "<source>-1" entries (none by default).
            suffix = "-1" if boots == ["--boot=-1"] else ""
            self.assertIn("--output=json", args)
            if "--dmesg" in args:
                self.assertIn("--priority=warning", args)
                output = self.responses.get("kernel" + suffix, [])
            elif "--priority=warning" in args:
                output = self.responses.get("journal" + suffix, [])
            else:
                self.assertIn("_SYSTEMD_UNIT=rg35xxh-panel.service", args)
                self.assertIn("UNIT=systemd-suspend.service", args)
                self.assertIn("SYSLOG_IDENTIFIER=rg35xxh-display", args)
                self.assertNotIn("SYSLOG_IDENTIFIER=chromium", args)
                output = self.responses.get("handtop" + suffix, [])
        elif args[0] == "systemctl":
            self.assertEqual(args[1:], ["--failed", "--no-legend", "--plain", "--no-pager"])
            output = self.responses["units"]
        else:
            self.assertEqual(args, ["dpkg-query", "-W", "-f", "${db:Status-Abbrev}\t${Version}", "handtop"])
            output = self.responses["version"]
        if isinstance(output, Exception):
            raise output
        if isinstance(output, list):
            output = "\n".join(output)
        return subprocess.CompletedProcess(args, 0, stdout=output)

    def load_profile(self, model, platform):
        self.assertEqual(model, self.root / "models" / "rg35xx-h.toml")
        self.assertEqual(platform, self.root / "platforms" / "h700.toml")
        return self.profile

    def write_log(self, name, lines, seconds):
        path = self.root / ".local/state" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(("\n".join(lines) + "\n").encode())
        os.utime(path, (_BOOT + seconds, _BOOT + seconds))
        return path

    def test_device_info_from_sources(self):
        self.model.write_bytes(b"\xef\xbb\xbf# editable from a PC\r\nmodel=rg35xx-h\r\nram=DDR4\r\n")
        self.abi.write_bytes(b"\xef\xbb\xbfrocknix=20261001\r\n  platform = h700\r\n")
        (self.firmware / "dtb.img").write_bytes(b"rev6")
        (self.firmware / "dtb-regular.img").write_bytes(b"regular")
        (self.firmware / "dtb-rev6.img").write_bytes(b"rev6")
        self.responses["version"] = "hi \t0.6.0+20261201\n"
        self.assertEqual(collect.device_info(), {
            "model": "rg35xx-h", "ram": "ddr4", "variant": "rev6", "platform": "h700",
            "handtop": "0.6.0+20261201", "image": None,
        })
        self.model.write_bytes(b"model=rg35xx-h\nram=DDR3\nimage=20261203\n")
        (self.firmware / "dtb.img").write_bytes(b"edited")
        info = collect.device_info()
        self.assertEqual(info["ram"], "ddr3")
        self.assertEqual(info["image"], "20261203")
        self.assertIsNone(info["variant"])

    def test_missing_corrupt_or_failing_sources(self):
        self.model.write_bytes(b"\xff")
        self.abi.write_bytes(b"platform=h700\nplatform=h700\n")
        self.responses["version"] = subprocess.TimeoutExpired("dpkg-query", 3)
        self.assertEqual(collect.device_info(), dict.fromkeys(DEVICE_FIELDS))
        self.abi.write_text("platform=h700\n", encoding="utf-8")
        self.responses["version"] = "rc \t0.6.0"
        with patch.object(collect, "_profile_tools", side_effect=OSError):
            self.assertEqual(collect.device_info(), {**dict.fromkeys(DEVICE_FIELDS), "platform": "h700"})

    def test_failed_units_omit_descriptions_and_name_bearing_units(self):
        self.responses["units"] = (
            "rg35xxh-panel.service loaded failed failed Path /home/river/panel.txt\n"
            "home-river-Pictures.mount loaded failed failed Home pictures\n"
            "user@1000.service loaded failed failed User Manager\n"
            "custom-backup.service loaded failed failed Custom Backup\n"
            "NetworkManager.service\tloaded failed failed Network Manager\n"
            "rg35xxh-panel.service loaded failed failed Description\n"
        )
        self.assertEqual(collect.failed_units(), ["NetworkManager.service", "rg35xxh-panel.service"])
        self.responses["units"] = subprocess.CalledProcessError(1, "systemctl")
        self.assertEqual(collect.failed_units(), [])

    def test_recent_events_merge_and_filter_fixed_sources(self):
        self.responses["journal"] = [
            _row("rg35xxh-panel.service: Failed with result 'timeout'.", 3, unit="rg35xxh-panel.service"),
            _row("PM: suspend entry (s2idle)", 4, transport="kernel"),
            _row("Unable to open Wayland display", 5, identifier="chromium"),
            _row("wlan0: IPv4 address 192.0.2.7 expired", 6, identifier="NetworkManager"),
            _row("rg35xxh-panel.service: Failed with result 'timeout'.", 8),
        ]
        self.responses["kernel"] = [_row("PM: suspend entry (s2idle)", 4, transport="kernel")]
        self.responses["handtop"] = [
            "broken {json",
            _row("rg35xxh-panel.service: Failed with result 'timeout'.", 3, unit="rg35xxh-panel.service"),
            _row("System returned from sleep operation 'suspend'.", 12, unit="systemd-suspend.service"),
            _row("Bluetooth peer from Anna's watch", 14, unit="rg35xxh-btpad.service"),
        ]
        self.write_log("labwc.log", ["Unable to open Wayland display"], 2)
        self.write_log("session/waybar.log", ["DSI-1 was removed"], 16)
        self.write_log("session/inputd.log", ["2026-12-02 10:00:05,000 INFO on-screen keyboard hidden",
                                             "2026-12-03 10:00:10,000 INFO on-screen keyboard shown",
                                             "2026-12-03 10:00:11,000 DEBUG key 0x123 -> down"], 11)
        self.write_log("session/kanshi.log", ["applying configuration 'docked'"], 13)
        self.write_log("session/chromium.log", ["host pocket-test unavailable"], 12)
        self.assertEqual(pairs(collect.recent_events()), [
            ("session", "Unable to open Wayland display"),
            ("handtop", "rg35xxh-panel.service: Failed with result 'timeout'."),
            ("kernel", "PM: suspend entry (s2idle)"),
            ("journal", "wlan0: IPv4 address <ip> expired"),
            ("journal", "rg35xxh-panel.service: Failed with result 'timeout'."),
            ("handtop", "on-screen keyboard shown"),
            ("handtop", "System returned from sleep operation 'suspend'."),
            ("handtop", "applying configuration 'docked'"),
            ("session", "DSI-1 was removed"),
        ])
        # Short of room, a line that reports a problem wins over the newest one.
        self.assertEqual(pairs(collect.recent_events(limit=1)), [("session", "Unable to open Wayland display")])

    def test_previous_boot_and_timed_out_sources(self):
        self.responses["journal"] = subprocess.TimeoutExpired("journalctl", 3)
        self.responses["kernel"] = subprocess.CalledProcessError(1, "journalctl")
        self.responses["handtop"] = [_row("PM: suspend exit", 8, unit="systemd-suspend.service")]
        self.write_log("labwc.log", ["Unable to open Wayland display"], -10)
        self.assertEqual(collect.recent_events(), [{"source": "handtop", "line": "PM: suspend exit", "boot": 0,
                                                    "time": utc(8), "level": "info",
                                                    "group": "systemd-suspend"}])

    def test_session_tail_drops_partial_record(self):
        partial = "private prefix of PM: suspend exit"
        safe = "Unable to open Wayland display"
        self.write_log("labwc.log", [partial, safe], 7)
        tail_size = len(f"PM: suspend exit\n{safe}\n")
        with patch.object(collect, "_TAIL_BYTES", tail_size):
            self.assertEqual(pairs(collect.recent_events()), [("session", safe)])

    def test_session_tail_never_follows_a_symlink(self):
        target = self.write_log("other.log", ["PM: suspend exit"], 7)
        try:
            (target.parent / "labwc.log").symlink_to(target)
        except OSError:
            self.skipTest("symlink creation is unavailable")
        self.assertEqual(collect.recent_events(), [])

    def test_journal_order_uses_monotonic_time(self):
        self.responses["journal"] = [_row("eth0: link is up", 2, wall=50),
                                     _row("eth0: link is down", 3, wall=10)]
        self.assertEqual([event["line"] for event in collect.recent_events()],
                         ["eth0: link is up", "eth0: link is down"])

    def test_event_cap_and_zero_limit(self):
        self.responses["journal"] = [_row(f"eth{index}: link is up", index) for index in range(225)]
        self.responses["journal"].append(_row("eth0: link is down", 226))
        self.assertEqual(collect.recent_events(0), [])
        self.assertEqual(self.commands, [])
        events = collect.recent_events(500)
        self.assertEqual(len(events), LIMITS["events"])
        self.assertEqual(events[-1]["line"], "eth0: link is down")

    def test_previous_boot_levels_groups_and_priority(self):
        self.responses["kernel-1"] = [_row("mmc0: error -110 whilst initialising SD card", 5, transport="kernel",
                                           priority="3")]
        self.responses["handtop-1"] = [_row("rg35xxh-panel: dtb.img matches the screen panel (regular; board pin "
                                            "PE6 = 1 (regular panel))", 6, identifier="rg35xxh-panel", priority="6")]
        self.responses["journal"] = [_row("KASLR disabled due to lack of seed", 1, transport="kernel")]
        self.responses["kernel"] = [_row("KASLR disabled due to lack of seed", 1, transport="kernel", priority="4")]
        self.write_log("session/waybar.log", ["DSI-1 was removed"], 16)
        events = collect.recent_events()
        self.assertEqual([(e["boot"], e["level"], e["group"], e["line"]) for e in events], [
            (-1, "error", "kernel", "mmc0: error -110 whilst initialising SD card"),
            (-1, "info", "rg35xxh-panel",
             "dtb.img matches the screen panel (regular; board pin PE6 = 1 (regular panel))"),
            (0, "warning", "kernel", "KASLR disabled due to lack of seed"),
            (0, "info", "waybar", "DSI-1 was removed"),
        ])
        self.assertEqual(events[0]["time"], utc(5))
        # With room for two lines: the error from the previous boot, then this boot's warning.
        self.assertEqual([e["line"] for e in collect.recent_events(limit=2)],
                         ["mmc0: error -110 whilst initialising SD card", "KASLR disabled due to lack of seed"])

    def test_repeated_lines_shown_once_with_count(self):
        self.responses["journal"] = [
            _row("mod.rt: RTKit error: org.freedesktop.DBus.Error.ServiceUnknown", 1, identifier="pipewire"),
            _row("wp-node: failed to create node from factory 'spa-node-factory'", 2, identifier=None,
                 comm="wireplumber"),
            _row("mod.rt: RTKit error: org.freedesktop.DBus.Error.ServiceUnknown", 3, identifier="pipewire"),
        ]
        self.assertEqual([event["line"] for event in collect.recent_events()], [
            "wp-node: failed to create node from factory 'spa-node-factory'",
            "mod.rt: RTKit error: org.freedesktop.DBus.Error.ServiceUnknown (repeated 2 times)",
        ])

    def test_diagnostic_and_strict_sources(self):
        self.responses["journal"] = [
            _row("profiles/sap/server.c:sap_server_register() Can't listen at channel 8.", 1,
                 identifier="bluetoothd"),
            _row("Using DNS server for private-site.example", 2, identifier="systemd-resolved"),
            _row("Failed to start alsa-restore.service - Save/Restore Sound Card State.", 3),
            _row("a password is required ; COMMAND=/usr/bin/secret", 4, identifier="sudo"),
        ]
        self.responses["kernel"] = [
            _row("KASLR disabled due to lack of seed", 1, transport="kernel"),
            _row("x29: ffff8000822c3510 x28: 0000000000000033", 2, transport="kernel"),
        ]
        self.responses["handtop"] = [
            _row("rg35xxh-btpad: paired with Anna's watch", 5, unit="rg35xxh-btpad.service"),
            _row("handtop-update: Release file expired", 6, identifier="handtop-update"),
        ]
        self.assertEqual([(event["source"], event["line"]) for event in collect.recent_events()], [
            ("kernel", "KASLR disabled due to lack of seed"),
            ("journal", "Failed to start alsa-restore.service - Save/Restore Sound Card State."),
            ("handtop", "Release file expired"),
        ])

    def test_drafts_and_room_for_user_text(self):
        with patch.object(collect, "failed_units") as units, patch.object(collect, "all_events") as recent:
            suggestion = collect.draft("suggestion", "sleep")
        self.assertEqual(suggestion["title"], "")
        self.assertFalse({"events", "failed_units", "report_id", "created"} & suggestion.keys())
        units.assert_not_called()
        recent.assert_not_called()
        events = [{"source": "journal", "line": f"{index:03}" + "🔧" * (LIMITS["line"] - 3), "boot": 0,
                   "time": "10:00:00", "level": "warning", "group": "systemd"} for index in range(200)]
        self.model.write_text("model=rg35xx-h\n", encoding="utf-8")
        stats = {}
        with patch.object(collect, "all_events", return_value=events):
            problem = collect.draft("problem", "wifi", stats)
        self.assertEqual(problem["title"], "Problem on rg35xx-h")
        self.assertEqual(problem["area"], "wifi")
        self.assertEqual(stats, {"available": 200, "included": len(problem["events"])})
        self.assertFalse({"report_id", "created"} & problem.keys())
        self.assertLess(len(problem["events"]), len(events))
        self.assertEqual(problem["events"], events[-len(problem["events"]):])
        report = {**problem, "report_id": "834c8aa3-5bbf-4338-a141-3d89e8934c73",
                  "created": "2026-12-03T10:00:00.123456Z",
                  "title": "🔧" * LIMITS["title"], "text": "🔧" * LIMITS["text"]}
        self.assertEqual(validate(report), [])
