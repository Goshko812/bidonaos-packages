# Package version audit (upstream sources only)

0.3.0 development additions (2026-12-22): `core/bash`, `core/coreutils`,
`core/diffutils`, `core/findutils`, `core/grep`, `core/gzip`, `core/less`,
`core/linux`, `core/linux-firmware`, `core/networkmanager`, `core/patch`,
`core/sed`, `core/tar`, `extra/bc`, `extra/libndp`, and `extra/readline` were
added for the installer base seed. `extra/efivar`, `extra/openssh`, and
`extra/wpa_supplicant` were adjusted for a systemd/NetworkManager desktop base.
These recipes were build-tested against the 0.2.0 glibc/systemd base; they are
not yet part of the per-package upstream version/CVE audit table below.

Check date: 2026-12-21

This audit checks every recipe in `core/`, `extra/`, and `wayland/` directly against the project's own upstream release pages, Git tags, or release tarball directories. No third-party distribution package databases were used as a version source. Upstream pre-releases and release candidates are ignored unless noted. The official KISS repository (`kisslinux/repo`) is archived (last activity 2024-04-26); the package recipes and BidonaOS-specific files in this repository are maintained here.

Audit headline:
- 3 recipes were still behind upstream and were updated during this audit: `core/git` 2.56.1 → 2.98.0, `extra/firefox` 162.0.1 → 162.0.2, `extra/man-pages` 6.20 → 6.21. All three source tarballs were downloaded and checked against the new SHA-256 entries via `bidonov download`; `git` and `man-pages` then built successfully in the clean chroot, while `firefox` was source-verified only.
- 25 recipes were updated in the preceding post-0.1.0 pass, 9 dependency recipes were added, and 5 lightweight desktop recipes were added in the desktop follow-up; all of those passed build tests except `foot-pgo` (needs a live Wayland session). `wlroots` and `sway` also built successfully after adding the `libinput` 1.33 symbol-compatibility patch to `sway`.
- The 5 lightweight desktop recipes added in the follow-up (`brightnessctl`, `nnn`, `swayidle`, `swaylock`, `wmenu`) were source-verified and passed clean-chroot builds; `nnn` needed a small patch to drop an unused `<fts.h>` include on musl.
- For the 0.2.0 profile work, `glibc` 2.44, `libxcrypt` 4.5.2, `dbus` 1.16.6, `pam` 1.7.4, `systemd` 263, `kmod` 34.4, `libseccomp` 2.6.2, `python-jinja2` 3.1.6, and `python-markupsafe` 3.0.4 were added as full-profile core/build recipes; profile scaffolding and single-source conditionals were added without changing minimal behavior. The `extra/rust` bootstrap artifact/target selection is profile-aware (musl for minimal, glibc for full). Both 0.2.0 bootstrap archives were built from the shared recipe tree; the full-profile root was boot-tested in QEMU with systemd, D-Bus, and PAM console login.
- No further version gaps were found in the other recipes. Legacy/rolling/snapshot exceptions are called out in the table.

Status values:
- **Current** — matches the latest upstream stable release (or latest upstream tag for tag-only projects).
- **Updated** — was behind upstream and updated in the post-0.1.0 pass or during this audit.
- **New** — recipe added in the post-0.1.0 updates (desktop additions, profile additions, or dependencies).
- **Rolling** — intentionally tracks upstream git master rather than a release.
- **Updated (LTS policy)** — latest release in the intentionally tracked LTS branch, not latest overall stable.
- **Legacy final** — final release of a discontinued/legacy upstream branch; newer major/parallel branches are noted where applicable.
- **Stable-branch snapshot** — pinned commit matches the upstream stable branch, not development master.
- **Custom** — BidonaOS-local recipe/overlay with no external upstream release.

Removed recipe (approved): `wayland/sway-no-seat` — obsolete static-patch Sway variant; use `wayland/sway` with `seatd`/`seatd-launch`.

Outstanding question: `extra/ttf-croscore` still uses the final tarball (1.31.0) from the old croscorefonts source. The fonts now live in the upstream `notofonts/noto-fonts` repository (`hinted/ttf/Arimo`, `Cousine`, `Tinos`); switching the source requires your approval.

