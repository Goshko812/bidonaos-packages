# Maintainer: Levente Polyak <anthraxx[at]archlinux[dot]org>
# Maintainer: Anatol Pomozov <anatol.pomozov@gmail.com>
# Maintainer: Christian Heusel <gromit@archlinux.org>
# Contributor: Allan McRae <allan@archlinux.org>
# Contributor: Jan de Groot <jgc@archlinux.org>

pkgbase=gdb
# gdb-common is a package that contains files common for all cross compiled versions
# of gdb (for arm/avr/...)
pkgname=(gdb gdb-common gdb-minimal)
pkgver=18.1
pkgrel=5
pkgdesc='The GNU Debugger'
arch=(x86_64)
url='https://www.gnu.org/software/gdb/'
license=(GPL-3.0-or-later LGPL-3.0-or-later)
makedepends=(
  bash
  expat
  glibc
  gmp
  libgcc
  mpfr
  ncurses
  python
  readline
  source-highlight
  texinfo
  xxhash
  xz
  zstd
)
source=(https://ftp.gnu.org/gnu/gdb/${pkgname}-${pkgver}.tar.xz{,.sig}
        gdb-18.1-fix-crashes.patch
        gdb-add-index-reproducible.patch)
sha1sums=('129db232e869bc23c37fef6be54710728e8f7e39'
          'SKIP'
          '00a01dd414efe60621506c6b79d7f7f7ec2d67c8'
          'b9628e96b0d9facb91f80ae1472f6b71ad00d8ae')
b2sums=('9cf68cd96ecd1b2f51235f80f30d4024eadea7e11fe8af1cde0103176c622b770d79fde2205739fad8fe314ffecddd450626976e1897b04899027d0d88f30e1d'
        'SKIP'
        'b9bf66a9d1c956c3f490a92f362f0dfa2ce03668417d28f3fb8a54a67c628690d3252fcaf7c17248d9d9791409548b28d89815ba006ec9d3540cb916d129f813'
        '64ade6dede2400f34b9ff6a8deab258d32ad2ae683646ae04a1b056978a9a9c6e35dec8c21879fcbce608aca08d13b1e1a60386fe3429ed2610e14c441e70fcb')
validpgpkeys=('F40ADB902B24264AA42E50BF92EDB04BFF325CF3') # Joel Brobecker

prepare() {
  cd gdb-$pkgver
  # fix crashes whenusing debuginfod https://sourceware.org/bugzilla/show_bug.cgi?id=34707
  patch -p1 -i ../gdb-18.1-fix-crashes.patch
  # multiple worker threads make .gdb_index non-reproducible, use single-thread
  patch -p1 -i ../gdb-add-index-reproducible.patch
}

build() {
  cd gdb-$pkgver

  local _confflags=(
    --prefix=/usr
    --disable-nls
    --enable-source-highlight
    --enable-tui
    --enable-targets=all
    --without-guile
    --with-system-readline
    --with-python=/usr/bin/python
    --with-system-gdbinit=/etc/gdb/gdbinit
  )

  local _minimal_confflags=(
    --without-expat
    --disable-tui
    --without-python
    --disable-inprocess-agent
    --disable-source-highlight
  )

  (
    mkdir -p build-minimal && cd "$_"
    ../configure \
      "${_confflags[@]}" \
      "${_minimal_confflags[@]}"
    make -O
  )

  mkdir -p build && cd build
  ../configure \
    "${_confflags[@]}"
  make -O
}

package_gdb-common() {
  depends=(python)

  cd gdb-$pkgver/build
  make -C gdb/data-directory DESTDIR="$pkgdir" install
}

package_gdb() {
  depends=(
    bash
    expat
    libgcc
    libstdc++
    gdb-common=$pkgver
    glibc
    gmp
    libelf
    liblzma.so
    libmpfr.so
    libncursesw.so
    libreadline.so
    libxxhash.so
    libzstd.so
    mpfr
    ncurses
    python
    readline
    source-highlight
    xxhash
    xz
    zstd
  )
  provides=(gdb-minimal)
  backup=(etc/gdb/gdbinit)

  cd gdb-$pkgver/build
  make -C gdb DESTDIR="$pkgdir" install
  make -C gdbserver DESTDIR="$pkgdir" install

  # install "custom" system gdbinit
  install -dm 755 "$pkgdir/etc/gdb"
  touch "$pkgdir/etc/gdb/gdbinit"

  # comes from gdb-common
  rm -r "$pkgdir/usr/share/gdb/"
}

package_gdb-minimal() {
  pkgdesc+=" - minimal version primarily for gdb-add-index usage"
  depends=(
    bash
    libgcc
    libstdc++
    glibc
    gmp
    libelf
    liblzma.so
    libmpfr.so
    libncursesw.so
    libreadline.so
    libxxhash.so
    libzstd.so
    mpfr
    ncurses
    readline
    xxhash
    xz
    zstd
  )
  conflicts=(gdb)

  cd gdb-$pkgver/build-minimal
  make -C gdb DESTDIR="$pkgdir" install

  # workaround to ensure proper debuginfo
  # https://gitlab.archlinux.org/pacman/pacman/-/work_items/228
  mv -v "$pkgdir"/usr/bin/gdb{,-minimal}
  ln -sv gdb-minimal "$pkgdir"/usr/bin/gdb

  rm -rv "$pkgdir"/usr/{include,share}
  rm -v "$pkgdir"/usr/bin/{gcore,gstack}
}

# vim: ts=2 sw=2 et:
