#!/bin/sh
# Build the BidonaOS 0.3.0 installer-only live ISO.
#
# The input seed root must already contain the base system, kernel, modules,
# linux-firmware, NetworkManager, GRUB, storage/network tools, and the boot
# dependencies. The installer files and live overlay are added here. The live
# initramfs root itself is the base seed (no duplicate seed archive is stored
# in RAM); the installer streams it to the target, excluding live-only files.
set -eu

unset CDPATH
ISO_DIR=$(cd -- "$(dirname -- "$0")" && pwd)
REPO_ROOT=$(cd -- "$ISO_DIR/.." && pwd)
OUTPUT=""
SEED_ROOT=""
WORKDIR=""
KEEP_WORK=0
LABEL="BIDONAOS030"
ZSTD_LEVEL=${BIDONA_ISO_ZSTD_LEVEL:-19}
MKSQUASHFS=${BIDONA_MKSQUASHFS:-mksquashfs}
SQUASHFS_COMP=${BIDONA_SQUASHFS_COMP:-zstd}
SQUASHFS_LEVEL=${BIDONA_SQUASHFS_LEVEL:-}
LIVE_FORMAT=${BIDONA_LIVE_FORMAT:-initramfs}
BINARY_REPO=""
BINARY_REPO_URL=""

usage() {
    cat >&2 <<EOF
Usage: ${0##*/} --seed-root ROOT --output FILE.iso [options]

Options:
  --seed-root ROOT   prepared BidonaOS glibc/systemd live base root
  --output FILE      output ISO path
  --workdir DIR      build directory (default: <output dir>/.iso-build.$$)
  --repo DIR         BidonaOS recipe repository (default: $REPO_ROOT)
  --binary-repo DIR  optional local binary package repository to embed in the ISO
  --binary-repo-url URL  optional HTTP(S) binary package repository base URL
  --live-format FMT  live root format: initramfs (default) or squashfs
  --keep-work        do not remove the build directory on success/failure
  -h, --help         show this help
EOF
    exit 2
}

while [ "$#" -gt 0 ]; do
    case $1 in
        --seed-root) [ "$#" -ge 2 ] || usage; SEED_ROOT=$2; shift 2 ;;
        --output)    [ "$#" -ge 2 ] || usage; OUTPUT=$2; shift 2 ;;
        --workdir)   [ "$#" -ge 2 ] || usage; WORKDIR=$2; shift 2 ;;
        --repo)      [ "$#" -ge 2 ] || usage; REPO_ROOT=$2; shift 2 ;;
        --keep-work) KEEP_WORK=1; shift ;;
        -h|--help)   usage ;;
        *) printf 'Unknown argument: %s\n' "$1" >&2; usage ;;
    esac
done

[ -n "$SEED_ROOT" ] || usage
[ -n "$OUTPUT" ] || usage
[ -d "$SEED_ROOT" ] || { printf 'Seed root does not exist: %s\n' "$SEED_ROOT" >&2; exit 1; }
SEED_ROOT=$(cd -- "$SEED_ROOT" && pwd)
OUTPUT_DIR="$(dirname "$OUTPUT")"
mkdir -p "$OUTPUT_DIR"
OUTPUT_DIR=$(cd -- "$OUTPUT_DIR" && pwd)
OUTPUT="$OUTPUT_DIR/$(basename "$OUTPUT")"

if [ ! -d "$REPO_ROOT/core" ] || [ ! -d "$REPO_ROOT/extra" ] || [ ! -d "$REPO_ROOT/wayland" ]; then
    printf 'Recipe repository is incomplete: %s\n' "$REPO_ROOT" >&2
    exit 1
fi

case $LIVE_FORMAT in
    squashfs|initramfs) ;;
    *) printf 'Invalid live format: %s (expected squashfs or initramfs)\n' "$LIVE_FORMAT" >&2; exit 1 ;;
esac

for cmd in tar zstd mkisofs python3; do
    command -v "$cmd" >/dev/null 2>&1 || {
        printf 'Required host command not found: %s\n' "$cmd" >&2
        exit 1
    }
