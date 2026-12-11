# RG40XX V: test results

A vertical body with a 640×480 screen and **one stick** at the bottom left: it moves the pointer, and **holding Y makes it scroll** (there is no second stick). Profile: [profiles/models/rg40xx-v.toml](../profiles/models/rg40xx-v.toml); sources: [evidence/rg40xx-v.md](../evidence/rg40xx-v.md).

**Status:** Test required (see [ports/README.md](../README.md)).

Images: `handtop-<date>-<version>-rg40xx-v.img.xz` (DDR4) and `handtop-<date>-<version>-rg40xx-v-DDR3.img.xz`, in the "Test required" pre-release.

**Please check especially:** The stick moves the pointer in every direction and comes back to the centre (Controls → Advanced → Sticks shows it); whether pressing the stick gives a click (L3, copy by default); Y + stick scrolls; the screen fills edge to edge (bigger panel, same resolution). Everything else: the [tester checklist](checklist.md).

## Results

One row per test report, newest first. W = works, ✗ = doesn't, – = not on this model, ? = not tested.

| Image (SHA-256, first 12) | RAM | Tester / report | Boot | Screen | Buttons | Sticks | Pointer, keyboard | Wi-Fi | Bluetooth | Sound | Sleep | Power | HDMI | Video | Ext. controller | Vibration | Update | Reporter |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| `131f514ab20d` (v0.6.0) | DDR4 | [desarius82](https://github.com/desarius82), [#68](https://github.com/junsulee119/handtop/issues/68) | W | W | W | W | W | W | ✗ | W | W | W | W | W | ? | W | W | W |

## Known problems

- **Bluetooth: devices are listed but don't connect** ([#68](https://github.com/junsulee119/handtop/issues/68)). The same Wi-Fi / Bluetooth chip as the RG35XX H and SP, where it works. Waiting for details: which device, what the Bluetooth window says, and a Reporter report sent right after a failed try.
- **Wi-Fi is off after sleep** ([#68](https://github.com/junsulee119/handtop/issues/68)): Wi-Fi is off while it sleeps by design and should reconnect within about 5 s of waking ([power-menu.md](../../docs/apps/power-menu.md)). Not known yet whether it comes back. **Screen off** keeps Wi-Fi on.
- **Battery drains fast** ([#68](https://github.com/junsulee119/handtop/issues/68)): no numbers yet.
- **Timezone can't be changed** ([#68](https://github.com/junsulee119/handtop/issues/68)): v0.6.0 had no setting for it; v0.6.1 adds the Date & time app.
