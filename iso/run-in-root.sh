#!/bin/sh
# Run a command inside a BidonaOS staging root.
# Usage: run-in-root.sh ROOT COMMAND [ARGS...]
set -eu

if [ "$#" -lt 2 ]; then
    echo "Usage: ${0##*/} ROOT COMMAND [ARGS...]" >&2
    exit 2
fi

unset CDPATH
root=$(cd -- "$1" && pwd)
shift

if [ "$(id -u)" = 0 ]; then
    exec chroot "$root" "$@"
fi

command -v unshare >/dev/null 2>&1 || {
    echo "run-in-root: root privileges or unshare are required" >&2
    exit 1
}

# Bind the host device tree so chrooted tools can open /dev/null. No network
# or host files are otherwise exposed.
# shellcheck disable=SC2016
exec unshare -rmpf --mount-proc sh -c '
set -eu
root=$1
shift
mount --make-rprivate /
if [ -d "$root/dev" ]; then
    mount --rbind /dev "$root/dev"
fi
exec chroot "$root" "$@"
' sh "$root" "$@"
