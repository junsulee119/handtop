import errno
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from email.utils import formatdate
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import importlib
import json
import os
from pathlib import Path
import socket
import stat
import subprocess
import sys
import tempfile
import threading
from types import ModuleType, SimpleNamespace
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit
from uuid import UUID, uuid4

ISSUE = {"issue": 42, "url": "https://github.com/example/test-repo/issues/42", "existing": False}


# Stand-ins for the format and rendering interfaces. The private import name keeps
# these isolated when unittest also discovers the collector and app tests.
def setUpModule():
    global config, fallback, queue, send
    package = ModuleType("_handtop_queue_test")
    package.__path__ = [str(Path(__file__).resolve().parents[1] / "handtop_report")]
    package.format = SimpleNamespace(validate=lambda report: [] if report.get("title") else ["title"])
    package.render = SimpleNamespace(render=render_report)
    package._profile_tools = lambda: None
    sys.modules[package.__name__] = package

    def unload():
        for name in tuple(sys.modules):
            if name == package.__name__ or name.startswith(package.__name__ + "."):
                del sys.modules[name]

    unittest.addModuleCleanup(unload)
    config, fallback, queue, send = [
        importlib.import_module(f"{package.__name__}.{name}") for name in ("config", "fallback", "queue", "send")
    ]


def render_report(report):
    lines = [event["line"] for event in report.get("events", [])]
    return report["title"], "\n".join([report["text"], *lines]), ["bug", "area:wifi", "device:rg35xx-h"]


class Handler(BaseHTTPRequestHandler):
    def do_POST(self):
        request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.server.requests.append((self.path, dict(self.headers), request))
        callback = self.server.before_response
        if callback:
            callback()
        status, headers, payload = self.server.answers.pop(0)
        self.send_response_only(status)
        for name, value in headers.items():
            self.send_header(name, value)
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        try:
            self.wfile.write(payload)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def do_GET(self):
        self.server.requests.append((self.path, dict(self.headers), None))
        self.send_error(404)

    def log_message(self, *args):
        pass


