# CI

Every push and pull request runs **`tools/ci-checks.sh`** in GitHub Actions (`.github/workflows/ci.yml`, Ubuntu 24.04 with Python 3.13, Debian trixie's version). Run the same script locally before opening a PR:

```
tools/ci-checks.sh
```

It needs bash, dash, shellcheck, Python 3 with pytest, git, dpkg and flock; no root, no hardware, no image build. Some suites need more and are **skipped with a message** when it's missing: node 20+ (the relay), `xvfb-run` and GTK 3 (the Reporter app), `python3-gi` with GdkPixbuf (the theme's image tests), Cairo (the wallpaper test), the Wayland development files (the snow). CI installs all of them (`.github/workflows/ci.yml`); a local run without them passes with those suites skipped. The full list of suites is `tools/ci-checks.sh` itself: besides the rows below it runs the tests of Controls, the media apps, Update, release data, image diff, the boot screen, the snow, the Reporter and its relay, Date & time, Doom, the device profiles and the FFmpeg build guards. Scratch files go to `work/ci-checks/` and are removed afterwards.

## What it checks

| Check | Why |
|---|---|
| `dash -n` on every `/bin/sh` script (by shebang, or a `# shellcheck shell=sh` line in sourced files) | On the device `/bin/sh` is dash; bash-only syntax there breaks at run time (AGENTS.md) |
| `bash -n` on every bash script and `*.sh` | Syntax errors |
| `shellcheck -S warning` on all of them | Errors and warnings fail CI. The ones that were in the tree in 2026-11 are silenced line by line with `# shellcheck disable=SCxxxx  # reason` (or fixed when that changed nothing), so a new warning stands out. A disable needs a reason on the same line. Info and style hints (`a && b \|\| c`, unfollowed `source`) are not enforced |
| `py_compile` on every `*.py` and Python script | Syntax errors in code that only runs on the device |
| Input daemon tests: `pytest` on all of `src/inputd/tests` (`test_core.py`: the pure logic and the config file; `test_daemon.py`: failure paths in `daemon.py` with evdev and GLib faked), and the direct run of `test_core.py` that the image build uses (`build/08-input.sh`), with **the same number of tests in that file** | The build once ran 29 of 31 tests because two were defined after the `if __name__ == "__main__"` block (audit 2026-10-30, L01) |
| `pytest` on `tests/` (`test_controller_services.py`: failure paths in `rg35xxh-btpad`, `rg35xxh-switchbt`, `rg35xxh-usbpad` with D-Bus, evdev and GLib faked; nothing touches Bluetooth or USB) | Audit 2026-10-30 M01 (a report the busy link refused counted as sent), M03 (watch left on a replaced channel), M08 (stop during the USB set-up skipped the clean-up) |
| Theme tests: `pytest` on `src/theme/tests` (the theme contract and `theme.json` checks; filling in from the base theme; safe import of broken and malicious zips: bad paths, links, encrypted entries, size lies, PNG bombs; export / duplicate; the renderer; the built-in Handtop themes rendering to the same rules as today's hand-written configs and palettes). `test_gdk.py` (real PNG decoding, scaling, shifting with GdkPixbuf) runs with the system Python when `python3-gi` and `gir1.2-gdkpixbuf-2.0` are installed (CI installs them), else it is skipped | A theme file comes from anyone: import must refuse anything outside the contract and change nothing when it does ([apps/theme.md](apps/theme.md)) |
| `tools/test-wifi-import.sh` from a copy of the repo whose path contains a space | The Wi-Fi import ran a command path unquoted (audit 2026-10-30, L03) |

Files sourced by other scripts have no shebang; they carry a `# shellcheck shell=bash` (or `sh`) line near the top so that shellcheck and this script know their shell.

## Candidate suite expectations

[The expectations file](../tools/ci-expectations.json) records the number and SHA-256 of the ordered `PASS: ` lines for Update, Jump and each stock migration. Keep these values alongside the tests so a change to the assertions can be reviewed in the same commit. Push CI checks the file format and the proposal helper. The separate [candidate checks](https://github.com/Handtop/handtop-ci) compare actual results against the reviewed values.

Before preparing a release, run each affected suite on a development build of the proposed source and check that it exited successfully. Include the reviewed entry in the same change as the tests. A stale entry found after the release build requires a new commit and rebuild to repeat the comparison. Review the individual checks in its complete local log, including any removals or changes in order. To print a proposed entry, use the case ID from the file, the exact candidate package version (without a leading `v`) and that log. For an H700 Update log from version `0.6.4`, run

```sh
python3 tools/ci-expectations.py --propose update-h700 0.6.4 update.log
```

The helper keeps line feeds and substitutes `@candidate` for the candidate version. Update applies that substitution only after `Handtop at ` and keeps the `+t2` suffix. An FFmpeg version change in a `PASS` line also changes the digest and needs review. The helper never edits files. Copy only the reviewed entry into the JSON and explain any coverage change in the commit. Keep local logs private.

Changes to the test interface also need a [runner review](https://github.com/Handtop/handtop-ci). Check these dependencies before changing them.

- Update uses the exact `09b-packages.sh` invocation in `tools/update-test.sh` to insert payload verification. The runner checks its own `Update payloads verified` marker and the suite's `update-test: N passed, 0 failed` summary. Development runs reproduce the package timestamp at the `date -u +%Y%m%d%H%M` call.
- Jump and migration checks depend on their version-specific target lines and final summary labels. Changing the Jump starting image also changes the reviewed image and case ID in the runner and the OS validator.

## What it does not cover

- **The image build** (root, qemu, about 1.5 hours): build it as in [building.md](building.md).
- **Anything on the device:** hardware, power, the session and controller modes still need a test on a real RG35XX H before merging (AGENTS.md).
- **Upstream updates:** that is the weekly drift check, [upstreams.md](upstreams.md).
