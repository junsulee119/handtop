# Handtop's apt repository

Part of updates without reflashing (since v0.5.0): Handtop's packages are published as a signed apt repository on GitHub Pages, <https://junsulee119.github.io/handtop-apt>, from the separate repository [junsulee119/handtop-apt](https://github.com/junsulee119/handtop-apt). Every card from v0.5.0 on (and every migrated v0.4.x card) installs from it through Apps → Update.

## Layout

- Suites `trixie-stable` (released) and `trixie-testing` (pre-releases, fixes under test), component `main`, architectures `arm64` and `all`, `Origin: Handtop`, `Acquire-By-Hash: yes`.
- Each `Release` carries `Valid-Until` 30 days after signing; clients refuse it after that, so **the repository is re-signed at least monthly**, even when nothing changed.
- Built with aptly on the build server. A release is a snapshot; `trixie-testing` is published from it, and after the device test the **same snapshot** is switched to `trixie-stable`, so stable gets exactly the tested files.

## Signing key

- Primary key `EF04B02F6569FB6FC8EAF9C5F5962C429E9C69FF` ("Handtop archive signing key", ed25519, certify only, expires 2036-11-15). It exists only in the maintainer's offline backups (passphrase-protected, with its revocation certificate).
- Releases are signed with an ed25519 signing subkey that expires 2028-11-17. The build server holds only that subkey, in `~/.handtop-apt/gnupg` (`gpg -K` shows `sec#`). A new subkey has to be made with the primary key and shipped to devices (keyring package) well before then.
- Created 2026-11-18 with `tools/apt/key-ceremony.sh`: the primary key lived only in RAM (`/dev/shm`) until the backup was copied off and `key-ceremony-wipe.sh` removed it.
- The passphrase is the maintainer's; no script stores it. Signing asks for it once per run.
- **Trust boundary:** the signing subkey sits on the build server, so the archive is only as trustworthy as that machine. A compromised build server is outside what this design protects against.

## Scripts (`tools/apt/`, run on the build server)

| Script | What | Who |
|---|---|---|
| `repo.sh init` / `baseline` / `add` / `snapshot` / `publish <snapshot> <suite>` / `migrate` / `list` | aptly state in `~/.handtop-apt` (`aptly/`, `public/`, `manifests/`). Publishes unsigned; `migrate` stages this checkout's `handtop-migrate` and the public key in `public/migrate/`, also unsigned | Build operator |
| `sign.sh` | sets `Date` and `Valid-Until`, writes `InRelease` and `Release.gpg` for each suite, and signs a staged `migrate/handtop-migrate` (detached `.asc`); checks all of them | the signer (passphrase) |
| `export.sh [--with-migrate] [--nonempty SUITE]… <checkout>` | checks the signed tree with `verify-tree.py` (both suites, signatures, Release fields and at least 7 days of validity, every index and by-hash object, every pool package, nothing unlisted; `--with-migrate`: this checkout's `handtop-migrate`, signed), copies it into a `handtop-apt` checkout (links as files, `.nojekyll`, public key, README; `.gitattributes` kept) and checks the checkout again | the build operator |
| `client-test.sh <url> [SUITE packages.txt]` | `apt-get update` against the live URL with a throwaway state; fails on any signature or expiry error. With a suite and a build's `work/pkg/packages.txt`: every package downloaded from that suite alone at its exact version must be the tested bytes | after every push |
| `key-ceremony.sh`, `key-ceremony-wipe.sh` | one-time key creation | the signer |

## Publishing

On a server with an existing publication, run `tools/apt/repo.sh baseline` before the first add
with this version of the tool. It compares each suite's indexes with its aptly snapshot and reads
the matching SHA-256-verified packages from `public/pool/`. Use the same command to restore missing
or stale published manifests. Keep `manifests/` with the aptly database and the published tree in
backups. If the published bytes or indexes are damaged, restore them from a matching archive backup
before rebuilding baselines. For unpublished packages left in the local repo by the older tool,
include their exact `.deb` files in the next `add` so the whole set is validated.

1. `repo.sh add …`, `repo.sh snapshot <name>`, `repo.sh publish <name> trixie-testing`.
2. The signer runs `tools/apt/sign.sh` from the same checkout, on the build server.
3. Export into a `handtop-apt` checkout (`tools/apt/export.sh`), commit and push; GitHub Pages deploys.
4. `client-test.sh https://junsulee119.github.io/handtop-apt`.

`add` compares each package to the highest lower Debian version of the same package and architecture
in either published suite. List intentional drops in `build/pkg/removed-files.txt`, including paths
leaving a package in a split. A different package that takes ownership needs versioned `Breaks` and
`Replaces` covering the old owner. The batch is imported into `handtop-incoming` first, and only a
complete import can enter the release repository. Use the whole tested set from `work/pkg/packages.txt`.
`snapshot` and `publish` require a recorded package set with matching manifests. Snapshots retain
published versions from both suites. Publication retains the target suite's versions and all stable
versions. Use `repo.sh` for archive writes so validation and aptly operations hold the same lock.

The first publication of `handtop-profiles` (Architecture all) passes the predecessor check as a
new package name. Ownership and package-set checks still apply. Later versions are compared with
its published baseline. Keep the tested `handtop-profiles` deb in the batch with `handtop` and
`handtop-platform-h700`. The metapackage requires profiles at its own version, and the H700 deb
supplies the versioned virtual `handtop-platform` dependency.

The `handtop-apt` checkout has `.gitattributes` `* -text`: any line-ending conversion would break the signatures.

## Monthly re-sign

Steps 2–4 above, about five minutes. Start **7 days before** the deployed `Valid-Until` (check it in the live `dists/*/InRelease`), even without a new release.

Tested 2026-11-18: an empty repository signed with the real subkey passes the client test against the live Pages URL; a `Release` signed with an expiry in the past is refused (`is expired`).
