# Moving a v0.4.0 or v0.4.1 card onto updates

Cards flashed with Handtop v0.4.0 or v0.4.1 were made before Handtop had packages: apt and the Update
app don't know their Handtop files. This one-time step moves such a card onto Handtop's packages, so
it gets updates from **Apps → Update** from then on, without reflashing. Cards flashed with v0.5.0 or
later don't need it.

From v0.6.3 on, the move always installs the same release, v0.6.3 (the *bridge*), whatever the newest
release is; until v0.6.3 is published, the command installs the newest release instead (and writes
Handtop's package source itself rather than a separate one for the bridge).

**After installing, open Update and check again for the latest release.** The bridge gets the
card onto the official Stable archive. There may be nothing newer yet. If there is, you can
install the newest compatible release in one step.

**Kept:** Wi-Fi networks and passwords, the home folder, the apps' settings (themes, Controls profiles,
media), SSH keys and the SSH choice, Tailscale, the services you turned on or off (except the two recovery
units, which the move links again so recovery works without a screen), your own packages and holds. (The holds v0.4.x put on its FFmpeg libraries are released: Handtop's FFmpeg packages replace them.)

## Before you start

- **Charge** the handheld (or plug in the charger). The install itself takes a few minutes.
- **Wi-Fi** connected; about 20–40 MB is downloaded (more when Debian has updates waiting).
- A **Terminal** on the handheld (Apps → Terminal, with the on-screen keyboard), or **SSH** from a PC
  (power menu → Enable SSH; set a password first, `passwd`).

## The command

Copy it from the release notes, or type it as is (one line):

```sh
sudo bash -euc 'trap "echo Download or signature check failed: nothing was changed." ERR; d=$(mktemp -d /run/handtop-migrate.XXXXXX); cd "$d"; for f in handtop-migrate handtop-migrate.asc handtop-archive.asc; do curl -fsSL --proto =https -o "$f" "https://junsulee119.github.io/handtop-apt/migrate/$f"; done; s=$(sqv --keyring handtop-archive.asc handtop-migrate.asc handtop-migrate); [ "$s" = EF04B02F6569FB6FC8EAF9C5F5962C429E9C69FF ]; trap - ERR; bash ./handtop-migrate'
```

`sudo` asks for your password first. The rest runs as root in a new private folder under `/run`, so
nothing else on the handheld can change the files between the check and the run. It downloads the
script, its signature and Handtop's public key one at a time (a failed download stops it), and runs
the script only if `sqv`, the signature checker apt itself uses, says it was signed by Handtop's
archive key (fingerprint `EF04B02F6569FB6FC8EAF9C5F5962C429E9C69FF`, also in the README). If any
step fails it stops without changing anything. The key apt will trust from then on is the one inside
the signed script, not the downloaded key file.

## What happens

1. **Checks** that this is an RG35XX H with Debian 13 and Handtop v0.4.x, not moved yet. The release is
   recognised from Handtop's files: the files only that release has must be there (at most 2 % of them
   may be missing: deleted ones come back), not one file only the other release has may be, and the boot
   partition's `rootfix.cpio` must be there and be that release's (DDR3 or DDR4). A card that mixes releases is
   refused: changed files couldn't be told apart, so reflashing the newest image for your model ([flashing.md](flashing.md)) is safer. Anything else: it stops
   and changes nothing.
2. **Adds** Handtop's archive key and FFmpeg pin (as the `handtop-keyring` package ships them) and a
   package source for the bridge release only (`handtop-bridge.sources`), and takes the update helper
   out of that release's `handtop-core` package. Handtop sources an earlier, unfinished move left on the
   card go for now (they come back if you say no); a source for Handtop's archive that someone else set
   up stops it before anything changes.
3. **Plans and downloads** everything and checks each file's SHA-256 against the signed indexes. It
   names the card it found (release and DDR3 / DDR4) and lists what you changed:
   - a **config file** you edited (in `/etc`) stays as you made it; Handtop's new version goes next to
     it as `.dpkg-dist`;
   - **another Handtop file** you changed is replaced by Handtop's version; your copy is saved in
     `/var/backups/handtop-migrate`.
   Files that are as v0.4.0 or v0.4.1 shipped them are simply updated.
4. **Asks** before going on. Saying no (or stopping it, or any error up to here) puts back everything
   the script changed: the key, source and pin files as they were, the FFmpeg holds, and the update
   helper's files; nothing was installed.
5. **Restarts** into the maintenance boot: text on the screen, no desktop, a few minutes. A power cut
   resumes at the next start. Then the desktop starts as usual, and Apps → Update shows the result.
