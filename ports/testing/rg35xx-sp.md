# RG35XX SP: test results

No sticks; a clamshell **lid** (closing it should put the handheld to sleep, opening it wake it); 640×480 screen like the RG35XX H. Profile: [profiles/models/rg35xx-sp.toml](../profiles/models/rg35xx-sp.toml); sources: [evidence/rg35xx-sp.md](../evidence/rg35xx-sp.md).

**Status:** Features confirmed on v0.6.0, DDR4 ([#66](https://github.com/junsulee119/handtop/issues/66)): one tester went through the full checklist. Becoming supported needs a second confirmation and the maintainer's approval (see [ports/README.md](../README.md#what-the-statuses-mean)); until then its images stay in the "Test required" pre-release.

Images: `handtop-<date>-<version>-rg35xx-sp.img.xz` (DDR4) and `handtop-<date>-<version>-rg35xx-sp-DDR3.img.xz`, in the "Test required" pre-release.

**Please check especially:** Lid sleep and wake; the buttons without sticks: hold Y and use the D-pad to scroll. Copy and paste have no button by default (they were on the stick clicks); assign them in Controls if you want, or use the editor's own. Everything else: the [tester checklist](checklist.md).

## Results

One row per test report, newest first. W = works, ✗ = doesn't, – = not on this model, ? = not tested.

| Image (SHA-256, first 12) | RAM | Tester / report | Boot | Screen | Buttons | Sticks | Pointer, keyboard | Wi-Fi | Bluetooth | Sound | Sleep | Power | HDMI | Video | Ext. controller | Vibration | Update | Reporter |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| `af36766a206b` (v0.6.0) | DDR4 | [StoneLeprecon](https://github.com/StoneLeprecon), [#66](https://github.com/junsulee119/handtop/issues/66) | W | W | W ¹ | – | W | W | W | W | W | W | W | W | ? | W | W ² | ? |

¹ Reported as "doesn't work" because the Controls app shows no live presses (by design); the buttons work.
² The update installed, after a black screen (below).

## Known problems

- **Black screen with a cursor for minutes during "Restart and install"** ([#66](https://github.com/junsulee119/handtop/issues/66)); the update finished after a restart, and it couldn't be reproduced after a reflash. Possible causes: [docs/services/update.md](../../docs/services/update.md#open-report-a-black-screen-with-a-cursor-for-minutes-66).
- **No charging through a USB-C dongle** while it hosts a keyboard or mouse (three dongles): hardware, no USB Power Delivery. Host mode itself works ([report](reports/2026-12-09-usb-otg-host-rg35xx-sp.md)).
- **The Controls app draws an RG35XX H** (no SP drawing yet): planned, [docs/apps/controls.md](../../docs/apps/controls.md#planned).
