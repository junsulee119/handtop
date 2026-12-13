# Doom

Open **Apps → Doom**. Move the pointer with the D-pad and press A to choose a row. B closes the hub.
With a keyboard, use Up, Down, Enter and Esc. The hub closes when it starts the game or setup.

- **Freedoom: Phase 1** and **Phase 2** are two free games. Both come with new images.
- **Controller and game setup** opens `chocolate-setup`. Use it to change buttons, sound and display options.
- **Heretic**, **Hexen** and **Strife** need your own game data. Put `heretic.wad` (or
  `heretic1.wad`), `hexen.wad` or `strife1.wad` in `~/.local/share/games/doom/` and reopen
  Doom. Capital letters in the filenames are fine. The hub also checks `DOOMWADDIR`,
  `DOOMWADPATH` and the `games/doom` directories in the XDG data locations, including
  `/usr/share/games/doom` by default.

If you updated an older card, the hub tells you what is missing. Install the games in Terminal
and reopen Doom.

```sh
sudo apt install chocolate-doom freedoom
```

## Playing Freedoom

Tap **Start** to switch Handtop to gamepad mode. Tap **Start** again to open the game's menu.
Select **Quit Game** and confirm. To use desktop controls instead, hold **Start** for one second,
then press **L1** (Esc) and choose **Quit Game**. Return to desktop mode after playing.

These defaults use the handheld labels with Handtop's standard Xbox button positions.

| Control | Action |
|---|---|
| Left stick, or the D-pad on a model without sticks | Move and turn |
| D-pad | Navigate the game menu |
| Y (Xbox X) | Fire or confirm |
| A (Xbox B) | Use or back |
| B (Xbox A) | Run |
| X (Xbox Y) | Next weapon |
| L1 / R1 | Strafe left / right |
| Select | Map |

## How the hub works

`handtop-desktop` provides the hub, theme icons and seven `NoDisplay=true` entries in
`/usr/local/share/applications`. Debian's commands still work. The hub calls
`/usr/games/chocolate-doom -iwad` with the selected file directly so installing another engine
doesn't change which one runs. The other games use their corresponding Chocolate engines.

When you launch a game or setup, the hub creates any missing `default.cfg` and
`chocolate-doom.cfg` in `~/.local/share/chocolate-doom/` (or under `$XDG_DATA_HOME`).
It never replaces an existing file. The games and setup save your changes themselves.
Other Chocolate engines have their own settings.

The defaults select Handtop's virtual Xbox controller by its SDL GUID. The physical H700
Gamepad stays visible to other apps. Chocolate Doom uses the SDL game controller layout on
models with sticks. On a stickless model it reads the Xbox D-pad as two joystick axes so it can
also move during play. Fullscreen uses the current output resolution. Mouse input starts off
so moving the desktop pointer after holding Start won't turn the player.

If the controller doesn't respond, choose **Microsoft X-Box 360 pad** in setup. If you move the
card between models with different sticks, check the axes there too. The hub preserves the
configuration you already have on the card.
