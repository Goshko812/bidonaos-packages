# Profiles and presets

Build profiles were removed from the `master` branch for BidonaOS 0.3.0.
Modern BidonaOS has one glibc/systemd base and one compiler target
(`x86_64-pc-linux-gnu`). Do not mix musl and glibc binaries or libraries in a
root filesystem: they use different ABIs, loaders, and compiler targets.

The old two-profile setup is preserved in the `0.2.0` tag and release:

- `minimal`: musl + BusyBox + `baseinit`, no D-Bus/systemd.
- `full`: glibc + systemd + D-Bus + PAM.

Those bootstrap archives and their `/etc/bidonaos/profile` metadata remain
valid for reproducing 0.2.0 roots, but no 0.3.0 recipe reads a profile file.

## Presets

Installer presets are package manifests on the single glibc base. They choose
which packages are built and installed, never the libc or toolchain:

- `presets/plasma.list`: standard KDE Plasma 6 Wayland desktop (default).
- `presets/base.list`: non-desktop base system.

Recipes that used to branch on `BIDONOV_PROFILE` now build only the glibc
variant. `core/musl`, `core/baseinit`, `extra/libudev-zero`, and `extra/mdevd`
remain in the tree as optional software recipes, but they are not part of the
0.3.0 base or installer presets.
