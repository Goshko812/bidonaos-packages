#!/bin/sh
set -eu

usage() {
    printf 'Usage: %s ROOT VERSION\n' "${0##*/}" >&2
    exit 2
}

[ "$#" -eq 2 ] || usage

root=${1%/}
version=$2

[ -d "$root" ] || {
    printf 'Bootstrap root does not exist: %s\n' "$root" >&2
    exit 1
}

case $version in
    ''|*[!A-Za-z0-9._-]*)
        printf 'Invalid version: %s\n' "$version" >&2
        exit 1
    ;;
esac

for path in \
    "$root/etc/os-release" \
    "$root/usr/bin/bidonov" \
    "$root/var/db/bidonov/installed/bidonov"
do
    [ -e "$path" ] || {
        printf 'Required bootstrap content is missing: %s\n' "$path" >&2
        exit 1
    }
done

grep -q '^NAME="BidonaOS"$' "$root/etc/os-release" || {
    printf 'Bootstrap root is not identified as BidonaOS in /etc/os-release\n' >&2
    exit 1
}

archive="bidonov-chroot-$version.tar.xz"

tar --numeric-owner --owner=0 --group=0 -C "$root" -cJf "$archive" .
sha256sum "$archive" > "$archive.sha256"

printf 'Created %s and %s\n' "$archive" "$archive.sha256"
