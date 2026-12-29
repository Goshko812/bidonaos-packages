# BidonaOS bare-metal preflight checklist

This checklist covers the first physical-machine test of the BidonaOS 1.0.0
installer ISO. It is written for an x86_64 laptop such as the ThinkPad T440s,
but the general checks apply to any spare machine. The QEMU tests verify the
installer and compiled desktop; physical hardware still needs its own first
boot check.

## Before you start

- Back up all data on the machine. The installer always erases the **entire
  selected disk**; it does not resize partitions or preserve an existing OS.
- Connect the AC adapter and keep the laptop open and awake during the
  installation. The source build can run for hours.
- Have wired Ethernet available if possible. If you must use Wi-Fi, have a
  WPA/WPA2-PSK network ready; 802.1X/WPA-Enterprise is not available in the
  installer.
- Check the machine has at least 4 GiB RAM for the live ISO (3 GiB minimum to
  unpack the initramfs reliably). The T440s was sold with 4 GiB, 8 GiB, or
  12 GiB; 8 GiB or more is recommended for desktop builds. If this unit has
  only 4 GiB, use `--live-format squashfs` when preparing the ISO or avoid
  heavy parallel builds.
- Have at least 35 GiB free on the selected disk for the `plasma` preset
  (10 GiB for `base`). The build workspace is removed after a successful
  install, but the disk must have room during compilation.
- Write the ISO as a raw image to a USB stick, for example
  `dd if=bidonaos-1.0.0-installer-amd64.iso of=/dev/sdX bs=4M status=progress
  oflag=sync`. Do not merely copy the ISO file onto a filesystem.
- Verify the download before writing it:

  ```sh
  sha256sum -c bidonaos-1.0.0-installer-amd64.iso.sha256
  gpg --verify bidonaos-1.0.0-installer-amd64.iso.asc bidonaos-1.0.0-installer-amd64.iso
  ```

## ThinkPad T440s preparation

Enter BIOS setup with `F1` at power-on and check these settings:

- **Secure Boot:** disable it (`Security` → `Secure Boot` → `Secure Boot`
  disabled). BidonaOS does not sign its bootloader or kernel for Secure Boot.
- **Boot mode:** UEFI is recommended (`Startup` → `UEFI/Legacy Boot` →
  `UEFI Only` or `Both` with `UEFI First`). Legacy/BIOS boot is also supported.
- **Boot order:** make the USB device first for the installation, and use
  `F12` for the one-time boot menu.
- **Storage:** AHCI is the default and is what BidonaOS expects. Do not use
  RAID/RST mode.
- If the machine has an internal M.2 cache/WWAN device in addition to the
  main SATA SSD, select the main SSD in the installer, not the cache module.
- A BIOS update is optional; the packaged Intel microcode is applied early at
  boot even when the installed BIOS is older.

Check the T440s hardware against the support notes below. The first install can take hours when the `plasma` preset compiles KDE and Qt from
source; use a signed binary package repository to avoid compiling prebuilt
packages. The `base` preset is much smaller.
On a 2-core/4-thread Haswell CPU with 8 GiB RAM, choose about 3 build jobs; use
4 only if the machine has more RAM or you accept slower interactive response.

## Hardware support notes for the T440s

| Component | Expected support |
| --- | --- |
| CPU / microcode | Intel Haswell ULT; `intel-ucode` 20261110 and AMD microcode from `linux-firmware` are embedded in the kernel for early loading without an initrd. |
| Graphics | Intel HD Graphics 4400 via `i915` and Mesa; external mini-DisplayPort/VGA output still needs a physical check. |
| Storage | SATA AHCI built in. |
| Ethernet | Intel I218-LM via built-in `e1000e`. |
| Wi-Fi | Intel Wireless 7260/7265 family via `iwlwifi`/`iwlmvm`, `linux-firmware` (including legacy `iwlwifi-*.ucode` compatibility links), and `wireless-regdb`; WPA/WPA2-PSK works. |
| Bluetooth | Intel combo radio via `btusb`/`btintel`; enable/disable with the ThinkPad hotkey or rfkill. |
| Audio | Intel HDA with Realtek codec support (`snd_hda_intel` + `snd_hda_codec_realtek`), routed through PipeWire/WirePlumber. |
| Keyboard, TrackPoint, touchpad | PS/2 keyboard and TrackPoint built in; Synaptics touchpad support built in through `psmouse`, RMI4/SMBus, and libinput. |
| ThinkPad hotkeys, fan, battery | `thinkpad_acpi` is built in with ACPI video/backlight and rfkill support. |
| Webcam | UVC webcam via `uvcvideo`. |
| SD card reader | Realtek RTSX PCI card reader via `rtsx_pci` and `mmc_realtek_pci` (if fitted). |
| Fingerprint reader | Not supported: no fprintd/libfprint stack is included. Use password login. |
| Optional WWAN / smart-card readers | Not included in the default closure; do not rely on them. |

