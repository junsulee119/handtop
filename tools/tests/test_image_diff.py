"""End-to-end fixtures built with the same partition tools as build/10-image.sh."""

import os
from pathlib import Path
import shutil
import subprocess
import sys

import pytest


TOOL = Path(__file__).resolve().parents[1] / "image-diff.py"
SECTOR = 512
BOOT_START = 1024 * 1024
BOOT_SIZE = 36 * 1024 * 1024
ROOT_START = BOOT_START + BOOT_SIZE
ROOT_SIZE = 8 * 1024 * 1024


def run(*args, **kwargs):
    return subprocess.run(args, check=True, capture_output=True, timeout=60, **kwargs)


def make_image(directory, new, packages=False):
    root = directory / "root"
    boot = directory / "boot"
    root.mkdir(parents=True)
    (boot / "ExtLinux").mkdir(parents=True)

    (root / "added" if new else root / "removed").write_text("only in one image\n")
    (root / "contents").write_text("longer contents\n" if new else "old\n")
    (root / "mode").write_text("read without taking on the image's permissions\n")
    (root / "mode").chmod(0o600)
    (root / "owner").write_text("same owner test data\n")
    (root / "link").symlink_to("new-target" if new else "old-target")
    (root / "long link").symlink_to("/missing/" + "x" * 80 + ("b" if new else "a"))
    (root / "allowed").mkdir()
    (root / "allowed" / "file").write_text("new\n" if new else "old\n")
    if new:
        (root / "type").mkdir()
    else:
        (root / "type").write_text("")
    if packages:
        dpkg = root / "var/lib/dpkg/info"
        dpkg.mkdir(parents=True)
        versions = {"libfoo1.2": ("1.0", "1.1"), "handtop-core": ("0.5.1", "0.6.0"), "bar": ("2.0", "2.0"),
                    "ffmpeg": ("7:7.1.5-0+deb13u1+handtop1", "7:7.1.5-0+deb13u1+handtop2")}
        (root / "var/lib/dpkg/status").write_text("".join(
            f"Package: {name}\nStatus: install ok installed\nVersion: {v[new]}\n\n" for name, v in versions.items()))
        for name, path in (("libfoo1.2", "/usr/lib/libfoo.so"), ("handtop-core", "/usr/local/bin/ht"),
                           ("bar", "/usr/bin/bar"), ("ffmpeg", "/usr/bin/ffmpeg")):
            (root / path[1:]).parent.mkdir(parents=True, exist_ok=True)
            (root / path[1:]).write_text("new\n" if new else "old\n")
            (dpkg / f"{name}:arm64.list" if name == "libfoo1.2" else dpkg / f"{name}.list").write_text(
                f"/.\n{path}\n")
        (dpkg / "libfoo1.2:arm64.md5sums").write_text("new\n" if new else "old\n")
    # An image name that requires escaping in debugfs's long directory listing.
    (root / "name with a \n and a \\").write_text("new\n" if new else "old\n")

    ext4 = directory / "root.ext4"
    run("mkfs.ext4", "-q", "-F", "-d", root, "-E", "root_owner=0:0", ext4, str(ROOT_SIZE // 1024))
    if new:
        run(
            "debugfs", "-w", "-f", "-", ext4,
            input=b"set_inode_field /owner uid 42424\nset_inode_field /owner gid 43434\n",
        )

    else:
        run("debugfs", "-w", "-R", "set_inode_field /mode mode 0100000", ext4)

    (boot / "ExtLinux" / "Boot menu [H].txt").write_text("new\n" if new else "old\n")
    (boot / "fat-mode.txt").write_text("same FAT data\n")
    (boot / "hidden.txt").write_text("new\n" if new else "old\n")
    (boot / ("added.txt" if new else "removed.txt")).write_text("only in one image\n")
    fat = directory / "boot.vfat"
    run("mkfs.vfat", "-F", "32", "-C", fat, str(BOOT_SIZE // 1024))
    run("mcopy", "-s", "-i", fat, *boot.iterdir(), "::/")
    run("mattrib", "-i", fat, "+h", "::/hidden.txt")
    if new:
        run("mattrib", "-i", fat, "+r", "::/fat-mode.txt")

    image = directory / "test image.img"
    with image.open("wb") as file:
        file.truncate(ROOT_START + ROOT_SIZE)
    run(
        "sfdisk", "--quiet", image,
        input=(
            f"label: dos\n"
            f"start={BOOT_START // SECTOR}, size={BOOT_SIZE // SECTOR}, type=c, bootable\n"
            f"start={ROOT_START // SECTOR}, size={ROOT_SIZE // SECTOR}, type=83\n"
        ).encode("ascii"),
    )
    with image.open("r+b") as file:
        file.seek(8 * 1024)
        file.write(b"fixture bootloader")
        for partition, offset in ((fat, BOOT_START), (ext4, ROOT_START)):
            file.seek(offset)
            with partition.open("rb") as data:
                shutil.copyfileobj(data, file, 1024 * 1024)
    return image


@pytest.fixture(scope="module")
def images(tmp_path_factory):
    fixtures = tmp_path_factory.mktemp("images")
    old = make_image(fixtures / "old", new=False)
    new = make_image(fixtures / "new", new=True)
    compressed = new.with_suffix(".img.xz")
    with compressed.open("wb") as file:
        subprocess.run(
            ["xz", "-1", "-c", "--", new], check=True, stdout=file, timeout=60,
        )
    return old, new, compressed


def compare(old, new, allow):
    return subprocess.run(
        [sys.executable, TOOL, old, new, "--allow", allow],
        capture_output=True, text=True, timeout=60,
    )


def test_reports_file_and_metadata_changes(images, tmp_path):
    old, _, compressed = images
    allow = tmp_path / "allow.txt"
    allow.write_bytes(b"\xef\xbb\xbf# Windows-edited allow file\r\n\r\n/allowed/**\tFixture exception\r\n")
    result = compare(old, compressed, allow)
    assert result.returncode == 1, result.stderr
    added, _, rest = result.stdout.partition("Removed (")
    removed, _, changed = rest.partition("Changed (")
    assert "Added (2)" in added
    assert "[unallowed] /added (ext4)" in added
    assert "[unallowed] /boot/firmware/added.txt (FAT)" in added
    assert "[unallowed] /removed (ext4)" in removed
    assert "[unallowed] /boot/firmware/removed.txt (FAT)" in removed
    assert "[unallowed] /contents (ext4)\n    size 4 -> 16, sha256 " in changed
    assert "[unallowed] /mode (ext4)\n    mode 0000 -> 0600\n" in changed
    assert f"[unallowed] /owner (ext4)\n    owner {os.getuid()}:{os.getgid()} -> 42424:43434\n" in changed
    assert "[unallowed] /link (ext4)\n    link target 'old-target' -> 'new-target'\n" in changed
    assert "[unallowed] /long link (ext4)\n    link target " in changed
    assert "[unallowed] /type (ext4)\n    type file -> directory, " in changed
    assert r"'/name with a \n and a \\'" in changed
    assert "[unallowed] /boot/firmware/ExtLinux/Boot menu [H].txt (FAT)\n    sha256 " in changed
    assert "[unallowed] /boot/firmware/fat-mode.txt (FAT)\n    mode 0755 -> 0555\n" in changed
    assert "[unallowed] /boot/firmware/hidden.txt (FAT)\n    sha256 " in changed
    assert "[allowed] /allowed/file (ext4)" in changed
    assert "Fixture exception" in changed
    assert "bootloader area" not in result.stdout


def test_only_allowed_changes_pass(images, tmp_path):
    old, new, compressed = images
    allow = tmp_path / "allow.txt"
    allow.write_text("/*\tAll fixture paths\n")
    allowed = compare(old, compressed, allow)
    assert allowed.returncode == 0, allowed.stderr
    assert "[allowed]" in allowed.stdout
    assert "[unallowed]" not in allowed.stdout

    allow.write_text("")
    identical = compare(new, compressed, allow)
    assert identical.returncode == 0, identical.stderr
    assert identical.stdout.splitlines() == ["Added (0)", "Removed (0)", "Changed (0)"]


def test_bootloader_area_is_checked(images, tmp_path):
    old, _, _ = images
    modified = tmp_path / "bootloader.img"
    shutil.copyfile(old, modified)
    allow = tmp_path / "allow.txt"
    allow.write_text("/*\tAll fixture paths\n")

    with modified.open("r+b") as file:
        file.seek(8 * 1024 - 1)
        file.write(b"\xff")
    outside = compare(old, modified, allow)
    assert outside.returncode == 0, outside.stderr

    with modified.open("r+b") as file:
        file.seek(BOOT_START - 1)
        file.write(b"\xff")
    inside = compare(old, modified, allow)
    assert inside.returncode == 1, inside.stderr
    assert "Changed (1)\n  [unallowed] bootloader area (8 KiB to first partition)\n    sha256 " in inside.stdout


def test_bad_allow_file_and_truncated_image_fail(images, tmp_path):
    old, new, _ = images
    allow = tmp_path / "allow.txt"
    allow.write_text("/file reason without a tab\n")
    malformed = compare(old, new, allow)
    assert malformed.returncode == 2
    assert "expected /path/glob, a tab and a reason" in malformed.stderr

    allow.write_text("")
    truncated = tmp_path / "truncated.img"
    with new.open("rb") as file:
        truncated.write_bytes(file.read(SECTOR))
    invalid = compare(old, truncated, allow)
    assert invalid.returncode == 2
    assert truncated.name in invalid.stderr


def test_package_updates_set_aside(tmp_path):
    old = make_image(tmp_path / "old", new=False, packages=True)
    new = make_image(tmp_path / "new", new=True, packages=True)
    allow = tmp_path / "allow.txt"
    allow.write_text("/allowed/**\tFixture exception\n")
    plain = compare(old, new, allow)
    assert "[unallowed] /usr/lib/libfoo.so (ext4)" in plain.stdout
    assert "Package updates" not in plain.stdout
    result = subprocess.run([sys.executable, TOOL, old, new, "--allow", allow, "--package-updates"],
                            capture_output=True, text=True, timeout=60)
    out = result.stdout
    assert result.returncode == 1, result.stderr                # other fixture changes still fail
    assert "[update] /usr/lib/libfoo.so (ext4)\n    sha256" in out
    assert "package update: libfoo1.2 1.0 -> 1.1" in out
    assert "[update] /var/lib/dpkg/info/libfoo1.2:arm64.md5sums (ext4)" in out
    assert "[unallowed] /usr/local/bin/ht (ext4)" in out          # Handtop's own package: strict
    assert "[unallowed] /usr/bin/ffmpeg (ext4)" in out            # Handtop's FFmpeg build: strict
    assert "[unallowed] /usr/bin/bar (ext4)" in out               # same version, changed file: strict
    assert "Package updates, not Handtop's (1)\n  libfoo1.2 1.0 -> 1.1 (2 files)" in out
