"""The theme contract, schema 1: every field, colour and image slot a theme can set.

theme.json carries the data; images sit at fixed paths in the theme folder (IMAGE_SLOTS). This
module is the single source for the checks (theme.py), the renderer (render.py) and GUIDE.md
(guide.py), so they cannot disagree."""
import re
from collections import OrderedDict

SCHEMA = 1
ID_RE = r"[a-z0-9][a-z0-9-]{0,39}\Z"        # theme id: folder name and file name
RESERVED_PREFIX = "handtop-"                # ids of the built-in themes
NAME_MAX = 32
BASES = ("dark", "light")

# ---- palette: the shared colours every other colour is derived from ---------------------------
PALETTE = OrderedDict([
    ("bg",          "background of the desktop's panels and windows"),
    ("surface",     "buttons and keys on the background"),
    ("surface_hi",  "a raised or active surface (active window, active title bar)"),
    ("border",      "lines around buttons and panels"),
    ("fg",          "text"),
    ("fg_dim",      "secondary text, inactive titles"),
    ("accent",      "accent fill (Apps button, highlighted button)"),
    ("accent_fg",   "accent used as text or outline on the background"),
    ("on_accent",   "text on an accent fill"),
    ("warn",        "warnings (battery low)"),
    ("error",       "errors (battery critical)"),
    ("brightness",  "the brightness bar and latched keys (amber in Handtop)"),
    ("success",     "positive state (connected, LED)"),
])

