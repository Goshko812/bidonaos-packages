#!/bin/sh
set -eu

usage() {
    printf 'Usage: %s ARCHIVE GPG-KEY-ID\n' "${0##*/}" >&2
    exit 2
}

[ "$#" -eq 2 ] || usage

archive=$1
key_id=$2

[ -f "$archive" ] || {
    printf 'Bootstrap archive does not exist: %s\n' "$archive" >&2
    exit 1
}

case $key_id in
    ''|-*)
        printf 'A GPG key ID or fingerprint is required\n' >&2
        exit 1
    ;;
esac

gpg --local-user "$key_id" --armor --detach-sign "$archive"
printf 'Created %s.asc\n' "$archive"
