# Handtop's apt repository

Apps → Update uses a signed apt archive. At the v0.6.3 transition, two addresses serve different generations of cards.

| Site | Pages repository | Suites after promotion |
|---|---|---|
| [Official](https://apt.handtop.org) | [Handtop/handtop-apt](https://github.com/Handtop/handtop-apt) | Stable and Testing advance. The bridge stays fixed. |
| [Legacy](https://junsulee119.github.io/handtop-apt) | [junsulee119/handtop-apt](https://github.com/junsulee119/handtop-apt) | Stable and Testing stop at v0.6.3. There is no bridge suite here. |

Stock v0.5.0 through v0.6.2 cards get v0.6.3 from the original address. The keyring moves stock Stable to official. Check again in Update after installation. Historical migration commands still fetch the signed installer at the original address. The installer uses the official bridge.

## Layout

- The component is `main` for `arm64` and `all`. Each suite has `Origin: Handtop` and `Acquire-By-Hash: yes`. Both sites retain old packages in their indexes and pools for rollback.
- One aptly database publishes to `public/`. A release goes to `trixie-testing` first. After automated and device checks, promote the same snapshot to `trixie-stable`.
- At cutover `repo.sh freeze` makes an independent `legacy/` copy of the signed Stable, Testing, pool and migration files. It requires all three official suites on the accepted v0.6.3 snapshot, including v0.6.2 history. It records the snapshot, four uncompressed `Packages` SHA-256 hashes, script hash and a digest of the immutable files in `build/pkg/legacy.txt`. This includes the contents of `Release` apart from dates, plus older by-hash objects. A retry cannot overwrite an existing copy or replace a different record.
- Keep both records in source and back up both trees. Only the dated metadata and signatures may change on legacy. No aptly publication targets it.

## The bridge

`trixie-bridge` is the fixed release v0.4.x cards move to ([migration](migrate.md)): v0.6.3's snapshot, published once at v0.6.3's promotion and then kept as it is. A migration therefore always installs the same Handtop packages, and the migrated card follows `trixie-stable` from its first update on.

- `repo.sh publish <snapshot> trixie-bridge` takes only packages already published in `trixie-stable`, stages this checkout's `handtop-migrate` and the public key in `public/migrate/`, and writes the record `build/pkg/bridge.txt`: the snapshot, the SHA-256 of the bridge's two uncompressed `Packages` indexes and of `handtop-migrate`. The record is committed; from then on the script and the bridge change together or not at all.
- `publish` never switches the bridge. `repo.sh bridge-replace <snapshot>` does (same rules, new record), and the bridge is then tested again in full, on hardware too. The script carries the archive key. Move the bridge to the release that ships the next signing subkey before the current one expires.
- A replacement is its own step, at the stable step of the release the bridge moves to. A new `handtop-migrate` stays on its own branch until then (no package contains it, so no build needs it): CI and every official export keep checking the published pair against the committed record. Apply it to the release checkout, run `repo.sh bridge-replace <snapshot>` there, and commit the script and the new record together.
- Once the bridge exists, `repo.sh migrate` stages only its recorded script. A later bridge replacement leaves the frozen legacy installer in place. Plan legacy key rollover and bridge replacement before the signing subkey expires.
- `sign.sh` re-signs the bridge with the other suites; only its `Date`, `Valid-Until` and signatures change.
- Every `official current` export requires the bridge record, its two indexes and the matching signed script. Legacy checks only its own record, even when the checkout contains both.

## Signing key

- Primary key `EF04B02F6569FB6FC8EAF9C5F5962C429E9C69FF` ("Handtop archive signing key", ed25519, certify only, expires 2036-11-15). It exists only in the maintainer's offline backups (passphrase-protected, with its revocation certificate).
- Releases are signed with an ed25519 signing subkey that expires 2028-11-17. The build server holds only that subkey, in `~/.handtop-apt/gnupg` (`gpg -K` shows `sec#`). A new subkey has to be made with the primary key and shipped to devices (keyring package) well before then.
- Created 2026-11-18 with `tools/apt/key-ceremony.sh`: the primary key lived only in RAM (`/dev/shm`) until the backup was copied off and `key-ceremony-wipe.sh` removed it.
- The passphrase is the maintainer's; no script stores it. Signing asks for it once per run.
- **Trust boundary:** the signing subkey sits on the build server, so the archive is only as trustworthy as that machine. A compromised build server is outside what this design protects against.

## Delivery through the Worker

The [Worker](../apt-worker/) lives with the source. In `apt-worker/`, run `node --test worker.test.mjs` before deploying with `npx wrangler deploy`. Its [Custom Domain](https://developers.cloudflare.com/workers/configuration/routing/custom-domains/) is `apt.handtop.org`. Leave both Pages sites on their default HTTPS hosts with no CNAME. An [organization Pages custom domain](https://docs.github.com/en/pages/configuring-a-custom-domain-for-your-github-pages-site/about-custom-domains-and-github-pages) can also change project-site routing.

The Worker maps archive paths to `https://handtop.github.io/handtop-apt`, keeps package-name escaping, forwards GET, HEAD, ranges and validators, drops credentials and query strings, and [requests uncached responses](https://developers.cloudflare.com/workers/runtime-apis/fetch/). Upstream redirects return 502. A 304 is a conditional response and passes through. Every official publication and renewal check fetches each upstream `InRelease` directly as well as through the Worker. Stop on a redirect, stale bytes or a TLS failure and check Pages routing before proceeding.

## Publishing

Run the scripts in `tools/apt/` on the signing host as a normal user from the reviewed source checkout. State lives under `HANDTOP_APT_HOME` (default `~/.handtop-apt`). Keep two dedicated Pages clones on `main`. In the examples, `O` and `L` are the official and legacy checkout paths. Set `M62` and `M63` to the published v0.6.2 package manifest and the tested v0.6.3 `work/pkg/packages.txt`. Keep the latter as the v0.6.3 release manifest.

On a server with an existing publication, run `tools/apt/repo.sh baseline` before the first add
with this version of the tool. It compares each suite's indexes with its aptly snapshot and reads
the matching SHA-256-verified packages from `public/pool/`. Use the same command to restore missing
or stale published manifests. Keep `manifests/` with the aptly database and the published tree in
backups. If the published bytes or indexes are damaged, restore them from a matching archive backup
before rebuilding baselines. For unpublished packages left in the local repo by the older tool,
include their exact `.deb` files in the next `add` so the whole set is validated.

`add` compares each package to the highest lower Debian version of the same package and architecture
in any published suite. List intentional drops in `build/pkg/removed-files.txt`, including paths
leaving a package in a split. A different package that takes ownership needs versioned `Breaks` and
`Replaces` covering the old owner. The batch is imported into `handtop-incoming` first, and only a
complete import can enter the release repository. Use the whole tested set from `work/pkg/packages.txt`.
`snapshot` and `publish` require a recorded package set with matching manifests. Snapshots retain
published versions from every suite. Publication retains the target suite's versions and all stable
versions (the bridge: only packages already in stable). Use `repo.sh` for archive writes so validation and aptly operations hold the same lock.

The first publication of `handtop-profiles` (Architecture all) passes the predecessor check as a
new package name. Ownership and package-set checks still apply. Later versions are compared with
its published baseline. Keep the tested `handtop-profiles` deb in the batch with `handtop` and
`handtop-platform-h700`. The metapackage requires profiles at its own version, and the H700 deb
supplies the versioned virtual `handtop-platform` dependency.

### Export and client checks

`export.sh ROLE STAGE CHECKOUT` replaces the contents of a dedicated checkout with `rsync --delete`. It checks the root, branch and both fetch and push URLs of `origin` first. It keeps `.git` and `.gitattributes` (`* -text` prevents line-ending conversion), creates `.nojekyll`, the README and public key, and verifies the tree before and after copying. Keep Worker code out of both destinations.

Keep GitHub credentials on the PC. For each publication, transfer the verified binary diff to the matching PC clone at the same base, review the staged changes and compare `git write-tree` with the server's export tree ID. Stop on any mismatch. Commit and push only from the PC.

`client-test.sh ROLE STAGE STABLE TESTING [BRIDGE]` takes **one manifest per suite in that order**. Each check starts with the verified signing-host tree. It compares deployed metadata, strong by-hash indexes, all pool files including rollback versions, both public key paths and the signed migration files. It uses a fresh APT state with the card's pins for each suite and checks every listed candidate, download hash and architecture. The official probe also checks HEAD, a byte range, a conditional request and a missing path. Allow for Pages propagation. Retry stale responses before moving on.

| Role and stage | Local tree | Expected suites and records |
|---|---|---|
| `official seed` | `public/` | Stable and Testing on v0.6.2, previous signed installer |
| `official testing` or `legacy testing` | `public/` | Stable on v0.6.2, Testing on v0.6.3, previous signed installer |
| `official current` | `public/` | Stable, Testing and `trixie-bridge` with `bridge.txt` |
| `legacy current` | `legacy/` | Only Stable and Testing with `legacy.txt` |

### One-time transition

Run the following from `tools/apt/`. At each publication comment, publish the indicated export from the PC and wait for Pages. Proceed only when the following client check passes.

```bash
# Seed from the existing signed archive. Keep the original site serving throughout.
./export.sh official seed "$O"
# Publish O, enable Pages from main at / and deploy the Worker.
./client-test.sh official seed "$M62" "$M62"
```

Require **25 candidates and matching downloads per suite** using `handtop-v0.6.2-packages.txt`. The seed check pins its published SHA-256. Also require the release build and checks before Testing. Add only new packages, reusing any already published FFmpeg bytes. Leave the previous signed installer in place throughout Testing.

```bash
./repo.sh snapshot v0.6.3
./repo.sh publish v0.6.3 trixie-testing
./sign.sh
./export.sh official testing "$O"
# Publish O.
./client-test.sh official testing "$M62" "$M63"
./export.sh legacy testing "$L"
# Publish L.
./client-test.sh legacy testing "$M62" "$M63"
```

Wait for all transition and device checks before promotion.

```bash
./repo.sh publish v0.6.3 trixie-stable
./repo.sh publish v0.6.3 trixie-bridge
./sign.sh
./export.sh official current "$O"
# Publish O and verify the bridge through the public address first.
./client-test.sh official current "$M63" "$M63" "$M63"
./repo.sh freeze
./export.sh legacy current "$L"
# Publish L.
./client-test.sh legacy current "$M63" "$M63"
```

Confirm that the legacy Pages tree has no bridge suite. Commit both generated records to source after verification. Leave the release tag on the built commit.

### Later releases

Use `repo.sh add` and `snapshot`, publish Testing, sign with `sign.sh`, and export only `official current`. After the push run `client-test.sh official current "$STABLE" "$TESTING" "$BRIDGE"` with the respective release manifests. On promotion repeat for Stable with the tested snapshot and updated Stable manifest. Keep the bridge manifest fixed until a deliberate replacement.

## Monthly re-sign

Renew **seven days before the earliest live Valid-Until across both sites**. Both sites get 30 days. Use the earlier of the two next-renewal times printed by the live checks, including after a release that renewed only official.

```bash
./sign.sh renew "$O" "$L"
# Transfer both exports and check their tree IDs on the PC. Publish official first.
./client-test.sh official current "$STABLE" "$TESTING" "$BRIDGE"
# After official passes, publish legacy from the PC.
./client-test.sh legacy current "$M63" "$M63"
```

The signer reads the passphrase once. It preflights both checkouts and both records, allows an overdue renewal of otherwise valid signed trees, signs the five suites, then verifies and exports both trees. It prints the destination and Git tree ID for each site using temporary indexes, leaving both checkout indexes unchanged. The normal export requires at least seven days of validity, valid signatures, every listed package and matching indexes.

If interrupted, keep serving the last verified publication. For a partial copy rerun `export.sh` for that destination and stage. For an interrupted push retry just that push. Keep the same signed bytes. If signing was interrupted between writes to a suite, restore the matching `Release`, `Release.gpg` and `InRelease` together from its last verified backup before repeating a joint renewal. Restore damaged frozen data from backup and verify against the committed record. Never switch a suite backwards or recreate legacy from a newer snapshot.

Run `bash tools/apt/repo-test.sh` from the source root to rehearse with temporary archive homes, disposable keys, local checkouts and file-based APT sources. The separate Worker and probe tests run in CI.
