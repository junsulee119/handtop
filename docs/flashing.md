# Flashing and First Boot

> Handtop is unofficial and comes without warranty: flashing replaces everything on the card, and you use it at your own risk. Keep your stock firmware card. See "Disclaimer" in the [README](../README.md#disclaimer).

## You need
- A microSD card, **16 GB or larger** (the image is ~3.3 GB; the system grows to fill the card on first boot). Keep the stock firmware card separately to go back any time.
- A card reader and **balenaEtcher** (or Rufus) on Windows.
- **The image for your model** and its `.sha256` file. Writing another model's image to the card gives a wrong screen and wrong controls:

  | Model | Image | Where |
  |---|---|---|
  | RG35XX H | `handtop-<date>-<version>-rg35xx-h.img.xz` | the normal release |
  | RG35XX SP | `handtop-<date>-<version>-rg35xx-sp.img.xz` | the "Test required" pre-release ([testing.md](testing.md)) |
  | RG40XX V | `handtop-<date>-<version>-rg40xx-v.img.xz` | the "Test required" pre-release |
  | RG CubeXX | `handtop-<date>-<version>-rgcubexx.img.xz` | the "Test required" pre-release |

  Most units have DDR4 RAM and use the image above. Boards with DDR3 need the same name with `-DDR3` before `.img.xz` (see "If something is wrong").

## Flash
1. (Optional) Check the download: in PowerShell, `Get-FileHash .\handtop-….img.xz` and compare with the `.sha256` file.
2. balenaEtcher → **Flash from file** → the `.img.xz` (no need to unpack) → select the SD card → **Flash**.
3. Windows may then say the card needs formatting — choose **Cancel** (the second partition is Linux; Windows cannot read it).

## Before the first boot (from Windows)
The card shows a drive named **RG35XXHBOOT** (the same name on every model):
- `wifi.txt` — fill in `SSID=` and `PASSWORD=` now, or later (any time, then reboot). Once the network is added, the password is blanked and an `# imported` line added. A password the handheld refuses (WPA needs 8–63 characters) stays in the file: correct it and boot again. Switching to an open network after an earlier import: leave `PASSWORD=` empty and delete the `# imported` line.
  Fill in or add `TIMEZONE=Asia/Seoul` (for example) to choose a timezone at boot, with or without Wi-Fi settings.
- `rg35xxh-input.conf` — controls rescue, all commented out: a line you uncomment wins over Apps → Controls; if the controls are broken, uncomment `use_app_settings = no` to ignore everything the Controls app saved ([services/input-daemon.md](services/input-daemon.md), "Settings layers").
- `panel.txt` — only on models with two screen panels: `auto` (default) or your model's variant, listed in the file (RG35XX H: `regular` / `rev6`; RG35XX SP and RG40XX V: `regular` / `v2`; [services/panel.md](services/panel.md)).
- `README.txt` — short version of this page.
Use **Eject** before removing the card.

## First boot
1. Card into the **TF1** (left) slot, power on.
2. First boot takes longer: the system partition is expanded and SSH keys are generated.
3. Expected: labwc desktop with the bottom panel (`☰ Apps`, clock, `⏻`).
4. **Garbled or black screen at first** → on models with two screen panels, the unit may have the other panel: the handheld notices it on the board, switches the device tree and restarts once by itself (noted in `logs\panel.txt`). If it stays garbled: on the PC, write your model's other variant instead of `auto` in `panel.txt` on RG35XXHBOOT (the choices are listed in the file), eject, boot again. Details: [services/panel.md](services/panel.md).
5. Login (sudo): user `rg`, password `rg35xxh`. **SSH is off** until you turn it on with Apps → **Enable SSH**, which first asks you to choose your own password.

## If something is wrong
- **Bluetooth on the first boot:** older images sometimes started without Bluetooth on the first boot after flashing. Since v0.3.9 a boot check restarts the Bluetooth driver once when the chip stays silent (confirmed on fresh flashes in v0.4.0). If Bluetooth is ever missing, restart once (Power → Restart) and attach the newest `logs/bt-NNNN.txt` from the boot partition to an issue.
- **Solid red LED, black screen, no backlight, even with a known-good card:** the power chip (AXP717) can stay latched after a hard freeze and a forced power-off. Unplug the charger, open the back, disconnect the battery connector for about 30 s, reconnect it and power on. Letting the battery drain completely works too, only slower.
- **No LED / completely unresponsive:** units shipped with either DDR4 or DDR3 RAM. If the standard image does nothing at all, flash the `-DDR3` image instead (or build it with `RAM_TYPES=DDR3`, see [building.md](building.md)).
- Logs: `logs\boot-NNNN.txt` on RG35XXHBOOT (written 60 s and 3 min after boot).
- No picture at all: a USB-to-serial adapter on the UART header (115200 baud) shows the boot messages.
- Back to stock: power off, put the stock card back.
