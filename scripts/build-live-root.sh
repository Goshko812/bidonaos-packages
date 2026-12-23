#!/bin/sh
# Build the extra packages needed by the BidonaOS 0.3.0 live installer root.
#
# Usage: scripts/build-live-root.sh --root ROOT [--repo REPO] [--jobs N]
#
# ROOT must already contain the glibc/systemd bootstrap base built by
# bootstrap/bootstrap.sh (systemd, D-Bus, PAM, glibc, gcc, make, meson,
# python, perl, openssl, kmod, util-linux, and bidonov). Packages are compiled
# inside ROOT with at most 4 jobs and installed into ROOT's bidonov database.
set -eu

REPO_ROOT=$(cd -- "$(dirname -- "$0")/.." && pwd)
ROOT=""
JOBS=4
SOURCE_CACHE=${XDG_CACHE_HOME:-"$HOME/.cache"}/bidonov/sources
PACKAGES="readline libndp tar gzip bash patch diffutils findutils sed grep coreutils less archpkg-runner lzip texinfo help2man glib python-packaging e2fsprogs dosfstools efivar efibootmgr grub wpa_supplicant networkmanager linux-firmware linux tzdata"

usage() {
    cat >&2 <<EOF
Usage: ${0##*/} --root ROOT [options]

  --root ROOT           glibc/systemd base root to extend in place (required)
  --repo DIR            recipe repository (default: $REPO_ROOT)
  --source-cache DIR    bidonov source tarball cache
                        (default: $SOURCE_CACHE)
  --jobs N              parallel build jobs, capped at 4 (default: 4)
  --packages "LIST"     override package list
EOF
    exit 2
}

while [ "$#" -gt 0 ]; do
    case $1 in
        --root) [ "$#" -ge 2 ] || usage; ROOT=$2; shift 2 ;;
        --repo) [ "$#" -ge 2 ] || usage; REPO_ROOT=$2; shift 2 ;;
        --source-cache) [ "$#" -ge 2 ] || usage; SOURCE_CACHE=$2; shift 2 ;;
        --jobs) [ "$#" -ge 2 ] || usage; JOBS=$2; shift 2 ;;
        --packages) [ "$#" -ge 2 ] || usage; PACKAGES=$2; shift 2 ;;
        -h|--help) usage ;;
        *) printf 'Unknown argument: %s\n' "$1" >&2; usage ;;
    esac
done

[ -n "$ROOT" ] || usage
[ -d "$ROOT" ] || { printf 'Root does not exist: %s\n' "$ROOT" >&2; exit 1; }
[ -d "$REPO_ROOT/core" ] || { printf 'Repository not found: %s\n' "$REPO_ROOT" >&2; exit 1; }
[ -x "$ROOT/usr/bin/bidonov" ] || { printf 'Root is not a BidonaOS base (missing bidonov): %s\n' "$ROOT" >&2; exit 1; }
case $JOBS in
    ''|*[!0-9]*) echo "--jobs must be an integer" >&2; exit 1 ;;
esac
if [ "$JOBS" -gt 4 ]; then JOBS=4; fi
if [ "$JOBS" -lt 1 ]; then JOBS=1; fi

ROOT=$(cd -- "$ROOT" && pwd)
REPO_ROOT=$(cd -- "$REPO_ROOT" && pwd)
mkdir -p "$SOURCE_CACHE"
SOURCE_CACHE=$(cd -- "$SOURCE_CACHE" && pwd)

command -v unshare >/dev/null 2>&1 || {
    echo "unshare is required to build inside the root without disturbing the host" >&2
    exit 1
}