done
if [ "$LIVE_FORMAT" = squashfs ]; then
    case $MKSQUASHFS in
        */*) [ -x "$MKSQUASHFS" ] || { printf 'mksquashfs not executable: %s\n' "$MKSQUASHFS" >&2; exit 1; } ;;
        *) command -v "$MKSQUASHFS" >/dev/null 2>&1 || {
               printf 'Required host command not found: %s (install squashfs-tools)\n' "$MKSQUASHFS" >&2
               exit 1
           } ;;
    esac
fi

if [ -z "$WORKDIR" ]; then
    WORKDIR="$OUTPUT_DIR/.iso-build.$$"
fi
mkdir -p "$WORKDIR"
WORKDIR=$(cd -- "$WORKDIR" && pwd)
LIVE_ROOT="$WORKDIR/live-root"
ISO_TREE="$WORKDIR/iso-tree"

cleanup() {
    rc=$?
    if [ "$rc" -ne 0 ] || [ "$KEEP_WORK" = 0 ]; then
        rm -rf "$WORKDIR"
    else
        printf 'Kept build directory: %s\n' "$WORKDIR" >&2
    fi
    exit "$rc"
}
trap cleanup EXIT
trap 'exit 130' INT TERM

log() {
    printf '==> %s\n' "$*"
}

log "Validating seed root"
for path in \
    usr/bin/bidonov \
    usr/lib/systemd/systemd \
    usr/lib/systemd/systemd-udevd \
    usr/bin/NetworkManager \
    usr/bin/nmcli \
    usr/bin/grub-mkstandalone \
    usr/bin/grub-mkimage \
    usr/bin/grub-install \
    usr/bin/efibootmgr \
    usr/bin/python3 \
    etc/os-release
do
    [ -e "$SEED_ROOT/$path" ] || {
        printf 'Seed root is missing required content: /%s\n' "$path" >&2
        exit 1
    }
done
[ -d "$SEED_ROOT/usr/lib/grub/i386-pc" ] || { echo "Seed root lacks GRUB i386-pc modules" >&2; exit 1; }
[ -d "$SEED_ROOT/usr/lib/grub/x86_64-efi" ] || { echo "Seed root lacks GRUB x86_64-efi modules" >&2; exit 1; }

KERNEL_IMAGE="$(find "$SEED_ROOT/boot" -maxdepth 1 -type f -name 'vmlinuz-*' | sort | tail -n 1)"
if [ -z "$KERNEL_IMAGE" ] || [ ! -f "$KERNEL_IMAGE" ]; then
    echo "Seed root has no /boot/vmlinuz-* kernel image" >&2
    exit 1
fi
KERNEL_VERSION="${KERNEL_IMAGE##*/vmlinuz-}"
log "Using kernel $KERNEL_VERSION"

log "Preparing live root"
rm -rf "$LIVE_ROOT" "$ISO_TREE"
mkdir -p "$LIVE_ROOT" "$ISO_TREE/boot/grub/i386-pc"
cp -a "$SEED_ROOT/." "$LIVE_ROOT/"
rm -rf "$LIVE_ROOT/repo" "$LIVE_ROOT/work" "$LIVE_ROOT/root/.cache" \
       "$LIVE_ROOT/var/cache/bidonov" "$LIVE_ROOT/var/cache/bidonaos-builder" \
       "$LIVE_ROOT/live"
mkdir -p "$LIVE_ROOT/proc" "$LIVE_ROOT/sys" "$LIVE_ROOT/dev" "$LIVE_ROOT/run" \
         "$LIVE_ROOT/tmp" "$LIVE_ROOT/live" "$LIVE_ROOT/etc" "$LIVE_ROOT/root"
chmod 1777 "$LIVE_ROOT/tmp"

# Remove runtime state copied from the build host/chroot.
find "$LIVE_ROOT/var/log" -mindepth 1 -maxdepth 1 -exec rm -rf {} + 2>/dev/null || :
rm -f "$LIVE_ROOT/etc/machine-id" "$LIVE_ROOT/etc/resolv.conf" \
      "$LIVE_ROOT/etc/bidonaos-live"
# systemd-resolved supplies the live resolver; link the standard stub file so
# NetworkManager DHCP DNS works during source downloads in the installer.
ln -s ../run/systemd/resolve/stub-resolv.conf "$LIVE_ROOT/etc/resolv.conf"
rm -rf "$LIVE_ROOT/etc/bidonaos" "$LIVE_ROOT/var/lib/bidonaos"

