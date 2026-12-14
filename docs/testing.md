# Become a tester: bring Handtop to your handheld

Handtop started on the Anbernic RG35XX H. From v0.6.0 it also runs on other handhelds with the
same chip (H700). Their images are **"Test required"** until enough testers have confirmed them
(the first reports are in: [current status](../ports/README.md)). If you
have one of them, you can help make it work, and it only takes an evening.

| Model | Status |
|---|---|
| RG35XX H | supported |
| RG35XX SP, RG40XX V, RG CubeXX | Test required ([current status](../ports/README.md)) |

## What "Test required" means

- The image is built from the same code and packages as the RG35XX H release, with your model's
  screen, buttons and hardware set up from public sources (ROCKNIX, Anbernic's own firmware).
  It passed every build check and a virtual test of its screen size before release; whether it
  runs on the real hardware is what testers find out.
- It follows the same safety rules as every Handtop image: no writes to the power chip, no
  endless vibration, nothing a model doesn't declare. Keep your stock firmware card: swapping the
  card back takes you back to stock.
- Something may not work: a button mapped wrong, a feature missing. That's what we need to hear
  about.

## The cycle

1. **Flash** the image for your model and RAM type.
2. **Try it** with the [tester checklist](../ports/testing/checklist.md) (about 15 minutes).
3. **Report** each problem from the handheld with the **Reporter** app.
4. **Fill in** the Test report form with your results.
5. **Get fixes** through Apps → Update, without reflashing. Check again and tell us.
6. Your model can move from "Test required" to **supported** once the rules below are met and the
   maintainer approves the change.

## Step by step

### 1. Pick the right image

- Open the [releases page](https://github.com/junsulee119/handtop/releases) and the newest
  **"Test required"** pre-release.
- Download the image named for your model: `handtop-<date>-<version>-<model>.img.xz`
  (`rg35xx-sp`, `rg40xx-v`, `rgcubexx`) and its `.sha256` file.
- **RAM type:** most units have DDR4 and use the image without a suffix. Some boards have DDR3
  and need the `-DDR3` image. If the DDR4 image shows nothing at all, not even the boot screen,
  try the DDR3 one, and say so in your report.

### 2. Flash it

Follow [docs/flashing.md](flashing.md): balenaEtcher (or Rufus), the `.img.xz` as it is, a card of
16 GB or more. Before the first boot, write your Wi-Fi name and password into `wifi.txt` on the
card's boot drive, so the Reporter can send reports straight away.

### 3. First boot and the checklist

Put the card in the first slot (TF1) and power on. The first boot takes longer. Then go through the
[tester checklist](../ports/testing/checklist.md) and note what works and what doesn't.

### 4. Report a problem with the Reporter

1. Apps → **Reporter** → **Report a problem**.
2. Give it a title and say what happened (the keyboard button next to each field opens an
   on-screen keyboard). Pick a category if one fits.
3. **System logs:** the lines from this boot and the previous one. Untick any line you don't want
   to share; it's sent as `[REDACTED]`.
4. **Issue preview:** everything in the box becomes a public GitHub issue. Read it, then
   **Submit as public issue**.
5. You get the issue number and a QR code to open it on your phone. Offline, the report waits
   on the handheld and is sent once it's online.

One report per problem. Ideas are welcome too: **Suggest a feature**.

If the handheld doesn't get as far as the desktop, use the
[Problem report form](https://github.com/junsulee119/handtop/issues/new?template=problem.yml)
from a phone or PC, and say what you saw on the screen.

### 5. Send your test report

Fill in the [Test report form](https://github.com/junsulee119/handtop/issues/new?template=test-report.yml):
the image file name and SHA-256, a result for each feature, and links to the problems you
reported. "Not tested" is fine; only report what you tried.

### 6. Fixes and updates

Fixes for your model arrive as updates: Apps → **Update** → Check for updates. After updating,
check the things you reported and tell us in the issue (or close it if it's fixed). A fix that
needs a new image (the boot partition: device tree, U-Boot) comes as a new "Test required" image.

## How a model becomes supported

- **Basic confirmed:** a tester confirms boot, screen and buttons on a named image.
- **Features confirmed:** the full checklist filled in on a named image.
- **Supported:** features confirmed by two testers (or one tester and the maintainer's own
  check), with no open problem in boot, screen, buttons or sleep. Its images then join the normal
  release.

The current state of each model is in [ports/README.md](../ports/README.md).