# ---- per-part colours ---------------------------------------------------------------------------
# key -> (rule, description, nullable). A theme may set any of them in "colors"; a missing one is
# derived from the theme's own palette by its rule:
#   "bg"                       a palette colour
#   "#rrggbb[aa]"              a fixed colour
#   ("mix", a, b, t)           a mixed with b (t = 0..1); a / b: palette names or fixed colours
#   ("alpha", a, x)            a with opacity x
# nullable: the theme may set null = leave the component's own default (labwc title-bar buttons).
M, A = "mix", "alpha"
COLORS = OrderedDict([
    # Waybar
    ("taskbar.bg",            ("bg", "taskbar background", False)),
    ("taskbar.fg",            ("fg", "taskbar text", False)),
    ("taskbar.border",        ((M, "bg", "fg", 0.15), "line above the taskbar", False)),
    ("taskbar.apps_bg",       ("accent", "Apps button", False)),
    ("taskbar.apps_fg",       ("on_accent", "Apps button text", False)),
    ("taskbar.active_bg",     ("surface_hi", "the active window's button", False)),
    ("taskbar.warn",          ("warn", "battery % when low", False)),
    ("taskbar.critical",      ("error", "battery % when critical", False)),
    # labwc
    ("titlebar.active_bg",    ("surface_hi", "active window title bar", False)),
    ("titlebar.inactive_bg",  ("surface", "inactive window title bar", False)),
    ("titlebar.active_fg",    ("fg", "active window title", False)),
    ("titlebar.inactive_fg",  ("fg_dim", "inactive window title", False)),
    ("titlebar.active_button",   ("fg", "title-bar buttons, active window (null: labwc's own)", True)),
    ("titlebar.inactive_button", ("fg_dim", "title-bar buttons, inactive window (null: labwc's own)", True)),
    # nwg-drawer
    ("drawer.bg",             ((A, "bg", 0.95), "app drawer background", False)),
    ("drawer.fg",             ("fg", "app names", False)),
    ("drawer.entry_bg",       ((A, "fg", 0.08), "search field", False)),
    ("drawer.hover_bg",       ((A, "fg", 0.1), "app under the pointer", False)),
    # wlogout
    ("powermenu.backdrop",    ((A, "bg", 0.92), "behind the buttons", False)),
    ("powermenu.button_bg",   ("surface", "button", False)),
    ("powermenu.button_border", ("border", "button border", False)),
    ("powermenu.fg",          ("fg", "button text", False)),
    ("powermenu.hover_bg",    ("accent", "highlighted button", False)),
    ("powermenu.hover_border", ("accent_fg", "highlighted button border", False)),
    ("powermenu.focus",       ("accent_fg", "keyboard focus outline", False)),
    # mako
    ("notify.bg",             ((A, "bg", 0.9), "notification background", False)),
    ("notify.fg",             ("fg", "notification text", False)),
    ("notify.border",         ("accent", "notification border", False)),
    # on-screen keyboard (input daemon)
    ("osk.bg",                ("bg", "keyboard background", False)),
    ("osk.key",               ("surface", "character key", False)),
    ("osk.border",            ("border", "character key border", False)),
    ("osk.fg",                ("fg", "character key label", False)),
    ("osk.spec",              ((M, "surface", "accent", 0.3), "special key (Tab, Shift, arrows)", False)),
    ("osk.spec_border",       ((M, "border", "accent", 0.5), "special key border", False)),
    ("osk.spec_fg",           ("accent_fg", "special key label", False)),
    ("osk.sel",               ("accent", "highlighted key", False)),
    ("osk.sel_border",        ("accent_fg", "highlighted key border", False)),
    ("osk.sel_fg",            ("on_accent", "highlighted key label", False)),
    ("osk.latch",             ((M, "surface", "brightness", 0.4), "latched Shift / Ctrl / Alt", False)),
    ("osk.latch_sel",         ((M, "surface", "brightness", 0.6), "latched and highlighted", False)),
    ("osk.latch_border",      ("brightness", "latched and highlighted border", False)),
    ("osk.badge",             ("accent_fg", "shoulder-button badge", False)),
    ("osk.hit",               ((M, "bg", "#000000", 0.4), "key just typed (press trace)", False)),
    ("osk.hit_border",        ("accent", "press trace border", False)),
    ("osk.hit_fg",            ("accent_fg", "press trace label", False)),
    # External Controller status screen (the drawn handheld)
    ("status.bg",             ("bg", "screen background", False)),
    ("status.body",           ("surface", "handheld body", False)),
    ("status.body_edge",      ("border", "body outline", False)),
    ("status.body_shade",     ((M, "surface", "#000000", 0.3), "body shading", False)),
    ("status.part",           ((M, "bg", "#000000", 0.3), "buttons and sticks", False)),
    ("status.part_edge",      ("border", "button outlines", False)),
    ("status.lit",            ("accent_fg", "pressed control", False)),
    ("status.lit_edge",       ((M, "accent_fg", "#ffffff", 0.5), "pressed control outline", False)),
    ("status.bezel",          ("#0d0d0f", "screen bezel", False)),
    ("status.bezel_edge",     ("border", "bezel outline", False)),
    ("status.screen",         ("#08090c", "the handheld's screen", False)),
    ("status.led",            ("success", "power LED", False)),
    ("status.cap",            ("surface", "stick caps and shoulder caps", False)),
    ("status.face_x",         ("#5c85ff", "X button", False)),
    ("status.face_y",         ("#59d16b", "Y button", False)),
    ("status.face_a",         ("#f24d4d", "A button", False)),
    ("status.face_b",         ("#fad940", "B button", False)),
    ("status.label",          ("fg", "button letters (null: drawn in the button colour)", True)),
    ("status.label_lit",      ("bg", "letters on a pressed button", False)),
    ("status.text",           ("fg", "page text (around the handheld)", False)),
    ("status.dim",            ("fg_dim", "secondary page text", False)),
    ("status.ok",             ("success", "connected", False)),
    ("status.warn",           ("warn", "waiting / warning", False)),
    ("status.screen_text",    ("#e8ebed", "text on the drawn screen (always dark)", False)),
    ("status.screen_dim",     ("#949eb0", "secondary text on the drawn screen", False)),
    ("status.screen_ok",      ("#8cd99e", "connected, on the drawn screen", False)),
    ("status.screen_warn",    ("#ffcc66", "warning, on the drawn screen", False)),
    # Display app
    ("display.bg",            ("bg", "background", False)),
    ("display.card",          ("surface", "layout card", False)),
    ("display.card_hi",       ("surface_hi", "highlighted card", False)),
    ("display.border",        ("border", "card border", False)),
    ("display.accent",        ("accent_fg", "selection", False)),
    ("display.text",          ("fg", "text", False)),
    ("display.dim",           ("fg_dim", "secondary text", False)),
    ("display.body",          ("fg", "drawn handheld / monitor body", False)),
    ("display.off",           ("#0a0b0e", "a switched-off screen", False)),
    ("display.desk",          ("accent", "drawn desktop", False)),
    ("display.bar",           ((M, "bg", "#000000", 0.3), "drawn taskbar", False)),
    ("display.win",           ("fg", "drawn window", False)),
    ("display.sun",           ("#f0c73d", "drawn picture (mirror mode)", False)),
    ("display.track",         ("border", "slider track", False)),
    ("display.btn",           ("surface_hi", "button", False)),
    # terminal (foot)
    ("terminal.bg",           ("bg", "terminal background", False)),
    ("terminal.fg",           ("fg", "terminal text", False)),
    ("terminal.cursor",       ("accent_fg", "cursor block", False)),
    ("terminal.cursor_text",  ("bg", "text under the cursor", False)),
    ("terminal.selection_bg", ("accent", "selection", False)),
    ("terminal.selection_fg", ("on_accent", "selected text", False)),
    ("terminal.ansi0",        ("surface", "black", False)),
    ("terminal.ansi1",        ("error", "red", False)),
    ("terminal.ansi2",        ("success", "green", False)),
    ("terminal.ansi3",        ((M, "brightness", "fg", 0.2), "yellow", False)),
    ("terminal.ansi4",        ((M, "#4a86e8", "fg", 0.25), "blue", False)),
    ("terminal.ansi5",        ((M, "#b45fd8", "fg", 0.2), "magenta", False)),
    ("terminal.ansi6",        ((M, "#2aa1b3", "fg", 0.2), "cyan", False)),
    ("terminal.ansi7",        ("fg_dim", "white", False)),
    ("terminal.ansi8",        ((M, "fg_dim", "bg", 0.4), "bright black (comments)", False)),
    ("terminal.ansi9",        ((M, "error", "fg", 0.4), "bright red", False)),
    ("terminal.ansi10",       ((M, "success", "fg", 0.4), "bright green", False)),
    ("terminal.ansi11",       ((M, "brightness", "fg", 0.4), "bright yellow", False)),
    ("terminal.ansi12",       ((M, "#4a86e8", "fg", 0.45), "bright blue", False)),
    ("terminal.ansi13",       ((M, "#b45fd8", "fg", 0.45), "bright magenta", False)),
    ("terminal.ansi14",       ((M, "#2aa1b3", "fg", 0.45), "bright cyan", False)),
    ("terminal.ansi15",       ("fg", "bright white", False)),
    # volume / brightness bar (rg35xxh-osd)
    ("osd.bg",                ((A, "bg", 0.9), "bar background", False)),
    ("osd.volume_border",     ("accent", "volume bar border", False)),
    ("osd.volume_level",      ("accent_fg", "volume level", False)),
    ("osd.brightness_border", ((M, "brightness", "bg", 0.5), "brightness bar border", False)),
    ("osd.brightness_level",  ("brightness", "brightness level", False)),
    ("osd.text",              ("fg", "the number", False)),
])