log "Updating udev hardware database in live root"
mkdir -p "$LIVE_ROOT/etc/udev"
"$ISO_DIR/run-in-root.sh" "$LIVE_ROOT" /usr/bin/systemd-hwdb update

log "Installing installer and live overlay"
mkdir -p "$LIVE_ROOT/usr/lib/bidona-installer"
rm -rf "$LIVE_ROOT/usr/lib/bidona-installer/bidona_installer"
cp -a "$REPO_ROOT/installer/bidona_installer" "$LIVE_ROOT/usr/lib/bidona-installer/"
cp -a "$REPO_ROOT/installer/bidona-installer" "$LIVE_ROOT/usr/bin/bidona-installer"
chmod 0755 "$LIVE_ROOT/usr/bin/bidona-installer"
cp -a "$ISO_DIR/overlay/." "$LIVE_ROOT/"
# Random live-only machine id (the installed target gets a fresh id during setup).
if [ -r /dev/urandom ]; then
    od -An -N16 -tx1 /dev/urandom | tr -d ' \n' > "$LIVE_ROOT/etc/machine-id"
else
    printf '0123456789abcdef0123456789abcdef' > "$LIVE_ROOT/etc/machine-id"
fi
printf '\n' >> "$LIVE_ROOT/etc/machine-id"
printf 'bidonaos-live\n' > "$LIVE_ROOT/etc/hostname"
cat > "$LIVE_ROOT/etc/issue" <<'EOF'
BidonaOS 0.3.0 Installer \n \l
EOF
cat > "$LIVE_ROOT/etc/motd" <<'EOF'
BidonaOS 0.3.0 live installer environment.
The installer starts automatically on tty1/ttyS0; use tty2 or Alt+F2 for a
plain root shell. The installed target is at /mnt after partitioning.
EOF

# Enable services in the live root.
enable_live_unit() {
    unit=$1
    wants=${2:-multi-user.target}
    if [ -e "$LIVE_ROOT/usr/lib/systemd/system/$unit" ]; then
        mkdir -p "$LIVE_ROOT/etc/systemd/system/$wants.wants"
        ln -sf "/usr/lib/systemd/system/$unit" \
            "$LIVE_ROOT/etc/systemd/system/$wants.wants/$unit"
    fi
}
enable_live_unit NetworkManager.service
enable_live_unit wpa_supplicant.service
enable_live_unit systemd-resolved.service
enable_live_unit systemd-timesyncd.service
if [ -e "$LIVE_ROOT/usr/lib/systemd/system/getty@.service" ]; then
    mkdir -p "$LIVE_ROOT/etc/systemd/system/getty.target.wants"
    ln -sf /usr/lib/systemd/system/getty@.service \
        "$LIVE_ROOT/etc/systemd/system/getty.target.wants/getty@tty1.service"
    ln -sf /usr/lib/systemd/system/getty@.service \
        "$LIVE_ROOT/etc/systemd/system/getty.target.wants/getty@tty2.service"
fi
if [ -e "$LIVE_ROOT/usr/lib/systemd/system/serial-getty@.service" ]; then
    mkdir -p "$LIVE_ROOT/etc/systemd/system/getty.target.wants"
    ln -sf /usr/lib/systemd/system/serial-getty@.service \
        "$LIVE_ROOT/etc/systemd/system/getty.target.wants/serial-getty@ttyS0.service"
fi
enable_live_unit systemd-udevd.service sysinit.target
enable_live_unit systemd-journald.service sysinit.target
enable_live_unit dbus.service

log "Copying pinned recipe snapshot and presets"
mkdir -p "$LIVE_ROOT/live/repo" "$LIVE_ROOT/live/presets"
for entry in core extra wayland presets LICENSE; do
    [ -e "$REPO_ROOT/$entry" ] || continue
    tar -C "$REPO_ROOT" \
        --exclude='__pycache__' --exclude='*.pyc' --exclude='.git' \
        -cf - "$entry" | tar -C "$LIVE_ROOT/live/repo" -xf -
done
cp -a "$REPO_ROOT/presets/." "$LIVE_ROOT/live/presets/"
if [ -n "$BINARY_REPO_URL" ]; then
    case $BINARY_REPO_URL in
        http://*|https://*) ;;
        *) printf 'Invalid binary repository URL: %s\n' "$BINARY_REPO_URL" >&2; exit 1 ;;
    esac
    printf '%s\n' "$BINARY_REPO_URL" > "$LIVE_ROOT/live/binary-repo"
