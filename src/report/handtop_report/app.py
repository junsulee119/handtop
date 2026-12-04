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
from .format import AREAS, validate  # noqa: E402
from .ui_widgets import Editor, Page, button, label, text_error  # noqa: E402

# Optional category on the details page: the user's guess at the area, not the cause ("other" is none).
TAGS = tuple((area, name) for area, name in AREAS.items() if area != "other")
LEVEL_CLASS = {"error": "rp-error", "warning": "rp-warning", "info": None}
CSS = b"""
.rp-card { border: 1px solid alpha(@theme_fg_color, 0.3); border-radius: 8px; padding: 10px; }
.rp-issue { border: 2px solid @theme_selected_bg_color; border-radius: 8px; padding: 12px;
            background-color: alpha(@theme_base_color, 0.6); }
.rp-heading { font-size: 1.25em; font-weight: bold; }
.rp-section { font-size: 0.85em; font-weight: bold; opacity: 0.75; }
.rp-dim { opacity: 0.72; }
.rp-mono { font-family: monospace; font-size: 0.85em; }
.rp-error { color: #e5484d; }
.rp-warning { color: #d4880f; }
.rp-banner { border: 1px solid #d4880f; border-radius: 6px; padding: 8px; }
.rp-event { padding: 0 4px; min-height: 0; }
"""
REDACTED = "[REDACTED]"
TITLES = {"problem": "Report a problem", "suggestion": "Suggest a feature"}
# ports/PLAN.md, "Reporter app": shown word for word above the preview.
# {thing} is "report" or "suggestion" (NOTICE_THING).
NOTICE = ("Thank you for taking the time to help Handtop. Your {thing} really matters, and we "
          "appreciate it. When you submit, everything in the box below is posted as a public "
          "GitHub issue that anyone can read.")
NOTICE_THING = {"problem": "report", "suggestion": "suggestion"}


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
    return url, path, copied, qr_bytes(url)


def qr_bytes(url):
    """The QR code for url as PNG bytes, or None (qrencode missing or failing). Runs qrencode, so
    call it from a worker thread."""
    try:
        with tempfile.TemporaryDirectory(prefix="handtop-report-") as scratch:
            image = Path(scratch) / "issue.png"
            if fallback.qr_png(url, str(image)):
                return image.read_bytes()
    except Exception:
        pass
    return None


