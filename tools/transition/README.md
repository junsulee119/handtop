# Archive transition test

Run from the repository on a Linux image-build host with arm64 binfmt enabled,
Python 3.11+, util-linux, rsync, xz, APT, dpkg and the AArch64 cross compiler
with libc headers. Use a dedicated checkout with space for one decompressed
image, one writable root tree, downloads and logs. The runner verifies the
compressed image against its adjacent `.sha256` before every extraction.
Use trusted release images and checksum files.

Replace `<CHECKOUT>` with the absolute path to the integrated release checkout
for Testing and Stable. A pre-merge dry run can use the reviewed checkout.
Set `images` to the directory of historical images, `fresh` to the release
image directory, and `legacy` and `official` to the two HTTPS archive URLs.
For the two modes that compile the interruption hook, set `headers` to the
AArch64 libc include directory. If the compiler already finds the headers,
omit `env C_INCLUDE_PATH="$headers"`.

```sh
sudo env C_INCLUDE_PATH="$headers" bash "<CHECKOUT>/tools/transition-test.sh" dry-run "$images" "$legacy" "$official"
sudo env C_INCLUDE_PATH="$headers" bash "<CHECKOUT>/tools/transition-test.sh" testing "$images" "$legacy" "$official" "$fresh"
sudo bash "<CHECKOUT>/tools/transition-test.sh" stable "$images" "$legacy" "$official"
```

Choose one command for the current publication state. The two HTTPS arguments
are assertions about the installed sources. They never replace a card's URLs.
Put stock RG35XX H images and sidecars together in one directory. The first
four releases have names ending in `-vX.Y.Z.img.xz`. From v0.6.2 the suffix is
`-vX.Y.Z-rg35xx-h.img.xz`. The optional last directory locates the fresh
v0.6.3 image if it is kept separately.

* **dry-run** uses two v0.6.1 cards while v0.6.2 is current on both legacy
  channels. It exercises the two cuts. Both keyrings still ship the same
  Stable address. This cannot prove the address change.
* **testing** runs after v0.6.3 reaches both Testing sites, while Stable still
  offers v0.6.2. It starts with `cut-testing` and `cut-stable-isolated` on
  separate v0.6.2 cards. The first case supplies the second case's signed
  Testing indexes. Both must pass for promotion. Even after a failure the
  runner continues with the five upgrades from v0.5.0 through v0.6.2, then
  the conffile edit, keyring hold, recovery and forward upgrade, failed
  checks and custom sources on separate v0.6.2 cards.
  A fresh v0.6.3 card checks the absence of an install reminder. Each
  historical worker must show the signed instruction to check again, the
  security package names and the limit on edited sources and held keyrings.
* **stable** runs after promotion, from v0.5.0 without ever enabling Testing.
  It requires v0.6.3 at the legacy Stable URL and verifies the first official
  Stable check against the installed archives.

Each case uses its own mount and PID namespaces. Images are loop-mounted
read-only for copying. The root tree runs with a temporary boot mount,
private devices, no host input devices or service sockets, and power actions
disabled. The live cases use the original workers, ordinary APT sources,
TLS, Signed-By, indexes and package pools. The first check after an install
must see the expected active targets. The rollback case uses
`handtop=previous`, checks the retained keyring and lets the old worker
enable legacy Testing again. Checks cover worker responses. Screen behaviour
and physical boots need separate tests.

## Running selected cases

`HANDTOP_TRANSITION_CASES` (a comma list of `case` or `case@image`, for example `rollback` or
`testing@0.5.1`) runs only those cases, in the round's order, into a new evidence directory. The
table and `selection.txt` mark it as a partial round; combine it with the earlier round's results.
`cut-stable-isolated` needs `cut-testing` in the same selection (it uses that card's authenticated
Testing snapshot).

## Accommodations

