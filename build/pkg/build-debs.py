#!/usr/bin/env python3
"""Build Handtop's own packages from a finished root filesystem (project doc update-system.md, step 2).

Every file classes.txt assigns to a package, plus that package's diversions (diversions.txt), is
copied out of <rootfs> into a package tree and built with dpkg-deb. So a package carries exactly
the bytes the image build produced, and installing it back into the image changes no file.

    sudo python3 build/pkg/build-debs.py <rootfs> <outdir> <version> [package ...]

Packages built by default: handtop-core, handtop-desktop, handtop-keyring, handtop-profiles and
handtop-video (the VA driver; it depends on the exact FFmpeg packages of the same build, version in
HANDTOP_FFMPEG_VERSION). FFmpeg itself is packaged under Debian's names by build-ffmpeg-debs.py (04c).
Writes <outdir>/<name>_<version>_<architecture>.deb and a manifest.
"""
import fnmatch
import hashlib
import os
import shutil
import stat
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
TOP = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, HERE)
import importlib.util  # noqa: E402

_spec = importlib.util.spec_from_file_location("audit", os.path.join(HERE, "audit-unowned.py"))
audit = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(audit)

MAINTAINER = "Handtop <https://github.com/junsulee119/handtop>"
DESCRIPTIONS = {
    "handtop-core": ("Handtop: input daemon, Controls, system services and helpers",
                     "Hardware-facing part of Handtop for H700 handhelds: the input daemon and its\n"
                     " Controls app, hardware set-up, panel and Bluetooth checks, External Controller\n"
                     " services, session scripts, udev rules, sudoers and polkit rules."),
    "handtop-desktop": ("Handtop: desktop look, themes and apps",
                        "The Handtop desktop: labwc, Waybar, drawer and power-menu configuration, the theme\n"
                        " system and nine built-in themes, icons and cursors, the media apps, the\n"
                        " volume and brightness bar, the boot screen and nwg-drawer."),
    "handtop-video": ("Handtop: hardware video decoding",
                      "The VA-API driver for Allwinner's video engine (v4l2-request) and the exact\n"
                      " FFmpeg build with the V4L2 request API decoders that Handtop was tested with."),
    "handtop-profiles": ("Handtop: platform and model profiles",
                         "Platform and model descriptions for Handtop handhelds, with the Python\n"
                         " profile reader and command-line interface."),
    "handtop-keyring": ("Handtop: archive key, package source and FFmpeg pin",
                        "The public key Handtop's package archive is signed with, the source entry for\n"
                        " https://junsulee119.github.io/handtop-apt and the pin that keeps Handtop's FFmpeg\n"
                        " build (and Handtop's packages) ahead of Debian's."),
}
LISTS = {"handtop-core": "base.list", "handtop-desktop": "desktop.list"}
FFMPEG_FAMILY = ("libavcodec61", "libavdevice61", "libavfilter10", "libavformat61", "libavutil59",
                 "libpostproc58", "libswresample5", "libswscale8", "ffmpeg")


def list_depends(name):
    if name == "handtop-keyring":
        return []
    if name == "handtop-profiles":
        return ["python3 (>= 3.11)"]
    if name == "handtop-video":
        ffv = os.environ.get("HANDTOP_FFMPEG_VERSION")
        if not ffv:
            raise SystemExit("HANDTOP_FFMPEG_VERSION is not set (build/config.sh FFMPEG_HANDTOP_VERSION)")
        return ["libva2"] + ["%s (= %s)" % (p, ffv) for p in FFMPEG_FAMILY]
    deps = []
    path = os.path.join(TOP, "build", "packages", LISTS[name])
    with open(path) as f:
        for line in f:
            word = line.split("#", 1)[0].split()
            if word:
                deps.append(word[0])
    return deps


def units():
    out = {}
    with open(os.path.join(HERE, "units.txt")) as f:
        for line in f:
            w = line.split("#", 1)[0].split()
            if w:
                out[w[0]] = w[1]
    return out


def collect(root):
    """{package: [paths]} for every unowned file classes.txt gives to a Handtop package."""
    owned = audit.owned_paths(root, ignore_prefix="handtop-")   # a reused rootfs has them already
    rules = audit.classes()
    files = {}
    for dp, dns, fns in os.walk(root):
        rel = dp[len(root):] or "/"
        if rel.startswith(audit.SKIP):
            dns[:] = []
            continue
        for name in fns + [d for d in dns if os.path.islink(os.path.join(dp, d))]:
            p = rel.rstrip("/") + "/" + name
            if p in owned or name.endswith(".pyc") or "/__pycache__/" in p + "/":
                continue
            cls = next((c for c, pat, _ in rules if fnmatch.fnmatchcase(p, pat)), None)
            if cls is None:
                raise SystemExit("unclassified file %s: run audit-unowned.py" % p)
            files.setdefault(cls, []).append(p)
    for path, pkg in audit.diversions().items():
        files.setdefault(pkg, []).append(path)
    return files


