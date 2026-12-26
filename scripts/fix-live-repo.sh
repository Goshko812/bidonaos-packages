#!/bin/sh
# Patch the pinned recipe snapshot in a running BidonaOS installer shell.
# Run from the live installer's "s: shell" on the download-error screen.
set -eu

TARGET=/mnt
PATCH_ONLY=0
for arg in "$@"; do
    case $arg in
        --patch-only) PATCH_ONLY=1 ;;
        *) TARGET=$arg ;;
    esac
done
REPO="$TARGET/var/lib/bidonaos/repo"

if [ ! -d "$REPO/extra" ] || [ ! -d "$REPO/wayland" ]; then
    echo "BidonaOS target recipe snapshot not found at $REPO" >&2
    echo "Run this from the installer error-shell while the target is mounted." >&2
    exit 1
fi

CHANGED_PKGS=""
write_file() {
    path=$1
    tmp="${path}.new.$$"
    mkdir -p "${path%/*}"
    cat > "$tmp"
    if [ ! -e "$path" ] || ! cmp -s "$path" "$tmp"; then
        mv -f "$tmp" "$path"
        case ${path##*/} in
            sources|checksums)
                rel=${path#"$REPO"/}
                pkg=${rel#*/}
                pkg=${pkg%%/*}
                CHANGED_PKGS="${CHANGED_PKGS} ${pkg}"
                ;;
        esac
    else
        rm -f "$tmp"
    fi
}

# Pin correct upstream source URLs (some GitLab archives changed format) and
# their current checksums for the 0.3.0 Plasma closure.
write_file "$REPO/extra/freetype-harfbuzz/sources" <<'EOF'
https://download-mirror.savannah.gnu.org/releases/freetype/freetype-2.15.0.tar.xz freetype
https://github.com/harfbuzz/harfbuzz/archive/refs/tags/15.2.0.tar.gz harfbuzz
EOF

write_file "$REPO/extra/libsodium/sources" <<'EOF'
https://download.libsodium.org/libsodium/releases/libsodium-1.0.22.tar.gz
EOF

write_file "$REPO/extra/libglvnd/sources" <<'EOF'
https://gitlab.freedesktop.org/glvnd/libglvnd/-/archive/v1.7.1/libglvnd-v1.7.1.tar.bz2
EOF

write_file "$REPO/extra/libglvnd/checksums" <<'EOF'
a5bf26f16ca07af2241a19e4852f073c6fcda182966ed6d18a80f3cc0806faad
EOF

write_file "$REPO/extra/bolt/checksums" <<'EOF'
f3668dda4f0533e79e2653aa76d4a4cb4d07437e85280cd28327dc46870b0938
EOF

write_file "$REPO/wayland/libinput/sources" <<'EOF'
https://gitlab.freedesktop.org/libinput/libinput/-/archive/VERSION/libinput-VERSION.tar.gz
EOF

write_file "$REPO/wayland/libinput/checksums" <<'EOF'
53639c9cfb7b7d8f61fa9e8e15b741eae8d224e3b819d7aa9ebfd6efda1fec98
EOF

write_file "$REPO/extra/libxrender/sources" <<'EOF'
https://xorg.freedesktop.org/releases/individual/lib/libXrender-0.9.13.tar.xz
EOF

write_file "$REPO/extra/libxrender/checksums" <<'EOF'
3fe88c609df6782e1e7af2e4de36b2563d70cd70ff7dcb1cda561ad64912bb64
EOF

write_file "$REPO/extra/sndio/sources" <<'EOF'
http://sndio.org/sndio-VERSION.tar.gz
EOF

write_file "$REPO/extra/mandoc/sources" <<'EOF'
http://mandoc.bsd.lv/snapshots/mandoc-VERSION.tar.gz
patches/mandoc-no-warn.patch
EOF

write_file "$REPO/extra/libcanberra/sources" <<'EOF'
https://deb.debian.org/debian/pool/main/libc/libcanberra/libcanberra_0.30.orig.tar.xz
EOF

write_file "$REPO/extra/libcanberra/checksums" <<'EOF'
c2b671e67e0c288a69fc33dc1b6f1b534d07882c2aceed37004bf48c601afa72
EOF

write_file "$REPO/extra/libcanberra/build" <<'EOF'
#!/bin/sh -e
./configure \
    --prefix=/usr \
    --libdir=/usr/lib \
    --sysconfdir=/etc \
    --localstatedir=/var \
    --disable-static \
    --disable-gtk-doc \
    --disable-gtk3 \
    --with-builtin=dso \
    --enable-null \
    --disable-oss \
    --enable-alsa \
    --enable-pulse
# Build serially: plugin targets can race under parallel make.
make -j1
make -j1 DESTDIR="$1" install
rm -f "$1"/usr/lib/*.la "$1"/usr/lib/gtk-3.0/modules/*.la
rm -rf "$1"/usr/share/gnome "$1"/usr/share/gdm
EOF
chmod +x "$REPO/extra/libcanberra/build"

write_file "$REPO/extra/icu/build" <<'EOF'
#!/bin/sh -e

# The ICU4C release tarball places its build tree under icu/source; bidonov
# strips the top-level icu directory, leaving source/ at the build root.
cd source

if [ ! -x ./configure ]; then
    if [ -x ./autogen.sh ]; then
        NOCONFIGURE=1 ./autogen.sh
    elif [ -x ./bootstrap ]; then
        NOCONFIGURE=1 ./bootstrap
    else
        autoreconf -fi
    fi
fi
./configure \
    --prefix=/usr \
    --libdir=/usr/lib \
    --sysconfdir=/etc \
    --localstatedir=/var \
    --disable-static
make
make DESTDIR="$1" install
EOF
chmod +x "$REPO/extra/icu/build"

# avahi's autogen.sh invokes gettextize; without the build dependency it
# turns into a sed command that reads from the installer terminal and blocks.
AVAHI_DEPS="$REPO/extra/avahi/depends"
if [ -f "$AVAHI_DEPS" ] && ! grep -qx 'gettext make' "$AVAHI_DEPS"; then
    printf 'gettext make\n' >> "$AVAHI_DEPS"
fi

MESA_DEPS="$REPO/extra/mesa/depends"
if [ -f "$MESA_DEPS" ] && ! grep -qx 'libxrandr' "$MESA_DEPS"; then
    printf 'libxrandr\n' >> "$MESA_DEPS"
fi

# Git-based X.Org library recipes run autogen.sh, which needs the m4 macros.
for pkg in libfontenc libxfont2 libxi libxpm libxtst xorg-server xorg-xkbcomp; do
    deps="$REPO/extra/$pkg/depends"
    if [ -f "$deps" ] && ! grep -qx 'xorg-util-macros make' "$deps"; then
        printf 'xorg-util-macros make\n' >> "$deps"
    fi
done

# Discard cached source files only for recipes whose source URL or checksum
# actually changed, so rerunning this script does not re-download valid files.
if [ -n "$CHANGED_PKGS" ]; then
    CACHE="$TARGET/var/cache/bidonaos-builder/bidonov/sources"
    for pkg in $CHANGED_PKGS; do
        rm -rf "${CACHE:?}/$pkg"
    done
fi
# The interrupted crate build may have left an inconsistent parallel build;
# always start libcanberra from a clean source cache (the tarball is tiny).
rm -rf "$TARGET/var/cache/bidonaos-builder/bidonov/sources/libcanberra"
rm -rf "$TARGET/var/cache/bidonaos-builder/bidonov/sources/mandoc"
rm -rf "$TARGET/var/cache/bidonaos-builder/bidonov/sources/sndio"

# Fix setuid bits in the staged target so su/login/passwd work after reboot.
for bin in usr/bin/su usr/bin/login usr/bin/busybox-suid; do
    if [ -e "$TARGET/$bin" ]; then
        if [ "$(id -u)" = 0 ]; then
            chown 0:0 "$TARGET/$bin"
        fi
        chmod u+s "$TARGET/$bin"
    fi
done

echo "Live installer recipe snapshot patched successfully."
if [ "$PATCH_ONLY" = 1 ]; then
    echo "Type 'exit' to return to the installer, then choose Retry (r)."
    exit 0
fi
echo "Starting installation resume..."
curl -fsSL https://raw.githubusercontent.com/Goshko812/bidonaos-packages/master/scripts/resume-live-install.sh | sh
