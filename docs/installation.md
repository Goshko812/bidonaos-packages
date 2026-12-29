# Installing BidonaOS 0.2.0

> **0.2.0 documentation:** This guide describes the 0.2.0 chroot bootstrap
> archives and manual installation. For the 1.0.0 installer ISO, TTY installer,
> binary package repositories, and source-based preset installation, see
> [1.0.0-installation.md](1.0.0-installation.md). The 0.3.0 installer guide is
> preserved in [0.3.0-installation.md](0.3.0-installation.md). The 0.2.0
> archives remain available from the `0.2.0` tag/release.

This guide describes installing the BidonaOS 0.2.0 bootstrap from the live
CD/USB of another Linux distribution, following the same general workflow as
the KISS installation guide. The 0.2.0 release ships two bootstrap archives
built from the same recipe tree:

- `bidonov-chroot-0.2.0-minimal.tar.xz` selects the `minimal` profile (musl,
  BusyBox, and `baseinit`).
- `bidonov-chroot-0.2.0-full.tar.xz` selects the `full` profile (glibc,
  systemd, D-Bus, and PAM foundation; desktop services are later work).

Choose one archive; do not mix packages between profiles. Each bootstrap is a
minimal chroot build environment, not a full installable operating system
image. The Linux kernel is built and installed manually, and the bootloader,
hardware setup, services, and users remain the system maintainer's
responsibility.

> **Security notice:** BidonaOS 0.2.0 uses Binutils 2.47 in both profiles and
> must not be treated as a hardened environment for untrusted object files.
> See [security.md](security.md) for the reviewed advisories and limitations.

You need root access, network connectivity, partition and filesystem tools,
`tar`, `xz`, and a prepared `/etc/fstab` for the target system.

## Prepare the live environment and target

Boot the live environment, log in as root, connect to the network, and prepare
your disks, partitions, and filesystems. Mount the target root filesystem at
`/mnt`, and create and mount any separate filesystems you need (for example
`/boot` or an EFI system partition). Have the target `/etc/fstab` ready.

Research your hardware and make note of the kernel features, drivers, firmware,
and filesystem support you will need later in the manual kernel build.

## Download and verify the bootstrap

Bootstrap archives are named `bidonov-chroot-VERSION-PROFILE.tar.xz`. The
0.2.0 release archives are `bidonov-chroot-0.2.0-minimal.tar.xz` and
`bidonov-chroot-0.2.0-full.tar.xz`. Obtain the archive you need, and its
accompanying `.sha256` and detached `.asc` files, from the release location.
Release archives are signed with the BidonaOS release key.

The 0.2.0 archives have SHA-256:

- minimal: `267ccc1c78369bd9ff5ddbc8a74c464bf8d81716f9fd169b4c1bfef324578475`
- full: `935e7f5cf4cfec525807f8b58248aa4afcef2900704dc439cd12aa6614957907`

Verify the checksum before extracting (substitute the archive you chose):

```sh
sha256sum -c bidonov-chroot-0.2.0-minimal.tar.xz.sha256
```

The checksum detects corruption and verifies that the archive matches the
published checksum. Verify the detached signature as well. Check the
BidonaOS release key fingerprint against the independently published value
before importing it:

```text
E0FC EB23 1232 4D2C DF86 B89D A562 1356 2113 9F2F
```

```sh
gpg --import bidonaos-release-key.asc
gpg --verify bidonov-chroot-0.2.0-minimal.tar.xz.asc bidonov-chroot-0.2.0-minimal.tar.xz
```

The signature authenticates the archive; the checksum detects corruption.
Verify both.

## Extract the bootstrap and enter the chroot

Extract the archive into the mounted target root:

```sh
cd /mnt
tar -xJf /path/to/bidonov-chroot-VERSION.tar.xz
```

Enter the chroot with the provided helper. It mounts the required virtual
filesystems and shares network configuration for the duration of the chroot
session, then cleans up on exit:

