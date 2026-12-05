#!/usr/bin/env python3
"""Compare Handtop DOS images using sfdisk, debugfs, mtools and xz. No mounts needed.

--package-updates sets aside the files of packages Handtop doesn't build (Debian's, Tailscale's)
whose version changed between the two images: a rebuild picks up their updates (security fixes
included) and those files can't be explained path by path. They are listed under the package
and its two versions instead of failing. Handtop's own packages (handtop*, or a version with
"+handtop") and every file of a package whose version stayed the same are compared as usual."""

import argparse
from dataclasses import dataclass, fields, replace
from fnmatch import fnmatchcase
import hashlib
from itertools import islice
import json
import os
from pathlib import Path
import re
import signal
import stat
import subprocess
import sys
from tempfile import TemporaryDirectory


BOOTLOADER_START = 8 * 1024
BOOT_PREFIX = "/boot/firmware"
CHUNK_SIZE = 1024 * 1024
INODE_BATCH = 256
TOOL_TIMEOUT = 600

TOOL_ENV = {
    **os.environ,
    "LC_ALL": "C.UTF-8",
    "MTOOLSRC": "/dev/null",
    "MTOOLS_DOTTED_DIR": "1",
    "MTOOLS_DATE_STRING": "yyyy-mm-dd",
    "MTOOLS_TWENTY_FOUR_HOUR_CLOCK": "1",
}
EXT4_ROW = re.compile(
    rb" *(\d+) +([0-7]+) +\(\d+\) +(-?\d+) +(-?\d+) +(\d+) +"
    rb"\d{1,2}-[A-Za-z]{3}- *-?\d+ \d{2}:\d{2} (.+)"
)
FAT_ROW = re.compile(
    r"(\S+) +(<DIR>|\d+) +\d{4}-\d{2}-\d{2} +\d{1,2}:\d{2} (?: (.+))?"
)
FILE_TYPES = {
    stat.S_IFREG: "file",
    stat.S_IFDIR: "directory",
    stat.S_IFLNK: "symlink",
    stat.S_IFBLK: "block device",
    stat.S_IFCHR: "character device",
    stat.S_IFIFO: "FIFO",
    stat.S_IFSOCK: "socket",
}


class ImageError(RuntimeError):
    pass


@dataclass(frozen=True)
class Entry:
    type: str
    mode: str
    owner: str
    size: int
    sha256: str | None = None
    link_target: str | None = None


def run_tool(*args, cwd=None, input_data=None, stdout=subprocess.PIPE):
    try:
        result = subprocess.run(
            args, cwd=cwd, env=TOOL_ENV, input=input_data,
            stdin=subprocess.DEVNULL if input_data is None else None,
            stdout=stdout, stderr=subprocess.PIPE, timeout=TOOL_TIMEOUT,
        )
    except subprocess.TimeoutExpired as exc:
        raise ImageError(f"{args[0]} timed out after {TOOL_TIMEOUT}s") from exc
    diagnostics = result.stderr.decode("utf-8", errors="replace").splitlines()
    if args[0] == "debugfs":
        # A failed debugfs command can return zero, so check stderr after its version banner.
        diagnostics = [line for line in diagnostics if not re.match(r"^debugfs \d", line)]
    if result.returncode or diagnostics:
        raise ImageError(f"{args[0]}: {' '.join(diagnostics) or f'exit {result.returncode}'}")
    return result.stdout


def read_allow(path):
    rules = []
    with path.open(encoding="utf-8-sig") as file:
        for number, line in enumerate(file, 1):
            if not line.strip() or line.lstrip().startswith("#"):
                continue
            pattern, tab, reason = line.partition("\t")
            if not tab or not pattern.startswith("/") or not reason.strip():
                raise ImageError(f"{path}:{number}: expected /path/glob, a tab and a reason")
            rules.append((pattern, reason.strip()))
    return rules


def partitions(image):
    table = json.loads(run_tool("sfdisk", "--json", str(image)))["partitiontable"]
    if table["label"] != "dos" or table["unit"] != "sectors" or len(table["partitions"]) != 2:
        raise ImageError("expected a DOS image with two partitions")
    sector_size = table["sectorsize"]
    boot, root = sorted(
        (part["start"] * sector_size, part["size"] * sector_size)
        for part in table["partitions"]
    )
    if (
        boot[0] < BOOTLOADER_START or min(boot[1], root[1]) <= 0
        or boot[0] + boot[1] > root[0] or root[0] + root[1] > image.stat().st_size
    ):
        raise ImageError("partition offsets or sizes fall outside the image layout")
    return boot, root