def required_match(path, pattern):
    # A nested file must not count toward the minimum for its parent directory.
    parts, patterns = path.split("/"), pattern.split("/")
    return len(parts) == len(patterns) and all(fnmatch.fnmatchcase(p, pat)
                                               for p, pat in zip(parts, patterns))


def script(body):
    return "#!/bin/sh\nset -e\n" + body


# Diversions of Debian's config files (diversions.txt; review 2026-11-19 #8). Added with --no-rename:
# the file on disk stays where it is, so dpkg compares it with ours like any conffile. Before that,
# Debian's copy is saved as <path>.debian if it is still as Debian shipped it (its md5 in dpkg's
# status), so Debian's later versions of it update that copy normally. Removing the Handtop package
# keeps its config files, as dpkg does for any package, so the diversion stays too; purging deletes
# ours and puts Debian's back. Without a saved copy (a card whose file was Handtop's before the
# packages came), Debian's updates arrive as <path>.debian.dpkg-dist: the next Handtop version
# adopts that file; otherwise purging says how to get Debian's back.
DIVERT_LIB = r"""# dpkg gives the new preinst and postrm the same temporary control directory.
# It skips dotfiles when installing control files and clears the directory for each unpack.
created="${0%/*}/.handtop-diversions"
debian_md5() {  # the md5 dpkg recorded for file $1 of Debian package $2
    dpkg-query -W -f='${Conffiles}\n' "$2" 2>/dev/null | awk -v p="$1" '$1 == p { print $2; exit }'
}
ours() {
    [ "$2" = "$PKG" ] && [ "$(dpkg-divert --truename "$1")" = "$1.debian" ]
}
"""

DIVERT_PRE = r"""    diverter=$(dpkg-divert --listpackage "$p")
    if [ -z "$diverter" ]; then
        if [ -f "$p" ] && [ ! -e "$p.debian" ] && [ "$(md5sum < "$p" | cut -d' ' -f1)" = "$(debian_md5 "$p" "$o")" ]; then
            cp -p "$p" "$p.debian.tmp"
            sync "$p.debian.tmp"
            mv "$p.debian.tmp" "$p.debian"
            sync "${p%/*}"
        fi
        if [ "$1" = install ]; then
            printf '%s\n' "$p" >> "$created"
        fi
        dpkg-divert --package "$PKG" --add --no-rename --divert "$p.debian" "$p" >/dev/null
    elif ! ours "$p" "$diverter"; then
        echo "$PKG: unexpected diversion for $p (expected $p.debian by $PKG)" >&2
        exit 1
    elif [ ! -e "$p.debian" ] && [ -f "$p.debian.dpkg-dist" ]; then
        mv "$p.debian.dpkg-dist" "$p.debian"
    fi
"""

# On purge dpkg has deleted our copy. On abort-install, undo only diversions this preinst added.
# The live file can still be Debian's (or the user's), so a saved copy identical to it goes.
DIVERT_POST = r"""    if { [ "$1" != abort-install ] || grep -Fxq "$p" "$created" 2>/dev/null; } &&
       ours "$p" "$(dpkg-divert --listpackage "$p")"; then
        if [ -f "$p" ] && [ -f "$p.debian" ] && cmp -s "$p" "$p.debian"; then rm -f "$p.debian"; fi
        if [ -e "$p" ] && [ -e "$p.debian" ]; then mv "$p" "$p.handtop"; echo "$PKG: kept $p as $p.handtop"; fi
        if [ -e "$p.debian" ]; then
            dpkg-divert --package "$PKG" --rename --remove "$p" >/dev/null
        else
            dpkg-divert --package "$PKG" --no-rename --remove "$p" >/dev/null
            [ -e "$p" ] || [ "$1" = abort-install ] ||
                echo "$PKG: $p is missing; Debian's copy: apt-get install --reinstall -o Dpkg::Options::=--force-confmiss $o"
        fi
    fi
"""


def divert_script(pkg, divs, actions, part):
    body = "PKG=%s\n%scase \"$1\" in %s)\n" % (pkg, DIVERT_LIB, actions)
    for p, owner in divs:
        body += "    p='%s'; o='%s'\n%s" % (p, owner, part)
    return body + "    ;;\nesac\n"


