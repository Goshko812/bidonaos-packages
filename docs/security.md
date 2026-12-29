# Bootstrap security review

BidonaOS 1.0.0 release note (2026-12-29): the master branch builds
the slim installer-only ISO with a curated linux-firmware package (only files
requested by the shipped kernel modules, plus AMD microcode and licenses),
zstd-19 initramfs, signed/checksum-verified optional binary package
repositories, and the kernel squashfs/overlay options. The 0.3.0 release note
below remains the baseline package-security review; no new package-specific
CVE review has been completed for 1.0.0. Do not treat the installer image as a
hardened system.

BidonaOS 0.3.0 release note (2026-12-24): the master branch builds
one glibc/systemd base and an installer-only live ISO. New base components
(Linux 6.18.70, linux-firmware 20261124, NetworkManager 1.58.1, wpa_supplicant
2.12.2, GRUB 2.16, OpenSSH 10.6p2, e2fsprogs 1.47.4, dosfstools 4.2, efivar 39,
efibootmgr 18, bash 5.3, tar 1.35, gzip 1.15, readline 8.3, libndp 1.9, and
bc 1.08.2) have been built from upstream sources but do not yet have the
package-by-package CVE review below. The live image runs the installer as root
and the installed system inherits the same Binutils 2.47 limitation for
untrusted object files. Do not treat this release as a hardened system.

Review date: 2026-12-21

BidonaOS 0.2.0 note (2026-12-22): the 0.2.0 release provides separate
`minimal` (musl/BusyBox) and `full` (glibc/systemd/D-Bus/PAM) bootstrap
archives built from the same recipe tree. Both include Binutils 2.47 and
remain subject to the Binutils limitations documented below for untrusted
object files. The added full-profile packages (glibc 2.44, systemd 263,
libxcrypt 4.5.2, D-Bus 1.16.6, Linux-PAM 1.7.4, kmod 34.4, libseccomp 2.6.2,
GCC 16.2.0, Python 3.15.3, and Perl 5.44.0) have been version-checked and
build-verified, but are not covered by the detailed CVE review below, which
applies to the 0.1.0 archive. Both profiles remain minimal chroot build
environments, not hardened installable OS images.

BidonaOS 0.1.0 review note (2026-12-21): this review covers the 0.1.0 bootstrap
archive built from the release recipes. It contains the 20 base packages,
including Binutils 2.47-2, OpenSSL 4.1.1-4 with bundled libretls 3.8.1, XZ
5.8.5-2, Git 2.56.1-2, BusyBox 1.38.0-3, Perl 5.44.0-2, and musl 1.2.6-2.
OpenSSL 4.1.1 was re-reviewed for this archive as documented below. Binutils
2.47-2 remains the latest upstream release available at the review date, so
the CVE disclosures in this review continue to apply to the 0.1.0 archive.

This review covers the base package set used for the BidonaOS 0.1.0 bootstrap
archive. The bootstrap is a minimal chroot build environment, not a full
installable operating system image; the Linux kernel, bootloader, hardware
setup, services, and users remain the system maintainer's responsibility.
Security-sensitive or untrusted workloads should not rely on this bootstrap as
a hardened system.

## Binutils 2.47-2

The recipe is built with `--enable-targets=x86_64-pep` and without GDB. The
following advisories were reviewed against the release tarball and the applied
patches:

### Patched or fixed

- CVE-2026-19548: fixed by upstream commit
  `d9ab6e42e739fe826b02a5f868586132ea2d893a` (PR ld/24600).
- CVE-2026-90828: fixed by OE backport of PR 34450.
- CVE-2026-91781: fixed by OE backport of commit
  `7322e9bc30cb282575a701c307851fd3d66fee68`.
- CVE-2026-91782: fixed by OE backports 1 through 5 of commits
  `d1268210b6f6eddd267a4ebe4b7d36b802af628d`,
  `471130b39c03623ec6d78ece377ff4da3f6bfe7b`,
  `283d3198beda5110a8417fd09b336a34bbd2705c`,
  `0a84e5602163e9f95a6f137ced28aff0507ce790`, and
  `a692a633d407995a5ce87e84a0b1032e9ac51360`. The second backport also
  covers CVE-2026-90803.
- CVE-2026-3441, CVE-2026-3442: CVE records list affected versions as before
  2.47; binutils 2.47 is unaffected.
- CVE-2026-4647, CVE-2026-6846, CVE-2026-15003: fixed in upstream 2.47.
- CVE-2026-19582: CVE record is REJECTED (false positive under upstream
  security policy).
- CVE-2026-18220: affects the DLX ELF backend and requires the DLX target to
  be built (typically `--enable-targets=all`). This recipe does not enable
  the DLX target.

### Known Binutils 2.47 vulnerabilities

The package does not include the unverified candidate hardening for these
reports. CVE records list Binutils 2.47 as affected; treat this package and any
bootstrap containing it as vulnerable when processing untrusted object files:

