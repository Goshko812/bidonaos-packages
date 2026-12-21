# BidonaOS bootstrap

The bootstrap archive is a minimal, already-built BidonaOS root filesystem. It
contains the compiler toolchain, base utilities, `bidonov`, and the installed
package database needed to continue building the system. The Linux kernel and
bootloader are installed separately.

## Build the bootstrap archive

`bootstrap/bootstrap.sh` is the BidonaOS fork of KISS's `kiss-bootstrap`
tooling from `kiss-community/maintainer-utils`. It builds the bootstrap
package set with `bidonov` in three stages: an initial build using the host
toolchain, a rebuild using the first-stage toolchain and libraries, and a
final rebuild inside the resulting root with `bubblewrap`.

The host needs rootless user namespaces (`unshare`), `bubblewrap`, `bidonov`
with the `bidonov-new` helper, `tar`, `xz`, and `sha256sum`. The first package
in `BIDONOV_BOOTSTRAP_PACKAGES` must be `baselayout`.

Create a local configuration from the example and adjust the repository paths
and build flags:

```sh
cp bootstrap/conf.example bootstrap/conf
./bootstrap/bootstrap.sh
```

The default output is `bidonov-chroot-YY.MM.DD.tar.xz` in the current
directory. Pass an explicit versioned path to choose the release name:

```sh
./bootstrap/bootstrap.sh bidonov-chroot-0.1.0-preview.4.tar.xz
```

The script also writes a matching `.sha256` checksum. It reuses the host's
`${XDG_CACHE_HOME:-$HOME/.cache}/bidonov/sources` source cache but keeps
binary caches and build state isolated in a temporary directory. An alternate
configuration can be selected with `BIDONOV_BOOTSTRAP_CONF`.

The script checks that the finished root contains `/etc/os-release`,
`/usr/bin/bidonov`, and `/var/db/bidonov/installed/bidonov` before archiving
it. Review the configuration and source licenses for every release, and keep
the installed package database in the archive.

Note: the `0.1.0-preview.4` preview archive was produced with the staging-root
workflow below. The three-stage `bootstrap.sh` helper is retained from the
upstream KISS tooling; its unprivileged stage 1 and 2 builds run installed
packages directly on the host rather than in a chroot, so hosts with absolute
runtime library paths (for example a shared `libperl`) or different tar
ownership behavior may require host-specific adjustments.

## Package an existing bootstrap root

To package a staging root that was built separately, install the base packages
into the staging root, then run:

```sh
./scripts/package-bootstrap.sh /path/to/staging-root VERSION
```

The staging root must identify itself as `BidonaOS` in `/etc/os-release`, have
`/usr/bin/bidonov`, and contain the installed package record for bidonov at
`/var/db/bidonov/installed/bidonov`. The script creates
`bidonov-chroot-VERSION.tar.xz` and its SHA-256 checksum in the current
directory.

This bootstrap is a preview chroot environment, not a full installable OS
release; see `docs/security.md` for the current security review and the
residual risk acceptance that applies only to the preview.

**Security notice:** Binutils 2.47 in this preview is unpatched for
CVE-2026-90801, CVE-2026-90802, CVE-2026-90804, CVE-2026-90829,
CVE-2026-90830, CVE-2026-90831, CVE-2026-91779, and CVE-2026-91780. Do not
use its linker on untrusted object files.

Signing and publication of refreshed preview archives remain on hold unless
explicitly authorized. If a preview is authorized for signing, sign it with
the dedicated BidonaOS signing key:

```sh
./scripts/sign-bootstrap.sh bidonov-chroot-VERSION.tar.xz GPG-KEY-FINGERPRINT
```

The published public key is `signing/bidonaos-release-key.asc`. Its fingerprint
is `E0FC EB23 1232 4D2C DF86 B89D A562 1356 2113 9F2F`. When publication is
authorized, publish the archive, checksum, detached signature, and fingerprint
as release assets. Keep the private key offline and backed up securely; it
expires on 2028-12-16.

## Contents and provenance

The bootstrap is assembled from the package recipes in this repository. Keep
the package database in the archive: it lets users rebuild the installed
system. Review the package list and build flags for every release, and retain
the source licenses and notices when redistributing packages. The staging root
carries those licenses under `/usr/share/licenses/<package>/`; keep that tree
in the archive. Remove temporary build caches and local recipe checkouts from
the staging root before packaging.
