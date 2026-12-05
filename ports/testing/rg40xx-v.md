# RG40XX V: test results

A vertical body with a 640×480 screen and **one stick** at the bottom left: it moves the pointer, and **holding Y makes it scroll** (there is no second stick). Profile: [profiles/models/rg40xx-v.toml](../profiles/models/rg40xx-v.toml); sources: [evidence/rg40xx-v.md](../evidence/rg40xx-v.md).

**Status:** Test required (see [ports/README.md](../README.md)).

Images: `handtop-<date>-<version>-rg40xx-v.img.xz` (DDR4) and `handtop-<date>-<version>-rg40xx-v-DDR3.img.xz`, in the "Test required" pre-release.

**Please check especially:** The stick moves the pointer in every direction and comes back to the centre (Controls → Advanced → Sticks shows it); whether pressing the stick gives a click (L3, copy by default); Y + stick scrolls; the screen fills edge to edge (bigger panel, same resolution). Everything else: the [tester checklist](checklist.md).

## Results

One row per test report, newest first. W = works, ✗ = doesn't, – = not on this model, ? = not tested.

| Image (SHA-256, first 12) | RAM | Tester / report | Boot | Screen | Buttons | Sticks | Pointer, keyboard | Wi-Fi | Bluetooth | Sound | Sleep | Power | HDMI | Video | Ext. controller | Vibration | Update | Reporter |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|

## Known problems

None reported yet.