def qr_image(png, size=320, grow=False):
    """The code as an image no wider than size. With grow, a smaller code is enlarged to about size,
    keeping every module the same whole number of pixels (qrencode draws 3 px modules)."""
    if png is None:
        return None
    try:
        stream = Gio.MemoryInputStream.new_from_bytes(GLib.Bytes.new(png))
        image = GdkPixbuf.Pixbuf.new_from_stream(stream)
    except GLib.Error:
        return None
    width = image.get_width()
    if width > size:
        image = image.scale_simple(size, size, GdkPixbuf.InterpType.NEAREST)
    elif grow and width >= 3:
        modules = width // 3
        target = modules * (size // modules)
        if target > width:
            image = image.scale_simple(target, target, GdkPixbuf.InterpType.NEAREST)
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


def styled(widget, *classes):
    for name in classes:
        if name:
            widget.get_style_context().add_class(name)
    return widget


def icon(name, size):
    image = Gtk.Image.new_from_icon_name(name, Gtk.IconSize.DIALOG)
    image.set_pixel_size(size)
    return image


ICONS = Path(__file__).resolve().parent / "icons"


def card_image(name, fallback):
    """One of the start screen's pixel-art drawings (tools/icons/gen_reporter_icon.py), 108 px."""
    path = ICONS / f"{name}.png"
    if path.is_file():
        return Gtk.Image.new_from_file(str(path))
    return icon(fallback, 96)


def card_button(image, title, action):
    """A tall card, its drawing above a bold title; the whole card is the button."""
    content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
    content.set_valign(Gtk.Align.CENTER)
    content.pack_start(image, False, False, 0)
    caption = styled(label(title), "rp-heading")
    caption.set_xalign(0.5)
    caption.set_justify(Gtk.Justification.CENTER)
    content.pack_start(caption, False, False, 0)
    widget = styled(Gtk.Button(), "rp-card")
    widget.add(content)
    widget.connect("clicked", lambda *_: action())
    return widget


def keyboard_button(action):
    """The small fallback for when the system keyboard (X) isn't working: Handtop's own keys."""
    widget = Gtk.Button()
    widget.add(icon("input-keyboard-symbolic", 16))
    widget.set_tooltip_text("Type with on-screen keys")
    widget.get_accessible().set_name("Type with on-screen keys")
    widget.set_valign(Gtk.Align.START)
    widget.connect("clicked", lambda *_: action())
    return widget


def mono(text, level=None):
    result = styled(label(text), "rp-mono", LEVEL_CLASS.get(level))
    result.set_selectable(False)
    return result


def status_text(sent, pending, failed):
    parts = []
    if sent:
        parts.append(f"{sent} sent")
    if pending:
        parts.append(f"{pending} waiting to be sent")
    if failed:
        parts.append(f"{failed} to post by hand")
    return " · ".join(parts) or "No reports yet."


class App:
    def __init__(self):
        self.loop = GLib.MainLoop()
        provider = Gtk.CssProvider()
        provider.load_from_data(CSS)
        screen = Gdk.Screen.get_default()
        if screen is not None:
            Gtk.StyleContext.add_provider_for_screen(screen, provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        self.window = Gtk.Window(title="Reporter")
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
        self.view = None
        self.kind = self.draft = None
        self.event_lines = ()
        self.stats = {}
        self.collecting = None      # the kind being collected, or None
        self.after_collect = None   # what to show once the running collection finishes
        self.sending = False
        self.home()
        self.window.show()
        self._send_waiting(force=False)
        # Send waiting reports the moment the handheld is online again, while the window is open.
        # (With the window closed, the NetworkManager hook does the same: docs/services/report-queue.md.)
        self.network = Gio.NetworkMonitor.get_default()
        self.network.connect("network-changed", self._network_changed)

    # ---- plumbing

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

    # ---- sending in the background

    def _network_changed(self, monitor, available):
        if available and monitor.get_connectivity() == Gio.NetworkConnectivity.FULL:
            self._send_waiting(force=True)

    def _send_waiting(self, force):
        """Send waiting reports (force: whatever their retry time), toast what went out, refresh."""
        if self.sending:
            return
        self.sending = True

        def work():
            if not queue.pending():
                return []
            return send.send_pending(force=force)

        def done(results):
            self.sending = False
            # Redraw only when something changed, so the start screen doesn't flicker on opening.
            if results:
                send.notify(results)
                if self.view in ("home", "history"):
                    getattr(self, self.view)()

        self._run(work, done)

    # ---- home

    def home(self):
        self.draft = None
        self.event_lines = ()
        page = self._show("home", "Reporter", self.window.destroy)
        page.put(styled(label("Thank you for helping make Handtop better. Reports become public GitHub issues."),
                        "rp-dim"))
        cards = Gtk.Box(spacing=12, homogeneous=True)
        cards.pack_start(card_button(card_image("problem", "dialog-warning-symbolic"), "Report a problem",
                                     lambda: self.details("problem")), True, True, 0)
        cards.pack_start(card_button(card_image("idea", "starred-symbolic"), "Suggest a feature",
                                     lambda: self.details("suggestion")), True, True, 0)
        # The two cards take the room the page has (taller on square screens).
        page.content.pack_start(cards, True, True, 0)
        status = Gtk.Box(spacing=8)
        self.status_label = styled(label("Reading saved reports…"), "rp-dim")
        status.pack_start(self.status_label, True, True, 0)
        status.pack_end(button("Sent reports", self.history), False, False, 0)
        page.put(status)
        page.show_all()
        self._refresh_status(page)

    def _refresh_status(self, page):
        def done(counts):
            if self.page is not page:
                return
            self.status_label.set_text("Could not read saved reports." if counts is None
                                       else status_text(*counts))

        self._run(lambda: (len(queue.sent()), len(queue.pending()), len(queue.failed())), done)

    # ---- details: title, description, tag

    def details(self, kind):
        if self.kind != kind or self.draft is None:
            self.kind = kind
            self.draft = {"format": 2, "kind": kind, "area": None, "title": "", "text": "", "device": None}
            self.event_lines = ()
            self.stats = {}
            self._collect(kind)
        page = self._show("details", TITLES[kind], self.home)

        # Two columns: what happened on the left, a category on the right.
        columns = Gtk.Box(spacing=16)
        left = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        left.pack_start(styled(label("Title"), "rp-section"), False, False, 0)
        title_row = Gtk.Box(spacing=6)
        self.title_entry = Gtk.Entry(text=self.draft["title"], max_length=120)
        self.title_entry.set_placeholder_text("Problem on this handheld" if kind == "problem"
                                              else "Your idea in a few words")
        self.title_entry.connect("changed", lambda entry: self.draft.__setitem__("title", entry.get_text()))
        title_row.pack_start(self.title_entry, True, True, 0)
        title_row.pack_start(keyboard_button(lambda: self._edit("title")), False, False, 0)
        left.pack_start(title_row, False, False, 0)

        left.pack_start(styled(label("Description (optional)"), "rp-section"), False, False, 0)
        text_row = Gtk.Box(spacing=6)
        self.text_view = Gtk.TextView(wrap_mode=Gtk.WrapMode.WORD_CHAR, accepts_tab=False)
        self.text_view.get_buffer().set_text(self.draft["text"])
        self.text_view.get_buffer().connect(
            "changed", lambda buf: self.draft.__setitem__("text", buf.get_text(*buf.get_bounds(), True)))
        scroll = Gtk.ScrolledWindow()
        scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroll.set_min_content_height(72)
        scroll.set_shadow_type(Gtk.ShadowType.IN)
        scroll.add(self.text_view)
        text_row.pack_start(scroll, True, True, 0)
        text_row.pack_start(keyboard_button(lambda: self._edit("text")), False, False, 0)
        left.pack_start(text_row, True, True, 0)                  # the description takes the height
        left.pack_start(styled(label("What happened, and what you expected instead. Press X for the "
                                     "keyboard." if kind == "problem" else
                                     "What you'd like, and how you'd use it. Press X for the keyboard."),
                               "rp-dim"), False, False, 0)
        columns.pack_start(left, True, True, 0)

        right = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        right.pack_start(styled(label("Category (optional)"), "rp-section"), False, False, 0)
        # One category at most: selecting one clears the others, selecting it again clears it.
        categories = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, homogeneous=True,
                                 min_children_per_line=2, max_children_per_line=2,
                                 row_spacing=4, column_spacing=4, valign=Gtk.Align.START)
        self.tag_buttons = {}
        for area, name in TAGS:
            chip = Gtk.ToggleButton(label=name)
            chip.set_active(self.draft["area"] == area)
            chip.connect("toggled", self._tag_toggled, area)
            categories.add(chip)
            self.tag_buttons[area] = chip
        right.pack_start(categories, False, False, 0)
        columns.pack_start(right, False, False, 0)
        page.content.pack_start(columns, True, True, 0)

        self.details_error = page.put(styled(label(""), "rp-error"))
        if kind == "problem":
            self.collect_status = page.put(styled(label(""), "rp-dim"))
            self._show_collect_status()
        page.advance("Continue", self._details_done)
        page.show_all()

    def _tag_toggled(self, chip, area):
        if chip.get_active():
            self.draft["area"] = area
            for other, widget in self.tag_buttons.items():
                if other != area and widget.get_active():
                    widget.set_active(False)
        elif self.draft["area"] == area:
            self.draft["area"] = None

    def _show_collect_status(self):
        if self.view != "details" or self.kind != "problem":
            return
        if self.collecting:
            self.collect_status.set_text("Collecting recent logs from this boot and the previous one…")
        elif self.draft.get("events") is None:
            self.collect_status.set_text("Could not collect recent logs. You can still send the report.")
        else:
            self.collect_status.set_text(f'{len(self.draft["events"])} recent log lines ready.')

    def _collect(self, kind):
        self.collecting = kind
        stats = {}

        def done(collected):
            self.collecting = None
            if self.kind == kind and self.draft is not None:
                if collected is not None:
                    for key in ("device", "failed_units", "events"):
                        if key in collected:
                            self.draft[key] = collected[key]
                    if not self.draft["title"]:
                        self.draft["title"] = collected["title"]
                        if self.view == "details":
                            self.title_entry.set_text(collected["title"])
                    self.event_lines = tuple(event["line"] for event in self.draft.get("events", ()))
                    self.stats = stats
            self._show_collect_status()
            after, self.after_collect = self.after_collect, None
            if after is not None and self.view == "collecting":
                after()

        self._run(lambda: collect.draft(kind, None, stats), done)

    def _edit(self, field):
        def save(value):
            self.draft[field] = value
            self.details(self.kind)

        multiline = field == "text"
        page = self._show("edit", "Description" if multiline else "Title", lambda: self.details(self.kind))
        editor = Editor(page, self.draft[field], multiline, save)
        page.show_all()
        editor.field.grab_focus()

    def _details_done(self):
        message = text_error(self.draft["title"], multiline=False) or text_error(self.draft["text"], multiline=True)
        self.details_error.set_text(message)
        if message:
            return
        following = self.events if self.kind == "problem" else self.preview
        if self.collecting or self.draft["device"] is None:
            if not self.collecting:
                self._collect(self.kind)
            page = self._show("collecting", "Collecting", lambda: self.details(self.kind))
            page.wait("Collecting device details and recent logs…")
            page.show_all()
            self.after_collect = following
        else:
            following()

    # ---- system logs

    def events(self):
        page = self._show("events", "System logs", lambda: self.details(self.kind))
        events = self.draft.get("events") or []
        self.draft.setdefault("events", events)
        self.draft.setdefault("failed_units", [])
        available = self.stats.get("available", len(events))
        summary = (f"{len(events)} lines from this boot and the previous one."
                   if len(events) >= available else
                   f"{len(events)} of {available} lines fit in a report: errors and warnings were kept first.")
        page.put(styled(label(summary + " Select a line to leave it out; it is sent as [REDACTED]."), "rp-dim"))
        if self.draft["failed_units"]:
            banner = styled(label("Failed services: " + ", ".join(self.draft["failed_units"])),
                            "rp-banner", "rp-warning")
            page.put(banner)
        rows = []
        if events:
            actions = page.put(Gtk.Box(spacing=8))
            actions.add(button("Leave all out", lambda: [row.set_active(False) for row in rows]))
            actions.add(button("Include all", lambda: [row.set_active(True) for row in rows]))
        else:
            page.put(label("No system logs were found."))
        boot = group = None
        for event, original in zip(events, self.event_lines):
            if event["boot"] != boot:
                boot, group = event["boot"], None
                page.put(styled(label("Previous boot" if boot == -1 else "This boot"), "rp-section"))
            name = event["group"] or event["source"]
            row = self._event_row(event, original, follows=name == group)
            group = name
            page.put(row)
            rows.append(row)
        page.advance("Continue", self.preview)
        page.show_all()

    def _event_row(self, event, original, follows):
        """One line: a check box (ticked = included), the time, the group (or an indent under the line
        above from the same group) and the text, coloured by level."""
        line = Gtk.Box(spacing=6)
        line.pack_start(mono(event["time"] or "--:--:--"), False, False, 0)
        name = event["group"] or event["source"]
        group = mono(name + ":")
        if follows:
            group.set_opacity(0)   # keeps the width: the text lines up under the first line of the group
        line.pack_start(group, False, False, 0)
        text = mono(original, event["level"])
        line.pack_start(text, True, True, 0)
        row = styled(Gtk.CheckButton(), "rp-event")
        row.add(line)
        row.set_active(event["line"] != REDACTED or original == REDACTED)

        def toggled(check):
            event["line"] = original if check.get_active() else REDACTED
            text.set_opacity(1 if check.get_active() else 0.4)

        row.connect("toggled", toggled)
        toggled(row)
        return row

    # ---- preview and submit

    def preview(self):
        # The ID and time are fixed here, not on Submit, so the footer in the preview is the one
        # GitHub shows. Nothing is saved or queued until the user presses Submit.
        if not self.draft.get("report_id"):
            self.draft["report_id"] = str(uuid4())
            self.draft["created"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        back = self.events if self.kind == "problem" else lambda: self.details(self.kind)
        page = self._show("preview", "Issue preview", back)
        problems = validate(self.draft)
        if problems:
            page.put(label("This report can't be sent: " + "; ".join(problems))).show()
            return
        title, body, labels = render.render(self.draft)
        page.put(styled(label(NOTICE.format(thing=NOTICE_THING[self.kind])), "rp-card"))
        toggle = Gtk.Box(spacing=8)
        toggle.pack_start(label("Show the exact text"), True, True, 0)
        switch = Gtk.Switch()
        toggle.pack_end(switch, False, False, 0)
        page.put(toggle)
        # The box holds exactly what gets published, in either view.
        issue = page.put(styled(Gtk.Box(orientation=Gtk.Orientation.VERTICAL), "rp-issue"))
        formatted = self._formatted(title, labels)
        issue.add(formatted)
        exact = mono(title + "\n\n" + body)
        exact.set_no_show_all(True)
        issue.add(exact)

        def switched(widget, _param):
            formatted.set_visible(not widget.get_active())
            exact.set_visible(widget.get_active())

        switch.connect("notify::active", switched)
        page.advance("Submit as public issue", self._submit)
        page.show_all()

    def _formatted(self, title, labels):
        """The issue roughly as GitHub shows it: title, description, device table, events."""
        draft = self.draft
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        box.add(styled(label(title), "rp-heading"))
        box.add(label(draft["text"]) if draft["text"] else styled(label("No description."), "rp-dim"))
        grid = styled(Gtk.Grid(column_spacing=16, row_spacing=2), "rp-card")
        device = draft["device"] or {}
        rows = [("Model", device.get("model")), ("RAM", device.get("ram")), ("Panel", device.get("variant")),
                ("Platform", device.get("platform")), ("Handtop", device.get("handtop")),
                ("Image", device.get("image")), ("Category", AREAS[draft["area"]] if draft["area"] else "none")]
        for index, (name, value) in enumerate(rows):
            grid.attach(styled(label(name), "rp-dim"), 0, index, 1, 1)
            grid.attach(label(value or "unknown"), 1, index, 1, 1)
        box.add(grid)
        if draft["kind"] == "problem":
            if draft["failed_units"]:
                box.add(styled(label("Failed services: " + ", ".join(draft["failed_units"])), "rp-warning"))
            events = draft["events"]
            expander = Gtk.Expander(label=f"System logs ({len(events)} lines, times in UTC)")
            lines = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
            for text, event in zip(render.event_text(events).split("\n"), self._event_heads(events)):
                lines.add(mono(text, event["level"] if event else None))
            expander.add(lines)
            box.add(expander)
        box.add(styled(label("Labels: " + ", ".join(labels)), "rp-dim"))
        box.add(styled(label(f'Report {draft["report_id"]}'), "rp-dim"))
        return box

    @staticmethod
    def _event_heads(events):
        """The event each line of render.event_text belongs to (None for a boot heading)."""
        heads, boot = [], None
        for event in events:
            if event["boot"] != boot:
                boot = event["boot"]
                heads.append(None)
            heads.append(event)
        return heads

    def _submit(self):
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
                sent = send.send_one(report_id)
            except Exception:
                # The report is saved; the retry timer and the network hook send it.
                return "result", report_id, None, None
            code = qr_bytes(sent.url) if sent is not None and sent.status == "sent" and sent.url else None
            return "result", report_id, sent, code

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
            _, report_id, sent, code = outcome
            if sent is not None and sent.status == "failed":
                self._show_fallback(report_id, back=self.home)
                return
            posted = sent is not None and sent.status == "sent"
            result = self._show("result", "Report posted" if posted else "Report queued", self.home)
            thanks = ("Thanks a lot! Reports like yours are how problems get found and fixed."
                      if report["kind"] == "problem" else
                      "Thanks a lot! Ideas like yours shape where Handtop goes next.")
            if posted:
                result.put(styled(label(f"Posted as issue #{sent.issue}."), "rp-heading"))
                # Text on the left; the code for the issue page on the right, for a phone.
                columns = result.put(Gtk.Box(spacing=16))
                text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
                text.pack_start(label(thanks), False, False, 0)
                text.pack_start(styled(label(sent.url), "rp-dim"), False, False, 0)
                error = label("")
                text.pack_start(error, False, False, 0)
                columns.pack_start(text, True, True, 0)
                image = qr_image(code, 200, grow=True)
                if image is not None:
                    side = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
                    side.pack_start(image, False, False, 0)
                    caption = styled(label("Scan to open it on your phone"), "rp-dim")
                    caption.set_justify(Gtk.Justification.CENTER)
                    caption.set_xalign(0.5)
                    caption.set_max_width_chars(16)
                    side.pack_start(caption, False, False, 0)
                    columns.pack_end(side, False, False, 0)
                result.advance("Open in Chromium", lambda: open_github(sent.url, error))
            else:
                result.put(styled(label("Saved. It will be sent when you're online."), "rp-heading"))
                result.put(label(thanks))
                result.put(label("You can close the Reporter. A notice appears when it has been posted."))
                if sent is not None and sent.message:
                    result.put(styled(label(sent.message), "rp-dim"))
            result.show_all()

        self._run(work, done)

    # ---- sent reports

    def history(self):
        page = self._show("history", "Sent reports", self.home)
        page.wait("Reading saved reports…")
        page.show_all()

        def done(reports):
            if self.page is not page:
                return
            page.content.foreach(page.content.remove)
            if reports is None:
                page.put(label("Could not read saved reports."))
            elif not any(reports):
                page.put(label("No reports yet."))
            else:
                self._report_rows(page, *reports)
            page.show_all()

        self._run(lambda: (queue.sent(), queue.pending(), queue.failed()), done)

    def _report_rows(self, page, sent, pending, failed):
        error = page.put(label(""))
        if pending:
            waiting = Gtk.Box(spacing=8)
            waiting.pack_start(styled(label(f"Waiting to send ({len(pending)})"), "rp-section"), True, True, 0)
            now = button("Sending…" if self.sending else "Send now", lambda: self._send_waiting(force=True))
            now.set_sensitive(not self.sending)
            waiting.pack_end(now, False, False, 0)
            page.put(waiting)
            for record in pending:
                title = record.get("title") if isinstance(record, dict) else None
                page.put(styled(label(str(title or "Untitled report")), "rp-card"))
        if failed:
            page.put(styled(label("Needs posting by hand"), "rp-section"))
            for record in failed:
                report_id = record.get("report_id") if isinstance(record, dict) else None
                title = str((record.get("title") if isinstance(record, dict) else None) or "Untitled report")
                if isinstance(report_id, str):
                    page.put(row(title, lambda report_id=report_id: self._show_fallback(report_id))[0])
                else:
                    page.put(label(title))
        if sent:
            page.put(styled(label("Sent"), "rp-section"))
            for record in sent:
                if not isinstance(record, dict):
                    page.put(label("Could not read a saved report."))
                    continue
                title = record.get("title") or "Untitled report"
                url = record.get("url")
                if isinstance(url, str) and record.get("issue") is not None:
                    caption = f"#{record['issue']} · {title}"
                    page.put(row(caption, lambda url=url: open_github(url, error))[0])
                else:
                    page.put(label(str(title)))

    def _retry_later(self, report_id):
        def done(moved):
            result = self._show("result", "Report queued" if moved else "Report not queued", self.home)
            if moved:
                result.put(styled(label("It will be tried again later."), "rp-heading"))
                result.put(label("Thanks for your patience, and for taking the time to report."))
                result.put(label("The handheld tries every hour, and right away when you select Send now. "
                                 "A notice appears when it has been posted."))
            else:
                result.put(label("Could not move the report back to the queue. Try again from Sent reports."))
            result.show_all()

        self._run(lambda: queue.retry_later(report_id), done)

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
                page.put(styled(label("Sorry, this report couldn't be sent for you"), "rp-heading"))
                page.put(label("The Handtop report service didn't accept it. We're sorry for the extra work. "
                               "You can post it yourself in a few steps (below), or select Try again later: "
                               "it stays on this handheld and is sent by itself once the service accepts it "
                               "again (tried every hour)."))
                steps = (
                    "1. Open the issue form: Open in Chromium here, or scan the code with your phone. "
                    "The title and your device details are already filled in.",
                    "2. Sign in to GitHub (a free account).",
                    "3. Paste the full report into \u201cReport from the handheld\u201d. "
                    + ("It is in the clipboard, and saved" if copied
                       else "It couldn't be copied to the clipboard; it is saved") + f" at {path}.",
                    "4. Read it once more, then select Create.",
                )
                for step in steps:
                    page.put(label(step))
                code = qr_image(png)
                if code is None:
                    page.put(styled(label("Could not make the QR code. Use the link below."), "rp-dim"))
                else:
                    code.set_halign(Gtk.Align.START)
                    page.put(code)
                page.put(styled(label(url), "rp-dim"))
                page.put(styled(label("Thank you for taking the time to help Handtop."), "rp-dim"))
                error = page.put(label(""))
                page.advance("Open in Chromium", lambda: open_github(url, error))
                later = button("Try again later", lambda: self._retry_later(report_id))
                page.footer.pack_end(later, False, False, 0)
            page.show_all()

        self._run(lambda: fallback_details(report_id), done)


def run():
    GLib.set_prgname("handtop-report")
    if not Gtk.init_check()[0]:
        sys.exit("handtop-report: could not open the desktop display")
    App().loop.run()
