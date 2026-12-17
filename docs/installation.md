# Installing BidonaOS

This guide describes installing a BidonaOS bootstrap from another Linux live
environment. You need root access, network connectivity, partition and
filesystem tools, `tar`, and `xz`.

## Prepare the target

Boot the live environment, connect to the network, partition and format the
target disk, and mount the root filesystem at `/mnt`. Create and mount any
separate filesystems you need. Prepare `/mnt/etc/fstab` for the installed
system.

## Download and verify the bootstrap

Download `bidonov-chroot-VERSION.tar.xz`, its `.sha256` file, detached `.asc`
signature, and `bidonaos-release-key.asc` from the BidonaOS release page. Check
the public key fingerprint against this independently published value before
importing it:

```text
E0FC EB23 1232 4D2C DF86 B89D A562 1356 2113 9F2F
```

Import the key and verify the archive signature:

```sh
gpg --import bidonaos-release-key.asc
gpg --verify bidonov-chroot-VERSION.tar.xz.asc bidonov-chroot-VERSION.tar.xz
```

Then check the checksum before extracting:

```sh
sha256sum -c bidonov-chroot-VERSION.tar.xz.sha256
```

The checksum detects corruption; the signature authenticates the release.
Verify both before extracting.

## Extract and enter the bootstrap

Extract the archive into the mounted target, then enter its chroot:

```sh
cd /mnt
tar -xJf /path/to/bidonov-chroot-VERSION.tar.xz
/mnt/usr/bin/bidonov-chroot /mnt
```

The chroot helper mounts the required virtual filesystems and shares network
configuration for the duration of the chroot session.

## Configure repositories and rebuild

Inside the chroot, clone the BidonaOS package repository to a writable
location. Set `BIDONOV_PATH` to the absolute paths of the repositories you
intend to use, separated by colons. For example:

```sh
git clone https://github.com/Goshko812/bidonaos-packages /root/bidonaos-packages
export BIDONOV_PATH=/root/bidonaos-packages/core:/root/bidonaos-packages/extra
```

Add the `wayland` or `testing` repository only if you intend to use it. The
repositories are ordinary directories of package recipes; enable only channels
that you choose to trust.

Use bidonov to update recipes, build the kernel and bootloader packages you
need, and rebuild the installed base packages. Kernel configuration and
installation remain the system maintainer's responsibility. Configure
`/etc/fstab`, networking, users, services, and bootloader settings before
rebooting.

This guide is the initial fork-specific outline. Hardware-specific kernel,
filesystem, and bootloader instructions still need to be expanded before a
general release.
