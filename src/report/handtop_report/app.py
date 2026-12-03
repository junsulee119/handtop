"""Handtop Reporter window. Collection and handling of already queued reports run off GTK."""
import sys
import tempfile
import threading
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit
from uuid import uuid4

import gi

gi.require_version("Gdk", "3.0")
gi.require_version("GdkPixbuf", "2.0")
gi.require_version("Gtk", "3.0")
from gi.repository import Gdk, GdkPixbuf, Gio, GLib, Gtk  # noqa: E402

from . import collect, fallback, queue, render, send  # noqa: E402
from .format import validate  # noqa: E402
from .ui_widgets import Editor, Page, button, label, text_error  # noqa: E402

AREAS = (
    ("display", "Display"), ("controls", "Controls"), ("sound", "Sound"), ("wifi", "Wi-Fi"),
    ("bluetooth", "Bluetooth"), ("video", "Video"), ("sleep", "Sleep"), ("update", "Update"),
    ("apps", "Apps"), ("other", "Other"),
)
REDACTED = "[REDACTED]"
# ports/PLAN.md, "Reporter app": shown word for word above the preview.
NOTICE = ("Thank you for taking the time to help Handtop. When you submit, everything below is "
          "posted as a public GitHub issue that anyone can read.")


def initial_size():
    """Use the internal output when present, or the connected display in monitor-only mode."""
    display = Gdk.Display.get_default()
    if display is None or display.get_n_monitors() == 0:
        return None
    monitor = display.get_primary_monitor() or display.get_monitor(0)
    profile_lib = "/usr/local/lib/handtop-profile"
    if profile_lib not in sys.path:
        sys.path.append(profile_lib)
    try:
        from handtop_profile.display import internal_output
        name = internal_output()
        screen = display.get_default_screen()
        for i in range(display.get_n_monitors()):
            if screen.get_monitor_plug_name(i) == name:
                monitor = display.get_monitor(i)
                break
    except ImportError:
        pass
    geometry = monitor.get_geometry()
    return geometry.width, max(1, geometry.height - 40)


def fallback_details(report_id):
    data = fallback.fallback(report_id)
    url, path = data["url"], str(data["path"])
    try:
        copied = fallback.copy_to_clipboard(data["text"])
    except Exception:
        copied = False
    png = None
    try:
        with tempfile.TemporaryDirectory(prefix="handtop-report-") as scratch:
            image = Path(scratch) / "issue.png"
            if fallback.qr_png(url, str(image)):
                png = image.read_bytes()
    except Exception:
        pass
    return url, path, copied, png


def qr_image(png):
    if png is None:
        return None
    try:
        stream = Gio.MemoryInputStream.new_from_bytes(GLib.Bytes.new(png))
        image = GdkPixbuf.Pixbuf.new_from_stream(stream)
    except GLib.Error:
        return None
    if image.get_width() > 320:
        image = image.scale_simple(320, 320, GdkPixbuf.InterpType.NEAREST)
    return Gtk.Image.new_from_pixbuf(image)


def open_github(url, error):
    try:
        parts = urlsplit(url)
        if (parts.scheme == "https" and parts.netloc == "github.com" and "/issues/" in parts.path
                and not any(ord(char) < 33 for char in url)):
            chromium = Gio.DesktopAppInfo.new("chromium.desktop")
            if chromium and chromium.launch_uris([url], None):
                error.set_text("")
                return
    except (GLib.Error, ValueError):
        pass
    error.set_text("Could not open the issue in Chromium. The link is shown here.")


def row(text, action=None):
    caption = label(text)
    widget = Gtk.Button() if action else Gtk.ToggleButton()
    widget.add(caption)
    if action:
        widget.connect("clicked", lambda *_: action())
    return widget, caption


