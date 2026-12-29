"""Curses TTY front-end for the BidonaOS installer."""

from __future__ import annotations

import curses
import os
import queue
import shlex
import subprocess
import sys
import threading
import time
import traceback
from dataclasses import dataclass, field
from typing import Any, Callable

from . import core


class TaskCancelled(Exception):
    """User chose to leave the current wizard flow."""


@dataclass
class TaskProgress:
    out: "queue.Queue[tuple[str, Any]]"
    lines: list[str] = field(default_factory=list)

    def log(self, line: str) -> None:
        self.out.put(("log", line))

    def status(self, text: str) -> None:
        self.out.put(("status", text))


class InstallerUI:
    def __init__(self, stdscr: "curses._CursesWindow") -> None:
        self.stdscr = stdscr
        self.has_colors = False
        try:
            curses.curs_set(0)
        except curses.error:
            pass
        self.stdscr.keypad(True)
        self.stdscr.timeout(-1)
        if curses.has_colors():
            try:
                curses.start_color()
                curses.use_default_colors()
                curses.init_pair(1, curses.COLOR_CYAN, -1)
                curses.init_pair(2, curses.COLOR_GREEN, -1)
                curses.init_pair(3, curses.COLOR_RED, -1)
                curses.init_pair(4, curses.COLOR_YELLOW, -1)
                curses.init_pair(5, curses.COLOR_BLACK, curses.COLOR_CYAN)
                self.has_colors = True
            except curses.error:
                self.has_colors = False

    def color(self, pair: int) -> int:
        return curses.color_pair(pair) if self.has_colors else 0

    # ---------- drawing helpers ----------

    def size(self) -> tuple[int, int]:
        height, width = self.stdscr.getmaxyx()
        return height, width

    def wrap(self, text: str, width: int) -> list[str]:
        if width <= 1:
            return [text]
        result: list[str] = []
        for paragraph in text.splitlines() or [""]:
            words = paragraph.split()
            if not words:
                result.append("")
                continue
            line = ""
            for word in words:
                if not line:
                    while len(word) > width:
                        result.append(word[:width])
                        word = word[width:]
                    line = word
                elif len(line) + 1 + len(word) <= width:
                    line += " " + word
                else:
                    result.append(line)
                    line = word
            if line:
                result.append(line)
        return result

    def safe_addstr(self, y: int, x: int, text: str, attr: int = 0) -> None:
        height, width = self.size()
        if y < 0 or y >= height or x >= width:
            return
        max_len = max(0, width - x - 1)
        try:
            self.stdscr.addnstr(y, x, text, max_len, attr)
        except curses.error:
            pass

    def center(self, y: int, text: str, attr: int = 0) -> None:
        _height, width = self.size()
        x = max(0, (width - len(text)) // 2)
        self.safe_addstr(y, x, text, attr)

    def draw_header(self, title: str, subtitle: str = "") -> None:
        height, width = self.size()
        self.stdscr.erase()
        self.stdscr.attron(self.color(5) | curses.A_BOLD)
        self.safe_addstr(0, 0, " " * max(0, width - 1))
        self.safe_addstr(0, 2, " BidonaOS 1.0.0 Installer ")
        self.safe_addstr(0, max(0, width - 14), " TTY / curses ")
        self.stdscr.attroff(self.color(5) | curses.A_BOLD)
        self.safe_addstr(2, 2, title, curses.A_BOLD)
        if subtitle:
            row = 3
            for line in self.wrap(subtitle, width - 4):
                self.safe_addstr(row, 2, line, self.color(4))
                row += 1
        self.safe_addstr(height - 2, 2, "Arrows/PgUp/PgDn: move   Enter: select   Esc: back", curses.A_DIM)

    def footer(self, text: str) -> None:
        height, _width = self.size()
        self.safe_addstr(height - 2, 2, text, curses.A_DIM)

    def key(self) -> int | str:
        try:
            return self.stdscr.get_wch()
        except curses.error:
            return -1

    # ---------- basic dialogs ----------

    def message(self, title: str, text: str, *, subtitle: str = "", wait: bool = True) -> None:
        self.draw_header(title, subtitle)
        height, width = self.size()
        row = 5
        for line in self.wrap(text, width - 6):
            if row >= height - 4:
                break
            self.safe_addstr(row, 3, line)
            row += 1
        self.footer("Press any key to continue")
        self.stdscr.refresh()
        if wait:
            while True:
                ch = self.key()
                if ch not in (-1, curses.KEY_RESIZE):
                    break

    def confirm(self, title: str, text: str, *, default_yes: bool = False, subtitle: str = "") -> bool:
        self.draw_header(title, subtitle)
        height, width = self.size()
        row = 5
        for line in self.wrap(text, width - 6):
            if row >= height - 5:
                break
            self.safe_addstr(row, 3, line)
            row += 1
        hint = "[Y/n]" if default_yes else "[y/N]"
        self.safe_addstr(row + 1, 3, f"Confirm {hint}: ", curses.A_BOLD)
        self.footer("y = yes   n/Esc = no")
        self.stdscr.refresh()
        while True:
            ch = self.key()
            if isinstance(ch, str):
                if ch.lower() == "y":
                    return True
                if ch.lower() == "n" or ch == "\x1b":
                    return False
                if ch in "\r\n":
                    return default_yes
            elif ch == curses.KEY_RESIZE:
                return self.confirm(title, text, default_yes=default_yes, subtitle=subtitle)

    def menu(
        self,
        title: str,
        subtitle: str,
        items: list[str] | list[tuple[str, Any]],
        *,
        selected: int = 0,
        footer: str = "Enter: select   q/Esc: back",
        extra_lines: list[str] | None = None,
    ) -> int | None:
        """Scrollable menu returning the selected index or None for back."""
        labels: list[str] = []
        for item in items:
            labels.append(item[0] if isinstance(item, tuple) else str(item))
        if not labels:
            labels = ["(nothing available)"]
            disabled = True
        else:
            disabled = False
        index = max(0, min(selected, len(labels) - 1))
        offset = 0
        self.stdscr.timeout(-1)
        while True:
            self.draw_header(title, subtitle)
            height, width = self.size()
            top = 5
            if extra_lines:
                for line in extra_lines:
                    for wrapped in self.wrap(line, width - 4):
                        if top < height - 5:
                            self.safe_addstr(top, 2, wrapped, self.color(4))
                            top += 1
                top += 1
            bottom = height - 3
            visible = max(1, bottom - top)
            if index < offset:
                offset = index
            if index >= offset + visible:
                offset = index - visible + 1
            for row_i in range(visible):
                item_i = offset + row_i
                if item_i >= len(labels):
                    break
                label = labels[item_i]
                attr = 0
                if item_i == index and not disabled:
                    attr = curses.A_REVERSE | curses.A_BOLD
                    self.safe_addstr(top + row_i, 1, " " * max(0, width - 2), attr)
                prefix = "> " if item_i == index else "  "
                self.safe_addstr(top + row_i, 2, prefix + label, attr)
            if offset > 0:
                self.safe_addstr(top, width - 4, "^", curses.A_DIM)
            if offset + visible < len(labels):
                self.safe_addstr(bottom - 1, width - 4, "v", curses.A_DIM)
            self.footer(footer)
            self.stdscr.refresh()
            ch = self.key()
            if ch == curses.KEY_RESIZE:
                continue
            if ch in (curses.KEY_UP, "k"):
                if index > 0:
                    index -= 1
            elif ch in (curses.KEY_DOWN, "j"):
                if index < len(labels) - 1:
                    index += 1
            elif ch in (curses.KEY_PPAGE,):
                index = max(0, index - visible)
            elif ch in (curses.KEY_NPAGE,):
                index = min(len(labels) - 1, index + visible)
            elif ch in (curses.KEY_HOME, "g"):
                index = 0
            elif ch in (curses.KEY_END, "G"):
                index = len(labels) - 1
            elif ch in ("\n", "\r", curses.KEY_ENTER):
                if disabled:
                    continue
                return index
            elif ch in ("q", "\x1b"):
                return None

    def input(
        self,
        title: str,
        prompt: str,
        *,
        default: str = "",
        password: bool = False,
        subtitle: str = "",
        note: str = "",
    ) -> str | None:
        value = default
        self.stdscr.timeout(-1)
        try:
            curses.curs_set(1)
        except curses.error:
            pass
        while True:
            self.draw_header(title, subtitle)
            height, width = self.size()
            row = 5
            for line in self.wrap(prompt, width - 6):
                if row >= height - 8:
                    break
                self.safe_addstr(row, 3, line, curses.A_BOLD)
                row += 1
            if note:
                for line in self.wrap(note, width - 6):
                    if row < height - 8:
                        self.safe_addstr(row, 3, line, curses.A_DIM)
                        row += 1
            row += 1
            self.safe_addstr(row, 3, "> ", curses.A_BOLD)
            shown = ("*" * len(value)) if password else value
            available = max(1, width - 7)
            shown_tail = shown[-available:]
            self.safe_addstr(row, 5, shown_tail)
            self.footer("Enter: accept   Esc: cancel   Backspace: delete")
            self.stdscr.refresh()
            ch = self.key()
            if isinstance(ch, str):
                if ch in ("\n", "\r"):
                    return value
                if ch == "\x1b":
                    return None
                if ch in ("\x7f", "\b"):
                    value = value[:-1]
                elif ch == "\x15":  # Ctrl-U
                    value = ""
                elif ch >= " " and ch != "\x7f":
                    value += ch
            elif ch in (curses.KEY_ENTER,):
                return value
            elif ch in (curses.KEY_BACKSPACE, 127, 8):
                value = value[:-1]

    def password(self, title: str, prompt: str, *, allow_empty: bool = False, subtitle: str = "") -> str | None:
        while True:
            first = self.input(title, prompt, password=True, subtitle=subtitle)
            if first is None:
                return None
            if not first and not allow_empty:
                self.message("Password required", "Please enter a non-empty password, or press Esc to cancel.", subtitle=title)
                continue
            second = self.input(title, "Repeat password", password=True, subtitle=subtitle)
            if second is None:
                return None
            if first != second:
                self.message("Passwords do not match", "The two entries were different. Please try again.", subtitle=title)
                continue
            return first

    # ---------- background task runner ----------

    def run_task(
        self,
        title: str,
        subtitle: str,
        func: Callable[[TaskProgress], Any],
    ) -> tuple[bool, Any, str]:
        """Run func in a thread and show its log/status until it finishes.

        Returns (ok, result, error_text). Keyboard shortcuts: F2 full log,
        PgUp/PgDn scroll, Esc/F2 leave log view.
        """
        q: "queue.Queue[tuple[str, Any]]" = queue.Queue()
        progress = TaskProgress(q)
        result_box: dict[str, Any] = {}

        def worker() -> None:
            try:
                result_box["value"] = func(progress)
            except Exception as exc:  # noqa: BLE001 - displayed to the user
                result_box["error"] = f"{type(exc).__name__}: {exc}"
                result_box["trace"] = traceback.format_exc()
            finally:
                q.put(("done", None))

        thread = threading.Thread(target=worker, daemon=True)
        thread.start()

        status_text = "Working..."
        full_log = False
        log_scroll = 0
        self.stdscr.timeout(100)
        lines = progress.lines
        try:
            while True:
                while True:
                    try:
                        kind, payload = q.get_nowait()
                    except queue.Empty:
                        break
                    if kind == "log":
                        lines.append(str(payload))
                        if len(lines) > 5000:
                            del lines[:1000]
                    elif kind == "status":
                        status_text = str(payload)
                    elif kind == "done":
                        pass

                height, width = self.size()
                self.stdscr.erase()
                if full_log:
                    self.draw_header(title + " — full log", "F2/Esc: return to progress   PgUp/PgDn: scroll")
                    visible = max(1, height - 6)
                    max_scroll = max(0, len(lines) - visible)
                    log_scroll = max(0, min(log_scroll, max_scroll))
                    view = lines[log_scroll:log_scroll + visible]
                    for i, line in enumerate(view):
                        self.safe_addstr(3 + i, 2, line)
                    self.footer(f"lines {log_scroll + 1}-{log_scroll + len(view)} / {len(lines)}   F2: back")
                else:
                    self.draw_header(title, subtitle)
                    self.safe_addstr(5, 3, status_text, curses.A_BOLD)
                    spin = "|/-\\"[int(time.time() * 8) % 4]
                    self.safe_addstr(5, max(3, width - 8), spin, self.color(2))
                    visible = max(1, height - 13)
                    tail = lines[-visible:]
                    for i, line in enumerate(tail):
                        self.safe_addstr(7 + i, 3, line)
                    self.footer("F2: full log   builds may take a long time; do not power off")
                self.stdscr.refresh()
                if not thread.is_alive() and q.empty():
                    break
                try:
                    ch = self.stdscr.get_wch()
                except curses.error:
                    ch = -1
                if ch == curses.KEY_F2:
                    full_log = not full_log
                elif full_log and ch in (curses.KEY_PPAGE, curses.KEY_UP):
                    log_scroll = max(0, log_scroll - max(1, height - 8))
                elif full_log and ch in (curses.KEY_NPAGE, curses.KEY_DOWN):
                    log_scroll = min(max(0, len(lines) - (height - 6)), log_scroll + max(1, height - 8))
                elif full_log and ch == "\x1b":
                    full_log = False
        finally:
            self.stdscr.timeout(-1)
        thread.join(timeout=1)
        if "error" in result_box:
            core.log_line(result_box.get("trace", result_box["error"]))
            return False, None, result_box["error"]
        return True, result_box.get("value"), ""

    def drop_to_shell(self, cfg: core.Config | None = None) -> None:
        self.message(
            "Opening root shell",
            "The installer will resume after you exit the shell. The target is at "
            "/mnt. Use 'exit' to return to the installer.",
            wait=True,
        )
        try:
            curses.def_prog_mode()
            curses.endwin()
        except curses.error:
            pass
        env = os.environ.copy()
        if cfg:
            env["BIDONA_TARGET"] = "/mnt"
            env["BIDONOV_PATH"] = "/live/repo/core:/live/repo/extra:/live/repo/wayland"
        print("\nBidonaOS installer shell. Type 'exit' to return.\n")
        try:
            subprocess.call(["/bin/sh"], env=env)
        except Exception as exc:  # noqa: BLE001
            print(f"Could not start shell: {exc}")
            input("Press Enter to return to the installer...")
        print("\nReturning to installer...")
        try:
            curses.reset_prog_mode()
            self.stdscr.clear()
            self.stdscr.refresh()
        except curses.error:
            pass

    def show_error(self, title: str, error: str, lines: list[str]) -> str:
        """Return one of retry/view/shell/abort."""
        while True:
            self.draw_header(title, "The step did not complete. You can inspect the log and retry.")
            height, width = self.size()
            row = 5
            for line in self.wrap(error, width - 6):
                if row >= 9:
                    break
                self.safe_addstr(row, 3, line, self.color(3) | curses.A_BOLD)
                row += 1
            row = 10
            for line in lines[-(max(1, height - 16)):]:
                self.safe_addstr(row, 3, line)
                row += 1
                if row >= height - 5:
                    break
            options = [
                "Retry this step (resumes installed packages)",
                "View full installer log",
                "Open shell on the live system",
                "Abort installation",
            ]
            self.safe_addstr(height - 5, 3, "r: retry   v: view log   s: shell   a/Enter: abort", curses.A_BOLD)
            self.stdscr.refresh()
            ch = self.key()
            if ch in ("r", "R"):
                return "retry"
            if ch in ("v", "V"):
                self.show_full_log()
            elif ch in ("s", "S"):
                return "shell"
            elif ch in ("a", "A", "\n", "\r", "\x1b"):
                return "abort"
            elif ch == curses.KEY_RESIZE:
                continue

    def show_full_log(self) -> None:
        try:
            lines = core.INSTALL_LOG.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            lines = ["(installer log is empty)"]
        scroll = len(lines)
        self.stdscr.timeout(-1)
        while True:
            self.draw_header("Installer log", f"{core.INSTALL_LOG}   Esc: back   PgUp/PgDn: scroll")
            height, width = self.size()
            visible = max(1, height - 6)
            scroll = max(0, min(scroll, len(lines)))
            start = max(0, min(scroll - visible, len(lines) - visible))
            view = lines[start:start + visible]
            for i, line in enumerate(view):
                self.safe_addstr(3 + i, 2, line)
            self.footer(f"lines {start + 1}-{start + len(view)} / {len(lines)}   Esc: back")
            self.stdscr.refresh()
            ch = self.key()
            if ch == curses.KEY_RESIZE:
                continue
            if ch in ("\x1b", "q"):
                return
            if ch in (curses.KEY_UP, "k"):
                scroll = max(0, scroll - 1)
            elif ch in (curses.KEY_DOWN, "j"):
                scroll = min(len(lines), scroll + 1)
            elif ch == curses.KEY_PPAGE:
                scroll = max(0, scroll - visible)
            elif ch == curses.KEY_NPAGE:
                scroll = min(len(lines), scroll + visible)


def detected_cpus() -> int:
    return max(1, os.cpu_count() or 1)


class InstallerApp:
    def __init__(self, ui: InstallerUI) -> None:
        self.ui = ui
        self.cfg = core.Config()
        self.cfg.firmware = core.firmware_mode()
        self.cfg.parallel_jobs = min(4, detected_cpus())

    # ---------- screens ----------

    def welcome(self) -> bool:
        while True:
            text = (
                "This program installs BidonaOS 1.0.0 onto a disk.\n\n"
                "The live ISO is an installer environment: it contains a base glibc/systemd "
                "seed, kernel, firmware, NetworkManager, disk tools, and the TUI installer. "
                "Prebuilt packages from an available verified binary repository are used first; "
                "any remaining packages are compiled from source on the target using the pinned "
                "recipe snapshot from this image.\n\n"
                "WARNING: partitioning erases the selected disk. Back up your data first.\n\n"
                f"Firmware mode: {self.cfg.firmware.upper()}\n"
                f"Detected CPUs: {detected_cpus()} (default build jobs: {self.cfg.parallel_jobs}; configurable during setup)"
            )
            self.ui.draw_header("Welcome to BidonaOS", "Installer-only live image — nothing is installed until you confirm.")
            height, width = self.ui.size()
            row = 5
            for line in text.splitlines():
                for wrapped in self.ui.wrap(line, width - 6):
                    if row < height - 5:
                        self.ui.safe_addstr(row, 3, wrapped, curses.A_BOLD if line.startswith("WARNING") else 0)
                        row += 1
                row += 0 if line == "" else 0
            self.ui.footer("Enter: start   q/Esc: exit installer   s: shell")
            self.ui.stdscr.refresh()
            ch = self.ui.key()
            if ch in ("\n", "\r", curses.KEY_ENTER):
                return True
            if ch in ("q", "\x1b"):
                return False
            if ch in ("s", "S"):
                self.ui.drop_to_shell(self.cfg)

    def disk_screen(self) -> bool:
        while True:
            disks = core.list_disks()
            for disk in disks:
                disk["ok_size"] = disk["size"] >= core.MIN_DISK_BYTES
            items: list[tuple[str, Any]] = []
            for i, disk in enumerate(disks):
                label = (
                    f"{disk['path']}  {core.human_size(disk['size'])}  "
                    f"{disk.get('model') or 'disk'}  "
                    f"{'removable' if disk.get('removable') else (disk.get('transport') or 'block')}"
                )
                if not disk["ok_size"]:
                    label += "  [too small]"
                items.append((label, i))
            items.append(("Rescan disks", "rescan"))
            idx = self.ui.menu(
                "Select target disk",
                "Choose the whole disk to erase and install BidonaOS onto. All existing partitions and data will be destroyed.",
                items,
                footer="Enter: select   r: rescan   q/Esc: back",
                extra_lines=[
                    f"Firmware mode: {self.cfg.firmware.upper()}.  "
                    f"Minimum disk size: {core.human_size(core.MIN_DISK_BYTES)}.",
                    "The installer always creates GPT with a BIOS boot partition, a 512 MiB FAT32 ESP, optional swap, and an ext4 root.",
                ],
            )
            if idx is None:
                return False
            choice = items[idx][1]
            if choice == "rescan":
                continue
            disk = disks[choice]
            if not disk["ok_size"]:
                self.ui.message("Disk too small", f"{disk['path']} is only {core.human_size(disk['size'])}. Choose a larger disk.")
                continue
            text = (
                f"Target: {disk['path']} ({core.human_size(disk['size'])})\n"
                f"Model: {disk.get('model') or 'unknown'}\n"
                f"Firmware: {self.cfg.firmware.upper()}\n\n"
                "EVERYTHING on this disk will be erased: partition table, filesystems, and all data.\n"
                "There is no undo."
            )
            if not self.ui.confirm("Confirm target disk", text):
                continue
            while True:
                max_swap = min(64, max(0, disk["size"] // (1024**3) - 8))
                default_swap = 8 if disk["size"] >= 64 * 1024**3 else (4 if disk["size"] >= 32 * 1024**3 and max_swap >= 4 else 0)
                text = self.ui.input(
                    "Swap size",
                    f"Optional swap size in GiB (0 disables swap, max {max_swap}):",
                    default=str(default_swap),
                    subtitle=f"Target: {disk['path']} ({core.human_size(disk['size'])})",
                )
                if text is None:
                    break
                try:
                    swap = int(text.strip() or "0")
                except ValueError:
                    swap = -1
                if swap < 0 or swap > max_swap:
                    self.ui.message("Invalid swap size", f"Enter an integer between 0 and {max_swap}.")
                    continue
                layout = core.disk_partition_bytes(disk["size"], swap)
                self.cfg.disk = disk["path"]
                self.cfg.disk_size = disk["size"]
                self.cfg.swap_gib = swap
                root_gib = layout["root_bytes"] / 1024**3
                if layout["root_bytes"] < 4 * 1024**3:
                    self.ui.message("Not enough space", "The root filesystem would be smaller than 4 GiB. Reduce swap or choose another disk.")
                    continue
                if disk["size"] < 16 * 1024**3:
                    if not self.ui.confirm(
                        "Small target disk",
                        f"Root will only be {root_gib:.1f} GiB. The Plasma preset needs at least "
                        f"{core.human_size(core.MIN_FREE_BYTES['plasma'])} free during compilation. Continue anyway?",
                    ):
                        continue
                self.cfg.swap_gib = swap
                return True

    def network_screen(self) -> bool:
        while True:
            devices = core.network_devices()
            extra = ["NetworkManager device status:"]
            if devices:
                for dev in devices:
                    extra.append(
                        f"  {dev['device']:<12} {dev['type']:<10} {dev['state']:<22} {dev['connection']}"
                    )
            else:
                extra.append("  (no devices reported)")
            extra.append("")
            extra.append(f"General state: {core.out(['nmcli', '-t', '-f', 'STATE', 'general', 'status'], check=False) or 'unknown'}")
            if core.binary_repo_ready(self.cfg):
                extra.append(f"Binary repo:   {core.binary_repo_location(self.cfg)}")
            else:
                extra.append("Binary repo:   none (source build)")
            items: list[tuple[str, Any]] = [
                ("Connect to Wi-Fi…", "wifi"),
                ("Connect wired device (DHCP)…", "wired"),
                ("Test internet/source connectivity", "test"),
                ("Set binary package repository (optional)…", "binary"),
                ("Refresh network status", "refresh"),
                ("Continue with this network setup", "continue"),
            ]
            idx = self.ui.menu(
                "Network setup",
                "NetworkManager manages networking. Package sources and optional binary packages are "
                "downloaded during installation, so a working connection is required when packages are not "
                "already available locally or prebuilt.",
                items,
                extra_lines=extra,
            )
            if idx is None:
                return False
            action = items[idx][1]
            if action == "refresh":
                continue
            if action == "binary":
                value = self.ui.input(
                    "Binary package repository",
                    "Path or HTTP(S) base URL of the optional prebuilt package repository. "
                    "Leave empty for automatic /live/packages detection, or enter 'off' to disable it.",
                    default=self.cfg.binary_repo,
                    subtitle="Prebuilt packages are checksum-verified and used before compiling from source.",
                )
                if value is not None:
                    cleaned = value.strip()
                    if cleaned.lower() in ("", "off", "none", "disabled"):
                        self.cfg.binary_repo = "off" if cleaned else ""
                    else:
                        self.cfg.binary_repo = cleaned
                continue
            if action == "wifi":
                ok, networks, err = self.ui.run_task(
                    "Scanning Wi-Fi networks",
                    "NetworkManager is scanning for nearby access points.",
                    lambda progress: core.wifi_networks(),
                )
                if not ok:
                    self.ui.message("Wi-Fi scan failed", err)
                    continue
                if not networks:
                    self.ui.message("No Wi-Fi networks", "No SSIDs were found. Check that a Wi-Fi device is present and enabled.")
                    continue
                labels = []
                for net in networks:
                    sec = net["security"] or "open"
                    labels.append(f"{net['ssid']}   signal {net['signal']}%   [{sec}]")
                pick = self.ui.menu("Select Wi-Fi network", "Choose an access point to connect to.", labels)
                if pick is None:
                    continue
                net = networks[pick]
                password = ""
                if not (net["security"] == "" or net["security"] == "--"):
                    password = self.ui.password(
                        "Wi-Fi password",
                        f"Password for '{net['ssid']}':",
                        allow_empty=True,
                    )
                    if password is None:
                        continue
                ok, _res, err = self.ui.run_task(
                    "Connecting Wi-Fi",
                    f"Connecting to '{net['ssid']}' via NetworkManager.",
                    lambda progress: core.connect_wifi(net["ssid"], password, progress.log),
                )
                if not ok:
                    self.ui.message("Wi-Fi connection failed", err + "\n\nCheck the password and signal, then retry.")
                continue
            if action == "wired":
                wired = [d for d in devices if d["type"] == "ethernet"]
                if not wired:
                    self.ui.message("No wired device", "NetworkManager did not report an Ethernet device.")
                    continue
                labels = [f"{d['device']}  {d['state']}  {d['connection']}" for d in wired]
                pick = self.ui.menu("Select wired device", "Bring up this Ethernet device with DHCP.", labels)
                if pick is None:
                    continue
                dev = wired[pick]["device"]
                ok, _res, err = self.ui.run_task(
                    "Connecting wired network",
                    f"Requesting a DHCP lease on {dev}.",
                    lambda progress: core.connect_wired(dev, progress.log),
                )
                if not ok:
                    self.ui.message("Wired connection failed", err)
                continue
            if action == "test":
                ok, result, err = self.ui.run_task(
                    "Testing connectivity",
                    "Checking whether upstream source sites are reachable.",
                    lambda progress: core.connectivity_check("https://github.com/", progress.log),
                )
                if ok and result:
                    self.ui.message("Connectivity OK", "HTTPS connectivity to the source host works.")
                else:
                    self.ui.message("Connectivity failed", err or "Could not reach https://github.com/. Check the network or DNS.")
                continue
            if action == "continue":
                if core.network_ready():
                    return True
                if self.ui.confirm(
                    "Network not connected",
                    "NetworkManager is not connected. Compiling packages from source needs network access "
                    "to fetch upstream source archives. Continue anyway?",
                    default_yes=False,
                ):
                    return True
                continue

    def account_screen(self) -> bool:
        while True:
            root_set = "set" if self.cfg.root_password else "not set"
            user_label = (
                f"{self.cfg.username} (groups: wheel,audio,video,input)"
                if self.cfg.username
                else "none (optional)"
            )
            items = [
                f"Hostname: {self.cfg.hostname}",
                f"Timezone: {self.cfg.timezone}",
                f"Locale: {self.cfg.locale}",
                f"Root password: {root_set}",
                f"Regular user: {user_label}",
                f"Build jobs: {self.cfg.parallel_jobs} (detected CPUs: {detected_cpus()})",
                "Continue",
            ]
            idx = self.ui.menu(
                "Users and localization",
                "Set the installed system's identity, timezone, locale, accounts, and build parallelism.",
                items,
            )
            if idx is None:
                return False
            if idx == 0:
                while True:
                    value = self.ui.input("Hostname", "Hostname (letters, digits, hyphens):", default=self.cfg.hostname)
                    if value is None:
                        break
                    value = value.strip()
                    if value and len(value) <= 63 and all(c.isalnum() or c == "-" for c in value) and not value.startswith("-") and not value.endswith("-"):
                        self.cfg.hostname = value
                        break
                    self.ui.message("Invalid hostname", "Use 1-63 letters, digits, or hyphens; do not start or end with a hyphen.")
            elif idx == 1:
                labels = list(core.TIMEZONES) + ["Other (type manually)…"]
                pick = self.ui.menu("Timezone", "Select the system timezone.", labels)
                if pick is None:
                    continue
                if pick == len(labels) - 1:
                    while True:
                        value = self.ui.input("Timezone", "IANA timezone name (e.g. Europe/Berlin):", default=self.cfg.timezone)
                        if value is None:
                            break
                        value = value.strip()
                        if value and ".." not in value and all(c.isalnum() or c in "_+/-" for c in value):
                            self.cfg.timezone = value
                            break
                        self.ui.message("Invalid timezone", "Enter an IANA name such as Europe/Berlin or UTC.")
                else:
                    self.cfg.timezone = labels[pick]
            elif idx == 2:
                pick = self.ui.menu("Locale", "Select the system locale.", core.LOCALES, selected=core.LOCALES.index(self.cfg.locale) if self.cfg.locale in core.LOCALES else 0)
                if pick is not None:
                    self.cfg.locale = core.LOCALES[pick]
            elif idx == 3:
                password = self.ui.password("Root password", "Enter the root password:")
                if password is not None:
                    self.cfg.root_password = password
            elif idx == 4:
                while True:
                    username = self.ui.input(
                        "Regular user",
                        "Username (leave empty to skip, Esc to cancel):",
                        default=self.cfg.username,
                        note="The user is added to wheel, audio, video, input, render, and related groups.",
                    )
                    if username is None:
                        break
                    username = username.strip()
                    if username == "":
                        self.cfg.username = ""
                        self.cfg.user_password = ""
                        break
                    if len(username) <= 32 and username[0].islower() and all(c.islower() or c.isdigit() or c in "_-" for c in username):
                        password = self.ui.password("User password", f"Enter a password for '{username}':")
                        if password is None:
                            break
                        self.cfg.username = username
                        self.cfg.user_password = password
                        break
                    self.ui.message("Invalid username", "Use lowercase letters, digits, underscore, or hyphen; start with a letter or underscore.")
            elif idx == 5:
                max_jobs = detected_cpus()
                while True:
                    value = self.ui.input(
                        "Build jobs",
                        f"Parallel build jobs (1-{max_jobs}):",
                        default=str(self.cfg.parallel_jobs),
                        note="More jobs build faster but require more RAM. The default is 4.",
                    )
                    if value is None:
                        break
                    try:
                        jobs = int(value.strip())
                    except ValueError:
                        jobs = -1
                    if 1 <= jobs <= max_jobs:
                        self.cfg.parallel_jobs = jobs
                        break
                    self.ui.message("Invalid job count", f"Enter an integer between 1 and {max_jobs}.")
            else:
                if not self.cfg.root_password:
                    self.ui.message("Root password missing", "Set a root password before continuing.")
                    continue
                return True

    def preset_screen(self) -> bool:
        presets = core.list_presets()
        if not presets:
            self.ui.message("No presets found", f"No preset manifests were found in {core.PRESET_SOURCE}.")
            return False
        labels = []
        for name, desc in presets:
            try:
                count = len(core.parse_preset(name))
            except core.InstallerError:
                count = 0
            labels.append(f"{name:<10} {desc}  ({count} top-level packages)")
        default = next((i for i, (name, _d) in enumerate(presets) if name == "plasma"), 0)
        idx = self.ui.menu(
            "Select installation preset",
            "A preset is a package manifest on the single glibc/systemd base. It does not change the libc or "
            "compiler target. Every selected package not already in the base seed is compiled from source "
            "inside the target system.",
            labels,
            selected=default,
            extra_lines=[
                f"Estimated compile workspace needed before cleanup:",
                f"  base:   at least {core.human_size(core.MIN_FREE_BYTES['base'])} free",
                f"  plasma: at least {core.human_size(core.MIN_FREE_BYTES['plasma'])} free",
                "Build jobs are configurable up to detected logical CPUs (default 4).",
            ],
        )
        if idx is None:
            return False
        self.cfg.preset = presets[idx][0]
        return True

    def summary_screen(self) -> bool:
        try:
            packages = core.parse_preset(self.cfg.preset)
        except core.InstallerError as exc:
            self.ui.message("Preset error", str(exc))
            return False
        missing = []
        for pkg in packages:
            recipe = core.find_recipe(pkg, live_repo_root())
            if not recipe:
                missing.append(pkg)
        lines = [
            f"Firmware mode:   {self.cfg.firmware.upper()}",
            f"Target disk:     {self.cfg.disk}  ({core.human_size(self.cfg.disk_size)})",
            f"Partitioning:    GPT, 1 MiB BIOS boot, 512 MiB FAT ESP, {self.cfg.swap_gib} GiB swap, ext4 root",
            f"Hostname:        {self.cfg.hostname}",
            f"Timezone/Locale: {self.cfg.timezone} / {self.cfg.locale}",
            f"Root password:   {'set' if self.cfg.root_password else 'NOT SET'}",
            f"Regular user:    {self.cfg.username or 'none'}",
            f"Build jobs:      {self.cfg.parallel_jobs} (detected CPUs: {detected_cpus()})",
            f"Preset:          {self.cfg.preset} ({len(packages)} top-level packages)",
            f"Recipe snapshot: {core.REPO_SOURCE} -> /{core.TARGET_REPO}",
            (
                f"Binary repo:     {core.binary_repo_location(self.cfg)}"
                if core.binary_repo_ready(self.cfg)
                else "Binary repo:     none (source build)"
            ),
            f"Build cache:     /{core.TARGET_BUILD_CACHE} (removed after success)",
            "",
        ]
        if missing:
            lines.append("ERROR: recipes missing for: " + ", ".join(missing))
        else:
            lines.append("All preset recipes are present in the pinned snapshot.")
        text = "\n".join(lines) + "\n\nProceed with partitioning and installation?"
        if not self.ui.confirm("Review and confirm", text, default_yes=False):
            return False
        if missing:
            self.ui.message("Cannot install", "The ISO snapshot is incomplete: " + ", ".join(missing))
            return False
        return True

    # ---------- installation phases ----------

    def _run_phase(self, title: str, subtitle: str, func: Callable[[core.ServiceLog], Any]) -> bool:
        while True:
            def runner(progress: TaskProgress) -> Any:
                return func(progress.log)

            ok, _result, err = self.ui.run_task(title, subtitle, runner)
            if ok:
                return True
            try:
                log_lines = core.INSTALL_LOG.read_text(encoding="utf-8", errors="replace").splitlines()[-18:]
            except OSError:
                log_lines = []
            choice = self.ui.show_error(title + " failed", err, log_lines)
            if choice == "retry":
                core.log_line(f"Retrying phase: {title}")
                continue
            if choice == "shell":
                self.ui.drop_to_shell(self.cfg)
                continue
            return False

    def perform_install(self) -> bool:
        cfg = self.cfg
        core.INSTALL_LOG.write_text("", encoding="utf-8")

        if not self._run_phase(
            "Partitioning and formatting disk",
            f"Erasing {cfg.disk} and creating GPT partitions, ESP, optional swap, and ext4 root. This destroys all data on the disk.",
            lambda log: core.partition_disk(cfg, log),
        ):
            return False

        if not self._run_phase(
            "Installing base seed and recipe snapshot",
            "Extracting the live glibc/systemd base seed onto the target and copying the pinned recipe snapshot and presets.",
            lambda log: (core.extract_seed(log), core.copy_install_media(log)),
        ):
            return False

        if not self._run_phase(
            "Configuring the base system",
            "Writing hostname, timezone, locale, accounts, fstab, machine-id, NetworkManager profiles, and service links.",
            lambda log: core.configure_base_system(cfg, log),
        ):
            return False

        def build(log: core.ServiceLog) -> None:
            packages = core.target_packages_to_build(cfg, log)
            total = len(packages)
            if not total:
                log("All preset packages are already installed in the target.")
                return
            log(f"Packages to compile and install ({total}): " + " ".join(packages))
            # build_preset writes its own chroot commands, so only the
            # status callback is used for per-package progress.
            core.build_preset(cfg, log)

        if not self._run_phase(
            "Compiling and installing selected preset",
            "Fetching upstream sources and compiling packages in the target. This can take a long time; the build can be retried and resumes from installed packages.",
            build,
        ):
            return False

        if not self._run_phase(
            "Configuring installed services",
            "Enabling NetworkManager, Bluetooth, display manager, and desktop user services that were installed by the selected preset.",
            lambda log: core.configure_post_packages(cfg, log),
        ):
            return False

        if not self._run_phase(
            "Installing bootloader",
            f"Installing GRUB for {cfg.firmware.upper()} and writing /boot/grub/grub.cfg for the installed kernel.",
            lambda log: core.install_bootloader(cfg, log),
        ):
            return False

        if not self._run_phase(
            "Finalizing installation",
            "Cleaning build artifacts, writing installation metadata, and unmounting the target.",
            lambda log: core.finish_install(cfg, log),
        ):
            return False
        return True

    def done_screen(self) -> None:
        while True:
            self.ui.draw_header("Installation complete", "BidonaOS 1.0.0 has been installed to the target disk.")
            height, width = self.ui.size()
            text = (
                f"Target: {self.cfg.disk}\n"
                f"Preset: {self.cfg.preset}\n"
                f"Firmware: {self.cfg.firmware.upper()}\n"
                f"User: {self.cfg.username or 'none'}   Hostname: {self.cfg.hostname}\n\n"
                "Remove the installation media before booting from the disk.\n"
                "The base system is ready to boot: systemd, D-Bus, PAM, NetworkManager, and the installed kernel."
            )
            row = 5
            for line in text.splitlines():
                for wrapped in self.ui.wrap(line, width - 6):
                    if row < height - 6:
                        self.ui.safe_addstr(row, 3, wrapped, curses.A_BOLD)
                        row += 1
            self.ui.footer("Enter/r: reboot   s: shell   p: power off")
            self.ui.stdscr.refresh()
            ch = self.ui.key()
            if ch in ("\n", "\r", "r", "R", curses.KEY_ENTER):
                try:
                    os.sync()
                    core.run(["reboot"], check=False, capture=False)
                except Exception as exc:  # noqa: BLE001
                    self.ui.message("Reboot failed", str(exc))
                return
            if ch in ("s", "S"):
                self.ui.drop_to_shell()
                continue
            if ch in ("p", "P"):
                try:
                    core.run(["poweroff"], check=False, capture=False)
                except Exception:
                    pass
                return

    def run(self) -> int:
        if not self.welcome():
            return 0
        while True:
            if not self.disk_screen():
                if self.ui.confirm("Exit installer", "Return to the welcome screen?"):
                    continue
                return 0
            if not self.network_screen():
                continue
            if not self.account_screen():
                continue
            if not self.preset_screen():
                continue
            if not self.summary_screen():
                continue
            if self.perform_install():
                self.done_screen()
                return 0
            self.ui.message(
                "Installation aborted",
                "The installation did not complete. The target disk is mounted at /mnt and partial work may be "
                "present. You may retry from the installer or inspect the system from a shell.",
            )
            return 1


def live_repo_root():
    """Repository root on the live media (used for preflight checks)."""
    return core.REPO_SOURCE


def _main(stdscr: "curses._CursesWindow") -> int:
    ui = InstallerUI(stdscr)
    app = InstallerApp(ui)
    try:
        return app.run()
    except KeyboardInterrupt:
        return 130
    except Exception as exc:  # noqa: BLE001
        core.log_line(traceback.format_exc())
        try:
            ui.message("Installer crashed", f"{type(exc).__name__}: {exc}\n\nSee {core.INSTALL_LOG} for details.")
        except Exception:
            pass
        return 1


def main() -> int:
    if not sys.stdout.isatty() and not os.environ.get("BIDONA_FORCE_TUI"):
        print("bidona-installer must be run from a TTY (tty1 or a serial console).", file=sys.stderr)
        return 2
    os.environ.setdefault("ESCDELAY", "25")
    try:
        return curses.wrapper(_main)
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
