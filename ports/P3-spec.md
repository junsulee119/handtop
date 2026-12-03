# P3: code reads the profile (spec)

**Status (2026-12-03): agreed with Jason.** This file is the contract the P3 tasks follow; a task that needs to break it stops and says so instead of inventing its own rule. Background: [PLAN.md](PLAN.md); the profile format: [P2-spec.md](P2-spec.md).

## Goal

Every program takes what differs between models from the profile, and the screen size from the real output, so the RG40XX V, RG CubeXX and RG35XX SP images work as well as the RG35XX H's. **The RG35XX H must behave exactly as in v0.5.1**: every change here is checked against the regression list in [testing/rg35xx-h-baseline.md](testing/rg35xx-h-baseline.md) on a real unit before P3 is merged.

Not in P3: rotated panels (RG28XX, P6), the reporter app (P4), releasing other models' images (P5), a second platform.

## What the survey found (2026-12-03, `device-support` at `a6cad08`)

| Area | Today | Files |
|---|---|---|
| Internal output name | `DSI-1` written in five places | `rg35xxh-display`, `rg35xxh-controller-screen`, input daemon (`EXT_OUTPUT`), `labwc/rc.xml`, `kanshi/config` |
| 640×480 in programs | Display app (modes, positions, `W, H`), External Controller window, Controls art, default window sizes of five apps, Theme preview | `rg35xxh-display`, `rg35xxh-external-controller`, `src/controls`, `src/media`, `src/update`, `src/theme` |
| 640×480 in assets | boot screen (`SCR_W/H`; already centred on a bigger framebuffer), wallpapers and boot logo from `tools/icons/gen_logo.py`, Pocket wallpaper | `src/bootsplash`, `tools/icons`, `tools/themes` |
| Fixed layouts | drawer `-c 4 -is 56`, power menu's three columns "within 640 px", on-screen keyboard rows (fills the width), taskbar 32 px | `rg35xxh-drawer`, `theme/render.py` (wlogout), `inputd/osk.py`, `waybar/config.jsonc` |
| Sticks | right stick scrolls, L3 copy, R3 paste by default; stick settings in Controls; Re-center sticks app | `inputd/core.py`, `src/controls`, `rg35xxh-recenter-sticks` |
| Lid | `HandleLidSwitch=ignore`; the RG35XX SP's device tree has a `gpio-keys-lid` device (`SW_LID`, wake source) | `logind.conf.d/10-rg35xxh.conf`, input daemon |
| LEDs | `green:power` on, `red:status` off by exact name; the daemon blinks `red:status` | `rg35xxh-hwinit`, input daemon |
| Panel variant | `rg35xxh-panel`: PE6 with pull-up, `regular` / `rev6`, H only since P2's guard | `rg35xxh-panel` |
| Tests | headless labwc at a fixed 640×480 on `HEADLESS-1`; QEMU at 640×480 | `tools/headless-test.sh`, `waybar-test.sh`, `osk-test.sh`, `qemu-test.sh` |

The RG35XX SP's joypad has no stick axes at all (`stick_axes: 0` in its device tree); the RG40XX V's and CubeXX's declare four.

## Rules

1. **The screen size comes from the running output**, never from the profile, when a program can ask (GDK monitor geometry, `wlr-randr --json`). The profile's `display.width/height` is the fallback when nothing is running yet (boot screen, build-time generators, tests).
2. **Use the space; never centre a 640×480 layout** on a bigger screen. Pixel sizes of controls, fonts and icons stay as they are (the four panels are 8–10 px/mm); more room means more columns or rows. Square and wide screens are both "at least 640×480".
3. **Nothing per model is hardcoded.** Code asks the profile (`handtop_profile`) or the system. A model value that isn't in the profile yet becomes a profile key (schema 2, below), with a source.
4. **A missing or unusable profile changes nothing**: code falls back to today's RG35XX H behaviour and logs one line. Hardware checks (PE6, lid, LEDs) run only when the profile names them.
5. **Tests can pretend to be any model:** `HANDTOP_MODEL_FILE`, `HANDTOP_PROFILE_ROOT` (P2) and the new `HANDTOP_INTERNAL_OUTPUT` (for `HEADLESS-1`) are honoured everywhere a program reads them.

## Profile schema 2

Schema 1 files stay valid; the loader accepts 1 and 2. New keys (sourced like every other value):

| Profile | Key | Type | H700 / model values |
|---|---|---|---|
| platform | `display.internal_output` | string | `"DSI-1"` on H700 (one display pipeline for every H700 model) |
| platform | `leds.power`, `leds.status` | string: the LED's *function* (`/sys/class/leds/*:<function>`) | `"power"`, `"status"` |
| model | `outputs.rgb_leds` | bool | the RG40XX V and CubeXX stick LEDs (`kbd_backlight`); P3 keeps them off |

`input.sticks`, `input.l3_r3` and `input.lid` already exist. The static configs that name the output (`labwc/rc.xml`, `kanshi/config`) keep `DSI-1`; `tools/profiles/check.py` fails if they ever disagree with the platform profile, so a second platform has to render them.

## Shared helper

`handtop_profile.display` (part of the profiles package):

```python
def internal_output() -> str        # HANDTOP_INTERNAL_OUTPUT, else platform display.internal_output, else "DSI-1"
def internal_size(outputs=None) -> tuple[int, int]
    # the internal output's current mode from `wlr-randr --json` (or the given parsed list);
    # else the profile's display.width/height; else (640, 480)
def has_sticks() -> bool            # input.sticks > 0; no profile: True (the RG35XX H)
def led_path(function) -> str | None  # /sys/class/leds/<name> whose name ends with ":<function>", only if the profile lists it
```