Under emulation only, the `rollback` case rebuilds apt's binary cache (`apt-cache gencaches`, from
the card's existing lists: no refresh) after the old worker's channel switches and before its
forward check. After `handtop=previous`, the old worker's first apt call rebuilds that cache from
the full package lists; under QEMU this takes about as long as the 0.6.2 worker's 60 s `apt-mark`
limit, on the handheld seconds. The worker, its limits and every assertion stay as they are. The
case records `accommodation.json` (time, list digest, worker) and a note in the table. On a native
arm64 host nothing is warmed up.

## Worker checks

Only require the new fields from v0.6.3. The original worker enables
Testing and downloads the plan. The legacy Testing file must match its
stock SHA-256 through installation, resume and the first local status call.
The new worker's check must change only the URI in that file, preserving
comments, spacing and the final newline. A second check leaves it alone.
The same-channel operation also repairs a stock file. The runner checks
edits, disabled entries, symlinks, hard links and their targets separately.

A completed check can return usable Debian results even when Handtop is
missing. Compare the response's `coverage` with the saved `checked.json`,
including the channel, both suite states, reason and verification flag.
A verified Testing check requires official Stable and official Testing.
With Testing absent or disabled, only official Stable can verify the card.
An edited or held legacy Stable with repaired Testing is mixed, and a
keyring hold must also generate a warning.

After a Handtop install, `status.check_again` must remain set across
partial coverage, an offline refresh and a failed solver. The last two
must revoke download permission. A verified retry with no updates must
record the installed plan and generation in `last_verified` and clear the
reminder. A later failure must keep that observation and leave the hint
cleared. Each numbered check has a matching snapshot of the saved record.

## How the cut works

Only the first interrupted apply loads `cut.c` as an Arm shared library.
It calls the real rename first. When dpkg has committed an installed
handtop-keyring stanza to its numbered updates journal, the call blocks
before dpkg can continue. The supervisor verifies the root and namespace
init PID, then stops that private boot, including all of apt's subprocesses.
There is no timer race with the next configure and no edited package,
maintainer script or worker. A missing journal record fails the test.

The runner records package order, active sources, policy against the frozen
lists, missing candidates, plan ID, schedule generation and hashes. It
compares Stable with the exact file extracted from the approved keyring.
Testing must still have its original bytes or be absent throughout. The
second apply starts offline with a fresh `/run`. Its worker hash must match
the installed handtop-core version, using the original image and approved
core archive as references. No intervening update, download, reschedule or
manual dpkg repair is performed. Success requires the same plan and
generation, a final success record, cleared marker and clean dpkg audit.

## Isolated Stable-only transport

The live cut with Testing saves the legacy Testing Packages files and
InRelease after the original worker has authenticated them. On a separate
card the old worker first checks real Stable without Testing. Before
download, the runner checks the saved uncompressed index hashes against
that Testing InRelease and copies just those Packages bytes into the
existing Stable cache filenames. It retains the Stable release information
for pinning and the original source and suite for lookup. The worker freezes
these lists itself and fetches the unmodified archives via the shared
legacy HTTPS pool. Each planned Handtop hash must match the saved snapshot.

This cache deliberately pairs newer Packages data with older Stable
metadata. The original Stable signature does **not** attest to those
staged indexes. No site is changed, no synthetic suite is published and no
trust option is disabled. No Testing file, entry or list is allowed on this
card. No official list is seeded. When the keyring switches the source,
APT has only the original filenames and dpkg state for the interrupted plan.
The later live Stable run remains necessary.

## Evidence

Progress goes to the terminal and `round.log` in the printed directory under
`work/`. Read `results.md` for the table and `results.json` for the hashes.
Per-card directories contain worker responses, source snapshots, APT targets,
plans, package states, worker hashes and logs. For an interruption inspect
`cut-order.log`, `cut-policy.txt`, `cut-candidates.json`, `installed-record.txt`
and `resume-worker.json`. Scratch cards are discarded after namespace teardown.
Re-running creates a new results directory. Any failed or missing row blocks
promotion. Keep the evidence and investigate before retrying.

Run the host-side checks with `python3 -m unittest discover -s tools/transition`.