# ---- other fields ------------------------------------------------------------------------------
WALLPAPER_MODES = ("center", "fill", "fit", "stretch", "tile")
WALLPAPER_SCALING = ("smooth", "pixel")
GTK_SCHEMES = ("prefer-dark", "default", "prefer-light")
CURSOR_SIZES = (16, 64)          # inclusive range
FONT_SCALES = (0.75, 1.5)
BORDERS = (1, 3)                 # line width multiplier (taskbar line, notification and
                                 # power-menu borders, on-screen keyboard keys); 1 = Handtop's

# ---- image slots -------------------------------------------------------------------------------
# Slot names are also their file names: slot "taskbar/battery-3" is icons/taskbar/battery-3.png.
# Each slot: (width, height, kind)
#   required     must exist in a complete theme; a missing one comes from the base Handtop theme
#   optional     a missing one comes from the base Handtop theme (Wi-Fi, decision 6)
#   generated    a missing one is made from its parent slot when the parent is the theme's own
#                (shake frames, small app icons); otherwise the base theme's is used
# SYSTEM_OK slots may be set to "system" in theme.json "icons": the package's own icon is used.
INPUT_MODES = ("desktop", "gamepad", "bt", "wired")
SHAKES = (-2, -1, 1, 2)
HANDTOP_APPS = ("theme", "external-controller", "display", "enable-ssh", "recenter-sticks", "controls",
                "videos", "music", "update", "reporter", "datetime", "doom")
DEFAULT_APPS = ("foot", "thunar", "mousepad", "chromium", "htop", "micro", "qpdfview", "xarchiver",
                "blueman", "ristretto")