6. **Follows `trixie-stable`** from then on: the install brings `handtop.sources` with
   `handtop-keyring`, and once it has succeeded the bridge's source is removed. Open **Apps → Update**
   and choose **Check for updates**. The [reminder](apps/update.md#after-installing-handtop) stays
   until a check verifies the new source and finishes planning.

During the install it also writes `/etc/handtop/boot-abi` and `/etc/handtop/model`, adds
`recovery.txt` to the boot partition, and on a v0.4.0 card turns the old active
`rg35xxh-input.conf` into the commented-out rescue file of v0.4.1 (the old one is kept as
`rg35xxh-input.conf.v0.4.0`; a file you edited stays as it is).

`handtop=previous` in `recovery.txt` can't go back to v0.4.x (it had no packages): it goes back to the
release the move installed (the bridge), from the first update after the move on.

## If something goes wrong

- Before the restart: anything the script changed is put back when it stops. Run the command again.
- If the install in the maintenance boot fails (twice in a row, or three power cuts), the card starts
  normally again and **the downloaded move is kept**: Apps → Update shows **Resume the move**, and running
  the same command again offers it too: that exact move (same packages, same decisions about your files;
  files that went missing or got damaged meanwhile are fetched again and checked against the plan).
  Until then the Update app doesn't download updates or switch channels, so nothing replaces the kept
  move. FFmpeg is held again meanwhile, as on v0.4.x.
- A file you change after answering yes (for example between two attempts) keeps your version: a config
  file stays as you made it (Handtop's next to it as `.dpkg-dist`), another file is saved in
  `/var/backups/handtop-migrate` as `<name>.changed-after-plan`. The result lists them.
- To give a kept move up instead: `sudo /usr/local/sbin/handtop-update abandon-migration` (the plan,
  downloads and the bridge's source go, FFmpeg is held again as before). Packages it already installed stay; if the card doesn't
  work properly then, flash the newest image for your model ([flashing.md](flashing.md)).
- A power cut before you answered: the next run of the command first puts back what the interrupted run
  changed, then starts over. What happened is in the log on the
  boot partition. If the boot partition couldn't be written during the install, `recovery.txt` (and on
  v0.4.0 the input file) are written at a later start.
- The log is `/var/log/handtop-migrate.log`; the maintenance boot's log is copied to the boot partition
  (`logs\update-NNNNNN.txt`, readable from a PC).
- If the desktop doesn't come back, `recovery.txt` on the boot partition offers `joypad=previous`;
  otherwise reflash the newest image for your model ([flashing.md](flashing.md)).

## For maintainers

- The script is `tools/apt/handtop-migrate`; the work is the update worker's `migrate` plan
  (`overlay/usr/local/sbin/handtop-update`, docs/services/update.md). It identifies the card by
  comparing its Handtop files with `overlay/usr/local/share/handtop/releases.tsv`, made by
  `tools/release-data.py` from the release images' file lists (`tools/image-manifest.sh`). A new
  migratable release needs its images added there.
- The installer uses `https://apt.handtop.org` for the bridge. Older command addresses still
  deliver the signed installer. An active competing source at either public address or the
  organization's Pages origin stops the move.
- For a pre-publication rehearsal on a stock H, run the verified script with
  `sudo env HANDTOP_MIGRATE_SUITE=trixie-testing bash ./handtop-migrate`. Only the suite changes.
  The same model check, official address and archive key apply. The isolated chroot tests alone
  use `HANDTOP_MIGRATE_SOURCE`, which supplies a trusted local fixture.
- The bridge is `trixie-bridge`, published once at v0.6.3's promotion together with this script and
  recorded in `build/pkg/bridge.txt` ([apt-repository.md](apt-repository.md#the-bridge)). From then on the
  script and the bridge are frozen: CI refuses a changed script, export refuses a changed bridge. A fix
  to either is `repo.sh bridge-replace`, a step of its own ([apt-repository.md](apt-repository.md#the-bridge)),
  and the full test below again, on hardware too. Until the bridge
  is published, the published script is still the previous one, which installs from `trixie-stable`.
- Publishing: `tools/apt/repo.sh publish <snapshot> trixie-bridge` puts the bridge, the script and the
  public key in place; `tools/apt/sign.sh` signs them (the script with a detached signature),
  `tools/apt/export.sh` copies them to `handtop-apt`.
- Test: `tools/migrate-test.sh <image.img.xz>` (root, build server, second checkout, after
  `tools/update-device-archive.sh`) moves a chroot copy of a v0.4.x image with one edited config
  file and one edited Handtop file onto the bridge (`HANDTOP_ARCHIVE_TREE`: a copy of the published
  archive), then updates it to the release being built. It runs every release: the bridge stays, but
  Debian's packages the move also installs keep changing. When the bridge is made or replaced: the real
  command on a freshly flashed card too.
- The first update after the move jumps from the bridge to the newest release: `tools/jump-test.sh
  <v0.6.3 image>` tests that jump, going back and forward again, every release.