def image_blocks(file, start, size):
    file.seek(start)
    while size:
        block = file.read(min(size, CHUNK_SIZE))
        if not block:
            raise ImageError("unexpected end of image")
        size -= len(block)
        yield block


def debugfs(scratch, commands):
    encoded = [command.encode("ascii") for command in commands]
    output = run_tool(
        "debugfs", "-f", "-", "root.ext4", cwd=scratch,
        input_data=b"\n".join(encoded) + b"\n",
    )
    # The command echo delimits listings. ls -l escapes newlines in filenames.
    sections = re.split(rb"^debugfs: ([^\n]+)\n", output, flags=re.MULTILINE)
    if sections[0] or sections[1::2] != encoded:
        raise ImageError("unexpected debugfs command output")
    return sections[2::2]


def batches(items):
    items = iter(items)
    while batch := list(islice(items, INODE_BATCH)):
        yield batch


def ext4_entries(scratch):
    paths = {"/": 2}
    entries = {}
    pending = [("/", 2)]
    while pending:
        children = []
        for batch in batches(pending):
            listings = debugfs(scratch, [f"ls -l <{inode}>" for _, inode in batch])
            for (parent, directory), listing in zip(batch, listings):
                found_directory = False
                for line in listing.strip(b"\n").splitlines():
                    # lost+found reserves directory records with inode zero.
                    if re.fullmatch(rb" +0 +0 \(0\) +0 +0 +0 +", line):
                        continue
                    match = EXT4_ROW.fullmatch(line)
                    if not match:
                        raise ImageError(f"unexpected debugfs listing for {parent!r}: {line!r}")
                    inode, mode, uid, gid, size, raw_name = match.groups()
                    name = os.fsdecode(re.sub(
                        rb"\\x([0-9a-fA-F]{2})",
                        lambda escaped: bytes.fromhex(escaped[1].decode("ascii")),
                        raw_name,
                    ))
                    inode, mode = int(inode), int(mode, 8)
                    kind = FILE_TYPES.get(stat.S_IFMT(mode))
                    if not kind or inode < 2 or "/" in name or "\0" in name:
                        raise ImageError(f"invalid inode in debugfs listing for {parent!r}")
                    # debugfs versions that print UID/GID with %d can show negative values.
                    owner = f"{int(uid) & 0xffffffff}:{int(gid) & 0xffffffff}"
                    entry = Entry(kind, f"{stat.S_IMODE(mode):04o}", owner, int(size))
                    if name == ".":
                        if inode != directory or kind != "directory":
                            raise ImageError(f"invalid directory inode for {parent!r}")
                        found_directory = True
                        entries[inode] = entry
                        continue
                    if name == "..":
                        continue
                    path = f"{parent.rstrip('/')}/{name}"
                    if path in paths or (kind == "directory" and inode in entries):
                        raise ImageError(f"repeated ext4 path or directory: {path!r}")
                    paths[path] = inode
                    entries[inode] = entry
                    if kind == "directory":
                        children.append((path, inode))
                if not found_directory:
                    raise ImageError(f"missing directory inode for {parent!r}")
        pending = children

    (scratch / "ext4-data").mkdir()
    payloads = [inode for inode, entry in entries.items() if entry.type in ("file", "symlink")]
    for batch in batches(payloads):
        commands = []
        for inode in batch:
            if entries[inode].type == "symlink":
                commands.append(f"rdump <{inode}> ext4-data")
            else:
                commands.append(f"dump <{inode}> ext4-data/<{inode}>")
        # Use one scratch name per inode. This avoids extracting image directory names or modes.
        debugfs(scratch, commands)
        for inode in batch:
            entry = entries[inode]
            data = scratch / "ext4-data" / f"<{inode}>"
            if data.lstat().st_size != entry.size:
                raise ImageError(f"ext4 inode {inode} has a different size after extraction")
            if entry.type == "symlink":
                entries[inode] = replace(entry, link_target=os.readlink(data))
            else:
                with data.open("rb") as file:
                    entries[inode] = replace(entry, sha256=hashlib.file_digest(file, "sha256").hexdigest())
            data.unlink()
    return {path: entries[inode] for path, inode in paths.items()}