APP_ICON_NAMES = {            # slot -> icon name looked up by GTK / labwc / Waybar
    "theme": "rg35xxh-theme", "external-controller": "rg35xxh-external-controller",
    "display": "rg35xxh-display", "enable-ssh": "rg35xxh-enable-ssh",
    "recenter-sticks": "rg35xxh-recenter-sticks", "controls": "rg35xxh-controls",
    "videos": "rg35xxh-videos", "music": "rg35xxh-music", "update": "rg35xxh-update",
    "reporter": "handtop-report",
    "datetime": "handtop-datetime",
    "doom": "handtop-doom",
    "foot": "foot", "thunar": "org.xfce.thunar", "mousepad": "org.xfce.mousepad",
    "chromium": "chromium", "htop": "htop", "micro": "micro", "qpdfview": "qpdfview",
    "xarchiver": "xarchiver", "blueman": "blueman", "ristretto": "org.xfce.ristretto",
}
WIFI = (["nm-device-wired", "nm-device-wired-secure", "nm-no-connection"]
        + [f"nm-signal-{n}{s}" for n in ("00", "25", "50", "75", "100") for s in ("", "-secure")]
        + [f"nm-stage0{st}-connecting{f:02d}" for st in (1, 2, 3) for f in range(1, 12)])
BLUETOOTH = ("blueman-tray", "blueman-active", "blueman-disabled")
POWER_ACTIONS = ("sleep", "reboot", "logout", "shutdown", "saver")
USB_TARGETS = ("pc", "console")


UPDATE_BADGES = ("update", "update-failed")   # downloaded or scheduled / the last update failed


def _battery():
    for ch in ("", "-charging"):
        for low in ("", "-low"):
            for n in range(6):
                for sv in ("", "-saver"):
                    yield f"battery{ch}{low}-{n}{sv}"


def _slots():
    s = OrderedDict()
    s["taskbar/apps"] = (16, 16, "required")
    s["taskbar/power"] = (24, 24, "required")
    for m in INPUT_MODES:
        s[f"taskbar/inputmode-{m}"] = (23, 23, "required")
        for dx in SHAKES:
            s[f"taskbar/inputmode-{m}-shake{dx}"] = (23, 23, "generated")
    for b in _battery():
        s[f"taskbar/{b}"] = (20, 11, "required")
    for u in UPDATE_BADGES:        # the Update app's taskbar badge (rg35xxh-update-badge)
        s[f"taskbar/{u}"] = (23, 23, "optional")
    for w in WIFI:
        s[f"tray/{w}"] = (23, 23, "optional")
    for b in BLUETOOTH:
        s[f"tray/{b}"] = (23, 23, "required")
    for a in HANDTOP_APPS + DEFAULT_APPS:
        s[f"apps/{a}"] = (56, 56, "required")
        s[f"apps/{a}@22"] = (22, 22, "generated")
        s[f"apps/{a}@20"] = (20, 20, "generated")
    for p in POWER_ACTIONS:
        s[f"power-menu/{p}"] = (72, 72, "required")
        s[f"power-menu/{p}-focus"] = (72, 72, "required")
    for t in USB_TARGETS:
        s[f"controller/usbtarget-{t}"] = (23, 23, "required")
    return s


IMAGE_SLOTS = _slots()
SYSTEM_OK = {k for k in IMAGE_SLOTS if k.startswith("tray/")
             or (k.startswith("apps/") and k.split("/")[1].split("@")[0] in DEFAULT_APPS)}


def parent(slot):
    """The slot a generated slot is made from (None for others)."""
    if IMAGE_SLOTS[slot][2] != "generated":
        return None
    if "@" in slot:
        return slot.split("@")[0]
    return slot.rsplit("-shake", 1)[0]


def slot_file(slot):
    return f"icons/{slot}.png"


WALLPAPER_FILE = "images/wallpaper.png"
_WALLPAPER_VARIANT = re.compile(r"images/wallpaper-([1-9][0-9]{0,3})x([1-9][0-9]{0,3})\.png")


def wallpaper_file(size):
    return f"images/wallpaper-{size[0]}x{size[1]}.png"


def wallpaper_size(rel):
    match = _WALLPAPER_VARIANT.fullmatch(rel)
    if match:
        width, height = map(int, match.groups())
        if width <= MAX_WALLPAPER_SIZE[0] and height <= MAX_WALLPAPER_SIZE[1]:
            return width, height
    return None

