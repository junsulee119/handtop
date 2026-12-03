"""Exercise actual GTK pages with fake collector, queue, sender and fallback modules."""
import copy
from pathlib import Path
import sys
import threading
import time
import types
import unittest
from unittest.mock import Mock, patch

import gi

gi.require_version("Gdk", "3.0")
gi.require_version("Gtk", "3.0")
from gi.repository import Gdk, GLib, Gtk

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def draft(kind, area):
    return {
        "format": 1, "kind": kind, "area": area, "title": "Display problem" if kind == "problem" else "",
        "text": "", "device": dict.fromkeys(("model", "ram", "variant", "platform", "handtop", "image")),
        "failed_units": [], "events": [
            {"source": "journal", "line": "Display started"},
            {"source": "handtop", "line": "Output changed"},
        ] if kind == "problem" else [],
    }


def children(widget, widget_type):
    if isinstance(widget, widget_type):
        yield widget
    if isinstance(widget, Gtk.Container):
        for child in widget.get_children():
            yield from children(child, widget_type)


class ReporterTest(unittest.TestCase):
    def setUp(self):
        self.assertTrue(Gtk.init_check()[0], "Run the reporter tests under xvfb-run.")
        self.collector = Mock()
        self.collector.draft.side_effect = draft
        self.queue = Mock()
        self.queue.pending.return_value = []
        self.queue.sent.return_value = []
        self.queue.failed.return_value = []
        self.sender = Mock()
        self.sender.send_pending.return_value = []
        self.fallback = Mock()
        modules = {"collect": self.collector, "queue": self.queue, "send": self.sender, "fallback": self.fallback}
        package = types.ModuleType("handtop_report")
        package.__path__ = [str(Path(__file__).resolve().parents[1] / "handtop_report")]
        for name, module in modules.items():
            setattr(package, name, module)
        # The real renderer and format checks run; no installed profiles means no device label.
        package._profile_tools = lambda: None
        with patch.dict(sys.modules, {"handtop_report": package, "handtop_report.app": None,
                                      "handtop_report.render": None, "handtop_report.format": None}):
            for name in ("app", "render", "format"):
                del sys.modules["handtop_report." + name]
            from handtop_report import app
            self.app = app
        self.start()

    def start(self):
        self.window = self.app.App()
        self.addCleanup(self.window.window.destroy)
        self.wait(lambda: self.sender.send_pending.called)

    def wait(self, check):
        context = GLib.MainContext.default()
        end = time.monotonic() + 3
        while time.monotonic() < end:
            while context.pending():
                context.iteration(False)
            if check():
                return
            time.sleep(0.005)
        self.fail("The page did not finish updating.")

    def click(self, text):
        for widget in children(self.window.page, Gtk.Button):
            caption = widget.get_child()
            value = widget.get_label() or (caption.get_text() if isinstance(caption, Gtk.Label) else "")
            if value == text:
                widget.clicked()
                return
        self.fail(f"Button missing: {text}")

    def labels(self):
        return [widget.get_text() for widget in children(self.window.page, Gtk.Label)]

    def key_back(self):
        self.assertTrue(self.window._key(self.window.window, types.SimpleNamespace(keyval=Gdk.KEY_Escape)))

    def problem(self):
        self.click("Report a problem")
        self.click("Display")
        self.wait(lambda: self.window.view == "form")
        self.click("Continue")
        self.assertEqual(self.window.view, "events")

    def test_problem_redaction_and_back_preserve_the_draft(self):
        self.problem()
        original = copy.deepcopy(self.window.draft["events"])
        self.click("journal: Display started")
        self.assertEqual(self.window.draft["events"][0]["line"], "[REDACTED]")
        self.click("[REDACTED]")
        self.assertEqual(self.window.draft["events"], original)
        self.click("Redact all")
        self.assertEqual([event["line"] for event in self.window.draft["events"]], ["[REDACTED]"] * 2)
        self.click("Continue")
        self.assertEqual(self.window.view, "preview")
        self.assertIn(self.app.NOTICE, self.labels())
        body = next(text for text in self.labels() if text.startswith("_No description._"))
        self.assertIn("journal: [REDACTED]\nhandtop: [REDACTED]", body)
        self.assertIn(self.window.draft["report_id"], body)
        self.key_back()
        self.assertEqual(self.labels().count("[REDACTED]"), 2)
        self.click("Restore all")
        self.assertEqual(self.window.draft["events"], original)
        self.key_back()
        self.assertEqual(self.window.view, "form")
        self.queue.submit.assert_not_called()
        self.sender.send_one.assert_not_called()

    def test_suggestion_title_and_on_screen_keys(self):
        self.click("Suggest a feature")
        self.assertEqual(len(tuple(children(self.window.page.content, Gtk.Button))), 10)
        self.click("Other")
        self.wait(lambda: self.window.view == "form")
        self.click("Continue")
        self.assertIn("Enter a title.", self.labels())
        self.click("Edit title")
        self.click("Shift")
        self.click("H")
        self.click("q")
        self.click("Backspace")
        self.click("i")
        self.click("Done")
        self.assertEqual(self.window.draft["title"], "Hi")
        self.click("Edit details (optional)")
        self.click("a")
        self.click("New line")
        self.click("b")
        self.click("Done")
        self.assertEqual(self.window.draft["text"], "a\nb")
        self.click("Continue")
        self.assertEqual(self.window.view, "preview")
        self.assertEqual(self.window.draft["events"], [])
        self.queue.submit.assert_not_called()

    def submit_problem(self):
        self.problem()
        self.click("Continue")
        report_id = self.window.draft["report_id"]
        self.queue.submit.side_effect = lambda report: report["report_id"]
        self.click("Submit as public issue")
        self.wait(lambda: self.window.view != "sending")
        submitted, = self.queue.submit.call_args.args
        self.assertEqual(submitted["report_id"], report_id)
        return report_id

    def test_submit_keeps_the_previewed_id_and_shows_the_issue(self):
        self.sender.send_one.return_value = types.SimpleNamespace(
            status="sent", issue=7, url="https://github.com/o/r/issues/7", message="")
        report_id = self.submit_problem()
        self.sender.send_one.assert_called_once_with(report_id)
        self.assertEqual(self.window.view, "result")
        self.assertIn("Posted as issue #7.", self.labels())
        self.key_back()
        self.assertEqual(self.window.view, "home")

    def test_submit_offline_stays_queued(self):
        self.sender.send_one.return_value = types.SimpleNamespace(status="retry", issue=None, url=None,
                                                                   message="No network.")
        self.submit_problem()
        self.assertIn("Saved. It will be sent when you're online.", self.labels())
        self.assertIsNone(self.window.draft)

    def test_submit_permanent_failure_opens_the_fallback(self):
        self.sender.send_one.return_value = types.SimpleNamespace(status="failed", issue=None, url=None, message="")
        self.fallback.fallback.return_value = {"url": "https://github.com/o/r/issues/new?title=x",
                                               "text": "body", "path": "/home/u/Documents/r.md"}
        self.fallback.copy_to_clipboard.return_value = True
        self.fallback.qr_png.return_value = False
        report_id = self.submit_problem()
        self.wait(lambda: any("Full text saved" in text for text in self.labels()))
        self.fallback.fallback.assert_called_once_with(report_id)
        self.key_back()
        self.assertEqual(self.window.view, "home")

    def test_submit_save_error_posts_nothing(self):
        self.problem()
        self.click("Continue")
        self.queue.submit.side_effect = OSError("Could not save the report.")
        self.click("Submit as public issue")
        self.wait(lambda: self.window.view == "result")
        self.assertIn("Nothing was posted.", self.labels())
        self.sender.send_one.assert_not_called()

    def test_back_from_collection_discards_its_result(self):
        started, release = threading.Event(), threading.Event()

        def collect(kind, area):
            started.set()
            release.wait(2)
            return draft(kind, area)

        self.collector.draft.side_effect = collect
        self.addCleanup(release.set)
        self.click("Report a problem")
        self.click("Display")
        self.assertTrue(started.wait(1))
        self.assertIn("Collecting report details…", self.labels())
        self.key_back()
        self.click("Sleep")
        self.assertEqual(self.collector.draft.call_count, 1)
        release.set()
        self.wait(lambda: self.window.view == "form")
        self.assertEqual(self.window.draft["area"], "sleep")
        self.assertEqual(self.collector.draft.call_count, 2)

    def test_read_error_can_retry_without_showing_raw_exception(self):
        self.collector.draft.side_effect = OSError("private diagnostic")
        self.click("Report a problem")
        self.click("Display")
        self.wait(lambda: self.window.view == "collect_error")
        self.assertNotIn("private diagnostic", self.labels())
        self.collector.draft.side_effect = draft
        self.click("Try again")
        self.wait(lambda: self.window.view == "form")

    def test_history_and_fallback_keep_the_url_when_helpers_fail(self):
        issue = "https://github.com/example/repo/issues/15"
        prefill = "https://github.com/example/repo/issues/new?title=Example"
        self.queue.sent.return_value = [{"title": "Already sent", "issue": 15, "url": issue}]
        self.queue.pending.return_value = [{"title": "In the queue"}]
        self.queue.failed.return_value = [{"title": "Try manually", "report_id": "failed-id"}]
        self.fallback.fallback.return_value = {"url": prefill, "path": "/tmp/report.txt", "text": "Full text"}
        self.fallback.copy_to_clipboard.side_effect = OSError("copy failed")
        self.fallback.qr_png.return_value = False
        self.click("Sent reports")
        self.wait(lambda: "In the queue" in self.labels())
        with patch.object(self.app, "open_github") as browser:
            self.click(f"#15 · Already sent\n{issue}")
            self.assertEqual(browser.call_args.args[0], issue)
            self.click("Try manually")
            self.wait(lambda: prefill in self.labels())
            self.click("Open in Chromium")
            self.assertEqual(browser.call_args.args[0], prefill)
        self.assertIn("Could not copy the text to the clipboard. Use the saved copy.", self.labels())
        self.assertIn("Could not make the QR code. Use the link below.", self.labels())
        self.assertIn("Full text saved at /tmp/report.txt", self.labels())
        self.fallback.fallback.assert_called_once_with("failed-id")
        self.fallback.copy_to_clipboard.assert_called_once_with("Full text")
        _, image = self.fallback.qr_png.call_args.args
        self.assertFalse(Path(image).parent.exists())
        self.key_back()
        self.assertEqual(self.window.view, "history")

    def test_retries_existing_reports_once_on_open(self):
        self.queue.pending.return_value = [{"title": "Queued"}]
        self.click("Sent reports")
        self.key_back()
        self.wait(lambda: "1 report waiting to be sent." in self.labels())
        self.sender.send_pending.assert_called_once_with()
        self.sender.send_one.assert_not_called()
        self.queue.submit.assert_not_called()