```sh
/mnt/usr/bin/bidonov-chroot /mnt
```

## Set up the repositories

The base bootstrap contains no package repositories. Clone the BidonaOS
package repository to a writable location inside the chroot:

```sh
git clone https://github.com/Goshko812/bidonaos-packages /root/bidonaos-packages
```

The repository contains the `core`, `extra`, and `wayland` recipe directories.
Set `BIDONOV_PATH` to the absolute paths of the repositories you intend to use,
separated by colons. Enable `core` and `extra` for a basic system, and add
`wayland` if you want a graphical Wayland session:

```sh
export BIDONOV_PATH=/root/bidonaos-packages/core:/root/bidonaos-packages/extra
```

Only enable repositories and channels that you choose to trust. If your
repository checkout uses signed Git commits, enable Git signature verification
for it before relying on updates:

```sh
cd /root/bidonaos-packages
git config merge.verifySignatures true
```

Repository signing is separate from bootstrap archive signing; only treat a
repository as verified if its commit signatures are configured and checked.

## Rebuild the system

The bootstrap is a minimal build environment. After enabling the repositories,
configure compiler flags if desired and rebuild the installed base packages so
they match the current recipes and your chosen compiler settings.

### Compiler flags (optional)

Keep the flags conservative. `-O2` or `-Os` is safer than aggressive
optimization. Omit `-pipe` on memory-constrained systems; omit `-march=native`
if you intend to reuse packages on other machines. Set `MAKEFLAGS` to match the
number of CPU threads available (for example, `-j4`):

```sh
export CFLAGS="-O2 -pipe -march=native"
export CXXFLAGS="$CFLAGS"
export MAKEFLAGS="-j4"
```

Adjust `-j4` to your machine's thread count and memory capacity.

### Update recipes and rebuild installed packages

Update the enabled repositories and check for package upgrades:

```sh
bidonov update
```

Then rebuild all installed packages from the installed-package database:

```sh
cd /var/db/bidonov/installed && bidonov build *
```

If a package fails to build, inspect the build log and fix or report the
recipe before continuing.

## Build and install the kernel

The Linux kernel is not managed by `bidonov`; building and configuring it is
the system maintainer's responsibility.

### Download kernel sources

Download the kernel sources of your choice. Official kernel releases are
available from `kernel.org`, and linux-libre releases from
`linux-libre.fsfla.org`.

```sh
curl -fLO KERNEL_SOURCE
tar -xf KERNEL_SOURCE
cd linux-*
```

### Download firmware (if required)

If your hardware requires firmware, download the latest `linux-firmware`
snapshot from the kernel.org firmware repository and copy the required files,
preserving their directory hierarchy, to `/usr/lib/firmware`:

```sh
mkdir -p /usr/lib/firmware
cp -R ./path/to/driver /usr/lib/firmware
```

Only install firmware needed by your hardware.

### Configure the kernel

This guide does not assume an initramfs. Unless you install and configure one
separately, your kernel must be able to locate and mount the root filesystem
without loading modules from an initramfs. Build the required storage,
filesystem, and console drivers into the kernel (`=y`) rather than as modules
(`=m`).

Generate a starting configuration and adjust it to your hardware:

```sh
make defconfig
make menuconfig
```

`make menuconfig` requires `ncurses`; install it first with `bidonov build
ncurses` if it is not already present. Save your configuration for later use:

```sh
cp .config /path/to/kernel-config
```

Set `CONFIG_IKHEADERS=n`; enabling it can cause kernel build failures with
BusyBox. Setting `CONFIG_IKCONFIG=y` and `CONFIG_IKCONFIG_PROC=y` is
recommended so the configuration is available at runtime through
`/proc/config.gz`.

### Install packages needed by the kernel build

Depending on your kernel configuration, the build may require additional
packages. Install them with `bidonov` if they are not already present:

- **perl**: required for some kernel build scripts. Install with `bidonov
  build perl`, or disable the scripts that need it.
