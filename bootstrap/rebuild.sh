#!/bin/sh
#
# Rebuild all installed bootstrap packages inside the bootstrap root.
# Forked from kiss-community/maintainer-utils kiss-bootstrap.

set -eu

DB_DIR="/var/db/bidonov/installed"
DUMMY_PACKAGE_DIR="/tmp/pkg/__dummy"
FINAL_PKGS_FILE="/tmp/depends"

get_depends() {
	printf '%s\n' "$1"

	depfile="$DB_DIR/$1/depends"
	[ -f "$depfile" ] || return 0

	while read -r dep deptype; do
		case $dep in
			''|\#*) continue ;;
		esac

		[ "$deptype" = "make" ] || get_depends "$dep"
	done < "$depfile"
}

export BIDONOV_PATH="${DUMMY_PACKAGE_DIR%/*}"

# BusyBox is installed early in bootstrap stages, so tools from later packages
# (gawk, util-linux, kmod, ncurses, systemd) are parked under choices when
# they conflict with BusyBox applet symlinks.  Activate those alternatives
# before the final rebuild so normal tools are used and remain active after
# BusyBox is rebuilt without the conflicting applet links.
if [ "${BIDONOV_PROFILE:-minimal}" = full ]; then
	for choice in /var/db/bidonov/choices/*; do
		[ -f "$choice" ] || [ -h "$choice" ] || continue
		name=${choice##*/}
		pkg=${name%%>*}
		[ "$pkg" = busybox ] && continue
		rest=${name#*>}
		path="/$(printf '%s' "$rest" | tr '>' '/')"
		BIDONOV_PROMPT=0 bidonov a "$pkg" "$path" || :
	done
fi

cd "$DB_DIR"

set -- *

bidonov new "$DUMMY_PACKAGE_DIR" 1
printf '%s\n' "$@" > "$DUMMY_PACKAGE_DIR/depends"

BIDONOV_PROMPT=0 bidonov build "${DUMMY_PACKAGE_DIR##*/}" "$@"

final="$(
	while read -r pkg; do
		get_depends "$pkg"
	done < "$FINAL_PKGS_FILE" | sort -u
)"

# Remove unneeded packages, such as make dependencies.
for pkg in "$@"; do
	for search in $final; do
		[ "$search" = "$pkg" ] && continue 2
	done

	BIDONOV_FORCE=1 BIDONOV_PROMPT=0 bidonov remove "$pkg"
done

rm -rf "$DUMMY_PACKAGE_DIR"
