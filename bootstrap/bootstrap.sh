#!/bin/sh
#
# Build a BidonaOS bootstrap root filesystem using bidonov.
#
# Forked from kiss-community/maintainer-utils kiss-bootstrap.
# See ./LICENSE in this directory.

BASEDIR="$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"
CONF="${BIDONOV_BOOTSTRAP_CONF:-"$BASEDIR/conf"}"

if [ -f "$CONF" ]; then
	# shellcheck disable=SC1090
	. "$CONF"
fi

set -eu

: "${BIDONOV_BOOTSTRAP_PATH:?BIDONOV_BOOTSTRAP_PATH is required}"
: "${BIDONOV_BOOTSTRAP_PACKAGES:?BIDONOV_BOOTSTRAP_PACKAGES is required}"
: "${BIDONOV_BOOTSTRAP_CFLAGS:=-march=x86-64 -mtune=generic -pipe -Os}"
: "${BIDONOV_BOOTSTRAP_CXXFLAGS:=-march=x86-64 -mtune=generic -pipe -Os}"
: "${BIDONOV_BOOTSTRAP_MAKEFLAGS:=-j$(nproc 2>/dev/null || printf 1)}"
: "${BIDONOV_PROFILE:=minimal}"
: "${TAR_OPTIONS:=--no-same-owner}"
export TAR_OPTIONS

case $BIDONOV_PROFILE in
	 minimal|full) ;;
	 *)
		printf "Unsupported BIDONOV_PROFILE '%s' (expected minimal or full)\n" "$BIDONOV_PROFILE" >&2
		exit 1
	;;
esac

for cmd in bidonov bidonov-new bwrap unshare tar xz sha256sum; do
	command -v "$cmd" >/dev/null 2>&1 || {
		printf "Command '%s' not found!\n" "$cmd" >&2
		exit 1
	}
done

# Capture the host unshare before stage cleanup paths can shadow it with a
# freshly built BusyBox/package applet.
UNSHARE="$(command -v unshare)"

OUTFILE="${1:-$PWD/bidonov-chroot-$(date +'%y.%m.%d').tar.xz}"
OUTDIR="$(dirname "$OUTFILE")"
OUTBASE="$(basename "$OUTFILE")"
OUTDIR="$(CDPATH= cd -- "$OUTDIR" 2>/dev/null && pwd)" || {
	printf "Output directory does not exist: %s\n" "$(dirname "$OUTFILE")" >&2
	exit 1
}
OUTFILE="$OUTDIR/$OUTBASE"

case $OUTBASE in
	*.tar.xz|*.txz) COMPRESS=1 ;;
	*.tar)          COMPRESS=0 ;;
	*)
		printf 'Output file must end in .tar.xz, .txz, or .tar: %s\n' "$OUTBASE" >&2
		exit 1
	;;
esac

TMPDIR="$(mktemp -d)"
cleanup() {
	rm -rf "$TMPDIR"
}
trap cleanup EXIT
trap 'exit 130' INT TERM

STAGE1="stage1"
STAGE2="stage2"
DUMMY_PACKAGE_DIR="$TMPDIR/repo/__dummy-bootstrap"
CHROOT_HACK_PATH="$TMPDIR/chroot_path"

