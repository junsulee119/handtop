"""Unprivileged Update page checks for tools/update-app-shots.sh --host."""
import os
from pathlib import Path
import sys
import tempfile
import time

SHOTS = """pending:main moved:main offline:main missing:results disabled:results mixed:results
           legacy:results custom:results old:results uptodate:results held:results ready:ready
           scheduled:scheduled updates:results"""


def run(dest, scratch):
    os.environ.update(XDG_STATE_HOME=scratch, XDG_CONFIG_HOME=scratch, XDG_DATA_HOME=scratch,
                      HANDTOP_UPDATE_FAKE="idle")
    from handtop_theme import builtin, render, theme
    repo = Path(__file__).resolve().parents[3]
    themes = os.path.join(scratch, "builtins")
    builtin.assemble(repo, themes)
    fonts = Path(scratch) / "fonts"
    fonts.mkdir()
    for path in Path(themes).glob("*/fonts"):
        (fonts / path.parent.name).symlink_to(path)
    import gi
    gi.require_version("Gtk", "3.0")
    gi.require_version("Gdk", "3.0")
    from gi.repository import Gdk, GLib, Gtk
    from handtop_update import app, worker

    def settle(window, page):
        deadline = time.monotonic() + 5
        stable = 0
        while time.monotonic() < deadline:
            GLib.MainContext.default().iteration(False)
            if not window.busy and window.stack.get_visible_child_name() == page and window.win.get_mapped():
                stable += 1
                if stable >= 20:
                    return
            time.sleep(0.005)
        raise AssertionError((worker.FAKE, page, window.stack.get_visible_child_name()))

    def buttons(widget):
        if isinstance(widget, Gtk.Button):
            yield widget
        elif isinstance(widget, Gtk.Container):
            for child in widget.get_children():
                yield from buttons(child)

    screen = Gdk.Screen.get_default()
    settings = Gtk.Settings.get_default()
    for tid in os.environ.get("THEMES", "").split() or builtin.IDS:
        t = theme.load(os.path.join(themes, tid), themes)
        state = render.render(t, os.path.join(scratch, "rg35xxh", "theme"))
        settings.props.gtk_theme_name = t.gtk["theme"]
        settings.props.gtk_application_prefer_dark_theme = (t.gtk["color_scheme"] == "prefer-dark"
                                                           and t.gtk["theme"] == "Adwaita")
        settings.props.gtk_font_name = t.fonts["ui"] + " 9"
        settings.props.gtk_xft_dpi = int(96 * 1024 * t.fonts["scale"])
        css = Gtk.CssProvider()
        css.load_from_path(os.path.join(state, "gtk.css"))
        Gtk.StyleContext.add_provider_for_screen(screen, css, Gtk.STYLE_PROVIDER_PRIORITY_USER)
        for size in os.environ.get("SIZES", "640x440 480x600").split():
            width, height = map(int, size.split("x"))
            app.initial_size = lambda: (width, height)
            for shot in os.environ.get("SHOTS", SHOTS).split():
                worker.FAKE, page = shot.split(":")
                check = page == "results" or worker.FAKE == "offline"
                window = app.App(page if page in ("advanced", "list") else None)
                if check:
                    settle(window, "main")
                    next(b for b in buttons(window.stack.get_visible_child())
                         if b.get_label() == "Check for updates").clicked()
                settle(window, page)
                name = f"{tid}-{size}-{worker.FAKE}-{page}"
                assert tuple(window.win.get_size()) == (width, height), (name, window.win.get_size())
                controls = list(buttons(window.stack.get_visible_child()))
                assert controls and all(b.get_mapped() and b.get_can_focus() for b in controls), name
                for button in controls:
                    x, y = button.translate_coordinates(window.win, 0, 0)
                    assert 0 <= x and x + button.get_allocated_width() <= width, name
                    assert 0 <= y and y + button.get_allocated_height() <= height, name
                image = Gdk.pixbuf_get_from_window(window.win.get_window(), 0, 0, width, height)
                image.savev(str(dest / (name + ".png")), "png", [], [])
                if worker.FAKE == "mixed" and page == "results":
                    toggle = next(b for b in controls if b.get_label() == "Show")
                    toggle.clicked()
                    assert toggle.get_label() == "Hide"
                    next(b for b in controls if b.get_label() == "Back").clicked()
                    settle(window, "main")
                if page in ("ready", "scheduled", "main"):
                    # Check directional focus across the fixed actions, including a second row.
                    controls[0].grab_focus()
                    for direction in (Gtk.DirectionType.RIGHT, Gtk.DirectionType.DOWN,
                                      Gtk.DirectionType.LEFT, Gtk.DirectionType.UP):
                        window.win.child_focus(direction)
                        assert window.win.get_focus() in controls, name
                window.win.destroy()
            print(tid, size, "passed", flush=True)
        Gtk.StyleContext.remove_provider_for_screen(screen, css)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as folder:
        run(Path(sys.argv[1]), folder)
