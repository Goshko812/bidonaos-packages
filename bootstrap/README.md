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

The host needs rootless user namespaces (`unshare`), `bubblewrap` with
`libcap`, `bidonov` with the `bidonov-new` helper, `tar`, `xz`, `sha256sum`,
network access, and `/etc/resolv.conf` for git-backed recipes. The first
package in `BIDONOV_BOOTSTRAP_PACKAGES` must be `baselayout`.

Reproduce release archives from a BidonaOS host: stage 1 and 2 execute
newly built tools outside a chroot, so host runtime libraries (for example the
shared Perl library path) should match the packages being built. Both
`libcap` and `bubblewrap` are available as recipes in the `extra` repository
for preparing such a host. The source cache is reused from
`${XDG_CACHE_HOME:-$HOME/.cache}/bidonov/sources`.

Use one of the profile configurations in `profiles/` (or copy
`bootstrap/conf.example` to `bootstrap/conf` and adjust paths/build flags):

```sh
BIDONOV_BOOTSTRAP_CONF=profiles/minimal.conf ./bootstrap/bootstrap.sh
BIDONOV_BOOTSTRAP_CONF=profiles/full.conf    ./bootstrap/bootstrap.sh
```

`BIDONOV_BOOTSTRAP_CONF` may also be set to `bootstrap/conf`. The selected
profile is passed to recipes as `BIDONOV_PROFILE` and recorded in the finished
root at `/etc/bidonaos/profile`. See `docs/profiles.md` for details. Minimal
and full archives are built from the same recipe tree but separate bootstrap
runs because they use different libcs.

The default output is `bidonov-chroot-YY.MM.DD.tar.xz` in the current
directory. Pass an explicit versioned path to choose the release name:

```sh
./bootstrap/bootstrap.sh bidonov-chroot-0.2.0-minimal.tar.xz
```

The script also writes a matching `.sha256` checksum. It reuses the host's
`${XDG_CACHE_HOME:-$HOME/.cache}/bidonov/sources` source cache but keeps
binary caches and build state isolated in a temporary directory. An alternate
configuration can be selected with `BIDONOV_BOOTSTRAP_CONF`.

The script checks that the finished root contains `/etc/os-release`,
`/usr/bin/bidonov`, and `/var/db/bidonov/installed/bidonov` before archiving
it. Review the configuration and source licenses for every release, and keep
the installed package database in the archive.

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

This bootstrap is a minimal chroot build environment, not a full installable
OS image; see `docs/security.md` for the current security review and
limitations.

**Security notice:** Binutils 2.47 in this release is unpatched for
CVE-2026-90801, CVE-2026-90802, CVE-2026-90804, CVE-2026-90829,
CVE-2026-90830, CVE-2026-90831, CVE-2026-91779, and CVE-2026-91780. Do not
use its linker on untrusted object files.

Release archives are signed with the dedicated BidonaOS signing key:

```sh
./scripts/sign-bootstrap.sh bidonov-chroot-VERSION.tar.xz GPG-KEY-FINGERPRINT
```

The published public key is `signing/bidonaos-release-key.asc`. Its fingerprint
is `E0FC EB23 1232 4D2C DF86 B89D A562 1356 2113 9F2F`. Publish the archive,
checksum, detached signature, and fingerprint together as release assets. Keep
the private key offline and backed up securely; it expires on 2028-12-16.

## Contents and provenance

The bootstrap is assembled from the package recipes in this repository. Keep
the package database in the archive: it lets users rebuild the installed
system. Review the package list and build flags for every release, and retain
the source licenses and notices when redistributing packages. The staging root
carries those licenses under `/usr/share/licenses/<package>/`; keep that tree
in the archive. Remove temporary build caches and local recipe checkouts from
the staging root before packaging.