- **libelf**: required for kernel features such as objtool/BPF/modules.
  Install with `bidonov build libelf`.

### Build and install the kernel

Compile the kernel and install its modules and image:

```sh
make
```

If module support is enabled, install modules to `/usr/lib/modules`:

```sh
make INSTALL_MOD_STRIP=1 modules_install
```

Install the kernel image to `/boot`:

```sh
make install
```

The kernel's `make install` may install `vmlinuz` and `System.map`. Rename
version-specific copies if you want to keep multiple kernels:

```sh
mv /boot/vmlinuz    /boot/vmlinuz-VERSION
mv /boot/System.map /boot/System.map-VERSION
```

A bootloader error during `make install` is normal when no bootloader is
configured yet.

## Install required system packages

Install the packages needed for your system with `bidonov`. Package action
names can be abbreviated; `bidonov b` is equivalent to `bidonov build`.

### Init scripts

The `minimal` profile uses the portable `baseinit` initialization framework by
default:

```sh
bidonov build baseinit
```

The `full` profile already ships systemd as `/usr/bin/init` with the default
target `multi-user.target`; do not install `baseinit` into a full-profile
root. If the root has no `/etc/machine-id`, `systemd-firstboot` may run an
interactive setup prompt on first boot; complete it or pass
`systemd.firstboot=off` on the kernel command line.

### Bootloader

Choose GRUB for BIOS or UEFI systems, or EFISTUB with `efibootmgr` on UEFI
systems:

```sh
bidonov build grub
```

or, for EFISTUB/UEFI:

```sh
bidonov build efibootmgr
```

Install the bootloader to the target disk or EFI partition and configure it to
load your kernel and pass your root filesystem and kernel command line. Review
the bootloader documentation and your partition layout before rebooting.

### Filesystem utilities

Install the utilities needed to check and repair your filesystems:

```sh
bidonov build e2fsprogs
```

```sh
bidonov build dosfstools
```

For example, `e2fsprogs` provides ext2/ext3/ext4 tools and `dosfstools`
provides FAT/VFAT tools.

### WiFi (optional)

For wireless networking, choose one of:

```sh
bidonov build wpa_supplicant
```

```sh
bidonov build eiwd
```

### Dynamic IP addressing (optional)

For DHCP networking with `dhcpcd`:

```sh
bidonov build dhcpcd
```

Configure `/etc/fstab`, networking, hostname, services, and the bootloader
before rebooting.

## Post-installation

### Set the root password

```sh
passwd root
```

### Add a normal user

```sh
adduser USERNAME
```

### Install a graphical Wayland session (optional)

Add the `wayland` repository to `BIDONOV_PATH` if it is not already enabled:

```sh
export BIDONOV_PATH="$BIDONOV_PATH:/root/bidonaos-packages/wayland"
```

Graphical packages are built from the recipes like any other package. Typical
choices include:

- Wayland compositor: `sway` (`bidonov build sway`, includes `swaybar`/`swaynag`)
- Launcher: `wmenu`
- Terminal emulator: `foot`
- Web browser: `firefox`
- Media player: `mpv`
- Wallpaper setter: `wbg`
- Color temperature: `wlsunset`
- Clipboard manager: `wl-clipboard`
- Screenshot tool: `grim`
- Region selector: `slurp`
- Idle/lock: `swayidle`, `swaylock`
- Brightness: `brightnessctl`
- File manager: `nnn`

See [the lightweight Wayland desktop guide](desktop.md) for setup details and
the deliberately excluded components (D-Bus-dependent notifications/portals,
GUI network/Bluetooth applets, audio servers, and display managers).

A Wayland session requires a working kernel graphics driver, Mesa, and the
relevant compositor/terminal configuration. Configure and start the graphical
session after the base system boots successfully.

## Further reading

- Package manager and package system documentation.
- Device management, service management, and hostname configuration.
- [Bootstrap security review](security.md), including the Binutils 2.47 CVE
  disclosures and limitations.