class ReporterTest(unittest.TestCase):
    def setUp(self):
        temporary = self.enterContext(tempfile.TemporaryDirectory())
        self.home = Path(temporary)
        self.state = self.home / "state"
        environment = self.enterContext(patch.dict(os.environ, {"HOME": temporary,
                                                                 "HANDTOP_REPORT_STATE": str(self.state)}))
        environment.pop("HANDTOP_REPORT_RELAY", None)
        self.conf = self.home / "relay.conf"
        self.conf.write_text("url=" + config.PLACEHOLDER_RELAY + "\nrepo=example/test-repo\n", encoding="utf-8")
        self.enterContext(patch.object(config, "RELAY_CONF", self.conf))
        self.report = {
            "format": 2, "kind": "problem", "area": "wifi", "title": "Wi-Fi drops",
            "text": "USER DESCRIPTION", "device": {
                "model": "rg35xx-h", "ram": "ddr4", "variant": "rev6",
                "platform": "h700", "handtop": "0.6.0", "image": None,
            },
            "failed_units": ["example.service"], "events": [
                {"source": "journal", "line": "EVENT MARKER", "boot": 0, "time": "10:00:00",
                 "level": "warning", "group": "NetworkManager"}],
        }

    def relay(self, *answers):
        server = self.enterContext(ThreadingHTTPServer(("127.0.0.1", 0), Handler))
        server.requests = []
        server.before_response = None
        server.answers = [(status, headers, body if isinstance(body, bytes) else json.dumps(body).encode())
                          for status, headers, body in answers]
        thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True)
        thread.start()

        def stop():
            server.shutdown()
            thread.join()

        self.addCleanup(stop)
        os.environ["HANDTOP_REPORT_RELAY"] = f"http://127.0.0.1:{server.server_port}"
        return server

    def saved(self, state, report_id):
        return self.state / state / (report_id + ".json")

    def record(self, state, report_id):
        return json.loads(self.saved(state, report_id).read_text(encoding="utf-8"))

    def fail_report(self):
        self.relay((410, {}, b"retired"))
        report_id = queue.submit(self.report)
        self.assertEqual(send.send_one(report_id).status, "failed")
        return report_id

    def test_submit_validates_and_assigns_an_id(self):
        with self.assertRaisesRegex(ValueError, "Invalid report"):
            queue.submit({**self.report, "title": ""})
        self.assertFalse(self.state.exists())

        report_id = queue.submit(self.report)
        self.assertEqual(UUID(report_id).version, 4)
        saved, = queue.pending()
        self.assertEqual(saved["report_id"], report_id)
        self.assertIsNotNone(datetime.fromisoformat(saved["created"]).tzinfo)
        self.assertEqual({k: saved[k] for k in self.report}, self.report)
        self.assertNotIn("report_id", self.report)
        self.assertNotEqual(queue.submit(self.report), report_id)

    def test_submit_keeps_the_preview_id_once(self):
        previewed = {**self.report, "report_id": str(uuid4()), "created": "2026-12-03T10:00:00Z"}
        self.assertEqual(queue.submit(previewed), previewed["report_id"])
        saved, = queue.pending()
        self.assertEqual(saved["created"], "2026-12-03T10:00:00Z")
        with self.assertRaisesRegex(ValueError, "already saved"):
            queue.submit(previewed)
        self.assertEqual(len(queue.pending()), 1)

    def test_default_state_path_and_private_modes(self):
        del os.environ["HANDTOP_REPORT_STATE"]
        report_id = queue.submit(self.report)
        directory = self.home / ".local/state/handtop-report"
        for path in (directory, directory / "queue", directory / "sent", directory / "failed"):
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o700)
        self.assertEqual(stat.S_IMODE((directory / "queue" / (report_id + ".json")).stat().st_mode), 0o600)

    def test_atomic_write_orders_syncs_and_preserves_old_record_on_failure(self):
        queue._prepare_state()
        trace = []
        fsync, replace = os.fsync, os.replace

        def sync(fd):
            trace.append("sync dir" if stat.S_ISDIR(os.fstat(fd).st_mode) else "sync file")
            fsync(fd)

        def rename(source, destination):
            trace.append("rename")
            replace(source, destination)

        with patch.object(os, "fsync", side_effect=sync), patch.object(os, "replace", side_effect=rename):
            report_id = queue.submit(self.report)
        self.assertEqual(trace, ["sync file", "rename", "sync dir", "sync dir"])

        path = self.saved("queue", report_id)
        before = path.read_bytes()
        with patch.object(os, "replace", side_effect=OSError(errno.ENOSPC, "disk full")):
            with self.assertRaises(OSError):
                queue._write_record(path, {**self.record("queue", report_id), "attempts": 1})
        self.assertEqual(path.read_bytes(), before)
        self.assertFalse(list(self.state.glob(".report-*")))

    def test_queue_sync_failure_prevents_posting(self):
        report_id = queue.submit(self.report)
        server = self.relay((200, {}, ISSUE))
        with patch.object(queue, "_sync_dir", side_effect=OSError(errno.EIO, "sync failed")), self.assertLogs(queue.LOG):
            self.assertEqual(send.send_one(report_id).status, "retry")
        self.assertEqual(server.requests, [])
        self.assertTrue(self.saved("queue", report_id).exists())
        self.assertEqual(send.send_one(report_id).status, "sent")

    def test_corrupt_files_are_quarantined(self):
        queue._prepare_state()
        broken = self.state / "queue" / "broken.json"
        broken.write_bytes(b"bad data\xff")
        mismatched_id = queue.submit(self.report)
        other_file = self.saved("queue", mismatched_id)
        mismatched = self.record("queue", mismatched_id)
        mismatched["report"]["report_id"] = "wrong-id"
        other_file.write_text(json.dumps(mismatched), encoding="utf-8")
        other_bytes = other_file.read_bytes()
        good = queue.submit(self.report)

        with self.assertLogs(queue.LOG, level="WARNING") as logs:
            self.assertEqual([report["report_id"] for report in queue.pending()], [good])
        self.assertEqual(len(logs.output), 2)
        self.assertNotIn("broken", " ".join(logs.output))
        self.assertCountEqual([p.read_bytes() for p in (self.state / "corrupt").iterdir()],
                              [b"bad data\xff", other_bytes])
        self.assertFalse(broken.exists())
        self.assertFalse(other_file.exists())

    def test_success_and_existing_receipt(self):
        server = self.relay((200, {}, ISSUE), (200, {}, {**ISSUE, "existing": True}))
        for _ in range(2):
            report_id = queue.submit(self.report)
            path = self.saved("queue", report_id)
            sent = send.send_one(report_id)
            self.assertEqual((sent.status, sent.issue, sent.url), ("sent", ISSUE["issue"], ISSUE["url"]))
            self.assertEqual(send.send_one(report_id), sent)
            self.assertFalse(path.exists())
            self.assertEqual(self.record("sent", report_id)["report"]["report_id"], report_id)
            route, headers, request = server.requests[-1]
            self.assertEqual(route, "/v1/reports")
            self.assertEqual(headers["User-Agent"], "handtop-report/0.6.0")
            self.assertEqual(headers["Content-Type"], "application/json")
            self.assertEqual(request, self.record("sent", report_id)["report"])
        self.assertEqual(len(server.requests), 2)
        self.assertEqual(len(queue.sent()), 2)
        for receipt in queue.sent():
            self.assertEqual(set(receipt), {"report_id", "title", "issue", "url", "sent"})
        self.assertEqual(queue.pending(), [])

    def test_permanent_rejections(self):
        codes = (400, 413, 410, 404)
        server = self.relay(*[(code, {}, {"error": "PRIVATE REMOTE ERROR"}) for code in codes])
        for code in codes:
            with self.subTest(code=code):
                report_id = queue.submit(self.report)
                result = send.send_one(report_id)
                self.assertEqual(result.status, "failed")
                self.assertNotIn("PRIVATE", result.message)
                self.assertEqual(send.send_one(report_id), result)
                self.assertTrue(self.saved("failed", report_id).exists())
                self.assertFalse(self.saved("queue", report_id).exists())
        self.assertCountEqual([record["area"] for record in queue.failed()], ["wifi"] * len(codes))
        self.assertEqual(len(server.requests), len(codes))

    def test_retry_after_seconds_date_and_invalid_header(self):
        now = 1_800_000_000
        delay = 120
        other_clock = now - 86_400
        server = self.relay(
            (429, {"Retry-After": str(delay)}, b""),
            (429, {"Retry-After": formatdate(other_clock + delay, usegmt=True),
                   "Date": formatdate(other_clock, usegmt=True)}, b""),
            (429, {"Retry-After": "invalid"}, b""),
        )
        for elapsed in (delay, delay, 60):
            with self.subTest(elapsed=elapsed), patch.object(send.time, "time", return_value=now):
                report_id = queue.submit(self.report)
                self.assertEqual(send.send_one(report_id).status, "retry")
                self.assertEqual(self.record("queue", report_id)["retry_at"], now + elapsed)
                self.assertEqual(send.send_one(report_id).status, "retry")
                self.assertEqual(send.send_pending(), [])
                self.assertTrue(self.saved("queue", report_id).exists())
        self.assertEqual(len(server.requests), 3)

    def test_retry_later_puts_a_refused_report_back_in_the_queue(self):
        report_id = self.fail_report()
        self.assertTrue(queue.retry_later(report_id))
        self.assertEqual(queue.failed(), [])
        record = self.record("queue", report_id)
        self.assertEqual(record["status"], "queue")
        self.assertNotIn("message", record)
        self.assertAlmostEqual(record["retry_at"] - record["retry_started"], queue.RETRY_LATER_SECONDS)
        self.assertEqual(send.send_pending(), [])          # not due for an hour
        self.relay((200, {}, ISSUE))
        result, = send.send_pending(force=True)            # Send now, or the network coming back
        self.assertEqual((result.status, result.issue), ("sent", ISSUE["issue"]))
        self.assertEqual(self.record("sent", report_id)["report"]["report_id"], report_id)
        self.assertFalse(queue.retry_later(report_id))     # no longer refused

    def test_force_sends_before_the_retry_time(self):
        self.relay((502, {}, b""), (200, {}, ISSUE))
        report_id = queue.submit(self.report)
        self.assertEqual(send.send_one(report_id).status, "retry")
        self.assertEqual(send.send_pending(), [])
        result, = send.send_pending(force=True)
        self.assertEqual((result.status, result.issue), ("sent", ISSUE["issue"]))
        self.assertEqual(queue.pending(), [])

    def test_toasts_count_sent_reports_and_say_when_one_needs_posting(self):
        calls = []
        with patch.object(send.subprocess, "run", side_effect=lambda args, **kwargs: calls.append(args[-2:])):
            send.notify([send.Result("sent", issue=4, url="u")])
            send.notify([send.Result("sent", issue=4, url="u"), send.Result("sent", issue=5, url="v"),
                         send.Result("retry"), send.Result("failed", message="gone")])
            send.notify([send.Result("retry")])
        self.assertEqual(calls, [
            ["Report sent", "Posted as issue #4."],
            ["2 reports sent", "Posted as issues #4, #5."],
            ["A report needs posting by hand", "Open Reporter → Sent reports."],
        ])
        with patch.object(send.subprocess, "run", side_effect=OSError):
            send.notify([send.Result("sent", issue=4, url="u")])

    def test_backoff_reuses_the_exact_report_after_each_retry(self):
        delays = (60, 300, 900, 3600, 3600)
        server = self.relay(*[(503, {}, b"") for _ in delays], (200, {}, {**ISSUE, "existing": True}))
        report_id = queue.submit(self.report)
        now = 1_800_000_000
        for delay in delays:
            with patch.object(send.time, "time", return_value=now):
                result, = send.send_pending()
                self.assertEqual(result.status, "retry")
                self.assertEqual(self.record("queue", report_id)["retry_at"], now + delay)
            with patch.object(send.time, "time", return_value=now + delay - 1):
                self.assertEqual(send.send_pending(), [])
            now += delay
        with patch.object(send.time, "time", return_value=now):
            result, = send.send_pending()
        self.assertEqual(result.status, "sent")
        self.assertEqual(len(server.requests), len(delays) + 1)
        self.assertTrue(all(request[2] == server.requests[0][2] for request in server.requests))

    def test_clock_moving_backward_does_not_strand_report(self):
        self.relay((502, {}, b""), (200, {}, ISSUE))
        report_id = queue.submit(self.report)
        with patch.object(send.time, "time", return_value=1_800_000_000):
            self.assertEqual(send.send_one(report_id).status, "retry")
        with patch.object(send.time, "time", return_value=1_700_000_000):
            self.assertEqual(send.send_one(report_id).status, "sent")

    def test_network_error_and_timeout_keep_report_queued(self):
        with socket.socket() as no_listener:
            no_listener.bind(("127.0.0.1", 0))
            port = no_listener.getsockname()[1]
            os.environ["HANDTOP_REPORT_RELAY"] = f"http://127.0.0.1:{port}"
            offline = queue.submit(self.report)
            self.assertEqual(send.send_one(offline).status, "retry")
            self.assertEqual(self.record("queue", offline)["attempts"], 1)

        server = self.relay((200, {}, ISSUE))
        release = threading.Event()
        server.before_response = lambda: release.wait(2)
        try:
            report_id = queue.submit(self.report)
            self.assertEqual(send.send_one(report_id, timeout=0.05).status, "retry")
            self.assertEqual(self.record("queue", report_id)["attempts"], 1)
        finally:
            release.set()
        self.assertEqual(len(server.requests), 1)

    def test_invalid_success_and_redirect_keep_report_queued(self):
        server = self.relay((200, {}, b"{"), (200, {}, {**ISSUE, "url": "file:///private"}),
                            (200, {}, {"issue": 42, "url": ISSUE["url"]}),
                            (307, {"Location": "/elsewhere"}, b""))
        ids = [queue.submit(self.report) for _ in range(4)]
        self.assertEqual([result.status for result in send.send_pending()], ["retry"] * 4)
        self.assertEqual(len(server.requests), 4)
        self.assertTrue(all(path == "/v1/reports" for path, _, _ in server.requests))
        self.assertCountEqual([record["report_id"] for record in queue.pending()], ids)

    def test_app_and_batch_share_the_sending_lock(self):
        server = self.relay((200, {}, ISSUE))
        entered, release = threading.Event(), threading.Event()

        def pause():
            entered.set()
            release.wait(5)

        server.before_response = pause
        report_id = queue.submit(self.report)
        with ThreadPoolExecutor(max_workers=1) as workers:
            result = workers.submit(send.send_pending)
            try:
                self.assertTrue(entered.wait(2))
                self.assertEqual(send.send_one(report_id).status, "retry")
                self.assertEqual(send.send_pending(), [])
                self.assertEqual(len(queue.pending()), 1)
            finally:
                release.set()
            receipt, = result.result(timeout=2)
            self.assertEqual(receipt.status, "sent")
        self.assertEqual(send.send_one(report_id).status, "sent")
        self.assertEqual(len(server.requests), 1)

    def test_finishes_recorded_outcome_after_interruption_without_posting_again(self):
        for status, answer in (("sent", (200, {}, ISSUE)), ("failed", (413, {}, b""))):
            with self.subTest(status=status):
                server = self.relay(answer)
                report_id = queue.submit(self.report)
                move = queue._move

                def interrupted(source, destination):
                    if destination.parent.name == status:
                        raise OSError(errno.ENOSPC, "disk full")
                    move(source, destination)

                with patch.object(queue, "_move", side_effect=interrupted), self.assertLogs(queue.LOG):
                    self.assertEqual(send.send_one(report_id).status, "retry")
                self.assertEqual(self.record("queue", report_id)["status"], status)
                original_inode = self.saved("queue", report_id).stat().st_ino
                recovered, = send.send_pending()
                self.assertEqual(recovered.status, status)
                self.assertFalse(self.saved("queue", report_id).exists())
                self.assertEqual(self.saved(status, report_id).stat().st_ino, original_inode)
                self.assertEqual(len(server.requests), 1)

    def test_relay_override_and_placeholder(self):
        self.conf.write_bytes(b"\xef\xbb\xbf# config\r\n url = https://relay.example.test \r\n")
        self.assertEqual(config.relay_url(), "https://relay.example.test")
        os.environ["HANDTOP_REPORT_RELAY"] = config.PLACEHOLDER_RELAY.upper() + "/"
        self.assertEqual(config.relay_url(), os.environ["HANDTOP_REPORT_RELAY"])
        report_id = queue.submit(self.report)
        with patch.object(send, "build_opener") as opener:
            self.assertEqual(send.send_one(report_id).status, "retry")
            opener.assert_not_called()

    def test_fallback_opens_the_issue_form_with_the_device_fields(self):
        profiles = SimpleNamespace(load=lambda model: SimpleNamespace(
            get=lambda key, default: "Anbernic RG35XX H" if key == "name" else default))
        report_id = self.fail_report()
        with patch.object(fallback, "_profile_tools", return_value=profiles):
            result = fallback.fallback(report_id)
        parsed = urlsplit(result["url"])
        self.assertEqual((parsed.scheme, parsed.netloc, parsed.path),
                         ("https", "github.com", "/example/test-repo/issues/new"))
        query = parse_qs(parsed.query)
        self.assertEqual(query, {
            "template": ["problem.yml"], "title": [self.report["title"]], "area": ["Wi-Fi"],
            "model": ["RG35XX H (rg35xx-h)"], "ram": ["DDR4"], "panel": ["rev6"], "handtop": ["0.6.0"],
            "happened": ["USER DESCRIPTION"],
        })
        for private in ("EVENT MARKER", "example.service", report_id):
            self.assertNotIn(private, result["url"])
        self.assertEqual(result["text"], "USER DESCRIPTION\nEVENT MARKER")
        saved = self.home / "Documents" / f"handtop-report-{report_id}.md"
        self.assertEqual(Path(result["path"]), saved)
        self.assertEqual(saved.read_text(encoding="utf-8"), result["text"])
        self.assertEqual(stat.S_IMODE(saved.stat().st_mode), 0o600)

    def test_fallback_without_a_profile_or_tag_and_for_a_suggestion(self):
        self.report.update(kind="suggestion", area=None)
        del self.report["events"], self.report["failed_units"]
        report_id = self.fail_report()
        with patch.object(fallback, "_profile_tools", return_value=None):
            query = parse_qs(urlsplit(fallback.fallback(report_id)["url"]).query)
        self.assertEqual(query["template"], ["suggestion.yml"])
        self.assertEqual(query["model"], ["Other or unknown"])
        self.assertEqual(query["suggestion"], ["USER DESCRIPTION"])
        self.assertNotIn("area", query)

    def test_fallback_caps_the_encoded_url(self):
        self.report["title"] = "📶" * 120
        self.report["device"]["variant"] = "界" * 300
        self.report["device"]["handtop"] = "x" * 250
        self.report["text"] = "y" * 4000
        report_id = self.fail_report()
        with patch.object(fallback, "_profile_tools", return_value=None):
            result = fallback.fallback(report_id)
        self.assertLessEqual(len(result["url"]), 2000)
        query = parse_qs(urlsplit(result["url"]).query)
        self.assertEqual(query["title"], [self.report["title"]])
        self.assertEqual(query["handtop"], ["x" * 250])
        for field in ("panel", "happened"):
            self.assertNotIn(field, query)

    def test_clipboard_and_qr_use_stdin_and_report_helper_failure(self):
        png = self.home / "report.png"
        with patch.object(fallback.subprocess, "run", return_value=SimpleNamespace(stdout=b"PNG")) as run:
            self.assertTrue(fallback.copy_to_clipboard("some text"))
            self.assertTrue(fallback.qr_png("https://github.com/example/test-repo/issues/new", png))
            copy, qr = run.call_args_list
            self.assertEqual(copy.args[0][0], "wl-copy")
            self.assertEqual(copy.kwargs["input"], b"some text")
            self.assertEqual(qr.args[0][0], "qrencode")
            self.assertTrue(qr.kwargs["input"].startswith(b"https://github.com/"))
            self.assertEqual(copy.kwargs["timeout"], qr.kwargs["timeout"])
        self.assertEqual(png.read_bytes(), b"PNG")
        with patch.object(fallback.subprocess, "run", side_effect=FileNotFoundError):
            self.assertFalse(fallback.copy_to_clipboard("some text"))
            self.assertFalse(fallback.qr_png("url", png))
        with patch.object(fallback.subprocess, "run", side_effect=subprocess.TimeoutExpired("qrencode", 5)):
            self.assertFalse(fallback.qr_png("url", png))
