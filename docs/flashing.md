# Flashing and First Boot

> Handtop is unofficial and comes without warranty: flashing replaces everything on the card, and you use it at your own risk. Keep your stock firmware card. See "Disclaimer" in the [README](../README.md#disclaimer).

## You need
- A microSD card, **16 GB or larger** (the image is ~3.3 GB; the system grows to fill the card on first boot). Keep the stock firmware card separately to go back any time.
- A card reader and **balenaEtcher** (or Rufus) on Windows.
- The image: `handtop-<date>-<version>-rg35xx-h.img.xz` and its `.sha256` file. Most units use this one; boards with DDR3 RAM need `handtop-<date>-<version>-rg35xx-h-DDR3.img.xz` (see below).

## Flash
1. (Optional) Check the download: in PowerShell, `Get-FileHash .\handtop-….img.xz` and compare with the `.sha256` file.
2. balenaEtcher → **Flash from file** → the `.img.xz` (no need to unpack) → select the SD card → **Flash**.
3. Windows may then say the card needs formatting — choose **Cancel** (the second partition is Linux; Windows cannot read it).

## Before the first boot (from Windows)
The card shows a drive named **RG35XXHBOOT**:
- `wifi.txt` — fill in `SSID=` and `PASSWORD=` now, or later (any time, then reboot).
  Fill in or add `TIMEZONE=Asia/Seoul` (for example) to choose a timezone at boot, with or without Wi-Fi settings.
- `rg35xxh-input.conf` — controls rescue, all commented out: a line you uncomment wins over Apps → Controls; if the controls are broken, uncomment `use_app_settings = no` to ignore everything the Controls app saved ([services/input-daemon.md](services/input-daemon.md), "Settings layers").
- `panel.txt` — screen panel: `auto` (default), `regular` or `rev6` ([services/panel.md](services/panel.md)).
- `README.txt` — short version of this page.
Use **Eject** before removing the card.

## First boot
1. Card into the **TF1** (left) slot, power on.
2. First boot takes longer: the system partition is expanded and SSH keys are generated.
3. Expected: labwc desktop with the bottom panel (`☰ Apps`, clock, `⏻`).
4. **Garbled or black screen at first** → the unit has the newer (rev6) screen panel: the handheld notices it on the board, switches the device tree and restarts once by itself (noted in `logs\panel.txt`). If it stays garbled: on the PC, write `rev6` instead of `auto` in `panel.txt` on RG35XXHBOOT (`regular` for the other panel), eject, boot again. Details: [services/panel.md](services/panel.md).
5. Login (sudo): user `rg`, password `rg35xxh`. **SSH is off** until you turn it on with Apps → **Enable SSH**, which first asks you to choose your own password.

## If something is wrong
- **Bluetooth on the first boot:** older images sometimes started without Bluetooth on the first boot after flashing. Since v0.3.9 a boot check restarts the Bluetooth driver once when the chip stays silent (confirmed on fresh flashes in v0.4.0). If Bluetooth is ever missing, restart once (Power → Restart) and attach the newest `logs/bt-NNNN.txt` from the boot partition to an issue.
- **Solid red LED, black screen, no backlight, even with a known-good card:** the power chip (AXP717) can stay latched after a hard freeze and a forced power-off. Unplug the charger, open the back, disconnect the battery connector for about 30 s, reconnect it and power on. Letting the battery drain completely works too, only slower.
- **No LED / completely unresponsive:** RG35XX H units shipped with either DDR4 or DDR3 RAM. If the standard image does nothing at all, flash the `-DDR3` image instead (or build it with `RAM_TYPES=DDR3`, see [building.md](building.md)).
- Logs: `logs\boot-NNNN.txt` on RG35XXHBOOT (written 60 s and 3 min after boot).
- No picture at all: a USB-to-serial adapter on the UART header (115200 baud) shows the boot messages.
- Back to stock: power off, put the stock card back.