# Groups the desktop user (uid 1000, made by the image build with the groups in
# build/05-configure-base.sh) joins once, so cards made before a group was added get it by update.
# Recorded in the units ledger as group:<name>, so a user who later leaves a group stays out.
USER_GROUPS = {
    "handtop-desktop": ["systemd-journal"],   # the Reporter reads this boot's system and kernel log
}


def maintainer_scripts(pkg, paths, unit_policy):
    owners = audit.diversion_owners()
    divs = [(p, owners[p]) for p, k in audit.diversions().items() if k == pkg]
    out = {}
    if divs:
        out["preinst"] = script(divert_script(pkg, divs, "install|upgrade", DIVERT_PRE))
        out["postrm"] = script(divert_script(pkg, divs, "purge|abort-install|disappear", DIVERT_POST))
    mine = [u for u, pol in unit_policy.items() if pol == "enable" and "/etc/systemd/system/" + u in paths]
    user = [u for u, pol in unit_policy.items() if pol == "enable-user" and "/etc/systemd/user/" + u in paths]
    sudoers = [p for p in paths if p.startswith("/etc/sudoers.d/")]
    body = 'if [ "$1" = configure ]; then\n'
    for s in sudoers:
        body += "    visudo -cf '%s' >/dev/null\n" % s
    if mine:
        # Enable each unit once: on a fresh install, or the first time a version brings it.
        # Units the user disabled later stay disabled. Never start, stop or restart anything:
        # hardware owners must not be restarted behind their back (docs/hardware-safety.md).
        body += "    mkdir -p /var/lib/handtop\n    seen=/var/lib/handtop/units-enabled\n    touch \"$seen\"\n"
        body += "    for u in %s; do\n" % " ".join(mine)
        body += '        grep -qx "$u" "$seen" && continue\n'
        # Remembered only when enabling worked, so a failure is retried by the next version.
        body += '        if systemctl enable "$u" >/dev/null 2>&1; then echo "$u" >> "$seen"; '
        body += 'else echo "handtop: could not enable $u (tried again by the next update)" >&2; fi\n    done\n'
    if user:
        # The same once-only rule for user units, enabled for every user (systemctl --global);
        # recorded as user:<unit> so a system unit of the same name stays separate.
        body += "    mkdir -p /var/lib/handtop\n    seen=/var/lib/handtop/units-enabled\n    touch \"$seen\"\n"
        body += "    for u in %s; do\n" % " ".join(user)
        body += '        grep -qx "user:$u" "$seen" && continue\n'
        body += '        if systemctl --global enable "$u" >/dev/null 2>&1; then echo "user:$u" >> "$seen"; '
        body += 'else echo "handtop: could not enable user unit $u (tried again by the next update)" >&2; fi\n    done\n'
    if USER_GROUPS.get(pkg):
        body += "    user=$(getent passwd 1000 | cut -d: -f1)\n"
        body += '    if [ -n "$user" ]; then\n'
        body += "        mkdir -p /var/lib/handtop\n        seen=/var/lib/handtop/units-enabled\n        touch \"$seen\"\n"
        body += "        for g in %s; do\n" % " ".join(USER_GROUPS[pkg])
        body += '            grep -qx "group:$g" "$seen" && continue\n'
        body += '            if getent group "$g" >/dev/null && usermod -aG "$g" "$user"; then echo "group:$g" >> "$seen"; '
        body += 'else echo "handtop: could not add $user to $g (tried again by the next update)" >&2; fi\n'
        body += "        done\n    fi\n"
    if any(p.startswith("/etc/systemd/") for p in paths):
        body += "    [ -d /run/systemd/system ] && systemctl daemon-reload || true\n"
    if any(p.startswith("/etc/udev/") for p in paths):
        body += "    [ -d /run/udev ] && udevadm control --reload || true\n"
    if any(p.startswith("/usr/local/share/applications/") for p in paths):
        body += "    command -v update-desktop-database >/dev/null && update-desktop-database -q /usr/local/share/applications || true\n"
    body += "    :\nfi\n"
    out["postinst"] = script(body)
    return out


