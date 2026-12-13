"""A small GTK launcher. Only the selected game opens SDL."""

import argparse
import logging
import os

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, GLib, Gtk

from . import games


HINT = ("Press Start for gamepad mode. Quit from the game's menu: "
        "Start in gamepad mode, or L1 (Esc) in desktop mode, then Quit Game.")


def preview_entries(installed):
    return [games.Entry(name, ("preview",)) if installed and i < 3 else
            games.Entry(name, reason="needs the game's data files" if installed else "needs Chocolate Doom")
            for i, (name, _, _) in enumerate(games.GAMES)]


class App:
    def __init__(self, preview=None):
        self.preview = preview
        self.loop = GLib.MainLoop()
        self.window = Gtk.Window(title="Doom", icon_name="handtop-doom")
        display = self.window.get_display()
        area = (display.get_primary_monitor() or display.get_monitor(0)).get_workarea()
        self.window.set_default_size(min(area.width, 500), min(area.height, 385))
        self.window.connect("destroy", lambda *_: self.loop.quit())
        self.window.connect("key-press-event", self.key)
        self.back = Gtk.GestureMultiPress.new(self.window)
        self.back.set_button(Gdk.BUTTON_SECONDARY)
        self.back.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        self.back.connect("pressed", lambda *_: self.window.destroy())

        scroller = Gtk.ScrolledWindow()
        scroller.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self.window.add(scroller)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=7, margin=12)
        scroller.add(box)
        rows = preview_entries(preview == "installed") if preview else games.entries()
        missing = any(row.reason in ("needs Chocolate Doom", "needs Freedoom") for row in rows)
        self.notice = Gtk.Label(wrap=True, xalign=0)
        box.pack_start(self.notice, False, False, 0)
        if missing:
            self.notice.set_text("Game not installed. Run in Terminal:" if not any(row.command for row in rows)
                                 else "Some game files are missing. Run in Terminal:")
            command = Gtk.Label(label=games.INSTALL, selectable=True, xalign=0, wrap=True)
            command.get_style_context().add_class("monospace")
            box.pack_start(command, False, False, 0)
        else:
            self.notice.set_text(HINT)

        self.buttons = []
        for i, row in enumerate(rows):
            if i == 3:
                box.pack_start(Gtk.Separator(), False, False, 0)
            button = Gtk.Button(sensitive=bool(row.command))
            button.add(Gtk.Label(label=row.name + (" — " + row.reason if row.reason else ""), wrap=True))
            button.connect("clicked", self.launch, row)
            box.pack_start(button, False, False, 0)
            if row.command:
                self.buttons.append(button)
        close = Gtk.Button(label="Close")
        close.connect("clicked", lambda *_: self.window.destroy())
        box.pack_end(close, False, False, 0)
        self.buttons.append(close)
        self.window.show_all()
        self.buttons[0].grab_focus()

    def key(self, _window, event):
        if event.keyval == Gdk.KEY_Escape:
            self.window.destroy()
        elif event.keyval in (Gdk.KEY_Up, Gdk.KEY_Down):
            current = self.window.get_focus()
            idx = self.buttons.index(current) if current in self.buttons else -1
            step = 1 if event.keyval == Gdk.KEY_Down else -1
            self.buttons[(idx + step) % len(self.buttons)].grab_focus()
        elif event.keyval in (Gdk.KEY_Return, Gdk.KEY_KP_Enter) and self.window.get_focus() in self.buttons:
            self.window.get_focus().clicked()
        else:
            return False
        return True

    def launch(self, _button, row):
        if self.preview:
            return
        from handtop_profile.display import stick_count
        try:
            games.seed_config(games.data_home() / "chocolate-doom", stick_count())
        except OSError:
            logging.exception("Doom settings")
            self.notice.set_text("Could not save Doom settings. Check free space and permissions.")
            return
        try:
            os.execv(row.command[0], row.command)
        except OSError:
            logging.exception("Launching %s", row.name)
            self.notice.set_text("Could not start the game. Check the installation and reopen Doom.")


def run():
    parser = argparse.ArgumentParser()
    parser.add_argument("--preview", choices=("installed", "missing"))
    app = App(parser.parse_args().preview)
    app.loop.run()
