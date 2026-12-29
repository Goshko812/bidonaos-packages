#!/bin/busybox sh
# Minimal live-root init for a squashfs image embedded in the initramfs.
# Mounts the read-only root, creates a tmpfs-backed writable overlay, moves
# the backing mounts into the new root, and starts systemd.
set -eu

BB=/bin/busybox

$BB mount -t devtmpfs devtmpfs /dev 2>/dev/null || :
[ -e /dev/console ] || $BB mknod /dev/console c 5 1
$BB mkdir -p /dev/pts /dev/shm
$BB mount -t devpts devpts /dev/pts 2>/dev/null || :
$BB mount -t proc proc /proc 2>/dev/null || :
$BB mount -t sysfs sysfs /sys 2>/dev/null || :
$BB mkdir -p /run /tmp /lower /upper /newroot
$BB chmod 1777 /tmp

if [ -f /modules/squashfs.ko ] && ! $BB grep -qw squashfs /proc/filesystems; then
    $BB insmod /modules/squashfs.ko
fi
if [ -f /modules/overlay.ko ] && ! $BB grep -qw overlay /proc/filesystems; then
    $BB insmod /modules/overlay.ko
fi

[ -e /dev/loop0 ] || $BB mknod /dev/loop0 b 7 0
[ -e /dev/loop-control ] || $BB mknod /dev/loop-control c 10 237
$BB losetup /dev/loop0 /root.squashfs
$BB mount -t squashfs -o ro /dev/loop0 /lower

$BB mount -t tmpfs -o mode=0755 tmpfs /upper
$BB mkdir -p /upper/upper /upper/work
$BB mount -t overlay overlay \
    -o lowerdir=/lower,upperdir=/upper/upper,workdir=/upper/work /newroot

$BB mkdir -p /newroot/.live/lower /newroot/.live/overlay \
    /newroot/proc /newroot/sys /newroot/dev /newroot/run /newroot/tmp
$BB mount -o move /lower /newroot/.live/lower
$BB mount -o move /upper /newroot/.live/overlay
$BB mount -o move /dev /newroot/dev
$BB mount -o move /proc /newroot/proc
$BB mount -o move /sys /newroot/sys

exec $BB switch_root /newroot /usr/lib/systemd/systemd --system
