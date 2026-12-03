"""GTK widgets for the reporter. The session's GTK theme provides their appearance."""
import unicodedata

from gi.repository import Gtk, Pango

TITLE_LIMIT = 120
TEXT_LIMIT = 4000


def label(text, *, heading=False):
    result = Gtk.Label(label=text, xalign=0, wrap=True, wrap_mode=Pango.WrapMode.WORD_CHAR)
    if heading:
        attrs = Pango.AttrList()
        attrs.insert(Pango.attr_weight_new(Pango.Weight.BOLD))
        result.set_attributes(attrs)
    return result


def button(text, action, *, suggested=False):
    result = Gtk.Button(label=text)
    if suggested:
        result.get_style_context().add_class("suggested-action")
    result.connect("clicked", lambda *_: action())
    return result


class Page(Gtk.Box):
    def __init__(self, title, back, close=False):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        for side in ("start", "end", "top", "bottom"):
            getattr(self, "set_margin_" + side)(12)
        self.back = back
        self.pack_start(label(title, heading=True), False, False, 0)

        self.content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        scroller = Gtk.ScrolledWindow()
        scroller.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroller.add(self.content)
        self.pack_start(scroller, True, True, 0)

        self.footer = Gtk.Box(spacing=8)
        self.footer.pack_start(button("Close" if close else "Back", back), False, False, 0)
        self.pack_end(self.footer, False, False, 0)

        # The handheld's D-pad moves the pointer. These controls also let it scroll with A.
        adjustment = scroller.get_vadjustment()
        arrows = Gtk.Box(spacing=4)
        for char, description, direction in (("↑", "Page up", -1), ("↓", "Page down", 1)):
            step = button(char, lambda direction=direction: self._scroll(adjustment, direction))
            step.set_tooltip_text(description)
            step.get_accessible().set_name(description)
            arrows.add(step)
        arrows.show_all()
        arrows.hide()
        arrows.set_no_show_all(True)
        self.footer.pack_start(arrows, False, False, 0)
        adjustment.connect("changed", lambda a: arrows.set_visible(a.get_upper() > a.get_page_size()))

    @staticmethod
    def _scroll(adjustment, direction):
        adjustment.set_value(adjustment.get_value() + direction * adjustment.get_page_size() * 0.85)

    def put(self, widget):
        self.content.pack_start(widget, False, False, 0)
        return widget

    def advance(self, text, action):
        self.footer.pack_end(button(text, action, suggested=True), False, False, 0)

    def wait(self, text):
        loading = Gtk.Box(spacing=8)
        spinner = Gtk.Spinner()
        spinner.start()
        loading.pack_start(spinner, False, False, 0)
        loading.pack_start(label(text), True, True, 0)
        self.put(loading)


# From a field, the system keyboard can still be opened with X. This keyboard is local
# to the editor so the pointer and A can also type without involving the input daemon.
KEY_ROWS = (
    ("1234567890-=", "!@#$%^&*()_+"),
    ("qwertyuiop[]", "QWERTYUIOP{}"),
    ("asdfghjkl;'\\", 'ASDFGHJKL:"|'),
    ("zxcvbnm,./`", "ZXCVBNM<>?~"),
)


def text_error(text, multiline):
    if not multiline and not text.strip():
        return "Enter a title."
    limit = TEXT_LIMIT if multiline else TITLE_LIMIT
    if len(text) > limit:
        return f"Use {limit} characters or fewer."
    if any(unicodedata.category(c) == "Cc" and not (multiline and c == "\n") for c in text):
        return "Remove control characters from the text."
    return ""


class Editor:
    def __init__(self, page, value, multiline, save):
        self.multiline = multiline
        self.save = save
        if multiline:
            self.field = Gtk.TextView(wrap_mode=Gtk.WrapMode.WORD_CHAR, accepts_tab=False)
            self.field.get_buffer().set_text(value)
            scroll = Gtk.ScrolledWindow()
            scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
            scroll.set_min_content_height(62)
            scroll.add(self.field)
            page.put(scroll)
        else:
            self.field = page.put(Gtk.Entry(text=value, max_length=TITLE_LIMIT))
            self.field.connect("activate", lambda *_: self._done())

        self.keys = []
        # The theme's standard buttons leave too much horizontal padding for twelve keys.
        key_style = Gtk.CssProvider()
        key_style.load_from_data(b"button { min-width: 0; padding-left: 5px; padding-right: 5px; }")
        grid = Gtk.Grid(column_homogeneous=True, row_spacing=3, column_spacing=3)
        for row, (normal, shifted) in enumerate(KEY_ROWS):
            for column, (low, high) in enumerate(zip(normal, shifted)):
                key = button(low, lambda low=low, high=high: self._type(high if self.shift.get_active() else low))
                key.set_focus_on_click(False)
                key.get_style_context().add_provider(key_style, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
                grid.attach(key, column, row, 1, 1)
                self.keys.append((key, low, high))
        page.put(grid)
        commands = page.put(Gtk.Box(spacing=4))
        self.shift = Gtk.ToggleButton(label="Shift")
        self.shift.set_focus_on_click(False)
        self.shift.connect("toggled", self._shifted)
        commands.add(self.shift)
        commands.pack_start(button("Space", lambda: self._type(" ")), True, True, 0)
        commands.add(button("Backspace", lambda: self.field.emit("backspace")))
        if multiline:
            commands.add(button("New line", lambda: self._type("\n")))
        for control in commands.get_children():
            control.set_focus_on_click(False)
        self.error = page.put(label(""))
        page.advance("Done", self._done)

    def _type(self, char):
        self.field.emit("insert-at-cursor", char)
        self.shift.set_active(False)

    def _shifted(self, toggle):
        for key, low, high in self.keys:
            key.set_label(high if toggle.get_active() else low)

    def _done(self):
        if self.multiline:
            buf = self.field.get_buffer()
            value = buf.get_text(*buf.get_bounds(), True)
        else:
            value = self.field.get_text()
        error = text_error(value, self.multiline)
        self.error.set_text(error)
        if not error:
            self.save(value)
