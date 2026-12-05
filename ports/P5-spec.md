# P5: the first "Test required" release (spec)

**Status (2026-12-05): agreed with Jason.** This file is the contract the P5 work follows; a task that needs to break it stops and says so instead of inventing its own rule. Background: [PLAN.md](PLAN.md) ("Status and test reports", "Phases").

## Goal

Handtop v0.6.0 ships before Christmas: a normal release for the RG35XX H, and "Test required" images for the RG40XX V, RG CubeXX and RG35XX SP. Anyone with one of those handhelds can become a tester in one full cycle: flash the image, report problems and ideas from the device with the Reporter, fill in a short test report, get fixes through Apps → Update, and see their model move towards supported. The release is Handtop's biggest so far, with a release picture and an announcement video, framed as "we build this together".

**Dates (Jason, 2026-12-05):**
- **v0.6.0 around Dec 7–8**: the H release and the "Test required" pre-release, the picture and the video.
- **v0.6.x on Dec 12**: models that met the promotion rule (decision 2) become supported and join the normal release; fixes from the first reports. The rest stay "Test required" until they meet it.
- The Christmas snow starts Dec 20 on every card with v0.6.0 or later.

Not in P5: more models (P6), a second platform, an in-app test checklist (decided: an issue form instead), a transfer app.

## Decisions (Jason, 2026-12-05)

1. **Publishing:** "Handtop v0.6.0" is a normal, Latest release with the RG35XX H images (DDR4, DDR3). A separate GitHub **pre-release**, "Handtop v0.6.0 — Test required", carries the other models' images (each DDR4 and DDR3). Both are built from the same commit and use the same packages and archive, so testers update through Apps → Update like everyone. A model that reaches supported has its images added to the next normal release.
2. **Promotion:**
   - *Basic confirmed:* one tester confirms boot, screen and basic input on a named image and variant.
   - *Features confirmed:* the full checklist filled in (works / doesn't / not applicable / not tested) on a named image.
   - *Supported:* features confirmed by **2 testers** (or 1 tester and Jason's own review), with **no open problem** in boot, screen, input or sleep.
3. **Test reports:** a GitHub issue form, "Test report" (model, RAM type, image file and SHA-256, each feature works / doesn't / not applicable / not tested). Problems go through the Reporter as usual. Claude drafts the status table changes from reports; Jason approves them.
4. **Release type:** big. Release picture and an announcement video on v0.6.0, with three messages: (1) Handtop starts supporting other handhelds; (2) we need early testers: help us and bring Handtop to your own device; (3) the Reporter makes reporting easy, and this is how. The new devices are delivered untested and presented as "we build this together", with step-by-step instructions for testers. The Christmas theme and snow feature too.

5. **Pulling an image:** an image is pulled (removed from the pre-release, marked in the status table) only when it doesn't boot for two testers, risks the hardware (the safety rules in [docs/hardware-safety.md](../docs/hardware-safety.md)) or loses data; it is replaced by a fixed image as soon as there is one. Any other problem is listed as "Problem known" next to what works, and fixed through an update.
6. **Status table** in `ports/README.md`: one row per model and RAM variant, the status, the newest image confirmed and links to its reports. Results are per image version, never copied onto a new version (PLAN.md). Feature details live in `ports/testing/<model>.md`, one per model.
7. **Version:** v0.6.0 for everything; `device-support` merges into `main` with a merge commit before the release (PLAN.md, "Branches"), after the RG35XX H regression check.

## Tasks

| # | Task | Owner | Output |
|---|---|---|---|
| T1 | **Image diff: set upstream package updates aside.** `tools/image-diff.py --package-updates`: a changed file that belongs to a package Handtop doesn't build (Debian's, Tailscale's) whose version changed between the images (both images' `dpkg` status and file lists) is marked `[update]` with the package and both versions, and listed in a summary, instead of failing. Handtop's own packages (`handtop*`, or a version with `+handtop`) and files of unchanged packages stay strict. Checked 2026-12-05 on v0.5.1 against a current H image: 253 files of Chromium and OpenSSL set aside, nothing else. | Claude | tool, tests, `docs/` |
| T2 | **Tester path.** `.github/ISSUE_TEMPLATE/test-report.yml`; `ports/testing/checklist.md` (what to check, in order, 10–15 minutes); **a step-by-step guide for new testers** (`docs/testing.md`: pick the image, flash it, first boot, Wi-Fi, how to send a report with the Reporter, how to fill in the Test report, how fixes arrive); `ports/README.md` with the status table and how a model moves on; `ports/testing/<model>.md` for the three models; the review steps for Claude and Jason. | Claude | forms, docs |
| T3 | **Release mechanics for several models.** `docs/release-checklist.md` for a normal release plus a pre-release (which images go where, the pre-release's notes, what is tested where: the H on the device, the others in the virtual test); `RELEASE_VERSION=0.6.0`; `CHANGELOG.md` v0.6.0; `README.md` (status line, supported and "Test required" devices, install steps per model); the Reporter's issue forms list the same models. | Claude | docs, config |
| T4 | **Merge `device-support` into `main`** (merge commit), then the release round on the tagged commit: clean build of all models, the H against v0.5.1 (`image-diff.py` with the allow list and `--package-updates`), root tests, virtual test (all models × all themes), device test on the H (DDR4; DDR3 if possible), testing suite, update from v0.5.1 on a card, stable. | Jason + Claude | release |
| T5 | **Picture and video.** Release picture (`media/handtop-v0.6.0.png`, also the README's), the themes gallery with ten themes, an announcement video (storyboard first): the cycle from flashing to "supported", the new devices, the Christmas theme and snow. | Claude, Jason picks | media |

Order: T1, T2 and T3 in parallel (none touches another's files), done by Claude by Dec 6; T5's storyboard alongside; T4 on Dec 7–8.

## The tester checklist (T2, outline)

1. Flash the image for your model and RAM type; note the file name and SHA-256.
2. First boot: the boot screen, the desktop, the screen fills edge to edge, the right way up.
3. Every button, stick direction and centre (where the model has sticks), pointer and scrolling, on-screen keyboard, copy and paste.
4. Wi-Fi, Bluetooth (a controller or headphones), audio from the speaker and headphones.
5. Sleep and wake, screen off, Battery saver, restart, shut down.
6. HDMI plug and unplug (where present), a video in Videos.
7. External Controller modes (where the model has the radio or USB).
8. Apps → Update → up to date.
9. Anything wrong: the Reporter, one report per problem. Then the Test report form with the results.

## Risks

- **Dec 7–8 is tight:** T1–T3 in two days, and a failed release round costs a day. The video can follow the release by a day or two if it's the only thing left.
- **Dec 12 promotion:** four days is short for two full test reports per model; a model that doesn't meet the rule stays "Test required" (the date doesn't override the rule).
- **Testers with no Reporter:** a model whose network doesn't come up can't send reports from the device; the Reporter's by-hand path (QR code, issue form) and the Test report form work from a phone.
- **Review load:** every report needs a look; the issue form keeps them short and the labels (`device:<model>`) sort them.
- **Expectations:** the pre-release, the image names and the notes all say "Test required", and the notes say what that means and what is safe to try.
