# BidonaOS bootstrap

The bootstrap archive is a minimal, already-built BidonaOS root filesystem. It
contains the compiler toolchain, base utilities, `bidonov`, and the installed
package database needed to continue building the system. The Linux kernel and
bootloader are installed separately.

## Package a bootstrap root

Build the base packages in a clean BidonaOS environment, install them into a
staging root, then package that root:

```sh
./scripts/package-bootstrap.sh /path/to/staging-root VERSION
```

The staging root must identify itself as `BidonaOS` in `/etc/os-release`, have
`/usr/bin/bidonov`, and contain the installed package record for bidonov at
`/var/db/bidonov/installed/bidonov`. The script creates
`bidonov-chroot-VERSION.tar.xz` and its SHA-256 checksum in the current
directory.

Sign the archive with the dedicated BidonaOS signing key:

```sh
./scripts/sign-bootstrap.sh bidonov-chroot-VERSION.tar.xz GPG-KEY-FINGERPRINT
```

The published public key is `signing/bidonaos-release-key.asc`. Its fingerprint
is `E0FC EB23 1232 4D2C DF86 B89D A562 1356 2113 9F2F`. Publish the archive,
checksum, detached signature, and fingerprint as release assets. Keep the
private key offline and backed up securely; it expires on 2028-12-16.

## Contents and provenance

The bootstrap is assembled from the package recipes in this repository. Keep
the package database in the archive: it lets users rebuild the installed
system. Review the package list and build flags for every release, and retain
the source licenses and notices when redistributing packages.
