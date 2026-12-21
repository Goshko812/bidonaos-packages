# Lightweight Wayland desktop

This is the minimal Sway-based desktop set for BidonaOS. It intentionally
avoids D-Bus, systemd, elogind, Xwayland, and heavyweight desktop frameworks.

## Package set

Already available in this repository:

- Compositor: `sway` (installs `sway`, `swaybar`, `swaynag`, and `swaymsg`), `wlroots`
- Session/input: `libseat` (`seatd-launch` or the `seatd` service), `libinput`,
  `libevdev`, `mtdev`, `libxkbcommon`, `xkeyboard-config`
- Graphics: `mesa`, `libdrm`, `libdisplay-info`, `hwdata`, `pixman`
- Terminal: `foot`
- Browser and media: `firefox` (also handles PDFs and images), `mpv`, `ffmpeg`
- Fonts/icons: `ttf-croscore`, `fontconfig`, `freetype-harfbuzz`,
  `adwaita-icon-theme`, `hicolor-icon-theme`
- Clipboard and screenshots: `wl-clipboard`, `grim`, `slurp`
- Wallpaper and color temperature: `wbg`, `wlsunset`
- Audio: `alsa-lib`, `alsa-utils` (`amixer`, `alsactl`)

Lightweight desktop additions:

- `wmenu`: Wayland-native dmenu replacement; provides `wmenu-run`, which Sway's
  default configuration already expects
- `swayidle`: idle/DPMS/sleep hooks
- `swaylock`: screen locker (this recipe uses shadow password auth, no PAM)
- `brightnessctl`: backlight control (setuid-root helper for sysfs access)
- `nnn`: small terminal file manager

Build them with `bidonov build`, for example:

```sh
for p in sway wmenu foot firefox mpv wbg wlsunset grim slurp wl-clipboard \
         swayidle swaylock brightnessctl alsa-utils nnn ttf-croscore; do
    bidonov build "$p"
done
```

## Session setup

Add the `wayland` repository to `BIDONOV_PATH`, ensure your user is in the
`input`, `video`, and `tty` groups, and set a writable runtime directory:

```sh
export BIDONOV_PATH="$BIDONOV_PATH:/root/bidonaos-packages/wayland"
export XDG_RUNTIME_DIR="/run/user/$(id -u)"
```

Either run `seatd-launch sway` from a TTY or enable the `seatd` service and run
`sway`.

Sway's packaged default config (`/etc/sway/config`) uses `$term foot`,
`$menu wmenu-run`, and `swaybar` with a simple clock status command. Copy it to
`~/.config/sway/config` and adjust it as needed. This repository ships `wbg`
rather than `swaybg`; replace the default `output * bg ...` wallpaper line with
an `exec` line for `wbg`, for example:

```sway
set $menu wmenu-run
exec wbg /path/to/wallpaper.png

exec swayidle -w \
    timeout 300 'swaylock -f -c 000000' \
    timeout 600 'swaymsg "output * power off"' \
    resume 'swaymsg "output * power on"' \
    before-sleep 'swaylock -f -c 000000'

bindsym XF86AudioRaiseVolume exec amixer set Master 5%+
bindsym XF86AudioLowerVolume exec amixer set Master 5%-
bindsym XF86AudioMute exec amixer set Master toggle
bindsym XF86MonBrightnessUp exec brightnessctl set 5%+
bindsym XF86MonBrightnessDown exec brightnessctl set 5%-
bindsym Print exec grim -g "$(slurp)" - | wl-copy
```

Keep `swaybar`'s `status_command` simple (a shell one-liner or script printing
to stdout); no separate status daemon is required.

`swaylock` and `brightnessctl` are installed setuid root because they need to
read `/etc/shadow` and write sysfs backlight controls respectively. `swaylock`
drops privileges after startup, and `seatd-launch` is likewise setuid root so
unprivileged users can start a seat. Their post-install hooks restore these
setuid bits because the current `bidonov` installer copies files without
preserving them. Keep those permissions intact.

## Deliberately left out

- **Notifications and XDG portals**: standard notification daemons and
  `xdg-desktop-portal` require a session D-Bus bus. BidonaOS has no D-Bus stack;
  adding one just for these would defeat the lightweight/no-D-Bus design.
  Firefox's built-in PDF/image viewer and native file picker fallbacks cover
  basic desktop use.
- **Bluetooth and GUI network applets**: networking is managed by `dhcpcd`,
  `eiwd`/`wpa_supplicant`, and `openresolv`; Bluetooth would require BlueZ plus
  D-Bus and is not part of this minimal set.
- **PipeWire/PulseAudio**: ALSA (`alsa-lib`/`alsa-utils`) is sufficient for the
  lightweight setup; no audio server is pulled in.
- **Display manager**: starting Sway from a TTY via `seatd-launch` is lighter and
  simpler than adding greetd/PAM infrastructure.
- **Dedicated image viewer**: Firefox already views images; adding `swayimg`
  would pull in Lua or another runtime just for image viewing.
- **Office suite**: not needed for the minimal desktop; use the browser or
  terminal tools.
