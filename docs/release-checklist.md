# Release checklist

Before tagging a release and publishing its images and packages. Copy the list into the release PR or
issue and tick it off. The order matters: the packages tested are the packages published (same bytes),
and they only carry the release version when the build runs on the tagged commit.

## Release type: what each one ships

| Type | When | Deliverables |
|---|---|---|
| **Patch** (`x.y.Z`) | fixes, small changes | CHANGELOG entry, images, packages, release notes |
| **Feature** (`x.Y.0`, or a patch with something users will notice) | new app or visible feature | the above + a release picture (`media/handtop-vX.Y.Z.png`, also the README's top picture) |
| **Big** | a new direction (e.g. themes in v0.4.0, updates in v0.5.0) | the above + an announcement video; the README picture may span several releases ("vA → vB") |

Every release, whatever its type:

- **Versions:** `RELEASE_VERSION` is the new version. A published version never gets new bytes: a changed package is a new version, a changed FFmpeg build a new `FFMPEG_HANDTOP_REV`.
- **`CHANGELOG.md`:** a `## vX.Y.Z` section, written for users.
  - The Update app's release notes on every card (`Handtop-Changes`) come from it, as `build/pkg/build-platform-debs.py` extracts them: the first summary line (200 characters at most), then the bold lead of each top-level bullet (100 characters at most), 12 entries at most. Indented lines and "For builders" are left out.
  - Known limits get their own top-level bullet, with the limit itself in its bold lead (indented details don't reach the app).
  - A release that carries security fixes (its own or Debian's in the new image) says so in a top-level bullet.
  - A last bullet "For builders" covers anything only builders notice.
- **`README.md`:** no version numbers to keep up: the status badge and the download links follow the latest published release, and file names are written as `handtop-<date>-<version>-<model>.img.xz`. Only a release that adds a feature or a picture changes it (the features list, the top picture), and only after it is published ("Publish" below): `main` never names a release that isn't out yet.
- **Docs:** each changed component's doc (`docs/apps/`, `docs/services/`). For the update system also `docs/services/update-internals.md` (state files, invariants, decisions). Add a known limit to the doc it limits.

## Release notes and title

- **Title:** `Handtop vX.Y.Z — <what's new in a few words>`, e.g. "Handtop v0.5.0 — Updates without reflashing".
- **Notes, in this order** (`release/handtop-vX.Y.Z-release-notes.md` in the maintainer's folder):
  1. the picture, if there is one, linked from `main` (`https://raw.githubusercontent.com/Handtop/handtop/main/media/...`);
  2. one sentence on what the release is;
  3. **how to get it:**
     - from the previous release: Apps → Update;
     - from v0.4.x: the one-line migration command and the archive fingerprint;
     - a new install: which image (DDR4 or DDR3, and whether DDR3 was booted), flashing, login;
  4. the SHA-256 table of both images, and what `packages.txt` is;
  5. what's new, from the CHANGELOG, in the same words;
  6. what was tested on which unit;
  7. known issues, plus anything users may run into;
  8. the disclaimer and "Full history in `CHANGELOG.md`".
- **Assets:** the supported models' `.img.xz` images (DDR4 and DDR3 each), their `.sha256` files and `handtop-vX.Y.Z-packages.txt`.

## The "Test required" pre-release (since v0.6.0)

Models that are not supported yet ([ports/README.md](../ports/README.md)) get their images in a
**separate GitHub pre-release** of the same version, built from the same tagged commit with the same
packages, so testers update through the same archive.

- **Title:** `Handtop vX.Y.Z — Test required (<models>)`; tag `vX.Y.Z-test` on the release commit
  (GitHub gives every release its own tag; the build's version checks look for `vX.Y.Z` among the
  commit's tags, so the second tag doesn't change the build).
- **Notes, in this order:** what "Test required" means (built from documented sources, build checks
  and the virtual test passed, not run on the hardware yet; keep the stock card); the models and their
  images with the SHA-256 table; "Become a tester" in three lines with links to
  [docs/testing.md](testing.md), the checklist and the Test report form; known problems per model
  (from `ports/testing/<model>.md`); the disclaimer.
- **Assets:** each Test required model's DDR4 and DDR3 image and `.sha256`.
- **A model that becomes supported** (its status changed in `ports/README.md`): from the next release
  its images go into the normal release, and the pre-release no longer carries it. An old
  pre-release keeps its images; it isn't edited.
- **Pulling an image** ([ports/README.md](../ports/README.md)): delete the asset from the
  pre-release, add a line at the top of its notes saying why and since when, mark the model's page.

## Code and upstreams
- [ ] CI is green on the commit being released ([ci.md](ci.md)).
- [ ] The **"Upstream drift"** issue is closed, or every open line in it is decided: updated, or waived in `build/upstreams.conf` with a reason ([upstreams.md](upstreams.md)). Run the workflow by hand (Actions → Upstream drift → Run workflow) if the last weekly run is old.
- [ ] `CHANGELOG.md`: everything user-visible is under the new version's heading. **Say so when a release carries security fixes** (its own, or Debian's in the new image: the image diff's "Package updates" summary). Check what the Update app will show: the extracted `Handtop-Changes` (see "Every release" above) still carries the security notice and every known limit.
- [ ] `RELEASE_VERSION` in `build/config.sh` is the new version.
- [ ] FFmpeg build changed (patch, patchset pin, `build/ffmpeg/build.sh`, packaging) without a new Debian version: `FFMPEG_HANDTOP_REV` raised and recorded with `tools/ffmpeg-inputs.sh --update` (CI checks this). Never record changed inputs under a released rev.
- [ ] A Handtop package drops a file on purpose: it is listed in `build/pkg/removed-files.txt` (`tools/apt/repo.sh add` refuses unlisted drops).
- [ ] Regenerate `releases.tsv` when a release moves files out of Handtop's packages or accepts migrations from v0.4.x. Use the release images' manifests (`tools/image-manifest.sh`) and the build's `/etc/handtop/boot-abi` with `tools/release-data.py`. The script uses `build/pkg/modules.txt` to include the stock module hashes.
- [ ] The release commit pushed to `main`; **tag it locally on the build server's checkout** (`git tag v<version>`), not yet on GitHub.

## Build (build server, on the tagged commit)
- [ ] Clean build from an empty `work/` (no reused rootfs), with `HANDTOP_RELEASE=1`: `09b` refuses an untagged commit, checks every Handtop package carries the version, and writes `work/pkg/packages.txt` (package, version, architecture, SHA-256 of Handtop's and Handtop's FFmpeg packages). This is the **manifest**: the bytes in the image, which the archive must serve too.
- [ ] Images for **every model** (default `MODELS`: one root filesystem, then each model's DDR4 and DDR3 image); `.sha256` files next to them; keep `packages.txt` with them. Supported models' images go into the release, the others into the "Test required" pre-release (above).
- [ ] Compare each RG35XX H image (DDR4 and DDR3) with its predecessor using
  `tools/image-diff.py <old> <new> --allow ports/testing/rg35xx-h-allow.txt --package-updates`.
  Keep both reports. Include security fixes from the package summary in the release notes.
- [ ] Resolve every `[unallowed]` change. Fix unexpected changes. For an intentional one-off change,
  record its path, type, reported values and reason. Tie the review to the release commit and the
  SHA-256 hashes of both images and the report. Review again if any of them changes.
  Reserve the allow list for recurring differences and explain each entry.
- [ ] Keep each run's build and test commits, input versions, exit codes and results together.
  Verify that both checkouts have the same commit and local release tag. Hold publication if a required
  check failed, was skipped or has no result, or if a required review is open. Check for leftover
  mounts and loop devices after the tests.
- [ ] Virtual test on the release rootfs, as root on the build host ([virtual-test.md](virtual-test.md)): `sudo tools/virtual-test.sh --model all --all-themes` passes (every model, every theme); this is all the testing a "Test required" model gets before release.
- [ ] The build's own gates passed (every step stops on a failed check; read the end of the log). `09b` checked each diverted file's Debian copy (`<path>.debian`).
- [ ] Run `tools/update-device-archive.sh` for device testing and `tools/update-test.sh` (including
  `divert-test.sh`) on scratch copies of the finished build. Run `tools/apt/repo-test.sh` as an
  unprivileged user.
- [ ] For migration and Jump, make a separate flat APT archive from the original release packages.
  Verify every package against `packages.txt` and record the manifest's SHA-256 for the published
  archive checks. Set `HANDTOP_TEST_ARCHIVE` to this directory and `HANDTOP_ARCHIVE_TREE` to a
  verified copy of the published archive for both tests.
- [ ] Run `tools/migrate-test.sh` on stock v0.4.0 and v0.4.1 images. Check the move to the
  published bridge and the subsequent update to this release.
- [ ] From v0.6.4 on, run `tools/jump-test.sh` on the verified v0.6.3 RG35XX H DDR4 image.
  Check the direct update, rollback and second update. Keep this image and its checksum even
  when the previous release used for image comparisons changes.

## Testing suite
- [ ] `repo.sh add` the packages in `packages.txt` that the archive doesn't have yet: Handtop's, and FFmpeg's only when this build made them (`04c`'s log says "not published yet: building it"). A published FFmpeg version is downloaded by the build, so it is already in the archive with these bytes, and adding it again is refused.
- [ ] `repo.sh snapshot`, `repo.sh publish <snapshot> trixie-testing`; the signer runs `sign.sh`; `export.sh official current <checkout>` into the official site's checkout ([apt-repository.md](apt-repository.md#export-and-client-checks): the export checks the bridge and the migration files against `bridge.txt` by itself); move the verified export to the clone that pushes, compare the tree ID, commit and push; wait for Pages.
- [ ] Check the testing manifest against the SHA-256 recorded during the build. Run
  `client-test.sh official current <stable manifest> <testing manifest> <bridge manifest>`.
  Verify that each suite serves the expected package bytes through `apt.handtop.org` and
  that the origin answers without a redirect.
- [ ] Record the snapshot name and the `handtop-apt` commit.

## On the device (from testing)
- [ ] Flash the DDR4 image: first boot (desktop, Wi-Fi import, Bluetooth), the tests each merged PR listed for the device ([hardware-safety.md](hardware-safety.md)), Apps → Update → "up to date" on stable.
- [ ] DDR3 too when the release touches anything memory- or boot-related (or a community tester; say so in the notes if not tested).
- [ ] An update from the previous release on a flashed card, then `handtop=previous` back to it and forward again. (A jump over several releases, from the bridge, is the root round's `jump-test.sh`.)
- [ ] `joypad=previous` alone, then `joypad=current` alone: each restarts once and the expected driver is loaded.

## Stable suite
- [ ] `repo.sh publish <same snapshot> trixie-stable`; only when the bridge is made (below), also `repo.sh publish <same snapshot> trixie-bridge`; the signer runs `sign.sh`; `export.sh official current <checkout>`; move, compare, commit and push as for testing; wait for Pages.
- [ ] Run `client-test.sh official current …` with this release's verified manifest for Stable.
  Confirm its SHA-256 still matches the one used for Testing.
- [ ] The original address (`junsulee119.github.io/handtop-apt`) is a frozen copy since v0.6.3 and gets no release. Only renewals change it (below).

## The bridge (only when it is made, v0.6.3, or replaced)
v0.4.x cards move to `trixie-bridge` ([migrate.md](migrate.md), [apt-repository.md](apt-repository.md#the-bridge)). Other releases skip this section: the root round's `migrate-test.sh` and `jump-test.sh` cover the bridge for them.
- [ ] Before the stable step: on the RG35XX H, a stock v0.4.1 card (v0.4.0 too when one is at hand) moved with the bridge's `handtop-migrate` (for a replacement: the new one, from its branch), its SHA-256 checked against the release checkout, run with `HANDTOP_MIGRATE_SUITE=trixie-testing` (the real address, key and model check; `HANDTOP_MIGRATE_SOURCE` is for isolated tests only): data kept, the bridge's source gone and `handtop.sources` on `trixie-stable` afterwards, the next check verified, recovery works.
- [ ] At the stable step: `repo.sh publish <same snapshot> trixie-bridge` stages the checkout's script and writes `build/pkg/bridge.txt`; after signing, the export checks the bridge and `migrate/` against it, and `client-test.sh official current` checks the bridge with its manifest. Commit `bridge.txt` to `main`. For a replacement: apply the new script to the release checkout only now, run `repo.sh bridge-replace <same snapshot>`, and commit the script and `bridge.txt` together ([apt-repository.md](apt-repository.md#the-bridge)).
- [ ] After it is live: the migration files at `https://apt.handtop.org/migrate/` and at the original address are the recorded script, signed with the expected fingerprint. Then the literal one-line command from `docs/migrate.md` on a stock v0.4.1 card (v0.4.0 too when one is at hand): expected fingerprint, Handtop at the bridge's version, data kept, recovery works afterwards, the next check in Apps → Update is verified. Keep the card logs.

## The archive move (v0.6.3 only)
Cards on the original address move to `apt.handtop.org` with v0.6.3 ([apt-repository.md](apt-repository.md#one-time-transition)).
- [ ] Before testing: the official site is seeded from the published v0.6.2 tree, and `client-test.sh official seed` passes with v0.6.2's manifest on both suites. The release build fetches the published FFmpeg packages from the original address (`HANDTOP_APT_URL`).
- [ ] Testing goes to both sites (`export.sh official testing`, then `legacy testing`), each checked with `client-test.sh`; both stable suites still serve v0.6.2.
- [ ] `tools/transition-test.sh testing` with the stock RG35XX H images of v0.5.0 to v0.6.2 and the new image ([tools/transition/README.md](../tools/transition/README.md)): every row PASS, including both interrupted installs. **No promotion before this passes.**
- [ ] At the stable step, after `client-test.sh official current` passes: `repo.sh freeze`, `export.sh legacy current`, publish, `client-test.sh legacy current`, and no bridge suite at the original address. Commit `build/pkg/legacy.txt` with `bridge.txt`.
- [ ] After both stable suites pass: `tools/transition-test.sh stable` (the oldest image through the original address to a verified check on the official one). `docs/migrate.md`'s command moves to `apt.handtop.org` now, not before.

## Publish
- [ ] Push the tag; GitHub release with the supported models' images, their `.sha256` and `packages.txt`; title and notes as above (with the migration command and the archive fingerprint: they lead to the bridge).
- [ ] The "Test required" pre-release (above), if any model isn't supported yet: marked **pre-release**, notes and images as above; `ports/README.md` and each model's page name the new images.
- [ ] Check the published release: it is "Latest", not a draft or pre-release, and the assets' SHA-256 (GitHub shows them) match the build.
- [ ] After the release is live, and only then: its features in the README's features list and its picture, if any, committed to `media/` and shown in the README (the notes link it from `main`).
- [ ] The next re-sign date: 7 days before the earliest deployed `Valid-Until` of both sites ([apt-repository.md](apt-repository.md#monthly-re-sign)).

## If a release has to be withdrawn
- Don't switch `trixie-stable` back to an older snapshot: that drops the withdrawn version's index entries (cards that installed it then can't stage it as their kept release), and apt's pin never downgrades cards that already have it.
- Instead publish a **corrective higher version** (the last good code, rebuilt as the next patch release), into a snapshot that still has every earlier version (retention: all released versions stay indexed), through testing to stable as usual; `client-test.sh` confirms cards pick it.
- Until then, cards can go back with `handtop=previous` (not a just-migrated card: it has nothing packaged to go back to until its first update that changes Handtop's packages or FFmpeg). Say so in the release notes and the issue.
