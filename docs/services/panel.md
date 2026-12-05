# Screen panel check (`rg35xxh-panel`)

Some Anbernic handhelds ship with two screen panels. Each needs its own ROCKNIX device tree
because the panels need different set-up sequences. With the wrong tree the screen may be
garbled or black while the rest of the system boots.

## What it does

`rg35xxh-panel.service` reads the card's model profile before opening the boot partition or
GPIO. Models such as the RG CubeXX, which has one panel, skip the check. If the profile is
unavailable, cards that identify as an RG35XX H and older migrated cards with no model file
use the original H behavior.

| Model | PE6 bias | High | Low | `panel.txt` choices |
|---|---|---|---|---|
| RG35XX H | Pull-up, then return to bias disabled | `regular` | `rev6` | `auto`, `regular`, `rev6` |
| RG40XX V, RG35XX SP | Keep the board's bias | `regular` | `v2` | `auto`, `regular`, `v2` |

The profile's `boot.check` names the pin, bias and mapping. The service reads H700's PE6
five times in `auto`. A variant named in `panel.txt` selects that variant without a GPIO
read. The service compares `dtb.img` against the `dtb-<variant>.img` files named by
`boot.variants`. Those files contain ROCKNIX's DTBs with the video engine overlay.
[Video decoding](../video-decode.md)

| Situation | Result |
|---|---|
| The device tree already matches the choice | Boot continues and clears any try-once state. |
| A different known device tree is active | The service replaces `dtb.img`, records the switch in `logs/panel.txt` and requests one restart. |
| The automatic choice flips after a switch | The service logs the flip in `logs/panel.txt` and waits for a match or a manual override. An unknown `panel.txt` value uses the same `auto` guard. |
| A GPIO reading fails or the samples disagree | Boot continues with the current tree. |
| A variant file is missing, the target is empty, or `dtb.img` does not match a shipped variant | The service logs the problem and leaves the current tree in place. |

## Recover from a PC

If the screen stays black or garbled after the automatic check, power off and open
`RG35XXHBOOT` on a PC. Edit `panel.txt` and choose a variant for your model from the table.
Eject the card and boot. The next boot can take one extra restart to apply the choice.
Read `logs/panel.txt` for the switch or loop guard. If the service never ran or `dtb.img`
was edited by hand, copy the matching `dtb-<variant>.img` over `dtb.img` on that partition.

## Where PE6 comes from

Anbernic's stock RG35XX H firmware makes the same choice. Its U-Boot (Allwinner BSP) does it in `lcd_panel_uboot_fj035fhd05_v1_init`: it turns on PE6's pull-up, reads the pin, and sets `lcd_type = 1` when it is low, which selects a second panel set-up sequence; the stock kernel logs it as `allen_boe_lcd`. Found by reading a stock card read-only on 2026-10-28 (disassembly of its U-Boot; register details in the project notes). ROCKNIX and the mainline kernel don't use PE6: they ask the user to try both device trees ("impossible to know the difference without opening the device", ROCKNIX's H700 guide).

Measured: a regular-panel unit reads PE6 = 1 (with and without the pull-up, so the board probably has its own pull-up). A rev6 reading of 0 is expected from the stock code but **not measured yet**; if a rev6 unit reads 1, the script keeps the regular DTB and `panel.txt` (`rev6`) is the fix. Please report it.

Tested on a regular-panel RG35XX H (DDR4), 2026-10-28, with the service installed on v0.3.0:
`panel.txt` = `rev6` → switched, restarted once, came up with the rev6 device tree (`/proc/device-tree/rocknix-dt-id`); back to `auto` → PE6 = 1, switched back to regular, restarted once, normal; the next boot only said "matches". PE6 was back to "input bias disabled" afterwards and the input daemon started normally.

Stock RG40XX V and RG35XX SP firmware read PE6 with the board's existing bias. The
low-to-`v2` mapping comes from comparing the stock panel sequences with ROCKNIX's panel
firmware. It still needs a measurement on the second-panel units.
[Stock firmware evidence](../../ports/evidence/stock-firmware.md#result)

## Safety ([../hardware-safety.md](../hardware-safety.md))

- **GPIO ownership.** PE6 is unclaimed in ROCKNIX's device tree (`pinmux-pins` reports
  UNCLAIMED). The service takes an exclusive GPIO input request. With `pull = "up"` it
  requests bias disabled after the read, including a failed read after claiming the line.
  With `pull = "none"` it requests input alone, which preserves the board's bias.
  Shutdown signals wait for the short read and any bias cleanup to finish.
  [Linux GPIO v2 request flags](https://kernel.org/doc/html/v6.14/userspace-api/gpio/gpio-v2-get-line-ioctl.html)
- **Concurrent runs.** An exclusive lock on the boot directory covers the GPIO request,
  DTB and state update. A concurrent run logs and exits.
- **Restart:** it runs before `getty@tty1` (which starts the session), so the input daemon and other hardware owners aren't running yet, and after the first-boot jobs (root resize, swap file, SSH keys) so a restart never interrupts them. It also waits for a running Wi-Fi import (which rewrites `wifi.txt` on the same partition). Cost: on the very first boot the desktop starts after the root resize and swap file are done instead of alongside them, about 4 s later on a 64 GB card (measured: getty at 14.1 s, first-boot jobs done at 18.3 s); later boots skip those jobs.
- **Boot partition.** The service syncs and reads back the temporary tree, renames it to
  `dtb.img`, then syncs the directory. An interrupted copy leaves the existing tree
  in place. The next switch replaces a leftover `dtb.img.new`.
- **Errors.** A failed restart request leaves the selected tree ready for the next boot.
  The journal records errors. The service also records unexpected errors during a locked
  check in `logs/panel.txt`.
- **Fallback:** the boot partition still has `dtb-rocknix.img` and `device_trees/`, so a unit can always be fixed from a PC.

## Options considered

- **Check only on the first boot:** rejected. A card moved to a unit with the other panel would stay garbled.
- **Choose in U-Boot** (a boot script reading PE6 before the kernel loads): no garbled boot at all, but it replaces ROCKNIX's plain `extlinux.conf` boot, and a mistake there stops every unit from booting. Kept as a possible later step.
- **Keep the manual tip** (copy the rev6 file over `dtb.img`): that is what ROCKNIX does. It also lost hardware video decoding, because ROCKNIX's file has no video-engine node.

## Files

| File | What |
|---|---|
| `overlay/usr/local/sbin/rg35xxh-panel` | The check (Python, GPIO uAPI v2 via `ioctl`; libgpiod tools aren't installed) |
| `overlay/etc/systemd/system/rg35xxh-panel.service` | Unit, enabled in `build/09-services.sh` |
| `build/10-image.sh` | Builds each `dtb-<variant>.img` and starts `dtb.img` with the model's default tree |
| `boot-files/panel.txt` | Override on the boot partition (CRLF) |
| `/var/lib/rg35xxh/panel-switched` | Set after an automatic switch; removed once `dtb.img` matches (loop guard) |
| `tools/test-panel.sh` | Tests with a fake boot partition, model identity and GPIO (`RG35XXH_PANEL_BOOT`, `RG35XXH_PANEL_STATE`, `HANDTOP_MODEL_FILE`, `HANDTOP_PROFILE_ROOT`, `RG35XXH_PANEL_TEST_PE6`, `RG35XXH_PANEL_DRYRUN`) |