def boot_entries(scratch):
    listing = run_tool("mdir", "-a", "-f", "-/", "-i", "boot.vfat", "::/", cwd=scratch)
    if not listing.strip():
        return {}
    sizes = {}
    directory = ""
    for line in listing.decode("utf-8").split("\n"):
        if line.startswith("Directory for ::/"):
            directory = line.removeprefix("Directory for ::").rstrip("/")
        elif match := FAT_ROW.fullmatch(line):
            short, size, long = match.groups()
            name = long or short
            if name not in (".", ".."):
                path = f"{directory}/{name}"
                if path in sizes:
                    raise ImageError(f"repeated FAT path: {path!r}")
                sizes[path] = size

    attrs = {}
    listing = run_tool("mattrib", "-/", "-i", "boot.vfat", "::/", cwd=scratch)
    for line in listing.decode("utf-8").split("\n"):
        if not line:
            continue
        flags, marker, path = line.partition("::")
        if not marker or not path.startswith("/"):
            raise ImageError(f"unexpected mattrib listing: {line!r}")
        if path == "/":
            continue
        if path in attrs or any(part in ("", ".", "..") for part in path[1:].split("/")):
            raise ImageError(f"invalid or repeated FAT path: {path!r}")
        attrs[path] = flags
    if sizes.keys() != attrs.keys():
        raise ImageError("the FAT size and attribute listings disagree")

    extracted = scratch / "fat-data"
    extracted.mkdir()
    run_tool("mcopy", "-s", "-n", "-i", "boot.vfat", "::/*", "fat-data/", cwd=scratch)
    entries = {}
    for path, size in sizes.items():
        # FAT has no Unix owners or permissions. Use the image's root ownership and
        # umask=0022 for vfat, with the write bit cleared for FAT read-only entries.
        mode = "0555" if "R" in attrs[path] else "0755"
        data = extracted / path[1:]
        if size == "<DIR>" and data.is_dir():
            entries[BOOT_PREFIX + path] = Entry("directory", mode, "0:0", 0)
        elif size != "<DIR>" and data.is_file() and data.stat().st_size == int(size):
            with data.open("rb") as file:
                digest = hashlib.file_digest(file, "sha256").hexdigest()
            entries[BOOT_PREFIX + path] = Entry("file", mode, "0:0", int(size), digest)
        else:
            raise ImageError(f"FAT file type or size differs after extraction: {path!r}")
    return entries


DPKG_STATUS = "/var/lib/dpkg/status"
DPKG_INFO = "/var/lib/dpkg/info/"


def read_packages(scratch, entries):
    """Installed packages {name: version} and the package owning each file {path: name}, from
    dpkg's status and file lists in the root file system ({} and {} without dpkg)."""
    if DPKG_STATUS not in entries:
        return {}, {}
    versions = {}
    status = debugfs(scratch, [f"cat {DPKG_STATUS}"])[0].decode("utf-8", errors="replace")
    for stanza in status.split("\n\n"):
        fields_ = dict(line.split(": ", 1) for line in stanza.splitlines() if ": " in line and line[0] != " ")
        if fields_.get("Status", "").endswith(" installed") and "Package" in fields_:
            versions[fields_["Package"]] = fields_.get("Version", "")
    lists = sorted(p for p in entries if p.startswith(DPKG_INFO) and p.endswith(".list")
                   and p.isascii() and " " not in p)
    owners = {}
    for batch in batches(lists):
        for path, listing in zip(batch, debugfs(scratch, [f"cat {p}" for p in batch])):
            package = path[len(DPKG_INFO):-len(".list")].split(":")[0]
            for line in listing.decode("utf-8", errors="replace").splitlines():
                if line.startswith("/"):
                    owners.setdefault(line, package)
    return versions, owners


def handtop_package(name, *versions):
    return name.startswith("handtop") or any("handtop" in (v or "") for v in versions)


def package_of(path, owners):
    if path.startswith(DPKG_INFO):
        return path[len(DPKG_INFO):].rsplit(".", 1)[0].split(":")[0]   # pkg[:arch].list / .md5sums …
    return owners.get(path)


