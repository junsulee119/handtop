"""Game discovery and first-run settings. No SDL or input device access."""

from dataclasses import dataclass
import os
from pathlib import Path
import tempfile


GAMES = (
    ("Freedoom: Phase 1", "doom", ("freedoom1.wad",)),
    ("Freedoom: Phase 2", "doom", ("freedoom2.wad",)),
    ("Controller and game setup", "setup", ()),
    ("Heretic", "heretic", ("heretic.wad", "heretic1.wad")),
    ("Hexen", "hexen", ("hexen.wad",)),
    ("Strife", "strife", ("strife1.wad",)),
)
INSTALL = "sudo apt install chocolate-doom freedoom"
GUID = "030081b85e0400008e02000010010000"


@dataclass(frozen=True)
class Entry:
    name: str
    command: tuple[str, ...] = ()
    reason: str = ""


def data_home():
    return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share")


def wad_paths():
    for key in ("DOOMWADDIR", "DOOMWADPATH"):
        for value in os.environ.get(key, "").split(os.pathsep):
            if value:
                yield Path(value).absolute()
    yield data_home() / "games/doom"
    for base in (os.environ.get("XDG_DATA_DIRS") or "/usr/local/share:/usr/share").split(os.pathsep):
        if base:
            yield Path(base) / "games/doom"


def find_wads(paths):
    # Accept upper-case DOS filenames and DOOMWADPATH entries naming a file.
    wanted = {name for _, _, names in GAMES for name in names}
    found = {}
    for path in paths:
        try:
            for file in ([path] if path.is_file() else path.iterdir()):
                name = file.name.lower()
                if name in wanted and file.is_file() and os.access(file, os.R_OK):
                    found.setdefault(name, str(file))
        except OSError:
            continue
    return found


def entries(bin_dir=Path("/usr/games"), paths=None):
    wads = find_wads(wad_paths() if paths is None else paths)
    result = []
    for name, engine, names in GAMES:
        program = bin_dir / ("chocolate-" + engine)
        wad = next((wads[n] for n in names if n in wads), None)
        if not program.is_file() or not os.access(program, os.X_OK):
            result.append(Entry(name, reason="needs Chocolate Doom"))
        elif names and not wad:
            reason = "needs Freedoom" if engine == "doom" else "needs the game's data files"
            result.append(Entry(name, reason=reason))
        else:
            result.append(Entry(name, (str(program), "-iwad", wad) if wad else (str(program),)))
    return result


# Chocolate Doom 3.1's classic Xbox layout. The four original Doom actions
# live in default.cfg. The extra file maps their virtual buttons to SDL.
DEFAULT = """use_mouse 0
use_joystick 1
joyb_fire 0
joyb_speed 1
joyb_use 2
joyb_strafe -1
"""


def extra_config(sticks):
    # The SDL GameController API supplies menu directions but no movement
    # axes from the D-pad. Use SDL's Xbox joystick hat on stickless models.
    if sticks:
        axes = (0, 1, 2 if sticks > 1 else -1)
        buttons = (2, 0, 1, 9, 10, 3, 6, 4)
    else:
        axes = (0x20100, 0x20200, -1)  # CREATE_HAT_AXIS(0, horizontal/vertical)
        buttons = (2, 0, 1, 4, 5, 3, 7, 6)
    return f"""fullscreen 1
fullscreen_width 0
fullscreen_height 0
use_gamepad {int(bool(sticks))}
gamepad_type 1
joystick_guid "{GUID}"
joystick_x_axis {axes[0]}
joystick_y_axis {axes[1]}
joystick_strafe_axis {axes[2]}
joyb_strafeleft 3
joyb_straferight 4
joyb_nextweapon 5
joyb_menu_activate 6
joyb_toggle_automap 7
""" + "".join(f"joystick_physical_button{i} {button}\n" for i, button in enumerate(buttons))


def seed_config(directory, sticks):
    """Publish each missing file whole. A concurrent setup always wins."""
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    for name, text in (("default.cfg", DEFAULT), ("chocolate-doom.cfg", extra_config(sticks))):
        dest = directory / name
        if os.path.lexists(dest):
            continue
        with tempfile.NamedTemporaryFile(dir=directory, mode="w", encoding="ascii") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
            try:
                os.link(f.name, dest)
            except FileExistsError:
                continue
        fd = os.open(directory, os.O_DIRECTORY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