- CVE-2026-90801 (PR 34442)
- CVE-2026-90802 (PR 34443)
- CVE-2026-90804 (PR 34445)
- CVE-2026-90829 (PR 34451)
- CVE-2026-90830 (PR 34452)
- CVE-2026-90831 (PR 34454)
- CVE-2026-91779 (PR 34446)
- CVE-2026-91780 (PR 34447)

The public attachments were tested against candidate-patched builds, but that
did not establish fixes for all reported paths. In particular, CVE-2026-90802
and CVE-2026-90830 remain inconclusive because the available attachments were
rejected before reaching their reported vulnerable paths. The full `make
check-ld` run also had 37 unexplained failures; a targeted ELF group, EH-frame,
and x86-64 TLS run passed 29 tests. The candidate hardening has been removed
rather than shipped as a purported fix.

Do not treat this bootstrap as a hardened environment for arbitrary untrusted
object files. The `0.1.0` archive contains Binutils 2.47 and should be treated
as vulnerable to the CVEs listed above. No fixed upstream Binutils release was
available at the review date; the latest release in the upstream archives is
still 2.47.

## OpenSSL 4.1.1-4 and bundled libretls 3.8.1

OpenSSL 4.1.1 was released on 2026-12-01 as a security patch release in the
current maintained 4.1 branch. It fixes 16 CVEs that affected 4.1.0 before
4.1.1. The most severe are rated Moderate:

- CVE-2026-120665: ECH server name verification bypass after
  HelloRetryRequest; affects TLS clients configured to use ECH.
- CVE-2026-120667: heap buffer overflow when re-encoding cached ASN.1 items
  larger than `INT_MAX`.
- CVE-2026-123780: unbounded memory growth in the ECH transcript buffer from
  repeated ClientHellos; affects default TLS/DTLS server configurations.

The other advisories fixed in 4.1.1 are rated Low. They cover AES-SIV and
AES-GCM-SIV authentication handling, Suite B TLS 1.3 key-share processing,
QUIC stream/fragment and connection-ID resource handling, QUIC retransmission
and peer-detection handling, DANE NULL dereference handling, PEM
`X509_INFO` stack cleanup, CMS EC group-order handling, and relative CRL
distribution point verification. The OpenSSL 4.1 vulnerability page listed no
security advisories published after the 2026-12-01 4.1.1 release as of this
review date.

The recipe builds OpenSSL 4.1.1 from the verified upstream release tarball
using the shared-library `linux-x86_64` configuration with `no-unit-test` and
without an external FIPS provider. It also builds bundled libretls 3.8.1
against the system OpenSSL for libtls consumers; libretls is not covered by
OpenSSL's advisory process and had no separate advisories recorded in the
distribution trackers checked at the review date, so its upstream changes
should be reviewed when updating it.

## Other bootstrap packages

- BusyBox 1.38.0-3: includes the CVE-2026-136411 tftpd fix and a compatibility
  patch for Linux 6.18 CBQ UAPI removal. `CONFIG_TFTPD=y` remains enabled.
- Perl 5.44.0-2: backports CVE-2026-15534 (p1/p2), CVE-2026-82560 (p1/p2),
  CVE-2026-148636, and updates bundled modules File::Path 2.23
  (CVE-2026-139841/139842/139843/139845), Module::Load 0.40
  (CVE-2026-151128/151129), and CPAN::Meta::YAML 0.021.
- musl 1.2.6-2: existing patches cover CVE-2026-6042, CVE-2026-40200, and
  CVE-2026-107891.
- bzip2 1.0.8-2: includes the CVE-2026-42250 fix.
- curl 8.24.0-3: disables legacy OpenSSL ENGINE code explicitly with
  `-DOPENSSL_NO_ENGINE`, matching OpenSSL 4.1.1, which removed engine support
  and no longer exports `ENGINE` symbols.
- openssl 4.1.1-4: same upstream 4.1.1 sources and review as above; the
  package revision makes the certificate-refresh hook honor `BIDONOV_ROOT` so
  bootstrap stages populate `cert.pem` in the target root instead of the host.
- pigz 2.8-1: upgraded from 2.6 because the 2.6 source archive is no longer
  published at the recipe URL; 2.8 is the current maintained upstream release.
- XZ 5.8.5 and Git 2.56.1 were reviewed as current maintained releases
  covering the advisories cited during this audit. OpenSSL 4.1.1 and bundled
  libretls 3.8.1 are reviewed above.

## License and notice review

The 0.1.0 archive carries license and notice files under
`/usr/share/licenses/<package>/` for all 20 installed base packages:

- GNU toolchain and utilities: binutils, bison, flex, gcc, gawk, m4, make.
- System/runtime libraries and tools: musl, zlib, busybox, bzip2, curl, git,
  openssl, perl, pigz, xz, linux-headers.
- Project components: bidonov and baselayout include the repository MIT
  license.

License files for packages updated during this review were refreshed from the
corresponding source archives. Each package recipe installs its license files
into `/usr/share/licenses/<package>/`, and the package database manifests list
those files so package tarballs, manifests, and the staging root stay
consistent. The two project-owned packages, `bidonov` and `baselayout`, ship
the repository MIT license. Pigz ships the upstream license text from its
README.