cac_dir=${XDG_CACHE_HOME:-"${HOME%"${HOME##*[!/]}"}/.cache"}
cac_dir=${cac_dir%"${cac_dir##*[!/]}"}/bidonov/sources
mkdir -p "$cac_dir"
cac_dir="$(realpath "$cac_dir")"

setenv() {
	export AR=ar
	export CC=cc
	export CXX=c++
	export NM=nm
	export RANLIB=ranlib
	export CFLAGS="$BIDONOV_BOOTSTRAP_CFLAGS"
	export CXXFLAGS="$BIDONOV_BOOTSTRAP_CXXFLAGS"
	export MAKEFLAGS="$BIDONOV_BOOTSTRAP_MAKEFLAGS"

	unset CPPFLAGS

	export BIDONOV_ROOT="$1"
	export BIDONOV_PATH="$BIDONOV_BOOTSTRAP_PATH"
	export BIDONOV_PROFILE

	# Don't use the host binary cache, just its source cache.
	XDG_CACHE_HOME="$(mktemp -d "$TMPDIR/cache.XXXXXX")"
	export XDG_CACHE_HOME

	mkdir -p "$XDG_CACHE_HOME/bidonov"
	ln -sf "$cac_dir" "$XDG_CACHE_HOME/bidonov/sources"
}

cat <<EOF
BIDONOV_BOOTSTRAP_PATH = $BIDONOV_BOOTSTRAP_PATH
BIDONOV_BOOTSTRAP_PACKAGES = $BIDONOV_BOOTSTRAP_PACKAGES
BIDONOV_BOOTSTRAP_CFLAGS = $BIDONOV_BOOTSTRAP_CFLAGS
BIDONOV_BOOTSTRAP_CXXFLAGS = $BIDONOV_BOOTSTRAP_CXXFLAGS
BIDONOV_BOOTSTRAP_MAKEFLAGS = $BIDONOV_BOOTSTRAP_MAKEFLAGS
BIDONOV_PROFILE = $BIDONOV_PROFILE

OUTFILE = $OUTFILE
EOF

set +e

(
	set -e

	echo "Ctrl + C to cancel building"
	read -r _

	BWRAP="$(command -v bwrap)"

	mkdir -p "$TMPDIR/$STAGE1"
	mkdir -p "$TMPDIR/$STAGE2"

	mkdir "$CHROOT_HACK_PATH"
	cp "$BASEDIR/chroot-hack" "$CHROOT_HACK_PATH/chroot"
	chmod +x "$CHROOT_HACK_PATH/chroot"

	bidonov new "$DUMMY_PACKAGE_DIR" 1

	# shellcheck disable=2086
	set -- $BIDONOV_BOOTSTRAP_PACKAGES

	[ "$#" -gt 0 ] || {
		echo "BIDONOV_BOOTSTRAP_PACKAGES is empty!" >&2
		exit 1
	}

	[ "$1" = "baselayout" ] || {
		echo "First package to build must be 'baselayout'!" >&2
		exit 1
	}

	printf '%s\n' "$@" > "$DUMMY_PACKAGE_DIR/depends"

	# Initial build using host toolchain.
	(
		setenv "$TMPDIR/$STAGE1"
		# Let the host git use its own installed helpers during stage 1.
		unset GIT_EXEC_PATH
		if [ "$BIDONOV_PROFILE" = full ]; then
			# Use metadata from the growing stage-1 sysroot so packages
			# compile against matching headers and libraries instead of
			# host distribution pkg-config files.
			export PKG_CONFIG_PATH=
			# shellcheck disable=2030
			export PKG_CONFIG_SYSROOT_DIR="$TMPDIR/$STAGE1"
			# shellcheck disable=2030
			export PKG_CONFIG_LIBDIR="$TMPDIR/$STAGE1/usr/lib/pkgconfig:$TMPDIR/$STAGE1/usr/share/pkgconfig"
			# pkg-config would emit -I$STAGE1/usr/include here, which
			# precedes -isystem overrides such as systemd's. Suppress it
			# and provide the same directory as a system include path.
			# shellcheck disable=2030
			export PKG_CONFIG_SYSTEM_INCLUDE_PATH="$TMPDIR/$STAGE1/usr/include"
			# shellcheck disable=2030
			export C_INCLUDE_PATH="$TMPDIR/$STAGE1/usr/include${C_INCLUDE_PATH:+:$C_INCLUDE_PATH}"
			# shellcheck disable=2030
			export CPLUS_INCLUDE_PATH="$TMPDIR/$STAGE1/usr/include${CPLUS_INCLUDE_PATH:+:$CPLUS_INCLUDE_PATH}"
		fi
		# shellcheck disable=2030
		export LD_LIBRARY_PATH="$TMPDIR/$STAGE1/lib"
		# shellcheck disable=2030
		export PATH="$TMPDIR/$STAGE1/bin:$PATH"

		cd "$DUMMY_PACKAGE_DIR"
		LOGNAME=root BIDONOV_PROMPT=0 \
			"$UNSHARE" -r bidonov build
	)

	# Rebuild using libraries and toolchain built above.
	(
		setenv "$TMPDIR/$STAGE2"
		# Stage 1's git prepends its compiled-in exec path to PATH. Point it
		# at stage 1 so builtins do not resolve to the host's older git.
		# shellcheck disable=2031
		export GIT_EXEC_PATH="$TMPDIR/$STAGE1/usr/lib/git-core"
		# The compiler already searches the stage-1 sysroot; suppress
		# explicit -I entries for its system include directory so package
		# -isystem overrides keep working.
		# shellcheck disable=2031
		export PKG_CONFIG_SYSTEM_INCLUDE_PATH="$TMPDIR/$STAGE1/usr/include"
		# shellcheck disable=2031
		export LD_LIBRARY_PATH="$TMPDIR/$STAGE2/lib:$TMPDIR/$STAGE1/lib"
		# shellcheck disable=2031
		export PATH="$TMPDIR/$STAGE2/bin:$TMPDIR/$STAGE1/bin:/usr/bin"

		cmd_path="$(realpath "$(command -v cc)")"
		cmd_expected="$(realpath "$TMPDIR/$STAGE1/bin/cc")"

		[ "$cmd_path" = "$cmd_expected" ] || {
			cat <<EOF
Actual path of compiler binary differs!

Expected: $cmd_expected
Actual: $cmd_path
EOF

			exit 1
		}

		cd "$DUMMY_PACKAGE_DIR"

		PKG_CONFIG_PATH="" \
		PKG_CONFIG_SYSROOT_DIR="$TMPDIR/$STAGE1" \
		PKG_CONFIG_LIBDIR="$TMPDIR/$STAGE1/usr/lib/pkgconfig:$TMPDIR/$STAGE1/usr/share/pkgconfig" \
		CFLAGS="$CFLAGS --sysroot=$TMPDIR/$STAGE1" \
		CXXFLAGS="$CXXFLAGS --sysroot=$TMPDIR/$STAGE1" \
		LOGNAME=root BIDONOV_PROMPT=0 \
			"$UNSHARE" -r bidonov build
	)

	rm -rf "${TMPDIR:?}/$STAGE1"

	setenv ""

	srcdir_real="$(realpath "$XDG_CACHE_HOME/bidonov/sources")"
	rm -f "$XDG_CACHE_HOME/bidonov/sources"

	# Rebuild stage2 using itself.
	# The source cache stays writable because git recipes fetch during rebuild,
	# and the host resolver configuration is exposed inside the rebuilt root.
	created_resolv=""
	if [ ! -e "$TMPDIR/$STAGE2/etc/resolv.conf" ]; then
		created_resolv=1
	fi

	# The bind targets for TMPDIR and XDG_CACHE_HOME use absolute host paths.
	# Find the highest missing ancestor inside the stage root so bubblewrap's
	# mountpoint directories can be removed before creating the archive.
	created_tmp=""
	case $TMPDIR in
		/*)
			_rel=${TMPDIR#/}
			_walk="$TMPDIR/$STAGE2"
			while [ -n "$_rel" ]; do
				case $_rel in
					*/*) _part=${_rel%%/*}; _rel=${_rel#*/} ;;
					*)   _part=$_rel; _rel= ;;
				esac
				_walk="$_walk/$_part"
				if [ ! -e "$_walk" ]; then
					created_tmp=$_walk
					break
				fi
			done
			;;
	esac

	"$BWRAP" \
		--bind "$TMPDIR/$STAGE2" / \
		--dev /dev \
		--proc /proc \
		--tmpfs /tmp \
		--ro-bind /etc/resolv.conf /etc/resolv.conf \
		--bind "$TMPDIR" "$TMPDIR" \
		--bind "$XDG_CACHE_HOME" "$XDG_CACHE_HOME" \
		--bind "$srcdir_real" "$XDG_CACHE_HOME/bidonov/sources" \
		--ro-bind "$BASEDIR/rebuild.sh" /tmp/rebuild.sh \
		--ro-bind "$DUMMY_PACKAGE_DIR/depends" /tmp/depends \
		--uid 0 \
		--gid 0 \
		--die-with-parent \
		/bin/env -i \
			HOME="$XDG_CACHE_HOME" \
			SHELL=/bin/sh \
			USER=root \
			LOGNAME=root \
			BIDONOV_PROMPT=0 \
			BIDONOV_PROFILE="$BIDONOV_PROFILE" \
			TAR_OPTIONS="$TAR_OPTIONS" \
			AR="$AR" \
			CC="$CC" \
			CXX="$CXX" \
			NM="$NM" \
			RANLIB="$RANLIB" \
			CFLAGS="$CFLAGS" \
			CXXFLAGS="$CXXFLAGS" \
			MAKEFLAGS="$MAKEFLAGS" \
			XDG_CACHE_HOME="$XDG_CACHE_HOME" \
			PATH="$CHROOT_HACK_PATH:/usr/bin" \
			/bin/sh /tmp/rebuild.sh

	if [ "$created_resolv" = 1 ]; then
		rm -f "$TMPDIR/$STAGE2/etc/resolv.conf"
	fi
	if [ -n "$created_tmp" ]; then
		rm -rf "$created_tmp"
	fi

	# The in-chroot rebuild creates its dummy package under /tmp. Remove it
	# if a temporary directory located under /tmp kept it in the staged root.
	rm -rf "$TMPDIR/$STAGE2/tmp/pkg"

	for path in \
		usr/bin/bidonov \
		var/db/bidonov/installed/bidonov \
		etc/os-release
	do
		[ -e "$TMPDIR/$STAGE2/$path" ] || {
			printf 'Required bootstrap content is missing: /%s\n' "$path" >&2
			exit 1
		}
	done

	if [ "$COMPRESS" = 1 ]; then
		"$UNSHARE" -r tar --numeric-owner \
			-C "$TMPDIR/$STAGE2" -cJf "$OUTFILE" .
	else
		"$UNSHARE" -r tar --numeric-owner \
			-C "$TMPDIR/$STAGE2" -cf "$OUTFILE" .
	fi

	echo "Successfully built tarball at '$OUTFILE'"
)

ret="$?"

if [ "$ret" = 0 ]; then
	(
		cd "$OUTDIR"
		sha256sum "$OUTBASE" > "$OUTBASE.sha256"
	) || ret=$?
fi

[ "$ret" = 0 ] || echo "Build failed!" >&2

exit "$ret"
