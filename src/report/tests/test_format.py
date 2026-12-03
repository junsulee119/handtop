import copy
import json
import unittest

from handtop_report.format import AREAS, KINDS, LIMITS, validate


def _report(kind="problem"):
    report = {
        "format": 1, "report_id": "834c8aa3-5bbf-4338-a141-3d89e8934c73",
        "created": "2026-12-03T10:00:00Z", "kind": kind, "area": "wifi",
        "title": "Wi-Fi drops after sleep", "text": "First line\nSecond line",
        "device": {"model": "rg35xx-h", "ram": "ddr4", "variant": "rev6",
                   "platform": "h700", "handtop": "0.6.0", "image": None},
    }
    if kind == "problem":
        report["failed_units"] = ["example.service"]
        report["events"] = [{"source": "kernel", "line": "example"}]
    return report


class FormatTests(unittest.TestCase):
    def test_kinds_and_areas(self):
        self.assertEqual(set(AREAS), {"display", "controls", "sound", "wifi", "bluetooth",
                                     "video", "sleep", "update", "apps", "other"})
        self.assertEqual(set(KINDS), {"problem", "suggestion"})
        for kind in KINDS:
            for area in AREAS:
                self.assertEqual(validate({**_report(kind), "area": area}), [])

    def test_optional_text_and_unknown_device_fields(self):
        report = _report("suggestion")
        del report["text"]
        report["device"] = dict.fromkeys(report["device"])
        self.assertEqual(validate(report), [])

    def test_suggestion_must_omit_diagnostics(self):
        for key in ("failed_units", "events"):
            with self.subTest(key=key):
                self.assertTrue(validate({**_report("suggestion"), key: []}))

    def test_malformed_values(self):
        cases = (
            ("format", True), ("format", 2), ("kind", "feature"), ("area", []),
            ("area", "network"), ("report_id", "a"),
            ("report_id", "834c8aa3-5bbf-1338-a141-3d89e8934c73"),
            ("report_id", "834c8aa3-5bbf-4338-7141-3d89e8934c73"),
            ("created", "2026-02-30T10:00:00Z"), ("created", "2026-12-03T25:00:00Z"),
            ("created", "2026-12-03T10:00:00"), ("created", "2026-12-03T10:00:00+01:00"),
            ("title", ""), ("text", None), ("device", {}), ("device", []),
            ("failed_units", "example.service"), ("failed_units", [None]),
            ("events", None), ("events", [3]), ("events", [{"source": "app", "line": "example"}]),
            ("events", [{"source": "kernel", "line": "example", "extra": "example"}]),
            ("events", [{"source": [], "line": "example"}]),
            ("events", [{"source": "kernel", "line": [0]}]),
            ("extra", "unrecognized"),
        )
        self.assertTrue(validate([]))
        for field, value in cases:
            with self.subTest(field=field, value=value):
                self.assertTrue(validate({**_report(), field: value}))

    def test_missing_required_fields(self):
        for key in _report().keys() - {"text"}:
            with self.subTest(key=key):
                report = _report()
                del report[key]
                self.assertTrue(validate(report))

    def test_model_id_shape(self):
        for model in (None, "a", "a" * 32, "unknown-model"):
            report = _report()
            report["device"]["model"] = model
            self.assertEqual(validate(report), [])
        for model in ("", "a" * 33, "RG35XX", "some/path", [], "한글"):
            report["device"]["model"] = model
            self.assertTrue(validate(report), model)

    def test_control_characters_and_surrogates(self):
        report = _report()
        for bad in ("\0", "\x08", "\x7f", "\x85", "\t", "\r", "\ud800", "\udfff"):
            with self.subTest(char=repr(bad)):
                for field in ("title", "text"):
                    self.assertTrue(validate({**report, field: f"before{bad}after"}))
                self.assertTrue(validate({**report, "failed_units": ["foo" + bad]}))
                self.assertTrue(validate({**report, "events": [{"source": "kernel", "line": "x" + bad}]}))
                bad_device = copy.deepcopy(report["device"])
                bad_device["handtop"] = bad
                self.assertTrue(validate({**report, "device": bad_device}))
        self.assertTrue(validate({**report, "title": "two\nlines"}))
        self.assertEqual(validate({**report, "text": "two\nlines"}), [])

    def test_character_and_count_limits(self):
        report = _report()
        for field in ("title", "text"):
            edge = "é" * LIMITS[field]
            self.assertEqual(validate({**report, field: edge}), [])
            self.assertTrue(validate({**report, field: edge + "é"}))
        events = [{"source": "kernel", "line": "🔧" * LIMITS["line"]}]
        self.assertEqual(validate({**report, "events": events}), [])
        events[0]["line"] += "🔧"
        self.assertTrue(validate({**report, "events": events}))
        events = [{"source": "session", "line": "[REDACTED]"}] * LIMITS["events"]
        self.assertEqual(validate({**report, "events": events}), [])
        self.assertTrue(validate({**report, "events": events + events[:1]}))

    def test_compact_utf8_wire_size_limit(self):
        report = _report()
        report["text"] = "🔧" * LIMITS["text"]
        report["events"] = [{"source": "session", "line": "🔧" * LIMITS["line"]} for _ in range(13)]
        event = {"source": "session", "line": ""}
        report["events"].append(event)
        empty_size = len(json.dumps(report, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
        chars = LIMITS["body"] - empty_size
        event["line"] = "🔧" * (chars // 4) + "a" * (chars % 4)
        self.assertLess(len(event["line"]), LIMITS["line"])
        self.assertEqual(validate(report), [])
        event["line"] += "a"
        self.assertEqual(validate(report), ["compact UTF-8 JSON must be at most 32768 bytes"])
