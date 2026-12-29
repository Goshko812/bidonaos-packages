# BidonaOS TTY installer

`bidona-installer` is the Python `curses` installer started automatically on
the live ISO's `tty1` and serial console. It is intentionally dependency-light:
the live seed supplies Python 3 with curses, NetworkManager/nmcli, util-linux,
e2fsprogs, dosfstools, GRUB, efibootmgr, GnuPG (for signed binary repository
verification), and bidonov.

## Files

- `bidona-installer`: launcher copied to `/usr/bin/bidona-installer`.
- `bidona_installer/core.py`: disk, account, binary-repository/source package
  installation, bootloader, and metadata operations. Destructive operations are
  separated from the UI so they can be tested without a terminal.
- `bidona_installer/tui.py`: curses menus, input dialogs, password prompts,
  background task/log viewer, error/retry flow, and shell escape.
- `tests/test_backend.py`: unit tests for partition geometry, preset
  resolution, account database updates, FAT image creation, and cpio output.

## Installation flow

1. **Disk** — pick a whole disk from sysfs/lsblk, confirm destructive erase,
   and choose optional swap. The layout is GPT:
   - partition 1: 1 MiB BIOS boot (`bios_grub`)
   - partition 2: 512 MiB FAT32 EFI System Partition
   - partition 3: optional Linux swap
   - last partition: ext4 root, mounted at `/mnt`
2. **Network** — NetworkManager device status, Wi-Fi scan/password, wired DHCP,
   and an HTTPS connectivity test. Connection profiles created in the live
   environment are copied to the installed system.
3. **Accounts/localization** — hostname, timezone, locale, root password,
   optional regular user in `wheel`, `audio`, `video`, `input`, `render`, and
   related groups, and the parallel build-job count (default 4, selectable
   from 1 to detected logical CPUs).
4. **Preset** — `plasma` (default) or `base`; preset `include` directives are
   resolved recursively and de-duplicated.
5. **Confirm** — preflights that every top-level preset recipe is present.
6. **Install**:
   - partition/format the target;
   - stream the live base root to `/mnt` with tar, excluding live-only overlay,
     installer, proc/sys/dev/run/tmp, caches, and target mountpoints;
   - copy the pinned `/live/repo` recipe snapshot and `/live/presets`;
   - write hostname, hosts, timezone, locale, fstab by UUID, users, machine-id,
     NetworkManager profiles, and systemd wants links;
   - compile each selected preset package not already installed at the same
     version, inside `chroot /mnt`, using `bidonov` and the build-job count
   selected in the users/localization step (default 4, up to detected CPUs);
   - install GRUB (`grub-mkstandalone` + efibootmgr for UEFI, `grub-install`
     i386-pc for BIOS) and write `/boot/grub/grub.cfg`;
   - remove the build cache and write `/etc/bidonaos/install.json` with the
     preset, target layout, and recipe file hashes.

## Binary package repositories

A binary repository lets the installer skip compiling official presets while
keeping the native source recipes canonical. Build one from cached `.tar.zst`
packages with:

```sh
python3 scripts/build-binary-repo.py \
  --cache /path/to/bidonov/bin \
  --output /path/to/binary-repo \
  --preset plasma \
  --sign-key <gpg-key-id>
```

The output contains `index.json`, `packages/*.tar.zst`, per-file SHA-256
digests, and `index.json.asc` when signed. Embed a local repository with
`iso/build-iso.sh --binary-repo DIR` (or pass it through
`scripts/build-release-iso.sh`), or point an installer at a hosted one with
`--binary-repo-url https://example/bidonaos/packages` or
`BIDONA_BINARY_REPO=https://...`. Add `--exclude-installed /path/to/seed-root`
when building a 1.0.0 release repository to skip packages already shipped in
the live seed at the same version. If `index.json.asc` is present, the installer
requires `gpg`, imports the repository's `release-key.asc`, and verifies the
signature before using any package. Packages missing from the repository fall
back to source builds, and binary-installed packages are recorded in
`/var/lib/bidonaos/binary-packages.list` and `install.json`.

The ISO builder keeps the live root as a zstd-compressed initramfs by default
(`BIDONA_ISO_ZSTD_LEVEL`, default 19). A squashfs live root with a tiny overlay
initramfs is available with `--live-format squashfs` (requires `mksquashfs`
from the `squashfs-tools` recipe on the build host); it is still useful for
low-RAM environments, though the curated-firmware seed currently compresses
better as a zstd stream.

For physical-hardware preparation (backups, firmware settings, and the
ThinkPad T440s support notes), see `../docs/bare-metal-preflight.md`.

A failed phase offers **Retry**, which resumes from installed packages because
`bidonov` skips already-satisfied dependencies and the installer skips
top-level packages whose installed version matches the pinned recipe. `F2`
during any long task shows the full log; the same log is copied to
`/var/log/bidona-installer.log` on the target when installation finishes.

## Testing

```sh
python3 installer/tests/test_backend.py
```

The destructive backend can be exercised against a loopback/VM disk by setting
`BIDONA_TARGET`/`BIDONA_LIVE_MEDIA` before importing `bidona_installer.core`;
the TUI itself is tested in QEMU over the serial console.
