# Security

## Reporting a problem

Please report security problems **privately**, not in a public issue: on GitHub, open the repository's **Security** tab and choose **Report a vulnerability**. Include what you found, how to reproduce it, and which Handtop version (and DDR3 / DDR4 unit) you used.

## What to expect

Handtop is a small spare-time project. Reports are answered as soon as possible, and a fix goes into the next release, with a CHANGELOG line saying that it carries a security fix.

## How updates reach handhelds

Since v0.5.0, fixes reach a handheld through **Apps → Update**, without reflashing: Handtop's own packages and the pieces it builds (FFmpeg, the VA-API driver, the kernel modules for the installed kernel) come from Handtop's signed apt repository, and Debian's security updates come with them. Two exceptions:

- **The boot layer** (ROCKNIX's kernel, U-Boot, device trees, firmware) changes only with a new image. A release that needs one says so in the Update app.
- **Cards still on v0.4.0 or v0.4.1** first move onto updates with one command ([docs/migrate.md](docs/migrate.md)); older cards need a reflash.

What goes where: [docs/upstreams.md](docs/upstreams.md), "delivery".

What is tracked and how: [docs/upstreams.md](docs/upstreams.md) (pinned pieces, weekly drift check) and [docs/audits/](docs/audits/README.md) (codebase audits).
