#!/bin/bash
# Internal helper. Only the parent cleans up, after the private mount and PID
# namespaces have gone away, even if dpkg or the controller died.
set -euo pipefail
source "$(dirname "$(realpath "$0")")/../../build/config.sh"
img=$(realpath -e "$1")
shift
assert_build_paths
scratch=$(mktemp -d "$WORK/card.XXXXXX")
cleanup() {
    assert_no_mounts "$scratch"
    safe_rm -r "$scratch"
}
trap cleanup EXIT
echo "Unpacking $(basename "$img")"
xz -dc "$img" > "$scratch/disk"
# Handtop images have a DOS table, p1 FAT and p2 ext4. Size-limit each
# read-only loop. mount's automatic loop devices go away at unmount.
read -r fat size root len < <(sfdisk -J "$scratch/disk" | python3 -c '
import json,sys
t=json.load(sys.stdin)["partitiontable"]
a,b=t["partitions"]
if t["unit"]!="sectors" or a["type"] not in ("c","b") or b["type"]!="83":
    sys.exit("unexpected partition table")
print(*(p[k]*t["sectorsize"] for p in (a,b) for k in ("start","size")))')
unshare --mount --propagation private --pid --fork --kill-child --mount-proc \
    bash -euo pipefail -s -- "$scratch" "$fat" "$size" "$root" "$len" "$TOP" "$@" <<'CHROOT'
s=$1 r=$1/rootfs m=$1/mnt top=$6
mkdir "$m" "$r"
mount -o "loop,ro,noload,offset=$4,sizelimit=$5" "$s/disk" "$m"
rsync -aHAXx --numeric-ids "$m/" "$r/"
umount "$m"
[ -f "$r/etc/debian_version" ]
mkdir -p "$r/boot/firmware"
mount -t tmpfs -o size=256m tmpfs "$r/boot/firmware"
mount -o "loop,ro,offset=$2,sizelimit=$3" "$s/disk" "$m"
cp -a "$m/." "$r/boot/firmware/"
umount "$m"
shift 6

# No host tty, input devices, sysfs, service sockets or foreign processes.
# Older workers open tty1 for writing, even when power actions are off.
mount -t proc proc "$r/proc"
mount -t tmpfs tmpfs "$r/run"
mount -t tmpfs tmpfs "$r/dev"
mount --make-rslave "$r/dev"
for d in null zero full random urandom; do
    touch "$r/dev/$d"
    mount --bind "/dev/$d" "$r/dev/$d"
    mount --make-rslave "$r/dev/$d"
done
mkdir "$r/dev/pts" "$r/dev/shm"
mount -t devpts -o newinstance,ptmxmode=0666 devpts "$r/dev/pts"
mount --make-rslave "$r/dev/pts"
mount -t tmpfs -o mode=1777 tmpfs "$r/dev/shm"
ln -s pts/ptmx "$r/dev/ptmx"
ln -s /proc/self/fd "$r/dev/fd"
for n in 0 1 2; do
    stream=(stdin stdout stderr)
    ln -s "/proc/self/fd/$n" "$r/dev/${stream[$n]}"
done
cp -L --remove-destination /etc/resolv.conf "$r/etc/resolv.conf"
printf '#!/bin/sh\nexit 101\n' > "$r/usr/sbin/policy-rc.d"
chmod 755 "$r/usr/sbin/policy-rc.d"
exec python3 -Bu "$top/tools/transition/case.py" "$r" "$@" </dev/null
CHROOT