## Installer walkthrough notes

The installer is the TTY interface on `tty1` and the serial console. `tty2`
(`Alt+F2`) gives a root shell, and `F2` during a build switches to the build
log.

1. **Disk:** confirm you selected the main SSD. This is destructive.
2. **Swap:** optional; choose it if you want hibernation later. Suspend-to-RAM
   does not need swap.
3. **Network:** connect wired or WPA-PSK Wi-Fi and wait for the HTTPS
   connectivity test to succeed. The install cannot compile packages offline.
4. **Accounts/localization:** create your regular user (it receives `wheel`,
   `audio`, `video`, `input`, `render`, and related groups). Choose the build
   job count appropriate for the RAM and CPU.
5. **Preset:** choose `plasma` for the KDE desktop (or `base` for a text-mode
   system first). The `plasma` preset compiles the full desktop closure.
6. **Confirm:** start the install and leave the machine powered. If a package
   fails, choose **Retry**; already installed packages are skipped.

## After the first reboot

The minimal `base` preset does not include `sudo`. Log in as `root` on another
console (Ctrl+Alt+F2) or use `su -` with the root password. On the published
`740d2a0f...` ISO, if `su` reports `Authentication service cannot retrieve
authentication info`, log in as root and set the missing setuid bits:

```sh
chmod u+s /usr/bin/su /usr/bin/login /usr/bin/busybox-suid
```

Newer builds apply those bits automatically during package installation.

At the Plasma Login greeter screen, move the mouse, press a key, or click to
reveal the login prompt, then log in with the regular user. Test the following
commands from Konsole or a TTY:

```sh
uname -r
dmesg | grep -i microcode
cat /proc/cpuinfo | grep -m1 '^microcode'
lsmod | grep -E 'i915|iwlwifi|snd_hda|thinkpad|uvcvideo|rtsx'
systemctl --failed
nmcli device status
loginctl
```

A healthy T440s desktop normally shows:

- `6.18.70` from `uname -r`;
- `microcode: Updated early from: ...` in `dmesg` (or the BIOS's current
  revision if it is already newer than the packaged update);
- no failed systemd units;
- `i915`, `iwlwifi`, `snd_hda_intel`, `thinkpad_acpi`, and (if present)
  `uvcvideo` loaded after their hardware is used;
- NetworkManager listing Ethernet (for example `enp0s25`) and Wi-Fi (for example `wlp3s0`) devices.

Then check hardware features one at a time: brightness keys, volume/mute keys,
TrackPoint and touchpad, Wi-Fi reconnect after reboot, Bluetooth, webcam,
card reader, external display, audio output, and suspend (`systemctl suspend`
followed by wake). Hibernation requires swap and should be tested separately.

## If something goes wrong

- In GRUB, use the **BidonaOS (recovery console)** entry for a rescue boot.
- The installer log is shown with `F2` and copied to
  `/var/log/bidona-installer.log` on the target after a successful run.
- For desktop/driver failures, capture `journalctl -b -1 -p err` from a TTY
  or the live environment before reinstalling.
- If the live ISO does not boot, recheck Secure Boot, USB raw-write, RAM
  amount, and try a different USB port.

Report the machine model, RAM, selected preset, and relevant log lines when a
physical test fails so the support matrix and kernel configuration can be
updated.