| Repo | Package | Recipe version | Upstream latest checked | Status | Checked at (upstream) | Notes |
|---|---|---|---|---|---|---|
| core | `baseinit` | 1.0.3 | 1.0.3 | Current (archived upstream) | https://github.com/kisslinux/init/tags | Latest tag is 1.0.3; no newer upstream release or tag exists. |
| core | `baselayout` | 1 | n/a (BidonaOS local) | Custom | local files only | BidonaOS filesystem/layout and branding recipe; no external upstream release. |
| core | `bidonov` | 5.5.28 | git master (recipe 5.5.28) | Rolling | https://github.com/Goshko812/bidonov | Rolling source tracks master; HEAD 11e99fc as of 2026-12-21; no upstream tags. |
| core | `binutils` | 2.47 | 2.47 | Current | https://ftp.gnu.org/gnu/binutils/ | Latest GNU release tarball is 2.47. |
| core | `bison` | 3.8.2 | 3.8.2 | Current | https://ftp.gnu.org/gnu/bison/ | Latest GNU release tarball is 3.8.2. |
| core | `busybox` | 1.38.0 | 1.38.0 | Current | https://busybox.net/downloads/ | Latest busybox.net release tarball is 1.38.0. |
| core | `bzip2` | 1.0.8 | 1.0.8 | Current | https://sourceware.org/pub/bzip2/ | Latest sourceware release tarball is 1.0.8. |
| core | `curl` | 8.24.0 | 8.24.0 | Current | https://curl.se/download/ | Latest curl.se release tarball is 8.24.0. |
| core | `dbus` | 1.16.6 | 1.16.6 | New | https://gitlab.freedesktop.org/dbus/dbus/-/tags | Added for the full profile; latest upstream stable release is 1.16.6. |
| core | `flex` | 2.7.24 | 2.7.24 | Current | https://github.com/westes/flex/tags | Latest upstream tag is v2.7.24. |
| core | `gawk` | 5.4.2 | 5.4.2 | Current | https://ftp.gnu.org/gnu/gawk/ | Latest GNU release tarball is 5.4.2. |
| core | `gcc` | 16.2.0 | 16.2.0 | Current | https://ftp.gnu.org/gnu/gcc/ | Latest official GCC release is 16.2.0. |
| core | `git` | 2.98.0 | 2.98.0 | Updated | https://www.kernel.org/pub/software/scm/git/ | Updated from 2.56.1 to 2.98.0 during this audit; built successfully; upstream released 2.98.0 on 2026-12-21. |
| core | `glibc` | 2.44 | 2.44 | New | https://ftp.gnu.org/gnu/glibc/ | Added as the C library for the full profile; latest upstream GNU release is 2.44. |
| core | `grub` | 2.16 | 2.16 | Updated | https://gitlab.freedesktop.org/gnu-grub/grub/-/releases | Updated from 2.14 to 2.16; 2.18-rc2 is a pre-release, so 2.16 is latest stable. |
| core | `kmod` | 34.4 | 34.4 | New | https://github.com/kmod-project/kmod/tags | Added for the full profile/systemd-udev; latest upstream tag is v34.4. |
| core | `libseccomp` | 2.6.2 | 2.6.2 | New | https://github.com/seccomp/libseccomp/tags | Added for systemd sandboxing support; latest upstream tag is v2.6.2. |
| core | `libxcrypt` | 4.5.2 | 4.5.2 | New | https://github.com/besser82/libxcrypt/tags | Added for the full/glibc profile because glibc 2.44 removed libcrypt; latest upstream tag is v4.5.2. |
| core | `linux-headers` | 6.18.70 | 6.18.70 (LTS; latest stable 7.3.10) | Updated (LTS policy) | https://www.kernel.org/releases.json | Updated to latest 6.18 LTS per approval; latest overall stable is 7.3.10. |
| core | `m4` | 1.4.21 | 1.4.21 | Current | https://ftp.gnu.org/gnu/m4/ | Latest GNU release tarball is 1.4.21. |
| core | `make` | 4.4.1 | 4.4.1 | Current | https://ftp.gnu.org/gnu/make/ | Latest GNU release tarball is 4.4.1. |
| core | `musl` | 1.2.6 | 1.2.6 | Current | https://git.musl-libc.org/cgit/musl/refs/tags | Latest upstream tag is 1.2.6. |
| core | `openssl` | 4.1.1 | 4.1.1 | Current | https://www.openssl.org/source/ | Latest upstream release tarball is 4.1.1. |
| core | `pam` | 1.7.4 | 1.7.4 | New | https://github.com/linux-pam/linux-pam/tags | Added for the full profile; latest upstream tag is v1.7.4. |
| core | `pigz` | 2.8 | 2.8 | Current | https://zlib.net/pigz/ | Latest upstream release tarball is 2.8. |
| core | `systemd` | 263 | 263 | New | https://github.com/systemd/systemd/tags | Added as PID 1/service manager for the full profile; latest upstream tag is v263. |
| core | `xz` | 5.8.5 | 5.8.5 | Current | https://github.com/tukaani-project/xz/tags | Latest stable upstream tag is v5.8.5. |
| core | `zlib` | 1.4 | 1.4 | Current | https://zlib.net/ | Latest upstream release tarball is 1.4. |
| extra | `adwaita-icon-theme` | 51.0 | 51.0 | Current | https://download.gnome.org/sources/adwaita-icon-theme/51/ | GNOME directory LATEST-IS-51.0. |
| extra | `alsa-lib` | 1.2.16.1 | 1.2.16.1 | Current | https://www.alsa-project.org/files/pub/lib/ | Latest ALSA release tarball is 1.2.16.1. |
| extra | `alsa-utils` | 1.2.16 | 1.2.16 | Current | https://www.alsa-project.org/files/pub/utils/ | Latest ALSA utils tarball is 1.2.16. |
| extra | `atk` | 2.38.0 | 2.38.0 | Legacy final | https://download.gnome.org/sources/atk/2.38/ | LATEST-IS-2.38.0; final standalone ATK release, superseded upstream by at-spi2-core. |
| extra | `bkeymaps` | 1.13 | 1.13 | Current | https://dev.alpinelinux.org/bkeymaps/ | Only/latest Alpine bkeymaps tarball is 1.13. |
| extra | `brightnessctl` | 0.5.1 | 0.5.1 | New | https://github.com/Hummer12007/brightnessctl/tags | Added for lightweight desktop backlight control; latest upstream tag is 0.5.1; installed setuid root because udev rules are unused. |
| extra | `bubblewrap` | 0.13.1 | 0.13.1 | Updated | https://github.com/containers/bubblewrap/tags | Updated from 0.11.2 to 0.13.1. |
| extra | `cairo` | 1.18.6 | 1.18.6 | Current | https://cairographics.org/releases/ | Latest cairo release tarball is 1.18.6. |
| extra | `cbindgen` | 0.29.4 | 0.29.4 | Current | https://github.com/mozilla/cbindgen/tags | Latest upstream tag is 0.29.4; vendored crate list is pinned per release. |
| extra | `ccache` | 4.14.4 | 4.14.4 | Updated | https://github.com/ccache/ccache/tags | Updated from 4.14.1 to 4.14.4; adds xxhash build dependency. |
| extra | `clang` | 23.1.8 | 23.1.8 | Current | https://github.com/llvm/llvm-project/tags | Latest stable LLVM tag is llvmorg-23.1.8; llvmorg-24-init is a development marker. |
| extra | `cmake` | 4.5.2 | 4.5.2 | Current | https://cmake.org/files/v4.5/ | Latest tarball in v4.5 is 4.5.2. |
| extra | `dhcpcd` | 10.5.3 | 10.5.3 | Current | https://github.com/NetworkConfiguration/dhcpcd/tags | Latest upstream tag is v10.5.3. |
| extra | `dosfstools` | 4.2 | 4.2 | Current | https://github.com/dosfstools/dosfstools/tags | Latest upstream tag is v4.2. |
| extra | `e2fsprogs` | 1.47.4 | 1.47.4 | Current | https://mirrors.edge.kernel.org/pub/linux/kernel/people/tytso/e2fsprogs/ | Latest v1.47 x directory and tarball is 1.47.4. |
| extra | `efibootmgr` | 18 | 18 | Current | https://github.com/rhboot/efibootmgr/tags | Latest upstream release tag is 18. |
| extra | `efivar` | 39 | 39 | Current | https://github.com/rhboot/efivar/tags | Latest stable tag is 39; 40.rc1 is a pre-release. |
| extra | `eiwd` | 3.12 | 3.12 | Updated | https://github.com/ioraff/eiwd/releases | Updated from 2.22 (old fork) to 3.12 from maintained ioraff/eiwd; still no D-Bus. |
| extra | `expat` | 2.11.0 | 2.11.0 | Current | https://github.com/libexpat/libexpat/tags | Latest upstream release tag is R_2_11_0. |
| extra | `ffmpeg` | 9.1 | 9.1 | Current | https://ffmpeg.org/releases/ | Latest release tarball is 9.1. |
| extra | `firefox` | 162.0.2 | 162.0.2 | Updated | https://ftp.mozilla.org/pub/firefox/releases/ | Updated from 162.0.1 to 162.0.2 during this audit; upstream source published 2026-12-21. |
| extra | `firefox-privacy` | 1.0 | n/a (BidonaOS local) | Custom | local files only | BidonaOS Firefox privacy policy/overlay recipe; no external upstream. |
| extra | `fontconfig` | 2.18.4 | 2.18.4 | Current | https://gitlab.freedesktop.org/fontconfig/fontconfig/-/tags | Latest upstream tag is 2.18.4. |
| extra | `freetype-harfbuzz` | 2.15.0+15.2.0 | freetype 2.15.0 + harfbuzz 15.2.0 | Current | https://download-mirror.savannah.gnu.org/releases/freetype/ ; https://github.com/harfbuzz/harfbuzz/tags | Both components match latest upstream releases (2.15.0 and 15.2.0). |
| extra | `fribidi` | 1.0.18 | 1.0.18 | Current | https://github.com/fribidi/fribidi/tags | Latest upstream tag is v1.0.18. |
| extra | `gdk-pixbuf` | 2.44.8 | 2.44.8 | Current | https://download.gnome.org/sources/gdk-pixbuf/2.44/ | Latest 2.44 release tarball is 2.44.8. |
| extra | `glib` | 2.91.1 | 2.91.1 | Updated | https://download.gnome.org/sources/glib/2.91/ | Updated from 2.90.2 to 2.91.1; LATEST-IS-2.91.1; adds python-packaging build dependency. |
| extra | `gnugrep` | 3.12 | 3.12 | Current | https://ftp.gnu.org/gnu/grep/ | Latest GNU grep release is 3.12. |
| extra | `gnupg1` | 1.4.23 | 1.4.23 (legacy branch; newer 2.5.25 exists) | Legacy final | https://gnupg.org/ftp/gcrypt/gnupg/ | Latest 1.4.x release is 1.4.23; upstream also has newer 2.5.25 major branch. Kept as legacy recipe. |
| extra | `gperf` | 3.3 | 3.3 | Current | https://ftp.gnu.org/gnu/gperf/ | Latest GNU gperf release is 3.3. |
| extra | `gtk+3` | 3.24.52 | 3.24.52 | Current | https://gitlab.gnome.org/GNOME/gtk/-/tags | Latest 3.24.x tag is 3.24.52; recipe uses GitLab archive source (download.gnome.org tarballs stop at 3.24.43). |
| extra | `hicolor-icon-theme` | 0.18 | 0.18 | Current | https://icon-theme.freedesktop.org/releases/ | Latest release tarball is 0.18. |
| extra | `hwdata` | 0.414 | 0.414 | New | https://github.com/vcrhonek/hwdata/tags | Added as dependency for wlroots/libdisplay-info; latest upstream tag v0.414. |
| extra | `intel-vaapi-driver` | 2.4.6 | 2.4.6 | Updated | https://github.com/irql-notlessorequal/intel-vaapi-driver/releases | Updated from 2.4.5 to 2.4.6; latest upstream release (2026-12-06). |
| extra | `json-c` | 0.19 | 0.19 | Current | https://github.com/json-c/json-c/tags | Latest release tag is json-c-0.19-20260627. |
| extra | `kirc` | 1.2.2 | 1.2.2 | Current | https://github.com/mcpcpc/kirc/tags | Latest upstream tag is 1.2.2. |
| extra | `lame` | 4.1 | 4.1 | Current | https://sourceforge.net/projects/lame/files/lame/ | Latest release directory is 4.1. |
| extra | `libass` | 0.17.5 | 0.17.5 | Current | https://github.com/libass/libass/tags | Latest upstream tag is 0.17.5. |
| extra | `libcap` | 2.78 | 2.78 | Current | https://mirrors.edge.kernel.org/pub/linux/libs/security/linux-privs/libcap2/ | Latest release tarball is 2.78. |
| extra | `libdisplay-info` | 0.4.0 | 0.4.0 | New | https://gitlab.freedesktop.org/emersion/libdisplay-info/-/tags | Added for wlroots; latest upstream tag is 0.4.0. |
| extra | `libelf` | 0.197 | 0.197 | Current | https://sourceware.org/elfutils/ftp/0.197/ | Latest elfutils release is 0.197. |
| extra | `libffi` | 3.8.3 | 3.8.3 | Current | https://github.com/libffi/libffi/tags | Latest upstream tag is v3.8.3. |
| extra | `libjpeg-turbo` | 3.2.2 | 3.2.2 | Updated | https://github.com/libjpeg-turbo/libjpeg-turbo/tags | Updated from 3.2.1 to 3.2.2; no-docs patch refreshed. |
| extra | `libogg` | 1.3.6 | 1.3.6 | Current | https://github.com/xiph/ogg/tags | Latest upstream tag is v1.3.6. |
| extra | `libplacebo` | 7.387.0 | 7.387.0 | Current | https://code.videolan.org/videolan/libplacebo/-/tags | Latest upstream tag is v7.387.0. |
| extra | `libpng` | 1.6.59 | 1.6.59 | Current | https://github.com/pnggroup/libpng/tags | Latest stable tag is v1.6.59; 1.7 tags are development/beta. |
| extra | `libtheora` | 1.2.0 | 1.2.0 | Current | https://downloads.xiph.org/releases/theora/ | Latest release tarball is 1.2.0. |
| extra | `libudev-zero` | 1.0.5 | 1.0.5 | Current | https://github.com/illiliti/libudev-zero/tags | Latest upstream tag is 1.0.5. |
| extra | `libva` | 2.24.1 | 2.24.1 | Current | https://github.com/intel/libva/tags | Latest upstream tag is 2.24.1. |
| extra | `libva-utils` | 2.24.0 | 2.24.0 | Current | https://github.com/intel/libva-utils/tags | Latest upstream tag is 2.24.0. |
| extra | `libvorbis` | 1.3.7 | 1.3.7 | Current | https://ftp.osuosl.org/pub/xiph/releases/vorbis/ | Latest release tarball is 1.3.7. |
| extra | `libvpx` | 1.17.0 | 1.17.0 | Current | https://github.com/webmproject/libvpx/tags | Latest stable upstream tag is v1.17.0 (RC tags ignored). |
| extra | `libwebp` | 1.6.0 | 1.6.0 | Current | https://github.com/webmproject/libwebp/tags | Latest stable upstream tag is v1.6.0. |
| extra | `llvm` | 23.1.8 | 23.1.8 | Current | https://github.com/llvm/llvm-project/tags | Latest stable LLVM tag is llvmorg-23.1.8. |
| extra | `man-pages` | 6.21 | 6.21 | Updated | https://www.kernel.org/pub/linux/docs/man-pages/ | Updated from 6.20 to 6.21 during this audit; built successfully; upstream tarball dated 2026-12-20. |
| extra | `mandoc` | 1.14.6 | 1.14.6 | Current | https://mandoc.bsd.lv/snapshots/ | Latest snapshot release tarball is 1.14.6. |
| extra | `mdevd` | 0.1.8.2 | 0.1.8.2 | Current | https://github.com/skarnet/mdevd/tags ; https://github.com/skarnet/skalibs/tags | Latest mdevd tag v0.1.8.2; bundled skalibs companion is latest tag v2.16.0.0. |
| extra | `mesa` | 26.3.2 | 26.3.2 | Current | https://archive.mesa3d.org/ | Latest release tarball is 26.3.2. |
| extra | `meson` | 1.13.0 | 1.13.0 | Updated | https://github.com/mesonbuild/meson/tags | Updated from 1.12.1 to 1.13.0. |
| extra | `mold` | 3.0.0 | 3.0.0 | Current | https://github.com/rui314/mold/tags | Latest upstream tag is v3.0.0. |
| extra | `mpv` | git | git master (latest release v0.42.0) | Rolling | https://github.com/mpv-player/mpv | Rolling source tracks git master by design; latest release tag is v0.42.0. |
| extra | `mutt` | 2.5.0 | 2.5.0 | Current | https://ftp.osuosl.org/pub/mutt/ | Latest release tarball is 2.5.0. |
| extra | `nasm` | 3.02 | 3.02 | Current | https://www.nasm.us/pub/nasm/releasebuilds/ | Latest release directory is 3.02. |
| extra | `ncurses` | 6.6 | 6.6 | Current | https://invisible-mirror.net/archives/ncurses/ | Latest archive release tarball is 6.6. |
| extra | `nnn` | 5.3 | 5.3 | New | https://github.com/jarun/nnn/tags | Added as lightweight terminal file manager; latest upstream tag is v5.3. |
| extra | `nodejs` | 26.15.1 | 26.15.1 | Current | https://nodejs.org/download/release/index.json | Latest stable release is v26.15.1; v27 alpha builds are pre-release. |
| extra | `opendoas` | 6.8.2 | 6.8.2 | Current | https://github.com/Duncaen/OpenDoas/tags | Latest upstream tag is v6.8.2. |
| extra | `openresolv` | 3.17.4 | 3.17.4 | Current | https://github.com/NetworkConfiguration/openresolv/tags | Latest upstream tag is v3.17.4. |
| extra | `openssh` | 10.6p2 | 10.6p2 | Current | https://ftp.openbsd.org/pub/OpenBSD/OpenSSH/portable/ | Latest portable release tarball is 10.6p2. |
| extra | `opus` | 1.6.1 | 1.6.1 | Current | https://downloads.xiph.org/releases/opus/ | Latest release tarball is 1.6.1. |
| extra | `pango` | 1.59.0 | 1.59.0 | Current | https://download.gnome.org/sources/pango/1.59/ | LATEST-IS-1.59.0 in the 1.59 series. |
| extra | `pcre` | 8.45 | 8.45 | Legacy final | https://sourceforge.net/projects/pcre/files/pcre/ | Latest PCRE1 release is 8.45; final legacy branch, PCRE2 is a separate recipe at 10.50. |
| extra | `pcre2` | 10.50 | 10.50 | Current | https://github.com/PCRE2Project/pcre2/tags | Latest upstream tag is pcre2-10.50. |
| extra | `perl` | 5.44.0 | 5.44.0 | Current | https://www.cpan.org/src/5.0/ | Latest stable release is 5.44.0; 5.45.x files are development releases. |
| extra | `pkgconf` | 3.0.11 | 3.0.11 | Current | https://distfiles.dereferenced.org/pkgconf/ | Latest release tarball is 3.0.11. |
| extra | `python` | 3.15.3 | 3.15.3 (3.16.0 only alphas) | Updated | https://www.python.org/ftp/python/ | Updated from 3.14.10 to 3.15.3; 3.16.0 directory currently contains only alpha pre-releases. |
| extra | `python-jinja2` | 3.1.6 | 3.1.6 | New | https://pypi.org/project/Jinja2/ | Added as a build dependency of systemd; latest upstream release is 3.1.6. |
| extra | `python-markupsafe` | 3.0.4 | 3.0.4 | New | https://pypi.org/project/MarkupSafe/ | Added as a dependency of python-jinja2/systemd; latest upstream release is 3.0.4. |
| extra | `python-packaging` | 26.4 | 26.4 | New | https://github.com/pypa/packaging/tags | Added as build dependency for glib; latest upstream tag is 26.4. |
| extra | `rust` | 1.100.1 | 1.100.1 | Current | https://static.rust-lang.org/dist/channel-rust-stable.toml | Latest stable channel is 1.100.1; recipe bootstrap downloads are pinned to 1.99.0 stage binaries. |
| extra | `samurai` | 1.3 | 1.3 | Current | https://github.com/michaelforney/samurai/tags | Latest upstream tag is 1.3. |
| extra | `scdoc` | 1.11.5 | 1.11.5 | Current | https://git.sr.ht/~sircmpwn/scdoc/refs/tags | Latest upstream tag is 1.11.5. |
| extra | `sqlite` | 3.55.0 | 3.55.0 | Current | https://sqlite.org/download.html | Current SQLite product version is 3.55.0. |
| extra | `ssu` | 0.3.2 | 0.3.2 | Current | https://github.com/illiliti/ssu/tags | Latest upstream tag is 0.3.2. |
| extra | `strace` | 7.3 | 7.3 | Current | https://github.com/strace/strace/tags | Latest upstream tag is v7.3. |
| extra | `ttf-croscore` | 1.31.0 | 1.31.0 (old project final) | Legacy source / decision pending | https://sourceforge.net/projects/oooextras.mirror/files/ ; https://github.com/notofonts/noto-fonts | Old croscorefonts tarball project ends at 1.31.0; current Arimo/Cousine/Tinos fonts live in notofonts/noto-fonts (hinted/ttf). Source switch needs approval. |
| extra | `tzdata` | 2026f | 2026f | Current | https://github.com/eggert/tz/tags | Latest upstream tag is 2026f. |
| extra | `util-linux` | 2.42.4 | 2.42.4 | Current | https://mirrors.edge.kernel.org/pub/linux/utils/util-linux/v2.42/ | Latest tarball in v2.42 is 2.42.4. |
| extra | `vim` | git | git master (latest tag v9.2.1569) | Rolling | https://github.com/vim/vim | Rolling source tracks git master by design; latest release tag observed is v9.2.1569. |
| extra | `wpa_supplicant` | 2.12.2 | 2.12.2 | Updated | https://w1.fi/releases/ | Updated from 2.12 to 2.12.2; runit config flag fixed to -c. |
| extra | `x264` | 0.165.r3222.b35605a | stable branch b35605a (master c24e06c) | Stable-branch snapshot | https://code.videolan.org/videolan/x264.git | Pinned snapshot matches latest commit on upstream stable branch; newer development commits exist on master. |
| extra | `x265` | 4.4 | 4.4 | Current | https://github.com/Multicorewareinc/x265/tags | Latest upstream tag is 4.4. |
| extra | `xvidcore` | 1.3.7 | 1.3.7 | Current | https://downloads.xvid.com/downloads/ | Latest release tarball is 1.3.7. |
| extra | `xxhash` | 0.8.4 | 0.8.4 | New | https://github.com/Cyan4973/xxHash/tags | Added as build dependency for ccache; latest upstream tag v0.8.4. |
| extra | `zstd` | 1.6.0 | 1.6.0 | Current | https://github.com/facebook/zstd/tags | Latest stable upstream tag is v1.6.0. |
| wayland | `compose-tables` | 1.8.14 | 1.8.14 (libX11) | New | https://www.x.org/releases/individual/lib/ | Added for xkeyboard-config; tracks latest libX11 release 1.8.14. |
| wayland | `fcft` | 3.3.3 | 3.3.3 | New | https://codeberg.org/dnkl/fcft/refs/tags | Added for foot; latest upstream tag is 3.3.3. |
| wayland | `foot` | 1.29.0 | 1.29.0 | Updated | https://codeberg.org/dnkl/foot/refs/tags | Updated from 1.10.3 to 1.29.0. |
| wayland | `foot-pgo` | 1.29.0 | 1.29.0 | Updated | https://codeberg.org/dnkl/foot/refs/tags | Updated from 1.10.3 to 1.29.0 (shared foot sources; PGO build needs live Wayland session). |
| wayland | `grim` | 1.5.0 | 1.5.0 | Updated | https://gitlab.freedesktop.org/emersion/grim/-/tags | Updated from 1.3.2 to 1.5.0. |
| wayland | `libdrm` | 2.4.134 | 2.4.134 | Current | https://dri.freedesktop.org/libdrm/ | Latest release tarball is 2.4.134. |
| wayland | `libevdev` | 1.14.0 | 1.14.0 | New | https://www.freedesktop.org/software/libevdev/ | Added standalone dependency for libinput; latest release tarball is 1.14.0. |
| wayland | `libinput` | 1.33.1 | 1.33.1 | Updated | https://gitlab.freedesktop.org/libinput/libinput/-/tags | Updated from 1.19.3 to 1.33.1; old embedded evdev patch removed. |
| wayland | `libpciaccess` | 0.19.1 | 0.19.1 | Current | https://www.x.org/releases/individual/lib/ | Latest release tarball is 0.19.1. |
| wayland | `libseat` | 0.9.3 | 0.9.3 | Updated | https://git.sr.ht/~kennylevinsen/seatd/refs/tags | Updated from 0.6.3 to 0.9.3; seatd-launch setuid handling updated. |
| wayland | `libxkbcommon` | 1.13.3 | 1.13.3 | Updated | https://github.com/xkbcommon/libxkbcommon/tags | Updated from 1.3.1 to 1.13.3; 1.14.0-beta tags are pre-release. |
| wayland | `mtdev` | 1.1.7 | 1.1.7 | New | https://bitmath.org/code/mtdev/ | Added standalone dependency for libinput; latest release tarball is 1.1.7. |
| wayland | `pixman` | 0.46.4 | 0.46.4 | Updated | https://www.x.org/releases/individual/lib/ | Updated from 0.40.0 to 0.46.4; switched to meson build. |
| wayland | `slurp` | 1.5.0 | 1.5.0 | Updated | https://github.com/emersion/slurp/tags | Updated from 1.3.2 to 1.5.0. |
| wayland | `sway` | 1.12 | 1.12 | Updated | https://github.com/swaywm/sway/tags | Updated from 1.6.1 to 1.12; adds libinput 1.33 symbol-compatibility patch; sway-no-seat removed with approval; built successfully. |
| wayland | `swayidle` | 1.9.1 | 1.9.1 | New | https://github.com/swaywm/swayidle/tags | Added for lightweight Sway idle management; latest upstream tag is v1.9.1. |
| wayland | `swaylock` | 1.8.6 | 1.8.6 | New | https://github.com/swaywm/swaylock/tags | Added for lightweight Sway screen locking; latest upstream tag is v1.8.6; built without PAM using shadow auth. |
| wayland | `tllist` | 1.1.0 | 1.1.0 | New | https://codeberg.org/dnkl/tllist/refs/tags | Added for fcft/foot/wbg; latest upstream tag is 1.1.0. |
| wayland | `wayland` | 1.26.0 | 1.26.0 | Current | https://gitlab.freedesktop.org/wayland/wayland/-/tags | Latest upstream tag is 1.26.0. |
| wayland | `wayland-protocols` | 1.50 | 1.50 | Current | https://gitlab.freedesktop.org/wayland/wayland-protocols/-/tags | Latest upstream tag is 1.50. |
| wayland | `wbg` | 1.3.0 | 1.3.0 | Updated | https://codeberg.org/dnkl/wbg/refs/tags | Updated from 1.0.2 to 1.3.0. |
| wayland | `wl-clipboard` | 2.3.0 | 2.3.0 | Updated | https://github.com/bugaevc/wl-clipboard/tags | Updated from old pinned commit to v2.3.0; kept per approval instead of wayclip. |
| wayland | `wlroots` | 0.20.3 | 0.20.3 | Updated | https://gitlab.freedesktop.org/wlroots/wlroots/-/tags | Updated from 0.14.1 to 0.20.3; includes libinput 1.33 compatibility patch. |
| wayland | `wlsunset` | 0.4.0 | 0.4.0 | Updated | https://git.sr.ht/~kennylevinsen/wlsunset/refs/tags | Updated from 0.2.0 to 0.4.0. |
| wayland | `wmenu` | 0.2.0 | 0.2.0 | New | https://codeberg.org/adnano/wmenu/refs/tags | Added as minimal Wayland launcher and provides wmenu-run expected by Sway's default config; latest upstream tag is 0.2.0. |
| wayland | `xkeyboard-config` | 2.49 | 2.49 | Updated | https://gitlab.freedesktop.org/xkeyboard-config/xkeyboard-config/-/tags | Updated from 2.48 to 2.49. |

Total recipes: 149.