# ---- the theme's own pointer, fonts and CSS (all optional) ------------------------------------------
# Pointer: drawn at 48x48 (2x); Handtop makes a 24 px size from it and writes an Xcursor set.
# Shapes not drawn come from Handtop's pointer. Hotspots in theme.json cursor.hotspots, 48 px units.
CURSOR_SHAPES = OrderedDict([      # shape -> (cursor names, default hotspot at 48 px)
    ("arrow", (("left_ptr", "default", "arrow", "top_left_arrow"), (0, 0))),
    ("hand", (("hand2", "hand1", "pointer"), (10, 2))),
    ("text", (("xterm", "text", "ibeam"), (6, 14))),
    ("busy", (("watch", "wait"), (10, 14))),
    ("progress", (("left_ptr_watch", "progress"), (0, 0))),
])
CURSOR_ART = 48
CURSOR_SET_PREFIX = "Handtop-Theme-"   # ~/.local/share/icons/<prefix><id>: the rendered pointer set


def cursor_file(shape):
    return f"cursors/{shape}.png"


# Fonts: ui / mono, TrueType or OpenType, named in fonts.ui / fonts.mono by their family name.
FONT_ROLES = ("ui", "mono")
FONT_EXTS = (".ttf", ".otf")
FONT_LICENSE_FILE = "fonts/LICENSE.txt"
MAX_FONT_BYTES = 2 * 1024 * 1024
MAX_LICENSE_BYTES = 64 * 1024


def font_files(role):
    return [f"fonts/{role}{e}" for e in FONT_EXTS]


# CSS added after Handtop's own rules (GTK CSS): no @import, no url().
CSS_PARTS = OrderedDict([
    ("apps", "GTK 3 apps' windows (linked as ~/.config/gtk-3.0/gtk.css unless you have your own)"),
    ("taskbar", "the taskbar (Waybar)"),
    ("drawer", "the app drawer (nwg-drawer)"),
    ("powermenu", "the power menu (wlogout)"),
])
MAX_CSS_BYTES = 64 * 1024


def css_file(part):
    return f"css/{part}.css"
PREVIEW_FILE = "preview.png"
PREVIEW_SIZE = (256, 192)
GUIDE_FILE = "GUIDE.md"
THEME_FILE = "theme.json"

# ---- app names (default apps only) ----------------------------------------------------------------
NAMEABLE = OrderedDict([          # names key -> .desktop file
    ("foot", "foot.desktop"), ("thunar", "thunar.desktop"), ("mousepad", "org.xfce.mousepad.desktop"),
    ("chromium", "chromium.desktop"), ("htop", "htop.desktop"), ("micro", "micro.desktop"),
    ("qpdfview", "qpdfview.desktop"), ("xarchiver", "xarchiver.desktop"),
    ("ristretto", "org.xfce.ristretto.desktop"),
])
APP_NAME_MAX = 24

# ---- import limits --------------------------------------------------------------------------------
MAX_ZIP_BYTES = 25 * 1024 * 1024          # the .handtop-theme file itself
MAX_TOTAL_BYTES = 20 * 1024 * 1024        # unpacked
MAX_FILES = 300
MAX_ICON_BYTES = 256 * 1024
MAX_WALLPAPER_BYTES = 4 * 1024 * 1024
MAX_WALLPAPER_SIZE = (3840, 2160)
MAX_JSON_BYTES = 64 * 1024
MAX_JSON_DEPTH = 16              # theme.json nests 4 deep; deeper is refused, not parsed further
MAX_GUIDE_BYTES = 256 * 1024


def allowed_files(candidates=()):
    """Allowed paths -> (max bytes, exact size or None), including named wallpaper variants."""
    files = {THEME_FILE: (MAX_JSON_BYTES, None), PREVIEW_FILE: (MAX_ICON_BYTES, PREVIEW_SIZE),
             WALLPAPER_FILE: (MAX_WALLPAPER_BYTES, None)}
    for rel in candidates:
        size = wallpaper_size(rel)
        if size:
            files[rel] = (MAX_WALLPAPER_BYTES, size)
    for slot, (w, h, _kind) in IMAGE_SLOTS.items():
        files[slot_file(slot)] = (MAX_ICON_BYTES, (w, h))
    for shape in CURSOR_SHAPES:
        files[cursor_file(shape)] = (MAX_ICON_BYTES, (CURSOR_ART, CURSOR_ART))
    for role in FONT_ROLES:
        for f in font_files(role):
            files[f] = (MAX_FONT_BYTES, None)
    files[FONT_LICENSE_FILE] = (MAX_LICENSE_BYTES, None)
    for part in CSS_PARTS:
        files[css_file(part)] = (MAX_CSS_BYTES, None)
    return files