All four never raise and log once on a fallback. GTK programs may use the GDK monitor instead of `internal_size()`.

## Areas

1. **Input daemon** (`src/inputd`, except `osk.py`)
   - Default bindings for a model without sticks (decision 1): a new binding action `scroll_modifier` (held: the D-pad scrolls instead of moving the pointer), bound to Y by default there; L3 / R3 unbound. Everything else unchanged. Works with a joypad that has no axes (the RG35XX SP).
   - Lid (decision 3) through the `gpio-keys-lid` device, only when `input.lid` is true; new setting `lid_action` (`sleep` default, `screen_off`), validated like the other settings.
   - `EXT_OUTPUT` from `internal_output()`; the status LED from `led_path("status")`.
2. **On-screen keyboard and OSD** (`inputd/osk.py`, `src/osd`): keys fill the real width; the volume / brightness bar centred on the real size; the internal monitor found by output name, not by its width in mm.
3. **Display and External Controller** (`rg35xxh-display`, `rg35xxh-controller-screen`, `rg35xxh-external-controller`, `tests/test_display.py`): output name and native mode from the helper / the output itself; positions computed from the real size.
4. **Apps and session layout** (`src/controls`, `src/media`, `src/update`, `rg35xxh-drawer`, `rg35xxh-recenter-sticks`): no fixed 640×440 sizes; the drawer's columns from the width; Controls hides stick settings and L3/R3 on a model without sticks, offers `scroll_modifier` as an action, and shows the lid choice (decision 3) on models with a lid; Re-center sticks says there are none instead of running.
5. **Theme, boot screen and wallpapers** (all of `src/theme`, `src/bootsplash`, `tools/icons`, `tools/themes`): decision 2; the Theme app's sizes and its preview at the real screen size; the power menu (wlogout CSS in `render.py`) laid out for the width. The boot screen picks the image for the framebuffer's size (it already centres one on a bigger framebuffer); themes pick the wallpaper for the internal output's size, falling back to the 640×480 one.
6. **Panel check and hardware set-up** (`rg35xxh-panel`, `rg35xxh-hwinit`, `boot-files/panel.txt`): the check reads the pin, pull and variants from the profile (`dtb-<variant>.img`); the H keeps `regular` / `rev6` and its pull-up exactly; decision 4 for the models nobody here has tested. LEDs by function; RGB stick LEDs off.
7. **Virtual test platform** (`tools/virtual-test.sh`, replacing the fixed sizes in `headless-test.sh`, `waybar-test.sh`, `osk-test.sh`, `qemu-test.sh`): `--model <id>` runs headless labwc at the profile's size with `HANDTOP_INTERNAL_OUTPUT=HEADLESS-1` and that model's files, opens every app and status screen, and saves screenshots per theme (all nine) into `work/screens/<model>/<theme>/`. Run for all four models before P3 is merged.
8. **Profiles, schema 2 and the helper** (`src/profile`, `ports/profiles`, `tools/profiles`): the keys and helper above, the config-vs-profile check, tests.

## Order and tasks

| Task | Area | Branch |
|---|---|---|
| T1 | 8. Profiles, schema 2, helper | `p3/t1-profile-schema2` |
| T2 | 1. Input daemon | `p3/t2-input-daemon` |
| T3 | 2. On-screen keyboard and OSD | `p3/t3-osk-osd` |
| T4 | 3. Display and External Controller | `p3/t4-display-extctl` |
| T5 | 4. Apps and session layout | `p3/t5-apps` |
| T6 | 5. Theme, boot screen, wallpapers | `p3/t6-theme-wallpapers` |
| T7 | 6. Panel check and hardware set-up | `p3/t7-panel-hwinit` |
| T8 | 7. Virtual test platform | `p3/t8-virtual-test` |

- All tasks start from the same commit and run in parallel; each writes only its area's files and its components' docs (`docs/services/*`, `docs/apps/*`). No task edits `CHANGELOG.md`, `AGENTS.md` or `ports/` outside its area (integration does).
- T2–T8 code against the helper's interface above, written at the same time by T1.
- Merge order: T1, then T2–T7, then T8, which runs the virtual platform over everything merged.
- T2 and T7 touch hardware: their PRs carry the hardware-safety checklist, and both are tested on the RG35XX H before P3 is merged.

## Decisions (Jason, 2026-12-03)

1. **Controls on a model without sticks** (`input.sticks` = 0): the D-pad stays the pointer; **hold Y + D-pad = scroll**. **No default copy / paste keys** (L3 / R3 don't exist there); both stay bindable in Controls.
2. **Wallpapers and the boot logo:** Handtop's generators make each built-in theme's wallpaper and the boot logo for **every screen size in the profiles**, at whole-number pixel scale. A user's own theme wallpaper keeps its swaybg mode.
3. **The lid** (models with `input.lid`): **a choice in Controls**, "Closing the lid: Sleep / Screen off", shown only on models with a lid; **default Sleep**. Sleep = the power menu's Sleep (`rg35xxh-sleep`); Screen off = `rg35xxh-screen-off` (music, SSH and downloads keep running). Opening wakes, or turns the screen back on. Nothing happens while an External Controller mode runs. Stored as the input daemon setting `lid_action = sleep | screen_off` (the daemon reads it, Controls writes it, like every other control setting).
4. **The panel check on untested models** (RG40XX V, RG35XX SP): **switch automatically**, as the stock firmware does; `panel.txt` on the boot partition is the documented way back from a PC.
5. **Rotation** (RG28XX) waits for P6.
