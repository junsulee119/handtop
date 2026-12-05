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


def draft(kind, area=None, stats=None):
    def event(source, line, level, group):
        return {"source": source, "line": line, "boot": 0, "time": "10:00:00", "level": level, "group": group}

    events = [event("journal", "Display started", "warning", "systemd"),
              event("handtop", "Output changed", "info", "rg35xxh-display")] if kind == "problem" else []
    if stats is not None and kind == "problem":
        stats.update(available=5, included=2)
    report = {
        "format": 2, "kind": kind, "area": area, "title": "Problem on rg35xx-h" if kind == "problem" else "",
        "text": "", "device": dict.fromkeys(("model", "ram", "variant", "platform", "handtop", "image")),
    }
    if kind == "problem":
        report.update(failed_units=[], events=events)
    return report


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
        self.wait(lambda: not self.window.sending)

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
            # A plain button's label, or any label inside a card button.
            values = {widget.get_label()} | {label.get_text() for label in children(widget, Gtk.Label)}
            if text in values and not isinstance(widget, Gtk.CheckButton):
                widget.clicked()
                return
        self.fail(f"Button missing: {text}")

    def labels(self):
        return [widget.get_text() for widget in children(self.window.page, Gtk.Label)]

    def key_back(self):
        self.assertTrue(self.window._key(self.window.window, types.SimpleNamespace(keyval=Gdk.KEY_Escape)))

    def problem(self):
        self.click("Report a problem")
        self.wait(lambda: self.window.collecting is None)
        self.assertEqual(self.window.view, "details")
        self.assertEqual(self.window.title_entry.get_text(), "Problem on rg35xx-h")
        self.click("Continue")
        self.assertEqual(self.window.view, "events")

    def test_details_edit_in_place_and_tag_is_optional(self):
        self.click("Suggest a feature")
        self.wait(lambda: self.window.collecting is None)
        self.click("Continue")
        self.assertIn("Enter a title.", self.labels())
        self.window.title_entry.set_text("Hi")
        self.window.text_view.get_buffer().set_text("a\nb")
        self.click("Sound")
        self.click("Wi-Fi")
        self.assertEqual(self.window.draft["area"], "wifi")
        self.assertFalse(self.window.tag_buttons["sound"].get_active())
        self.click("Wi-Fi")
        self.assertIsNone(self.window.draft["area"])
        self.assertEqual((self.window.draft["title"], self.window.draft["text"]), ("Hi", "a\nb"))
        self.click("Continue")
        self.assertEqual(self.window.view, "preview")
        self.assertNotIn("events", self.window.draft)
        self.queue.submit.assert_not_called()

    def test_fallback_keyboard_edits_the_field(self):
        self.click("Suggest a feature")
        self.wait(lambda: self.window.collecting is None)
        keyboards = [w for w in children(self.window.page, Gtk.Button)
                     if w.get_tooltip_text() == "Type with on-screen keys"]
        self.assertEqual(len(keyboards), 2)
        keyboards[0].clicked()
        self.assertEqual(self.window.view, "edit")
        self.click("Shift")
        self.click("H")
        self.click("i")
        self.click("Done")
        self.assertEqual(self.window.view, "details")
        self.assertEqual(self.window.title_entry.get_text(), "Hi")

    def test_problem_redaction_and_back_preserve_the_draft(self):
        self.problem()
        self.assertIn("2 of 5 lines fit in a report: errors and warnings were kept first. Select a line to leave "
                      "it out; it is sent as [REDACTED].", self.labels())
        original = copy.deepcopy(self.window.draft["events"])
        rows = [w for w in children(self.window.page, Gtk.CheckButton)]
        rows[0].set_active(False)
        self.assertEqual(self.window.draft["events"][0]["line"], "[REDACTED]")
        rows[0].set_active(True)
        self.assertEqual(self.window.draft["events"], original)
        self.click("Leave all out")
        self.assertEqual([event["line"] for event in self.window.draft["events"]], ["[REDACTED]"] * 2)
        self.click("Continue")
        self.assertEqual(self.window.view, "preview")
        self.assertIn(self.app.NOTICE.format(thing="report"), self.labels())
        exact = next(text for text in self.labels() if "_No description._" in text)
        self.assertIn("10:00:00 W systemd: [REDACTED]", exact)
        self.assertIn(self.window.draft["report_id"], exact)
        self.key_back()
        self.assertEqual(self.window.view, "events")
        self.assertFalse(any(w.get_active() for w in children(self.window.page, Gtk.CheckButton)))
        self.click("Include all")
        self.assertEqual(self.window.draft["events"], original)
        self.key_back()
        self.assertEqual(self.window.view, "details")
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
        self.assertEqual(submitted["format"], 2)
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
        self.wait(lambda: "Sorry, this report couldn't be sent for you" in self.labels())
        self.assertTrue(any("It is in the clipboard, and saved at /home/u/Documents/r.md." in text
                            for text in self.labels()))
        self.fallback.fallback.assert_called_once_with(report_id)
        self.queue.retry_later.return_value = True
        self.click("Try again later")
        self.wait(lambda: self.window.view == "result")
        self.queue.retry_later.assert_called_once_with(report_id)
        self.assertIn("It will be tried again later.", self.labels())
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

    def test_continue_waits_for_a_slow_collection(self):
        started, release = threading.Event(), threading.Event()

        def slow(kind, area=None, stats=None):
            started.set()
            release.wait(2)
            return draft(kind, area, stats)

        self.collector.draft.side_effect = slow
        self.addCleanup(release.set)
        self.click("Report a problem")
        self.assertTrue(started.wait(1))
        self.assertIn("Collecting recent logs from this boot and the previous one…", self.labels())
        self.window.title_entry.set_text("Typed first")
        self.click("Continue")
        self.assertEqual(self.window.view, "collecting")
        release.set()
        self.wait(lambda: self.window.view == "events")
        self.assertEqual(self.window.draft["title"], "Typed first")
        self.assertEqual(self.collector.draft.call_count, 1)

    def test_collection_error_still_allows_a_report_without_logs(self):
        self.collector.draft.side_effect = OSError("private diagnostic")
        self.click("Report a problem")
        self.wait(lambda: self.window.collecting is None)
        self.assertIn("Could not collect recent logs. You can still send the report.", self.labels())
        self.assertNotIn("private diagnostic", " ".join(self.labels()))

    def test_history_and_fallback_keep_the_url_when_helpers_fail(self):
        issue = "https://github.com/example/repo/issues/15"
        prefill = "https://github.com/example/repo/issues/new?title=Example"
        self.queue.sent.return_value = [{"title": "Already sent", "issue": 15, "url": issue}]
        self.queue.pending.return_value = [{"title": "In the queue"}]
        self.queue.failed.return_value = [{"title": "Try manually", "report_id": "failed-id"}]
        self.fallback.fallback.return_value = {"url": prefill, "path": "/tmp/report.txt", "text": "Full text"}
        self.fallback.copy_to_clipboard.side_effect = OSError("copy failed")
        self.fallback.qr_png.return_value = False
        self.wait(lambda: not self.window.sending)
        self.click("Sent reports")
        self.wait(lambda: "In the queue" in self.labels())
        with patch.object(self.app, "open_github") as browser:
            self.click("#15 · Already sent")
            self.assertEqual(browser.call_args.args[0], issue)
            self.click("Try manually")
            self.wait(lambda: prefill in self.labels())
            self.click("Open in Chromium")
            self.assertEqual(browser.call_args.args[0], prefill)
        self.assertTrue(any("It couldn't be copied to the clipboard; it is saved at /tmp/report.txt." in text
                            for text in self.labels()))
        self.assertIn("Could not make the QR code. Use the link below.", self.labels())
        self.fallback.fallback.assert_called_once_with("failed-id")
        self.fallback.copy_to_clipboard.assert_called_once_with("Full text")
        _, image = self.fallback.qr_png.call_args.args
        self.assertFalse(Path(image).parent.exists())
        self.key_back()
        self.assertEqual(self.window.view, "history")

    def test_send_now_and_network_back_send_every_waiting_report_with_a_toast(self):
        results = [types.SimpleNamespace(status="sent", issue=3, url="u", message="")]
        self.queue.pending.return_value = [{"title": "Queued"}]
        self.sender.send_pending.return_value = results
        self.window.home()
        self.wait(lambda: "1 waiting to be sent" in self.labels())
        self.click("Sent reports")
        self.wait(lambda: "Queued" in self.labels())
        self.click("Send now")
        self.wait(lambda: self.sender.send_pending.call_args == ((), {"force": True}))
        self.wait(lambda: self.sender.notify.called)
        self.sender.notify.assert_called_with(results)
        self.sender.send_pending.reset_mock()
        monitor = types.SimpleNamespace(get_connectivity=lambda: self.app.Gio.NetworkConnectivity.FULL)
        self.window._network_changed(monitor, True)
        self.wait(lambda: self.sender.send_pending.called)
        self.assertEqual(self.sender.send_pending.call_args, ((), {"force": True}))

    def test_nothing_is_sent_on_open_when_the_queue_is_empty(self):
        self.sender.send_pending.assert_not_called()
        self.assertIn("No reports yet.", self.labels())