def build(root, outdir, version, pkg, paths, unit_policy):
    tree = os.path.join(outdir, "tree", pkg)
    if os.path.exists(tree):
        shutil.rmtree(tree)
    os.makedirs(os.path.join(tree, "DEBIAN"))
    conffiles, md5, size = [], [], 0
    for p in sorted(paths):
        src = root + p
        dst = tree + p
        os.makedirs(os.path.dirname(dst), mode=0o755, exist_ok=True)
        st = os.lstat(src)
        if st.st_uid != 0 or st.st_gid != 0:
            raise SystemExit("%s is not owned by root:root in the rootfs" % p)
        if stat.S_ISLNK(st.st_mode):
            os.symlink(os.readlink(src), dst)
            continue
        if not stat.S_ISREG(st.st_mode):
            raise SystemExit("%s is not a regular file or link" % p)
        shutil.copyfile(src, dst)
        os.chmod(dst, stat.S_IMODE(st.st_mode))
        size += st.st_size
        with open(src, "rb") as f:
            md5.append("%s  %s" % (hashlib.md5(f.read()).hexdigest(), p.lstrip("/")))
        if p.startswith("/etc/"):
            conffiles.append(p)
    for dp, dns, _ in os.walk(tree):
        for d in dns:
            os.chmod(os.path.join(dp, d), 0o755)
    deps = list_depends(pkg)
    if pkg == "handtop-desktop":
        deps.insert(0, "handtop-core (= %s)" % version)
    short, long_ = DESCRIPTIONS[pkg]
    arch = "all" if pkg == "handtop-profiles" else "arm64"
    control = ("Package: %s\nVersion: %s\nArchitecture: %s\nMaintainer: %s\nSection: misc\n"
               "Priority: optional\nInstalled-Size: %d\n%sHomepage: https://github.com/junsulee119/handtop\n"
               "Description: %s\n %s\n") % (pkg, version, arch, MAINTAINER, size // 1024 + 1,
                                            ("Depends: %s\n" % ", ".join(deps)) if deps else "", short, long_)
    d = os.path.join(tree, "DEBIAN")
    with open(os.path.join(d, "control"), "w") as f:
        f.write(control)
    with open(os.path.join(d, "md5sums"), "w") as f:
        f.write("\n".join(md5) + "\n")
    if conffiles:
        with open(os.path.join(d, "conffiles"), "w") as f:
            f.write("\n".join(conffiles) + "\n")
    for name, body in maintainer_scripts(pkg, paths, unit_policy).items():
        with open(os.path.join(d, name), "w") as f:
            f.write(body)
        os.chmod(os.path.join(d, name), 0o755)
    deb = os.path.join(outdir, "%s_%s_%s.deb" % (pkg, version, arch))
    subprocess.run(["dpkg-deb", "--root-owner-group", "-Zxz", "--build", tree, deb], check=True,
                   stdout=subprocess.DEVNULL, timeout=600)
    with open(os.path.join(outdir, "%s.manifest" % pkg), "w") as f:
        f.write("\n".join(sorted(paths)) + "\n")
    print("%s: %d files, %d conffiles, %d diversions -> %s" % (
        pkg, len(paths), len(conffiles), sum(1 for p, k in audit.diversions().items() if k == pkg), deb))


def main():
    if len(sys.argv) < 4:
        raise SystemExit(__doc__)
    root, outdir, version = sys.argv[1].rstrip("/"), sys.argv[2], sys.argv[3]
    want = sys.argv[4:] or list(DESCRIPTIONS)
    # Every tracked overlay file a package gets must be in it: an empty or partial package would
    # make dpkg delete the missing files from the card on upgrade.
    result = subprocess.run(["git", "-C", TOP, "ls-files", "-z", "--", "overlay/"],
                            stdout=subprocess.PIPE, timeout=60)
    if result.returncode or not result.stdout:
        raise SystemExit("build-debs: git found no tracked overlay paths: build from a Handtop checkout")
    files = collect(root)
    rules, divs = audit.classes(), audit.diversions()
    for f in result.stdout.rstrip(b"\0").split(b"\0"):
        p = os.fsdecode(f)[len("overlay"):]
        pkg = divs.get(p) or next((c for c, pat, _ in rules if fnmatch.fnmatchcase(p, pat)), None)
        if pkg in want and p not in files.get(pkg, []):
            raise SystemExit("%s would lack %s (from overlay/): refusing to build it" % (pkg, p))
    # No empty package, and the files other build steps generate must be there (required.txt).
    short = []
    for pkg in want:
        if not files.get(pkg):
            short.append("%s would be empty" % pkg)
    with open(os.path.join(HERE, "required.txt")) as f:
        for line in f:
            parts = line.split("#", 1)[0].split()
            if len(parts) < 2 or parts[0] not in want:
                continue
            need = int(parts[2]) if len(parts) > 2 else 1
            have = sum(1 for p in files.get(parts[0], []) if required_match(p, parts[1]))
            if have < need:
                short.append("%s has %d file(s) matching %s, needs %d" % (parts[0], have, parts[1], need))
    if short:
        raise SystemExit("refusing to build packages missing generated files (an earlier step failed?):\n  "
                         + "\n  ".join(short))
    os.makedirs(outdir, exist_ok=True)
    unit_policy = units()
    for pkg in want:
        build(root, outdir, version, pkg, files.get(pkg, []), unit_policy)


if __name__ == "__main__":
    main()