# The inner shell runs in a private mount namespace. It bind-mounts only /dev,
# /sys, /proc, resolver configuration, the recipe repository, and the source
# cache into the target root, then runs bidonov inside a chroot.
# shellcheck disable=SC2016
exec unshare -rmpf --mount-proc sh -c '
set -eu
root=$1
repo=$2
source_cache=$3
jobs=$4
packages=$5
shift 5
mount --make-rprivate /
mount --rbind /dev "$root/dev"
mount --rbind /sys "$root/sys"
mount -t proc proc "$root/proc"
mkdir -p "$root/repo" "$root/root/.cache/bidonov/sources" "$root/etc"
mount --bind "$repo" "$root/repo"
mount --bind "$source_cache" "$root/root/.cache/bidonov/sources"
rm -f "$root/etc/resolv.conf"
cp -L /etc/resolv.conf "$root/etc/resolv.conf" 2>/dev/null || :

set +e
chroot "$root" /usr/bin/env -i \
    HOME=/root LOGNAME=root USER=root SHELL=/bin/sh TERM=dumb \
    PATH=/usr/local/sbin:/usr/local/bin:/usr/bin:/usr/sbin:/sbin:/bin \
    BIDONOV_PATH=/repo/core:/repo/extra:/repo/wayland \
    BIDONOV_PROMPT=0 \
    BIDONOV_COMPRESS=zst \
    CFLAGS="-march=x86-64 -mtune=generic -pipe -O2" \
    CXXFLAGS="-march=x86-64 -mtune=generic -pipe -O2" \
    MAKEFLAGS="-j$jobs" \
    NINJAFLAGS="-j$jobs" \
    SAMUFLAGS="-j$jobs" \
    CMAKE_BUILD_PARALLEL_LEVEL="$jobs" \
    CARGO_BUILD_JOBS="$jobs" \
    TAR_OPTIONS="--no-same-owner" \
    /bin/sh -c "
        for p in $packages; do
            recipe=
            for d in core extra wayland; do
                if [ -f \"/repo/\$d/\$p/version\" ]; then
                    recipe=\"/repo/\$d/\$p/version\"
                    break
                fi
            done
            installed=\"/var/db/bidonov/installed/\$p/version\"
            if [ -n \"\$recipe\" ] && [ -f \"\$installed\" ] && cmp -s \"\$recipe\" \"\$installed\"; then
                printf \"==> Already installed: %s\\n\" \"\$p\"
                continue
            fi
            printf \"\\n==> Building live package: %s\\n\" \"\$p\"
            bidonov build \"\$p\" || exit 1
            bidonov install \"\$p\" || exit 1
        done
        # Activate non-BusyBox alternatives (GNU tar/gzip/sed/coreutils, etc.).
        # Leave already-active real packages alone so re-running this script
        # does not toggle alternatives back to the parked provider.
        for choice in /var/db/bidonov/choices/*; do
            [ -f \"\$choice\" ] || [ -h \"\$choice\" ] || continue
            name=\${choice##*/}
            pkg=\${name%%>*}
            [ \"\$pkg\" = busybox ] && continue
            rest=\${name#*>}
            path=/\$(printf \"%s\" \"\$rest\" | tr \">\" \"/\")
            base=\${path##*/}
            owners=\$(grep -lxF \"\$path\" /var/db/bidonov/installed/*/manifest 2>/dev/null || :)
            owner=
            if [ -n \"\$owners\" ]; then
                owner=\$(basename \"\$(dirname \"\$(printf '%s\\n' \"\$owners\" | head -n 1)\")\" )
            fi
            if [ \"\$owner\" = busybox ] || [ -z \"\$owner\" ] || { [ \"\$pkg\" = \"\$base\" ] && [ \"\$owner\" != \"\$pkg\" ]; }; then
                BIDONOV_PROMPT=0 bidonov a \"\$pkg\" \"\$path\" || :
            fi
        done
    "
rc=$?
set -e
umount "$root/root/.cache/bidonov/sources" 2>/dev/null || :
umount "$root/repo" 2>/dev/null || :
rm -rf "$root/root/.cache/bidonov" "$root/repo" 2>/dev/null || :
rm -f "$root/etc/resolv.conf"
exit "$rc"
' sh "$ROOT" "$REPO_ROOT" "$SOURCE_CACHE" "$JOBS" "$PACKAGES"