fi
if [ -n "$BINARY_REPO" ]; then
    [ -f "$BINARY_REPO/index.json" ] || {
        printf 'Binary repository lacks index.json: %s\n' "$BINARY_REPO" >&2
        exit 1
    }
    rm -rf "$LIVE_ROOT/live/packages"
    mkdir -p "$LIVE_ROOT/live/packages"
    cp -a "$BINARY_REPO/." "$LIVE_ROOT/live/packages/"
fi
# Record the source revision for auditability (best effort).
if command -v git >/dev/null 2>&1 && git -C "$REPO_ROOT" rev-parse HEAD >/dev/null 2>&1; then
    git -C "$REPO_ROOT" rev-parse HEAD > "$LIVE_ROOT/live/repo/REVISION"
fi
printf 'BidonaOS 0.3.0 live installer\n' > "$LIVE_ROOT/live/README"

log "Generating GRUB images in live root"
STAGE_DIR="$LIVE_ROOT/tmp/iso-build"
mkdir -p "$STAGE_DIR"
sed "s/@KERNEL@/$KERNEL_VERSION/g" "$ISO_DIR/live-grub.cfg" > "$STAGE_DIR/grub-live.cfg"
cat > "$STAGE_DIR/grub-early.cfg" <<EOF
search --no-floppy --label --set=root $LABEL
set prefix=(\$root)/boot/grub
configfile (\$root)/boot/grub/grub.cfg
EOF
# EFI standalone image includes all modules and an embedded config, providing
# both NVRAM and removable-media fallback boot without extra files on the ESP.
"$ISO_DIR/run-in-root.sh" "$LIVE_ROOT" /usr/bin/grub-mkstandalone \
    -O x86_64-efi \
    -o /tmp/iso-build/BOOTX64.EFI \
    "boot/grub/grub.cfg=/tmp/iso-build/grub-live.cfg"
# BIOS El Torito core image. The modules needed to read the ISO9660 filesystem
# and execute the live menu are built in; the menu itself is on the ISO.
"$ISO_DIR/run-in-root.sh" "$LIVE_ROOT" /usr/bin/grub-mkimage \
    -O i386-pc-eltorito \
    -o /tmp/iso-build/eltorito.img \
    -p /boot/grub \
    -d /usr/lib/grub/i386-pc \
    -c /tmp/iso-build/grub-early.cfg \
    iso9660 biosdisk normal configfile linux search search_label search_fs_uuid part_gpt part_msdos
cp -f "$STAGE_DIR/BOOTX64.EFI" "$WORKDIR/BOOTX64.EFI"
cp -f "$STAGE_DIR/eltorito.img" "$WORKDIR/eltorito.img"
cp -f "$STAGE_DIR/grub-live.cfg" "$WORKDIR/grub-live.cfg"
rm -rf "$STAGE_DIR"

log "Assembling ISO tree"
cp -f "$KERNEL_IMAGE" "$ISO_TREE/boot/vmlinuz-$KERNEL_VERSION"
cp -f "$WORKDIR/grub-live.cfg" "$ISO_TREE/boot/grub/grub.cfg"
cp -f "$WORKDIR/eltorito.img" "$ISO_TREE/boot/grub/i386-pc/eltorito.img"
python3 "$ISO_DIR/mkfat.py" "$ISO_TREE/boot/efi.img" "$WORKDIR/BOOTX64.EFI" EFI/BOOT/BOOTX64.EFI

