# RG40XX V: test results

A vertical body with a 640×480 screen and **one stick** at the bottom left: it moves the pointer, and **holding Y makes it scroll** (there is no second stick). Profile: [profiles/models/rg40xx-v.toml](../profiles/models/rg40xx-v.toml); sources: [evidence/rg40xx-v.md](../evidence/rg40xx-v.md).

**Status:** Features confirmed on v0.6.1, DDR4 ([#70](https://github.com/junsulee119/handtop/issues/70)): one tester went through the full checklist. Becoming supported needs a second confirmation and the maintainer's approval (see [ports/README.md](../README.md#what-the-statuses-mean)); until then its images stay in the "Test required" pre-release.

Images: `handtop-<date>-<version>-rg40xx-v.img.xz` (DDR4) and `handtop-<date>-<version>-rg40xx-v-DDR3.img.xz`, in the "Test required" pre-release.

**Please check especially:** The stick moves the pointer in every direction and comes back to the centre (Controls → Advanced → Sticks shows it); whether pressing the stick gives a click (L3, copy by default); Y + stick scrolls; the screen fills edge to edge (bigger panel, same resolution). Everything else: the [tester checklist](checklist.md).

## Results

One row per test report, newest first. W = works, ✗ = doesn't, – = not on this model, ? = not tested.

| Image (SHA-256, first 12) | RAM | Tester / report | Boot | Screen | Buttons | Sticks | Pointer, keyboard | Wi-Fi | Bluetooth | Sound | Sleep | Power | HDMI | Video | Ext. controller | Vibration | Update | Reporter |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| `767307d74c15` (v0.6.1) | DDR4 | [desarius82](https://github.com/desarius82), [#70](https://github.com/junsulee119/handtop/issues/70) | W | W | W | W | W | W | W ¹ | W | W | W | W | W | W | W | W | W |
| `131f514ab20d` (v0.6.0) | DDR4 | [desarius82](https://github.com/desarius82), [#68](https://github.com/junsulee119/handtop/issues/68) | W | W | W | W | W | W | ✗ | W | W | W | W | W | ? | W | W | W |

¹ Reported as working; the same tester saw "no audio endpoints" with a speaker and headphones on v0.6.0 (#68), so this is probably a controller or mouse, or headphones after the #69 workaround (asked).

## Known problems

- **Bluetooth headphones and speakers: "no audio endpoints"** ([#68](https://github.com/junsulee119/handtop/issues/68)): an Edifier M0 speaker and QCY MeloBuds paired but didn't connect. Same cause as [#69](https://github.com/junsulee119/handtop/issues/69) (PipeWire's Bluetooth plugin was missing), fixed in v0.6.2; on v0.6.1 and older, `sudo apt install libspa-0.2-bluetooth` and restart. Waiting for a check on v0.6.2.
- **Wi-Fi is off after sleep** ([#68](https://github.com/junsulee119/handtop/issues/68)): Wi-Fi is off while it sleeps by design and should reconnect within about 5 s of waking ([power-menu.md](../../docs/apps/power-menu.md)). Not known yet whether it comes back. **Screen off** keeps Wi-Fi on.
- **Battery drains fast** ([#68](https://github.com/junsulee119/handtop/issues/68)): no numbers yet.
- **Timezone can't be changed** ([#68](https://github.com/junsulee119/handtop/issues/68)): v0.6.0 had no setting for it; v0.6.1 adds the Date & time app.
