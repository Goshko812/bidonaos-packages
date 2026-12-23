# Maintainer: Thomas Dziedzic < gostrc at gmail >
# Contributor: François Charette <firmicus ατ gmx δοτ net>
# Contributor: Alex Dioso <adioso->gmail*com>

pkgname=perl-clone
pkgver=0.53
pkgrel=1
pkgdesc='Recursive copy of nested objects.'
arch=('x86_64')
url='https://github.com/cpan-authors/Clone'
license=('Artistic-1.0-Perl' 'GPL-1.0-or-later')
depends=('perl')
checkdepends=('perl-b-cow')
options=('!emptydirs')
source=("https://cpan.metacpan.org/authors/id/A/AT/ATOOMIC/Clone-$pkgver.tar.gz")
sha512sums=('51ebaa680171a2cf7c55b3b7d6c00461aeeb91b887a7ccb9994af0366759d923d62e714ab5a976c3fe486eb4e1f2366ba44f3a7ca7f7cdc6f0dbca978dabde08')

build() {
  cd Clone-$pkgver
  PERL_MM_USE_DEFAULT=1 perl Makefile.PL INSTALLDIRS=vendor
  make
}

check() {
  cd Clone-$pkgver
  make test
}

package() {
  cd Clone-$pkgver
  make DESTDIR="$pkgdir" install
}
