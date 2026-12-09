"""GTK window for Date & time."""

import argparse
import logging
import subprocess
from threading import Thread

import gi

gi.require_version("Gdk", "3.0")
gi.require_version("Gtk", "3.0")
from gi.repository import Gdk, GLib, Gtk  # noqa: E402

from . import clock, system  # noqa: E402


CSS = b"""
.datetime-clock { font-size: 2.25em; font-weight: bold; }
.datetime-heading { font-weight: bold; }
.datetime-city { padding: 7px 12px; }
"""
PREVIEW_ZONES = """Africa/Cairo
America/Argentina/Buenos_Aires
America/Los_Angeles
America/New_York
Antarctica/McMurdo
Asia/Seoul
Asia/Tokyo
Australia/Sydney
Europe/Berlin
Europe/London
Pacific/Auckland
UTC"""


def label(text="", *, heading=False):
    widget = Gtk.Label(label=text, xalign=0, wrap=True)
    if heading:
        widget.get_style_context().add_class("datetime-heading")
    return widget


class App:
    def __init__(self, preview=None):
        self.preview = preview
        self.loop = GLib.MainLoop()
        self.closed = False
        self.busy = False
        self.picker = None
        self.search = None
        self.back = self.close
        self.groups = {}
        self.timers = []

        self.window = Gtk.Window(title="Date & time", icon_name="handtop-datetime")
        display = self.window.get_display()
        monitor = display.get_primary_monitor() or display.get_monitor(0)
        if monitor is not None:
            area = monitor.get_workarea()
            self.window.set_default_size(min(480, area.width), min(380, area.height))

        provider = Gtk.CssProvider()
        provider.load_from_data(CSS)
        Gtk.StyleContext.add_provider_for_screen(
            self.window.get_screen(), provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION,
        )
        self.window.connect("destroy", self._closed)
        self.window.connect("key-press-event", self._key)
        self.back_click = Gtk.GestureMultiPress.new(self.window)
        self.back_click.set_button(Gdk.BUTTON_SECONDARY)
        self.back_click.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        self.back_click.connect("pressed", self._right_click)

        self.stack = Gtk.Stack()
        self.window.add(self.stack)
        self._build_home()
        self.window.show_all()
        self._tick()
        if preview:
            self.status.set_text("Synchronised")
            self._show_format("24")
            self.groups = system.parse_zones(PREVIEW_ZONES)
            if preview == "regions":
                self._show_regions()
            elif preview == "cities":
                self._show_cities("America")
        else:
            self._refresh_sync()
            self._run(clock.current_format, self._show_format)
            self.timers = [
                GLib.timeout_add_seconds(1, self._tick),
                GLib.timeout_add_seconds(15, self._refresh_sync),
            ]

    def _build_home(self):
        home = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=18, margin=18)
        clock_readout = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        self.time = Gtk.Label()
        self.time.get_style_context().add_class("datetime-clock")
        self.date = Gtk.Label(wrap=True, justify=Gtk.Justification.CENTER)
        self.status = Gtk.Label(label=system.SYNC_UNKNOWN, wrap=True, justify=Gtk.Justification.CENTER)
        clock_readout.add(self.time)
        clock_readout.add(self.date)
        clock_readout.add(self.status)
        home.pack_start(clock_readout, False, False, 0)
        home.pack_start(Gtk.Separator(), False, False, 0)

        timezone = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        timezone.add(label("Timezone", heading=True))
        self.zone = label()
        timezone.add(self.zone)
        self.change = Gtk.Button(label="Change timezone")
        self.change.set_halign(Gtk.Align.START)
        self.change.connect("clicked", lambda *_: self._open_picker())
        timezone.add(self.change)
        home.pack_start(timezone, False, False, 0)

        formats = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        formats.add(label("Taskbar clock", heading=True))
        self.format_picker = Gtk.ComboBoxText(halign=Gtk.Align.START, sensitive=False)
        for value in clock.FORMATS:
            self.format_picker.append(value, f"{value}-hour")
        self.format_picker.get_accessible().set_name("Taskbar clock format")
        self._format_changed = self.format_picker.connect("changed", self._change_format)
        formats.add(self.format_picker)
        self.format_note = label()
        formats.add(self.format_note)
        home.pack_start(formats, False, False, 0)

        self.notice = label()
        home.pack_start(self.notice, False, False, 0)
        scroll = Gtk.ScrolledWindow()
        scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroll.add(home)
        self.stack.add_named(scroll, "home")

    def _tick(self):
        if self.preview:
            tz = GLib.TimeZone.new_identifier("Asia/Seoul")
            now = GLib.DateTime.new(tz, 2026, 12, 9, 18, 41, 8)
        else:
            now = GLib.DateTime.new_now_local()
        self.time.set_text(now.format("%H:%M:%S"))
        self.date.set_text(now.format("%A, %B %-d, %Y"))
        zone = now.get_timezone().get_identifier()
        self.zone.set_text(system.zone_name(zone) if not zone.startswith(("/", ":")) else
                           now.get_timezone_abbreviation())
        return GLib.SOURCE_CONTINUE

    def _refresh_sync(self):
        self._run(system.sync_status, lambda status: self.status.set_text(status or system.SYNC_UNKNOWN))
        return GLib.SOURCE_CONTINUE

    def _show_format(self, value):
        self.clock_format = value
        with self.format_picker.handler_block(self._format_changed):
            self.format_picker.set_active_id(value or "")
        self.format_picker.set_visible(value in clock.FORMATS)
        self.format_picker.set_sensitive(value in clock.FORMATS)
        if value == "custom":
            note = "Clock format comes from your own Waybar config."
        elif value not in clock.FORMATS:
            note = "Clock format unavailable."
        else:
            note = ""
        self.format_note.set_text(note)
        self.format_note.set_visible(bool(note))

    def _change_format(self, picker):
        if self.preview:
            return
        selection = picker.get_active_id()
        if selection not in clock.FORMATS:
            return
        picker.set_sensitive(False)

        def saved(result):
            if result is None:
                self._show_format(self.clock_format)
                self.format_note.set_text("Could not save the clock format. Try again.")
                self.format_note.show()
            else:
                value, reloaded = result
                self._show_format(value)
                if not reloaded:
                    self.format_note.set_text("Clock format saved. Log in again to apply it.")
                    self.format_note.show()

        self._run(lambda: clock.set_format(selection), saved)

    def _run(self, operation, finished):
        def done(result):
            if not self.closed:
                finished(result)
            return GLib.SOURCE_REMOVE

        def work():
            try:
                result = operation()
            except (OSError, subprocess.SubprocessError) as error:
                logging.warning("Date & time: %s", error)
                result = None
            GLib.idle_add(done, result)

        try:
            Thread(target=work).start()
        except RuntimeError:
            done(None)

    def _open_picker(self):
        if self.preview:
            self._show_regions()
            return
        self.change.set_sensitive(False)
        self.notice.set_text("Loading timezones…")

        def loaded(groups):
            self.change.set_sensitive(True)
            self.notice.set_text("")
            if groups:
                self.groups = groups
                self._show_regions()
            else:
                self.notice.set_text("Could not load timezones. Try again.")

        self._run(system.list_zones, loaded)

    def _show_home(self):
        self.stack.set_visible_child_name("home")
        self.picker.destroy()
        self.picker = None
        self.search = None
        self.back = self.close
        self.change.grab_focus()

    def _show_regions(self):
        regions = [(region, region) for region in self.groups]
        self._show_list("Choose a region", regions, self._choose_region, self._show_home, search=True)

    def _search_changed(self, entry):
        text = entry.get_text()
        if not text.strip():
            self._fill(self.list_entries, self.list_pick)
            return
        results = system.search(self.groups, text)
        self._fill(results, self._apply_zone, empty="No matching timezone")

    def _search_key(self, entry, event):
        if event.keyval == Gdk.KEY_Down:
            row = self.choices.get_row_at_index(0)
            if row is not None and row.get_selectable():
                row.grab_focus()
            return True
        return False

    def _choose_region(self, region):
        if region == "UTC":
            self._apply_zone(self.groups[region][0])
        else:
            self._show_cities(region)

    def _show_cities(self, region):
        cities = ((system.zone_name(zone.partition("/")[2] or zone), zone)
                  for zone in self.groups[region])
        self._show_list(f"Choose a city in {region}", cities, self._apply_zone, self._show_regions)

    def _show_list(self, title, entries, on_pick, on_back, *, search=False):
        if self.picker is not None:
            self.picker.destroy()
        self.back = on_back
        self.list_entries = list(entries)
        self.list_pick = on_pick
        self.search = None
        self.picker = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10, margin=14)
        header = Gtk.Box(spacing=12)
        back = Gtk.Button(label="Back")
        back.connect("clicked", lambda *_: self._go_back())
        header.add(back)
        header.add(label(title, heading=True))
        self.picker.pack_start(header, False, False, 0)
        if search:
            # Typing filters live: on the on-screen keyboard (X) or a physical keyboard.
            self.search = Gtk.SearchEntry(placeholder_text="Search for a city")
            self.search.connect("search-changed", self._search_changed)
            self.search.connect("key-press-event", self._search_key)
            self.picker.pack_start(self.search, False, False, 0)

        self.choices = Gtk.ListBox(activate_on_single_click=True)
        self.choices.connect("row-activated", self._row_activated)
        self._fill(self.list_entries, on_pick)
        scroll = Gtk.ScrolledWindow(overlay_scrolling=False, shadow_type=Gtk.ShadowType.IN)
        scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroll.add(self.choices)
        self.picker.pack_start(scroll, True, True, 0)
        self.message = label()
        self.picker.pack_start(self.message, False, False, 0)
        self.stack.add_named(self.picker, "picker")
        self.picker.show_all()
        self.stack.set_visible_child(self.picker)
        self.choices.get_row_at_index(0).grab_focus()

    def _fill(self, entries, on_pick, *, empty=None):
        self.row_pick = on_pick
        for row in self.choices.get_children():
            row.destroy()
        for caption, value in entries:
            row = Gtk.ListBoxRow()
            text = label(caption)
            text.get_style_context().add_class("datetime-city")
            row.add(text)
            row.value = value
            self.choices.add(row)
        if not entries and empty:
            row = Gtk.ListBoxRow(selectable=False, activatable=False)
            text = label(empty)
            text.get_style_context().add_class("datetime-city")
            row.add(text)
            row.value = None
            self.choices.add(row)
        self.choices.show_all()

    def _row_activated(self, _listbox, row):
        if row.value is not None:
            self.row_pick(row.value)

    def _apply_zone(self, zone):
        if self.preview or self.busy:
            return
        self.busy = True
        self.choices.set_sensitive(False)
        self.message.set_text("Changing timezone…")

        def apply():
            system.set_zone(zone)
            return True

        def applied(success):
            self.busy = False
            if success:
                self._tick()
                self._show_home()
            else:
                self.choices.set_sensitive(True)
                self.message.set_text("Could not change the timezone. Try again from the local desktop.")

        self._run(apply, applied)

    def _key(self, _window, event):
        if event.keyval == Gdk.KEY_Escape:
            if self.search is not None and self.search.get_text():
                self.search.set_text("")          # Esc clears the search first, then goes back
            else:
                self._go_back()
            return True
        return False

    def _right_click(self, gesture, _presses, _x, _y):
        gesture.set_state(Gtk.EventSequenceState.CLAIMED)
        self._go_back()

    def _go_back(self):
        if not self.busy:
            self.back()

    def close(self):
        self.window.destroy()

    def _closed(self, _window):
        self.closed = True
        for timer in self.timers:
            GLib.source_remove(timer)
        self.loop.quit()


def run():
    parser = argparse.ArgumentParser(description="Handtop Date & time")
    parser.add_argument("--preview", choices=("home", "regions", "cities"),
                        help="show a sample screen without changing settings")
    args = parser.parse_args()
    App(args.preview).loop.run()


if __name__ == "__main__":
    run()