class App:
    def __init__(self):
        self.loop = GLib.MainLoop()
        self.window = Gtk.Window(title="Handtop Reporter")
        self.window.set_icon_name("handtop-report")
        size = initial_size()
        if size is not None:
            self.window.set_default_size(*size)
        self.window.connect("destroy", self._close)
        self.window.connect("key-press-event", self._key)
        # In the desktop mapping B is a right click. Catch it before entries open their menus.
        self.back_click = Gtk.GestureMultiPress.new(self.window)
        self.back_click.set_button(Gdk.BUTTON_SECONDARY)
        self.back_click.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        self.back_click.connect("pressed", self._back_click)
        self.closed = False
        self.page = None
        self.kind = self.draft = None
        self.event_lines = ()
        self.collecting = False
        self.next_collection = None
        self.retry_error = False
        self.home()
        self.window.show()
        self._run(send.send_pending, self._startup_retried)

    def _close(self, _window):
        self.closed = True
        self.loop.quit()

    def _key(self, _window, event):
        if event.keyval == Gdk.KEY_Escape:
            self.page.back()
            return True
        return False

    def _back_click(self, gesture, _presses, _x, _y):
        gesture.set_state(Gtk.EventSequenceState.CLAIMED)
        self.page.back()

    def _show(self, name, heading, back):
        self.view = name
        if self.page is not None:
            self.page.destroy()
        self.page = Page(heading, back, close=name == "home")
        self.window.add(self.page)
        self.page.show_all()
        return self.page

    def _run(self, work, done):
        def finish(result):
            if not self.closed:
                done(result)
            return False

        def run():
            try:
                result = work()
            except Exception:
                # Helper errors can include local filenames or report text.
                result = None
            GLib.idle_add(finish, result)

        try:
            threading.Thread(target=run, daemon=True).start()
        except RuntimeError:
            GLib.idle_add(finish, None)

    def _pending_label(self, page, status):
        query = self.pending_query = object()

        def done(pending):
            if self.page is not page or self.pending_query is not query:
                return
            lines = []
            if pending is None:
                lines.append("Could not check waiting reports.")
            elif len(pending) == 1:
                lines.append("1 report waiting to be sent.")
            elif pending:
                lines.append(f"{len(pending)} reports waiting to be sent.")
            if self.retry_error:
                lines.append("Could not retry waiting reports.")
            status.set_text("\n".join(lines))

        self._run(queue.pending, done)

    def _startup_retried(self, result):
        self.retry_error = result is None
        if self.view == "home":
            self._pending_label(self.page, self.pending_status)
        elif self.view == "history" and result:
            self.history()

    def home(self):
        self.draft = None
        self.event_lines = ()
        page = self._show("home", "Handtop Reporter", self.window.destroy)
        page.put(button("Report a problem", lambda: self.areas("problem")))
        page.put(button("Suggest a feature", lambda: self.areas("suggestion")))
        page.put(button("Sent reports", self.history))
        self.pending_status = page.put(label(""))
        page.show_all()
        self._pending_label(page, self.pending_status)

    def areas(self, kind):
        self.kind = kind
        page = self._show("areas", "Choose an area", self.home)
        for area, name in AREAS:
            page.put(button(name, lambda area=area: self._collect(area)))
        page.show_all()

    def _collect(self, area):
        if self.draft and self.draft["area"] == area:
            self.form()
            return
        page = self._show("collect", "Recent diagnostics", lambda: self.areas(self.kind))
        page.wait("Collecting report details…")
        page.show_all()
        if self.collecting:
            self.next_collection = (page, self.kind, area)
        else:
            self._start_collection(page, self.kind, area)

    def _start_collection(self, page, kind, area):
        def done(draft):
            self.collecting = False
            next_collection, self.next_collection = self.next_collection, None
            if self.page is page:
                if draft is None:
                    problem = self._show("collect_error", "Could not collect report details", page.back)
                    problem.put(button("Try again", lambda: self._collect(area))).show()
                else:
                    self.draft = draft
                    self.event_lines = tuple(event["line"] for event in draft.get("events", ()))
                    self.form()
            elif next_collection and self.page is next_collection[0]:
                self._start_collection(*next_collection)

        self.collecting = True
        self._run(lambda: collect.draft(kind, area), done)

    def form(self):
        page = self._show("form", "Report details", lambda: self.areas(self.kind))
        page.put(button("Edit title", lambda: self._edit("title")))
        page.put(label(self.draft["title"] or "A title is required."))
        page.put(button("Edit details (optional)", lambda: self._edit("text")))
        text = self.draft["text"]
        if text:
            page.put(label(text[:180] + ("…" if len(text) > 180 else "")))
        error = page.put(label(""))

        def advance():
            message = text_error(self.draft["title"], multiline=False)
            error.set_text(message)
            if not message:
                if self.kind == "problem":
                    self.events()
                else:
                    self.preview(self.form)

        page.advance("Continue", advance)
        page.show_all()

    def _edit(self, field):
        def save(value):
            self.draft[field] = value
            self.form()

        multiline = field == "text"
        page = self._show("edit", "Edit details" if multiline else "Edit title", self.form)
        editor = Editor(page, self.draft[field], multiline, save)
        page.show_all()
        editor.field.grab_focus()

    def events(self):
        page = self._show("events", "Recent events", self.form)
        rows = []

        def toggle(control, caption, event, original):
            hidden = control.get_active()
            event["line"] = REDACTED if hidden else original
            caption.set_text(REDACTED if hidden else f"{event['source']}: {original}")

        def set_all(hidden):
            for control in rows:
                control.set_active(hidden)

        events = self.draft.get("events", ())
        if events:
            page.put(label("Select a line to hide or restore it."))
            actions = page.put(Gtk.Box(spacing=8))
            actions.add(button("Redact all", lambda: set_all(True)))
            actions.add(button("Restore all", lambda: set_all(False)))
        else:
            page.put(label("No recent events."))

        for event, original in zip(events, self.event_lines):
            control, caption = row(f"{event['source']}: {original}")
            control.connect("toggled", toggle, caption, event, original)
            control.set_active(event["line"] == REDACTED and original != REDACTED)
            page.put(control)
            rows.append(control)
        page.advance("Continue", lambda: self.preview(self.events))
        page.show_all()

    def preview(self, back):
        # The ID and time are fixed here, not on Submit, so the footer in the preview is the one
        # GitHub shows. Nothing is saved or queued until the user presses Submit.
        if not self.draft.get("report_id"):
            self.draft["report_id"] = str(uuid4())
            self.draft["created"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        page = self._show("preview", "Public preview", back)
        problems = validate(self.draft)
        if problems:
            page.put(label("This report can't be sent: " + "; ".join(problems))).show()
            return
        title, body, _labels = render.render(self.draft)
        page.put(label(NOTICE))
        page.put(label(title, heading=True))
        text = page.put(label(body))
        text.get_style_context().add_class("monospace")
        page.advance("Submit as public issue", lambda: self._submit(page))
        page.show_all()

    def _submit(self, _preview):
        report = dict(self.draft)
        # Back goes home, not to the preview: once saved, the report is sent even if the user leaves.
        page = self._show("sending", "Sending report", self.home)
        page.wait("Saving and sending…")
        page.show_all()

        def work():
            try:
                report_id = queue.submit(report)
            except (OSError, ValueError) as error:
                return "error", str(error), None
            try:
                return "result", report_id, send.send_one(report_id)
            except Exception:
                # The report is saved; the timer and the next start of the app send it.
                return "result", report_id, None

        def done(outcome):
            if self.page is not page:
                return
            self.draft = None
            self.event_lines = ()
            if outcome is None or outcome[0] == "error":
                result = self._show("result", "Report not saved", self.home)
                result.put(label("Nothing was posted."))
                result.put(label(outcome[1] if outcome is not None else "Could not save the report."))
                result.show_all()
                return
            _, report_id, sent = outcome
            if sent is not None and sent.status == "failed":
                self._show_fallback(report_id, back=self.home)
                return
            result = self._show("result", "Report saved", self.home)
            if sent is not None and sent.status == "sent":
                result.put(label(f"Posted as issue #{sent.issue}.", heading=True))
                result.put(label(sent.url))
                error = result.put(label(""))
                result.advance("Open in Chromium", lambda: open_github(sent.url, error))
            else:
                result.put(label("Saved. It will be sent when you're online.", heading=True))
                result.put(label("You can close the Reporter; Sent reports shows when it's posted."))
                if sent is not None and sent.message:
                    result.put(label(sent.message))
            result.show_all()

        self._run(work, done)

    def history(self):
        page = self._show("history", "Sent reports", self.home)
        page.wait("Reading report history…")
        page.show_all()

        def done(reports):
            if self.page is not page:
                return
            page.content.foreach(page.content.remove)
            if reports is None:
                page.put(label("Could not read report history."))
            elif not any(reports):
                page.put(label("No reports yet."))
            else:
                self._report_rows(page, *reports)
            page.show_all()

        self._run(lambda: (queue.sent(), queue.pending(), queue.failed()), done)

    def _report_rows(self, page, sent, pending, failed):
        error = page.put(label(""))
        for status, heading, records in (("sent", "Sent", sent), ("retry", "Waiting to send", pending),
                                         ("failed", "Needs manual posting", failed)):
            if not records:
                continue
            page.put(label(heading, heading=True))
            for record in records:
                if not isinstance(record, dict):
                    page.put(label("Could not read a saved report."))
                    continue
                title = record.get("title") or "Untitled report"
                url = record.get("url")
                report_id = record.get("report_id")
                if status == "sent" and isinstance(url, str) and record.get("issue") is not None:
                    caption = f"#{record['issue']} · {title}\n{url}"
                    page.put(row(caption, lambda url=url: open_github(url, error))[0])
                elif status == "failed" and isinstance(report_id, str):
                    page.put(row(str(title), lambda report_id=report_id: self._show_fallback(report_id))[0])
                else:
                    page.put(label(str(title)))

    def _show_fallback(self, report_id, back=None):
        page = self._show("fallback", "Post on GitHub", back or self.history)
        page.wait("Preparing your report…")
        page.show_all()

        def done(details):
            if self.page is not page:
                return
            page.content.foreach(page.content.remove)
            if details is None:
                page.put(label("Could not prepare this report. Open it from Sent reports to try again."))
            else:
                url, path, copied, png = details
                page.put(label("Sign in to GitHub and paste the full text into the issue before posting."))
                if copied:
                    page.put(label("Full report text copied to the clipboard."))
                else:
                    page.put(label("Could not copy the text to the clipboard. Use the saved copy."))
                page.put(label(f"Full text saved at {path}"))
                code = qr_image(png)
                if code is None:
                    page.put(label("Could not make the QR code. Use the link below."))
                else:
                    page.put(code)
                page.put(label(url))
                error = page.put(label(""))
                page.advance("Open in Chromium", lambda: open_github(url, error))
            page.show_all()

        self._run(lambda: fallback_details(report_id), done)


def run():
    GLib.set_prgname("handtop-report")
    if not Gtk.init_check()[0]:
        sys.exit("handtop-report: could not open the desktop display")
    App().loop.run()