def read_image(path, packages=False):
    path = path.resolve()
    if not path.is_file():
        raise ImageError(f"{path}: expected an image file")
    with TemporaryDirectory(prefix="handtop-image-diff-") as temp:
        scratch = Path(temp)
        image = path
        if path.suffix == ".xz":
            image = scratch / "image.img"
            with image.open("wb") as file:
                run_tool("xz", "-dc", "--", str(path), stdout=file)

        boot, root = partitions(image)
        size = boot[0] - BOOTLOADER_START
        digest = hashlib.sha256()
        with image.open("rb") as file:
            for block in image_blocks(file, BOOTLOADER_START, size):
                digest.update(block)
            for name, (offset, length) in (("boot.vfat", boot), ("root.ext4", root)):
                with (scratch / name).open("wb") as part:
                    for block in image_blocks(file, offset, length):
                        part.write(block)
        if image != path:
            image.unlink()
        ext4 = ext4_entries(scratch)
        return (
            {"ext4": ext4, "FAT": boot_entries(scratch)},
            Entry("bootloader area", "", "", size, digest.hexdigest()),
            read_packages(scratch, ext4) if packages else ({}, {}),
        )


def changes_between(old, new):
    changes = []
    for field in fields(Entry):
        before, after = getattr(old, field.name), getattr(new, field.name)
        if before == after:
            continue
        label = field.name.replace("_", " ")
        if field.name == "link_target":
            before, after = repr(before), repr(after)
        changes.append(f"{label} {before} -> {after}")
    return ", ".join(changes)


def report(old, new, rules, package_updates=False):
    old_parts, old_loader, (old_versions, old_owners) = old
    new_parts, new_loader, (new_versions, new_owners) = new
    groups = {"Added": [], "Removed": [], "Changed": []}
    updated = {}                                       # package -> files set aside

    def update_reason(path):
        name = package_of(path, new_owners) or package_of(path, old_owners)
        before, after = old_versions.get(name), new_versions.get(name)
        if not name or before is None or after is None or before == after or handtop_package(name, before, after):
            return None
        updated[name] = updated.get(name, 0) + 1
        return f"package update: {name} {before} -> {after}"
    for partition, old_entries in old_parts.items():
        new_entries = new_parts[partition]
        for path in sorted(old_entries.keys() | new_entries.keys()):
            before, after = old_entries.get(path), new_entries.get(path)
            if before == after:
                continue
            group, detail = "Changed", ""
            if before is None:
                group = "Added"
            elif after is None:
                group = "Removed"
            else:
                detail = changes_between(before, after)
            reason = next((reason for glob, reason in rules if fnmatchcase(path, glob)), None)
            mark = "allowed"
            if reason is None and package_updates and partition == "ext4":
                reason = update_reason(path)
                mark = "update"
            shown = path if path.isprintable() else repr(path)
            groups[group].append((f"{shown} ({partition})", detail, reason, mark))
    if old_loader != new_loader:
        groups["Changed"].append((
            "bootloader area (8 KiB to first partition)",
            changes_between(old_loader, new_loader), None, "allowed",
        ))

    failed = False
    for group, rows in groups.items():
        print(f"{group} ({len(rows)})")
        for path, detail, reason, kind in rows:
            mark = kind if reason else "unallowed"
            print(f"  [{mark}] {path}")
            if detail:
                print(f"    {detail}")
            if reason:
                print(f"    {reason}")
            else:
                failed = True
    if package_updates:
        print(f"Package updates, not Handtop's ({len(updated)})")
        for name in sorted(updated):
            print(f"  {name} {old_versions[name]} -> {new_versions[name]} ({updated[name]} files)")
    return int(failed)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("old", type=Path)
    parser.add_argument("new", type=Path)
    parser.add_argument("--allow", required=True, type=Path, help="path globs with tab-separated reasons")
    parser.add_argument("--package-updates", action="store_true",
                        help="set aside files of non-Handtop packages whose version changed")
    args = parser.parse_args()
    try:
        rules = read_allow(args.allow)
        images = []
        for path in (args.old, args.new):
            try:
                images.append(read_image(path, args.package_updates))
            except (ImageError, OSError, ValueError, KeyError) as exc:
                raise ImageError(f"{path}: {exc}") from exc
        return report(*images, rules, args.package_updates)
    except (ImageError, OSError, UnicodeError) as exc:
        print(f"image-diff: {exc}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("image-diff: interrupted", file=sys.stderr)
        return 2


def interrupt(_signal, _frame):
    raise KeyboardInterrupt


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, interrupt)
    sys.exit(main())
