# Handtop on other handhelds: status

Where each model stands. Want to help? [Become a tester](../docs/testing.md). How a model is
described: [profiles/README.md](profiles/README.md) (the profile format) and [evidence/](evidence/README.md)
(the sources behind each value).

## Models

| Model | RAM | Status | Newest image confirmed | Details |
|---|---|---|---|---|
| RG35XX H | DDR4, DDR3 | **Supported** | every release | [testing/rg35xx-h-baseline.md](testing/rg35xx-h-baseline.md) |
| RG35XX SP | DDR4, DDR3 | Test required | results on v0.6.0, DDR4 ([#66](https://github.com/junsulee119/handtop/issues/66)); status not changed yet | [testing/rg35xx-sp.md](testing/rg35xx-sp.md) |
| RG40XX V | DDR4, DDR3 | Features confirmed | v0.6.1, DDR4 ([#70](https://github.com/junsulee119/handtop/issues/70)) | [testing/rg40xx-v.md](testing/rg40xx-v.md) |
| RG CubeXX | DDR4, DDR3 | Test required | none yet | [testing/rgcubexx.md](testing/rgcubexx.md) |

## What the statuses mean

| Status | Means |
|---|---|
| Test required | Built from documented sources ([evidence/](evidence/README.md)), every build check and the virtual test passed; no report from real hardware yet |
| Basic confirmed | A tester confirmed boot, screen and buttons on a named image and RAM type |
| Features confirmed | The full [checklist](testing/checklist.md) filled in on a named image (works / doesn't / not on this model / not tested) |
| Supported | Features confirmed by two testers (or one tester and the maintainer's own check), with no open problem in boot, screen, buttons or sleep. Its images join the normal release |
| Problem known | A reproduced problem on that image, shown next to what is already confirmed |

- Results count for one image (its SHA-256), model and RAM type. They are kept for older images
  but never copied onto a new one: a new image starts from what its predecessor showed, and the
  next test report confirms it.
- A short "it works" counts as Basic confirmed at most.
- An image is **pulled** from the download only when it doesn't boot for two testers, risks the
  hardware ([hardware-safety.md](../docs/hardware-safety.md)) or loses data, and is replaced by a
  fixed image as soon as there is one. Any other problem is listed as "Problem known" and fixed
  through an update.

## How reports are handled

1. Testers send problems with the Reporter (issues labelled `bug` and `device:<model>`) and their
   results with the **Test report** form (label `test-report`).
2. Each test report is read and the model's page in `testing/` gets a row for that image; a
   problem report is reproduced or asked about, then fixed in a profile, the code or a new image.
3. When a model meets the next status, the table above changes in a pull request that links the
   reports it rests on; the maintainer approves it.
4. A model that becomes supported moves from the "Test required" pre-release into the next
   normal release.