if [ "$LIVE_FORMAT" = squashfs ]; then
    log "Building squashfs live root"
    SQUASHFS_IMG="$WORKDIR/root.squashfs"
    rm -f "$SQUASHFS_IMG"
    # shellcheck disable=SC2046
    set -- "$MKSQUASHFS" "$LIVE_ROOT" "$SQUASHFS_IMG" \
        -noappend -no-progress -b 1M -comp "$SQUASHFS_COMP" \
        -processors "$(getconf _NPROCESSORS_ONLN 2>/dev/null || echo 4)"
    case $SQUASHFS_COMP in
        zstd) set -- "$@" -Xcompression-level "${SQUASHFS_LEVEL:-19}" ;;
        gzip) set -- "$@" -Xcompression-level "${SQUASHFS_LEVEL:-9}" ;;
    esac
    "$@"

    log "Building squashfs initramfs"
    INITRD_ROOT="$WORKDIR/initrd-root"
    rm -rf "$INITRD_ROOT"
    mkdir -p "$INITRD_ROOT/bin" "$INITRD_ROOT/dev" "$INITRD_ROOT/proc" \
        "$INITRD_ROOT/sys" "$INITRD_ROOT/modules"
    BUSYBOX="$LIVE_ROOT/usr/bin/busybox"
    [ -x "$BUSYBOX" ] || BUSYBOX="$LIVE_ROOT/bin/busybox"
    [ -x "$BUSYBOX" ] || { echo "Live root lacks a static /usr/bin/busybox" >&2; exit 1; }
    cp "$BUSYBOX" "$INITRD_ROOT/bin/busybox"
    chmod 0755 "$INITRD_ROOT/bin/busybox"
    for mod in squashfs overlay; do
        modfile=$(find "$LIVE_ROOT/usr/lib/modules/$KERNEL_VERSION" \
            "$LIVE_ROOT/lib/modules/$KERNEL_VERSION" -maxdepth 6 -type f \
            -name "$mod.ko" 2>/dev/null | head -n 1 || :)
        if [ -n "$modfile" ]; then
            cp "$modfile" "$INITRD_ROOT/modules/$mod.ko"
        fi
    done
    cp "$ISO_DIR/live-init-squashfs.sh" "$INITRD_ROOT/init"
    chmod 0755 "$INITRD_ROOT/init"
    ln "$SQUASHFS_IMG" "$INITRD_ROOT/root.squashfs" 2>/dev/null || \
        cp "$SQUASHFS_IMG" "$INITRD_ROOT/root.squashfs"
    python3 "$ISO_DIR/mkcpio.py" "$INITRD_ROOT" \
        --output "$WORKDIR/initramfs.cpio" \
        --add-char-dev console:5:1 \
        --add-char-dev null:1:3 \
        --add-char-dev tty:5:0
    rm -f "$INITRD_ROOT/root.squashfs"
    # The squashfs image is already compressed, so the outer initramfs cpio
    # can remain uncompressed (supported by the kernel initramfs loader).
    cp -f "$WORKDIR/initramfs.cpio" "$ISO_TREE/boot/initrd.img"
    rm -f "$WORKDIR/initramfs.cpio"
    cp -f "$ISO_TREE/boot/initrd.img" "$WORKDIR/initrd.img"
else
    log "Building initramfs (live root)"
    # Synthetic console/null nodes are needed because /dev is an empty mountpoint
    # in the live tree. Kernel unpacks this archive into tmpfs and runs /init.
    python3 "$ISO_DIR/mkcpio.py" "$LIVE_ROOT" \
        --output "$WORKDIR/initramfs.cpio" \
        --add-char-dev console:5:1 \
        --add-char-dev null:1:3 \
        --add-char-dev tty:5:0
    zstd -q -T0 "-$ZSTD_LEVEL" -c "$WORKDIR/initramfs.cpio" > "$ISO_TREE/boot/initrd.img"
    rm -f "$WORKDIR/initramfs.cpio"
    cp -f "$ISO_TREE/boot/initrd.img" "$WORKDIR/initrd.img"
fi

log "Creating hybrid BIOS/UEFI ISO"
# Remove the staging mountpoint copies; the ISO tree carries only boot files.
rm -f "$ISO_TREE/boot/efi.img.tmp"
mkisofs -quiet -R -J -l \
    -V "$LABEL" \
    -A "BidonaOS 0.3.0 Installer" \
    -publisher "BidonaOS" \
    -b boot/grub/i386-pc/eltorito.img \
    -no-emul-boot -boot-load-size 4 -boot-info-table \
    -eltorito-alt-boot -eltorito-platform efi \
    -b boot/efi.img -no-emul-boot \
    -o "$OUTPUT" "$ISO_TREE"

# Include checksums and basic metadata next to the ISO if requested by scripts;
# the release packaging script adds signatures separately.
(
    cd "$OUTPUT_DIR"
    sha256sum "$(basename "$OUTPUT")" > "$(basename "$OUTPUT").sha256"
)
log "ISO built: $OUTPUT"
ls -lh "$OUTPUT"
