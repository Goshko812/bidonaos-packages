# Build profiles

BidonaOS keeps one recipe tree (`core/`, `extra/`, `wayland/`) and uses build
profiles to select the libc/toolchain and package set for a bootstrap root.
A profile is a build configuration, not a separate repository tree.

## Profiles

- **`minimal`**: musl + BusyBox + `baseinit`/runit applets, no D-Bus/systemd
  (the 0.1.0-era setup; kept and maintained as an option).
- **`full`**: glibc + systemd + D-Bus + normal Linux services (available in
  0.2.0; desktop services such as NetworkManager and PipeWire are later work).

Profile bootstrap configurations live in:

```text
profiles/minimal.conf
profiles/full.conf
```

Build a profile archive with the same bootstrap script and recipe tree:

```sh
BIDONOV_BOOTSTRAP_CONF=profiles/minimal.conf \
    ./bootstrap/bootstrap.sh bidonov-chroot-0.2.0-minimal.tar.xz

BIDONOV_BOOTSTRAP_CONF=profiles/full.conf \
    ./bootstrap/bootstrap.sh bidonov-chroot-0.2.0-full.tar.xz
```

`BIDONOV_PROFILE` is exported by `bootstrap/bootstrap.sh` for all build stages.
The generated `/etc/bidonaos/profile` records the profile in the resulting root;
build scripts read the environment first, then that file, and default to
`minimal` when neither is present (which keeps existing 0.1.0 chroots working).

## Single-source recipe conditionals

Shared recipes must not be duplicated into profile-specific directories. When a
recipe has libc-specific build flags, patches, or source choices, it reads the
active profile and branches inside the same recipe. For example:

```sh
if [ -z "${BIDONOV_PROFILE:-}" ] && [ -r /etc/bidonaos/profile ]; then
    . /etc/bidonaos/profile
fi
: "${BIDONOV_PROFILE:=minimal}"

case "$BIDONOV_PROFILE" in
    full) target=x86_64-pc-linux-gnu ;;
    *)    target=x86_64-pc-linux-musl ;;
esac
```

Currently this is used for `core/gcc` (target triple and LTO plugin path),
`extra/mesa` (musl-only ELF TLS workaround), `extra/libelf` (musl-only patch),
`extra/firefox` (musl-only `prctl.h` workaround), and `extra/rust` (musl or
glibc bootstrap artifacts and target triple). `core/glibc` intentionally
refuses to build outside the `full` profile.

The full profile currently adds the foundation packages `glibc`, `libxcrypt`,
`dbus`, `pam`, `kmod`, `libseccomp`, `systemd`, and the Python Jinja2 stack
needed to build systemd. The remaining full desktop services are the next
integration step.

## Full-profile bootstrap host

The bootstrap exposes the stage-1 target libraries through `LD_LIBRARY_PATH`
while host tools are still running. For the full profile this includes the
target glibc, so the host dynamic loader and libc must be the same version as
`core/glibc` or newer (currently glibc 2.44). Building the full profile from a
0.1.0 musl BidonaOS root is not supported without a cross-bootstrap.

Build the full profile inside an existing full-profile root or on a glibc host
with a matching/newer glibc runtime. Once a full-profile root exists it can
rebuild itself. The bootstrap script points stage 2's git at stage 1's
`git-core` so new git builtins are not shadowed by an older host git.

Packages that are different software (for example `core/musl` vs `core/glibc`,
or `core/baseinit` vs `core/systemd`) remain separate recipes in `core/`.

In the full profile, BusyBox still provides fallback applets for commands not
supplied by the selected packages, but it does not own conflicts. Later
packages park conflicting commands as alternatives; `bootstrap/rebuild.sh`
activates those non-BusyBox alternatives before the in-chroot rebuild so
normal `gawk`, `util-linux`, `kmod`, `ncurses`, and `systemd` tools are used
and remain active after BusyBox is reinstalled. The full bootstrap also builds
systemd with POSIX `sh` helpers rather than requiring `bash`.

## Bootstrap artifacts

The minimal and full profiles need separate prebuilt bootstrap archives because
each contains a toolchain and core rootfs built for a different libc. They are
generated from the same recipes and bootstrap script; no recipe tree is
duplicated.

Do not mix packages built for different profiles in the same root filesystem.
Choose the profile when installing/building the bootstrap root and stay on it.
