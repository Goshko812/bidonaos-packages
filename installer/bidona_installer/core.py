"""Backend operations for the BidonaOS 1.0.0 TTY installer.

This module intentionally uses only the Python standard library and commands
that are part of the live base seed (util-linux, e2fsprogs, dosfstools, GRUB,
NetworkManager, and bidonov).  It has no curses dependency so the destructive
disk and target installation steps can be tested independently.
"""

from __future__ import annotations

import dataclasses
import datetime as _dt
import hashlib
import json
import os
import re
import secrets
import shlex
import shutil
import subprocess
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Callable, Iterable, Sequence

TARGET = Path(os.environ.get("BIDONA_TARGET", "/mnt"))
LIVE_MEDIA = Path(os.environ.get("BIDONA_LIVE_MEDIA", "/live"))
REPO_SOURCE = Path(os.environ.get("BIDONA_REPO_SOURCE", str(LIVE_MEDIA / "repo")))
PRESET_SOURCE = Path(os.environ.get("BIDONA_PRESET_SOURCE", str(LIVE_MEDIA / "presets")))
INSTALL_LOG = Path(os.environ.get("BIDONA_INSTALL_LOG", "/tmp/bidona-installer.log"))

TARGET_REPO = "var/lib/bidonaos/repo"
TARGET_PRESETS = "var/lib/bidonaos/presets"
TARGET_STATE = "var/lib/bidonaos/install-state.json"
TARGET_INFO = "etc/bidonaos/install.json"
TARGET_BUILD_CACHE = "var/cache/bidonaos-builder"
TARGET_BINARY_LOG = "var/lib/bidonaos/binary-packages.list"

# GPT partition type GUIDs.
GPT_BIOS_BOOT = "21686148-6449-6E6F-744E-656564454649"
GPT_ESP = "C12A7328-F81F-11D2-BA4B-00A0C93EC93B"
GPT_LINUX = "0FC63DAF-8483-4772-8E79-3D69D8477DE4"
GPT_SWAP = "0657FD6D-A4AB-43C4-84E5-0933C84B4F4F"

ESP_SIZE_MIB = 512
BIOS_BOOT_SIZE_MIB = 1
MIN_DISK_BYTES = 8 * 1024**3
MIN_FREE_BYTES = {"base": 10 * 1024**3, "plasma": 35 * 1024**3}
DEFAULT_MIN_FREE = 10 * 1024**3

TIMEZONES = [
    "UTC",
    "Europe/Berlin",
    "Europe/London",
    "Europe/Paris",
    "Europe/Madrid",
    "Europe/Rome",
    "Europe/Warsaw",
    "Europe/Kyiv",
    "America/New_York",
    "America/Chicago",
    "America/Denver",
    "America/Los_Angeles",
    "America/Toronto",
    "America/Sao_Paulo",
    "Asia/Tokyo",
    "Asia/Shanghai",
    "Asia/Singapore",
    "Asia/Kolkata",
    "Asia/Dubai",
    "Australia/Sydney",
]

LOCALES = ["C.UTF-8", "en_US.UTF-8", "de_DE.UTF-8", "fr_FR.UTF-8", "es_ES.UTF-8"]

ServiceLog = Callable[[str], None]


class InstallerError(RuntimeError):
    """An expected installer failure with a user-facing message."""


@dataclasses.dataclass
class Config:
    firmware: str = "uefi"  # "uefi" or "bios"
    disk: str = ""
    disk_size: int = 0
    swap_gib: int = 0
    hostname: str = "bidonaos"
    timezone: str = "UTC"
    locale: str = "C.UTF-8"
    root_password: str = ""
    username: str = ""
    user_password: str = ""
    preset: str = "plasma"
    parallel_jobs: int = 4
    source_mirror: str = ""
    binary_repo: str = ""
    # Filled by partition_disk().
    bios_part: str = ""
    esp_part: str = ""
    swap_part: str = ""
    root_part: str = ""
    root_uuid: str = ""
    root_partuuid: str = ""
    esp_uuid: str = ""
    swap_uuid: str = ""
    root_fstype: str = "ext4"

    def public_dict(self) -> dict:
        data = dataclasses.asdict(self)
        data.pop("root_password", None)
        data.pop("user_password", None)
        return data


def log_line(message: str) -> None:
    stamp = _dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    try:
        INSTALL_LOG.parent.mkdir(parents=True, exist_ok=True)
        with INSTALL_LOG.open("a", encoding="utf-8") as handle:
            handle.write(f"[{stamp}] {message}\n")
    except OSError:
        pass


def run(
    args: Sequence[str],
    *,
    input_text: str | None = None,
    check: bool = True,
    capture: bool = True,
    env: dict[str, str] | None = None,
    cwd: str | Path | None = None,
    logger: ServiceLog | None = None,
) -> subprocess.CompletedProcess[str]:
    cmd = [str(a) for a in args]
    log_line("run: " + shlex.join(cmd))
    if logger:
        logger("$ " + shlex.join(cmd))
    proc = subprocess.run(
        cmd,
        input=input_text,
        text=True,
        stdout=subprocess.PIPE if capture else None,
        stderr=subprocess.STDOUT if capture else None,
        env=env,
        cwd=cwd,
    )
    if capture and proc.stdout and logger:
        for line in proc.stdout.splitlines():
            logger(line)
    if check and proc.returncode != 0:
        out = (proc.stdout or "").strip()
        detail = out.splitlines()[-1] if out else f"exit status {proc.returncode}"
        raise InstallerError(f"Command failed: {shlex.join(cmd)}: {detail}")
    return proc


def live_command(
    args: Sequence[str],
    logger: ServiceLog | None = None,
    *,
    cwd: str | Path | None = None,
    env: dict[str, str] | None = None,
    tail_only: bool = False,
) -> int:
    """Run a long command, streaming output to the installer log and callback."""
    cmd = [str(a) for a in args]
    log_line("run: " + shlex.join(cmd))
    if logger:
        logger("$ " + shlex.join(cmd))
    proc = subprocess.Popen(
        cmd,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        bufsize=1,
        cwd=cwd,
        env=env,
    )
    assert proc.stdout is not None
    for line in proc.stdout:
        line = line.rstrip("\n")
        log_line(line)
        if logger:
            logger(line)
    return proc.wait()


def out(args: Sequence[str], check: bool = True) -> str:
    return run(args, check=check).stdout.strip()


def have_uefi() -> bool:
    return Path("/sys/firmware/efi").exists()


def firmware_mode() -> str:
    return "uefi" if have_uefi() else "bios"


def _read_text(path: Path, default: str = "") -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace").strip()
    except OSError:
        return default


def list_disks() -> list[dict]:
    """Return candidate whole disks from sysfs/lsblk."""
    disks: dict[str, dict] = {}
    lsblk = shutil.which("lsblk")
    if lsblk:
        # JSON avoids mis-parsing blank MODE/TRAN columns in fixed-width text.
        proc = run(
            [lsblk, "-J", "-b", "-d", "-o", "NAME,SIZE,TYPE,MODEL,TRAN,ROTA,RM"],
            check=False,
        )
        try:
            devices = json.loads(proc.stdout).get("blockdevices", [])
        except (ValueError, AttributeError):
            devices = []
        for dev in devices:
            name = str(dev.get("name", ""))
            if not name or dev.get("type") != "disk":
                continue
            if name.startswith(("loop", "ram", "zram", "sr", "fd")):
                continue
            try:
                size = int(dev.get("size") or 0)
            except (TypeError, ValueError):
                continue
            if size <= 0:
                continue
            disks[name] = {
                "name": name,
                "path": f"/dev/{name}",
                "size": size,
                "model": (dev.get("model") or "").strip(),
                "transport": dev.get("tran") or "",
                "rotational": bool(dev.get("rota")),
                "removable": bool(dev.get("rm")),
            }
    if disks:
        return sorted(disks.values(), key=lambda d: d["path"])

    # Fallback for a minimal environment without lsblk.
    sysblock = Path("/sys/block")
    for entry in sorted(sysblock.iterdir()) if sysblock.exists() else []:
        name = entry.name
        if name.startswith(("loop", "ram", "zram", "sr", "fd")):
            continue
        sectors = _read_text(entry / "size")
        if not sectors.isdigit():
            continue
        size = int(sectors) * 512
        if size < MIN_DISK_BYTES:
            continue
        disks[name] = {
            "name": name,
            "path": f"/dev/{name}",
            "size": size,
            "model": _read_text(entry / "device/model"),
            "transport": "",
            "rotational": _read_text(entry / "queue/rotational") == "1",
            "removable": _read_text(entry / "removable") == "1",
        }
    return sorted(disks.values(), key=lambda d: d["path"])


def human_size(value: int) -> str:
    number = float(value)
    for unit in ("B", "KiB", "MiB", "GiB", "TiB"):
        if number < 1024 or unit == "TiB":
            return f"{number:.1f} {unit}" if unit != "B" else f"{int(number)} B"
        number /= 1024
    return f"{value} B"


def part_path(disk: str, number: int) -> str:
    return f"{disk}p{number}" if disk[-1:].isdigit() else f"{disk}{number}"


def is_block_device(path: str) -> bool:
    return Path(path).exists() and stat_is_block(Path(path))


def stat_is_block(path: Path) -> bool:
    import stat

    try:
        return stat.S_ISBLK(path.stat().st_mode)
    except OSError:
        return False


def list_partitions(disk: str) -> list[str]:
    base = Path(disk).name
    sysdir = Path("/sys/class/block") / base
    result: list[str] = []
    for entry in sorted(sysdir.glob(f"{base}*")) if sysdir.exists() else []:
        name = entry.name
        if name == base or not (entry / "partition").exists():
            continue
        result.append(f"/dev/{name}")
    return result


def _mounted_under_target() -> list[tuple[str, str]]:
    mounts: list[tuple[str, str]] = []
    target = str(TARGET)
    try:
        lines = Path("/proc/self/mounts").read_text(encoding="utf-8").splitlines()
    except OSError:
        return mounts
    for line in lines:
        parts = line.split()
        if len(parts) < 2:
            continue
        source, mountpoint = parts[0], parts[1].replace("\\040", " ")
        if mountpoint == target or mountpoint.startswith(target.rstrip("/") + "/"):
            mounts.append((mountpoint, source))
    mounts.sort(key=lambda item: len(item[0]), reverse=True)
    return mounts


def unmount_target(logger: ServiceLog | None = None) -> None:
    for mountpoint, _source in _mounted_under_target():
        run(["umount", "-l", mountpoint], check=False, logger=logger)
    # Refresh and retry without lazy unmount; useful when a child is busy.
    time.sleep(0.2)
    for mountpoint, _source in _mounted_under_target():
        run(["umount", mountpoint], check=False, logger=logger)


def _disk_backing_root(disk: str) -> bool:
    """Best-effort protection against wiping the disk hosting the live media."""
    try:
        root_source = out(["findmnt", "-n", "-o", "SOURCE", "/"], check=False)
    except Exception:
        root_source = ""
    if not root_source or not root_source.startswith("/dev/"):
        return False
    real_source = os.path.realpath(root_source)
    if real_source.startswith(disk):
        return True
    try:
        pkname = out(["lsblk", "-no", "PKNAME", root_source], check=False).splitlines()
        for parent in pkname:
            if parent and f"/dev/{parent.strip()}" == disk:
                return True
    except Exception:
        pass
    return False


def disk_partition_bytes(disk_size: int, swap_gib: int) -> dict[str, int]:
    """Return the exact sector-aligned sizes in bytes for our GPT layout."""
    sector = 512
    start = 2048 * sector  # 1 MiB
    bios_bytes = BIOS_BOOT_SIZE_MIB * 1024**2
    esp_bytes = ESP_SIZE_MIB * 1024**2
    swap_bytes = max(0, swap_gib) * 1024**3
    swap_bytes = (swap_bytes // sector) * sector
    # Round the end of swap up to a 1 MiB boundary.
    def align_up(value: int, alignment: int = 1024**2) -> int:
        return ((value + alignment - 1) // alignment) * alignment

    bios_start = start
    esp_start = align_up(bios_start + bios_bytes)
    swap_start = align_up(esp_start + esp_bytes)
    root_start = align_up(swap_start + swap_bytes)
    # Leave 1 MiB at the end for the backup GPT and alignment.
    root_bytes = disk_size - root_start - 1024**2
    if root_bytes < 4 * 1024**3:
        raise InstallerError(
            f"Disk is too small for this layout ({human_size(disk_size)} total, "
            f"only {human_size(max(root_bytes, 0))} would remain for root)."
        )
    return {
        "bios_start": bios_start,
        "bios_bytes": bios_bytes,
        "esp_start": esp_start,
        "esp_bytes": esp_bytes,
        "swap_start": swap_start,
        "swap_bytes": swap_bytes,
        "root_start": root_start,
        "root_bytes": root_bytes,
    }


def sfdisk_script(disk_size: int, swap_gib: int) -> tuple[str, dict[str, int], dict[str, str]]:
    """Create a deterministic GPT layout with optional swap.

    Partition numbers are kept stable (1=bios_grub, 2=ESP) even on UEFI so
    firmware tooling and efibootmgr always see the same partition order.
    """
    layout = disk_partition_bytes(disk_size, swap_gib)
    sector = 512
    lines = ["label: gpt", "unit: sectors", "sector-size: 512"]

    def sectors(value: int) -> int:
        return value // sector

    lines.append(
        f"start={sectors(layout['bios_start'])}, "
        f"size={sectors(layout['bios_bytes'])}, type={GPT_BIOS_BOOT}"
    )
    lines.append(
        f"start={sectors(layout['esp_start'])}, "
        f"size={sectors(layout['esp_bytes'])}, type={GPT_ESP}"
    )
    parts = {"bios": "1", "esp": "2"}
    next_number = 3
    if layout["swap_bytes"] > 0:
        lines.append(
            f"start={sectors(layout['swap_start'])}, "
            f"size={sectors(layout['swap_bytes'])}, type={GPT_SWAP}"
        )
        parts["swap"] = str(next_number)
        next_number += 1
    lines.append(
        f"start={sectors(layout['root_start'])}, "
        f"size={sectors(layout['root_bytes'])}, type={GPT_LINUX}"
    )
    parts["root"] = str(next_number)
    script = "\n".join(lines) + "\n"
    return script, layout, parts


def partition_disk(cfg: Config, logger: ServiceLog | None = None) -> None:
    disk = cfg.disk
    if not disk or not os.path.exists(disk):
        raise InstallerError("No target disk selected.")
    if disk_partition_bytes(cfg.disk_size, cfg.swap_gib)["root_bytes"] < 4 * 1024**3:
        raise InstallerError("Target disk is too small for a usable root filesystem.")
    if _disk_backing_root(disk):
        raise InstallerError("Refusing to install onto the disk hosting the live media.")

    unmount_target(logger)
    script, _layout, parts = sfdisk_script(cfg.disk_size, cfg.swap_gib)
    log_line("partition script:\n" + script)
    if logger:
        logger("Partitioning " + disk)
        logger(script.rstrip())
    run(["wipefs", "-a", disk], check=True, logger=logger)
    run(
        ["sfdisk", "--wipe", "always", "--wipe-partitions", "always", disk],
        input_text=script,
        logger=logger,
    )
    run(["partprobe", disk], check=False, logger=logger)
    run(["udevadm", "settle", "--timeout=30"], check=False, logger=logger)
    for _ in range(100):
        if all(os.path.exists(part_path(disk, int(n))) for n in parts.values()):
            break
        time.sleep(0.1)
    else:
        raise InstallerError("Kernel did not create the new partitions; check the installer log.")

    cfg.bios_part = part_path(disk, int(parts["bios"]))
    cfg.esp_part = part_path(disk, int(parts["esp"]))
    cfg.swap_part = part_path(disk, int(parts["swap"])) if "swap" in parts else ""
    cfg.root_part = part_path(disk, int(parts["root"]))

    if cfg.swap_part:
        run(["mkswap", "-L", "BIDONASWAP", cfg.swap_part], logger=logger)
    run(["mkfs.fat", "-F", "32", "-n", "BIDONAESP", cfg.esp_part], logger=logger)
    run(
        ["mke2fs", "-t", "ext4", "-F", "-L", "BIDONAROOT", cfg.root_part],
        logger=logger,
    )
    cfg.root_uuid = blkid_uuid(cfg.root_part)
    cfg.root_partuuid = (out(["blkid", "-s", "PARTUUID", "-o", "value", cfg.root_part], check=False)
                         or out(["lsblk", "-no", "PARTUUID", cfg.root_part], check=False)).strip()
    cfg.esp_uuid = blkid_uuid(cfg.esp_part)
    cfg.swap_uuid = blkid_uuid(cfg.swap_part) if cfg.swap_part else ""

    run(["mount", "-t", "ext4", "-o", "defaults,noatime", cfg.root_part, str(TARGET)], logger=logger)
    (TARGET / "boot" / "efi").mkdir(parents=True, exist_ok=True)
    run(["mount", "-t", "vfat", "-o", "umask=0077", cfg.esp_part, str(TARGET / "boot" / "efi")], logger=logger)


def blkid_uuid(device: str) -> str:
    value = out(["blkid", "-s", "UUID", "-o", "value", device], check=False)
    if not value:
        raise InstallerError(f"Could not determine filesystem UUID for {device}.")
    return value.splitlines()[0].strip()


def extract_seed(logger: ServiceLog | None = None) -> None:
    """Copy the live base root to the mounted target.

    The live initramfs root is the base seed: it already contains the installed
    bidonov database, kernel, firmware, NetworkManager, and tools. We stream it
    directly with tar instead of storing a duplicate seed archive in RAM.
    Live-only runtime and autologin files are excluded.
    """
    if not (TARGET / "boot").is_dir():
        raise InstallerError("Target root is not mounted; partition the disk first.")
    excludes = [
        "./proc/*", "./sys/*", "./dev/*", "./run/*", "./tmp/*", "./mnt",
        "./live", "./repo", "./work", "./root/.cache", "./root/.profile",
        "./var/log/*", "./var/cache/bidonov", "./var/cache/bidonaos-builder",
        "./etc/resolv.conf", "./etc/machine-id", "./etc/bidonaos-live",
        "./etc/hostname", "./etc/issue", "./etc/motd",
        "./etc/systemd/system/getty@tty1.service.d",
        "./etc/systemd/system/serial-getty@ttyS0.service.d",
        "./init", "./usr/bin/bidona-installer", "./usr/lib/bidona-installer",
    ]
    exclude_args = " ".join(shlex.quote("--exclude=" + pattern) for pattern in excludes)
    script = (
        f"tar -C / --numeric-owner -cf - {exclude_args} . | "
        f"tar -C {shlex.quote(str(TARGET))} --numeric-owner -xpf -"
    )
    log_line("copying live base root to target")
    rc = live_command(["bash", "-o", "pipefail", "-c", script], logger)
    if rc != 0:
        raise InstallerError(f"Failed to copy live base root (tar exit status {rc}).")
    (TARGET / "mnt").mkdir(exist_ok=True)
    if not (TARGET / "usr" / "bin" / "bidonov").exists():
        raise InstallerError("Base seed copy did not produce /usr/bin/bidonov.")

def copy_install_media(logger: ServiceLog | None = None) -> None:
    """Install the pinned recipe snapshot and presets into the target."""
    for source, rel in ((REPO_SOURCE, TARGET_REPO), (PRESET_SOURCE, TARGET_PRESETS)):
        if not source.is_dir():
            raise InstallerError(f"Missing live media directory: {source}")
        dest = TARGET / rel
        if dest.exists():
            shutil.rmtree(dest)
        dest.parent.mkdir(parents=True, exist_ok=True)
        if logger:
            logger(f"Copying {source} -> /{rel}")
        shutil.copytree(source, dest, symlinks=True)
    # Keep the same stable repository paths in the target's environment.
    profile_dir = TARGET / "etc" / "profile.d"
    profile_dir.mkdir(parents=True, exist_ok=True)
    (profile_dir / "bidonaos-repo.sh").write_text(
        "# Pinned BidonaOS recipe snapshot installed by the 1.0.0 installer.\n"
        f'export BIDONOV_PATH="/{TARGET_REPO}/core:/{TARGET_REPO}/extra:/{TARGET_REPO}/wayland"\n',
        encoding="utf-8",
    )
    # Save the live media snapshot identity for auditability.
    snapshot = {
        "source": str(REPO_SOURCE),
        "copied_at": _dt.datetime.now(_dt.timezone.utc).isoformat(),
        "target_path": "/" + TARGET_REPO,
    }
    try:
        snapshot["git_commit"] = out(
            ["git", "-C", str(REPO_SOURCE), "rev-parse", "HEAD"], check=False
        ) or None
    except Exception:
        snapshot["git_commit"] = None
    state_dir = TARGET / "var" / "lib" / "bidonaos"
    state_dir.mkdir(parents=True, exist_ok=True)
    (state_dir / "snapshot.json").write_text(json.dumps(snapshot, indent=2) + "\n", encoding="utf-8")


def parse_preset(name: str, presets_dir: Path | None = None, _seen: set[str] | None = None) -> list[str]:
    """Resolve a preset manifest, including nested `include <preset>` lines."""
    base = Path(presets_dir) if presets_dir is not None else PRESET_SOURCE
    seen = _seen if _seen is not None else set()
    if not re.fullmatch(r"[a-z0-9][a-z0-9_.-]*", name):
        raise InstallerError(f"Invalid preset name: {name}")
    if name.endswith(".list"):
        name = name[:-5]
    if name in seen:
        return []
    seen.add(name)
    path = base / f"{name}.list"
    if not path.is_file():
        raise InstallerError(f"Preset not found: {name} ({path})")
    packages: list[str] = []
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        if line.startswith("include "):
            packages.extend(parse_preset(line.split(None, 1)[1].strip(), base, seen))
            continue
        # Allow whitespace-separated package names as a convenience.
        for token in line.split():
            if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.+-]*", token):
                raise InstallerError(f"Invalid package name in preset {name}: {token}")
            packages.append(token)
    # Stable de-duplication.
    result: list[str] = []
    for package in packages:
        if package not in result:
            result.append(package)
    return result


def list_presets(presets_dir: Path | None = None) -> list[tuple[str, str]]:
    base = Path(presets_dir) if presets_dir is not None else PRESET_SOURCE
    names = sorted(p.stem for p in base.glob("*.list"))
    descriptions = {
        "plasma": "Standard KDE Plasma 6 desktop (default)",
        "base": "Server/command-line base system",
    }
    return [(name, descriptions.get(name, name)) for name in names]


def find_recipe(package: str, repo_root: Path | None = None) -> Path | None:
    root = repo_root or TARGET / TARGET_REPO
    for sub in ("core", "extra", "wayland"):
        candidate = root / sub / package
        if candidate.is_dir():
            return candidate
    return None


def read_version(path: Path) -> str:
    try:
        return " ".join(path.read_text(encoding="utf-8").split())
    except OSError:
        return ""


def fingerprint_sources(repo_root: Path, packages: Iterable[str]) -> list[dict]:
    """Collect checksums for the files that define the selected package set."""
    items: list[dict] = []
    for package in sorted(set(packages)):
        recipe = find_recipe(package, repo_root)
        if not recipe:
            continue
        for path in sorted(recipe.rglob("*")):
            if not path.is_file() or path.is_symlink():
                continue
            rel = path.relative_to(recipe).as_posix()
            # Build logs and editor backup files are never recipe inputs.
            if rel.endswith((".swp", "~")) or "__pycache__" in rel:
                continue
            items.append(
                {
                    "package": package,
                    "file": rel,
                    "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                }
            )
    return items


def installed_version(target: Path, package: str) -> str:
    return read_version(target / "var" / "db" / "bidonov" / "installed" / package / "version")


def _target_packages_to_build(
    cfg: Config,
    target: Path,
    repo_root: Path,
    logger: ServiceLog | None = None,
) -> list[str]:
    packages = parse_preset(cfg.preset)
    missing: list[str] = []
    for package in packages:
        recipe = find_recipe(package, repo_root)
        if not recipe:
            raise InstallerError(f"Recipe for preset package '{package}' is missing from the ISO snapshot.")
        want = read_version(recipe / "version")
        have = installed_version(target, package)
        if want and have == want:
            if logger:
                logger(f"Already installed: {package} {have}")
            continue
        missing.append(package)
    return missing


def target_packages_to_build(cfg: Config, logger: ServiceLog | None = None) -> list[str]:
    return _target_packages_to_build(cfg, TARGET, TARGET / TARGET_REPO, logger)


def parse_depends_text(text: str) -> list[tuple[str, bool]]:
    """Parse a bidonov `depends` file into (package, is_build_only) pairs."""
    deps: list[tuple[str, bool]] = []
    for raw in text.splitlines():
        fields = raw.split("#", 1)[0].split()
        if not fields:
            continue
        build_only = len(fields) > 1 and fields[1] == "make"
        deps.append((fields[0], build_only))
    return deps


def _default_binary_repo_value() -> str:
    cfg_file = LIVE_MEDIA / "binary-repo"
    try:
        value = cfg_file.read_text(encoding="utf-8").strip()
        if value:
            return value
    except OSError:
        pass
    return str(LIVE_MEDIA / "packages")


def binary_repo_location(cfg: Config | None = None) -> str:
    cfg = cfg or Config()
    value = (cfg.binary_repo or "").strip() or os.environ.get("BIDONA_BINARY_REPO", "").strip()
    if not value:
        value = _default_binary_repo_value()
    if value.lower() in ("off", "none", "false", "0", "disabled"):
        return ""
    return value.rstrip("/")


def _binary_repo_explicit(cfg: Config) -> bool:
    if (cfg.binary_repo or "").strip() or os.environ.get("BIDONA_BINARY_REPO", "").strip():
        return True
    try:
        return bool((LIVE_MEDIA / "binary-repo").read_text(encoding="utf-8").strip())
    except OSError:
        return False


def binary_repo_ready(cfg: Config | None = None) -> bool:
    """True if a configured binary repository index is present/reachable-looking."""
    cfg = cfg or Config()
    location = binary_repo_location(cfg)
    if not location:
        return False
    index_ref, _base_ref = _binary_repo_refs(location)
    if _is_remote_ref(index_ref):
        return True
    return Path(index_ref).is_file()


def _binary_repo_refs(location: str) -> tuple[str, str]:
    if location.endswith(".json"):
        return location, location.rsplit("/", 1)[0]
    return location + "/index.json", location


def _is_remote_ref(value: str) -> bool:
    return value.startswith("http://") or value.startswith("https://")


def _read_ref_bytes(ref: str, timeout: int = 30) -> bytes:
    if _is_remote_ref(ref):
        with urllib.request.urlopen(ref, timeout=timeout) as response:
            return response.read()
    return Path(ref).read_bytes()


def _fetch_ref_file(ref: str, dest: Path, logger: ServiceLog | None = None) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_name(dest.name + ".part")
    try:
        if _is_remote_ref(ref):
            if logger:
                logger(f"Downloading {ref}")
            with urllib.request.urlopen(ref, timeout=120) as response, tmp.open("wb") as handle:
                shutil.copyfileobj(response, handle, 1024 * 1024)
        else:
            source = Path(ref)
            if not source.is_file():
                raise InstallerError(f"Binary package file not found: {source}")
            shutil.copyfile(source, tmp)
        tmp.replace(dest)
    except Exception:
        try:
            tmp.unlink()
        except OSError:
            pass
        raise


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _verify_binary_index_signature(
    index_bytes: bytes,
    sig_bytes: bytes,
    base_ref: str,
    logger: ServiceLog | None = None,
) -> None:
    gpg = shutil.which("gpg")
    if not gpg:
        raise InstallerError(
            "Binary repository index has a signature but gpg is not available in the live environment."
        )
    key_ref = base_ref.rstrip("/") + "/release-key.asc"
    try:
        key_bytes = _read_ref_bytes(key_ref)
    except Exception as exc:
        raise InstallerError(f"Missing binary repository verification key {key_ref}: {exc}") from exc
    with tempfile.TemporaryDirectory(prefix="bidona-gpg-") as temp_dir:
        tmp = Path(temp_dir)
        os.chmod(tmp, 0o700)
        index_file = tmp / "index.json"
        sig_file = tmp / "index.json.asc"
        key_file = tmp / "release-key.asc"
        gnupg_home = tmp / "gnupg"
        gnupg_home.mkdir(mode=0o700)
        index_file.write_bytes(index_bytes)
        sig_file.write_bytes(sig_bytes)
        key_file.write_bytes(key_bytes)
        common = [gpg, "--batch", "--quiet", "--homedir", str(gnupg_home)]
        imported = subprocess.run(
            [*common, "--import", str(key_file)],
            stdin=subprocess.DEVNULL, capture_output=True, text=True,
        )
        if imported.returncode != 0:
            raise InstallerError(f"Could not import binary repository signing key: {imported.stderr.strip()}")
        verified = subprocess.run(
            [*common, "--verify", str(sig_file), str(index_file)],
            stdin=subprocess.DEVNULL, capture_output=True, text=True,
        )
        if verified.returncode != 0:
            raise InstallerError(f"Binary repository signature verification failed: {verified.stderr.strip()}")
    log_line("verified binary repository index signature")
    if logger:
        logger("Verified binary repository index signature")


def load_binary_repo(cfg: Config, logger: ServiceLog | None = None) -> tuple[dict, str] | None:
    """Load an optional local/HTTP binary package repository index.

    The location can be a directory containing index.json, a direct path/URL to
    index.json, an HTTP(S) base URL, or empty for the default /live/packages.
    Returns (index, base_ref) where base_ref is the directory/URL containing
    index.json and packages/.
    """
    location = binary_repo_location(cfg)
    if not location:
        return None
    explicit = _binary_repo_explicit(cfg)
    index_ref, base_ref = _binary_repo_refs(location)
    try:
        raw = _read_ref_bytes(index_ref)
    except Exception as exc:
        if explicit:
            raise InstallerError(f"Could not read binary repository index {index_ref}: {exc}") from exc
        return None
    sig_ref = index_ref + ".asc"
    try:
        sig_bytes = _read_ref_bytes(sig_ref)
    except Exception:
        sig_bytes = None
    if sig_bytes is not None:
        _verify_binary_index_signature(raw, sig_bytes, base_ref, logger)
    try:
        index = json.loads(raw.decode("utf-8"))
    except Exception as exc:
        raise InstallerError(f"Invalid binary repository index {index_ref}: {exc}") from exc
    if not isinstance(index, dict) or index.get("format") != 1 or not isinstance(index.get("packages"), dict):
        raise InstallerError(f"Unsupported binary repository index format in {index_ref}")
    if logger:
        logger(f"Loaded binary package repository: {base_ref} ({len(index['packages'])} packages)")
    return index, base_ref


def find_binary_entry(index: dict, package: str, version: str) -> dict | None:
    entries = index.get("packages", {}).get(package)
    if isinstance(entries, dict):
        entries = [entries]
    if not isinstance(entries, list):
        return None
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        if version and entry.get("version") != version:
            continue
        if isinstance(entry.get("file"), str) and isinstance(entry.get("sha256"), str):
            return entry
    return None


@dataclasses.dataclass
class BinaryPlan:
    packages: list[tuple[str, dict]] = dataclasses.field(default_factory=list)
    top_level: list[str] = dataclasses.field(default_factory=list)
    source_fallback: list[str] = dataclasses.field(default_factory=list)


def plan_binary_install(
    cfg: Config,
    index: dict,
    *,
    repo_root: Path | None = None,
    target: Path | None = None,
    logger: ServiceLog | None = None,
) -> BinaryPlan:
    """Compute an ordered binary install plan, falling back per top-level package."""
    target = target or TARGET
    repo_root = repo_root or (target / TARGET_REPO)
    plan = BinaryPlan()
    planned: set[str] = set()
    memo: dict[tuple[str, str], bool] = {}

    def installed_now(package: str) -> str:
        return installed_version(target, package)

    def resolve(package: str, want_version: str, stack: list[str]) -> bool:
        if want_version and installed_now(package) == want_version:
            return True
        key = (package, want_version)
        if key in memo:
            return memo[key]
        if package in stack:
            return False
        entry = find_binary_entry(index, package, want_version)
        if not entry:
            memo[key] = False
            return False
        depends_text = "\n".join(str(line) for line in entry.get("depends", []) or [])
        for dep, build_only in parse_depends_text(depends_text):
            if build_only:
                continue
            dep_recipe = find_recipe(dep, repo_root)
            dep_version = read_version(dep_recipe / "version") if dep_recipe else ""
            if dep_version:
                if not resolve(dep, dep_version, stack + [package]):
                    memo[key] = False
                    return False
            elif not (target / "var/db/bidonov/installed" / dep / "version").is_file():
                memo[key] = False
                return False
        if package not in planned:
            planned.add(package)
            plan.packages.append((package, entry))
        memo[key] = True
        return True

    for package in _target_packages_to_build(cfg, target, repo_root, logger):
        recipe = find_recipe(package, repo_root)
        want = read_version(recipe / "version") if recipe else ""
        if resolve(package, want, []):
            plan.top_level.append(package)
        else:
            plan.source_fallback.append(package)
    return plan


def _binary_asset_ref(base_ref: str, filename: str) -> str:
    return base_ref.rstrip("/") + "/packages/" + filename


def install_binary_plan(
    cfg: Config,
    plan: BinaryPlan,
    base_ref: str,
    logger: ServiceLog | None = None,
    progress: Callable[[str, int, int], None] | None = None,
) -> list[tuple[str, str, str, str]]:
    """Install all packages in a BinaryPlan via checksum-verified tarballs."""
    if not plan.packages:
        return []
    target_bin = TARGET / TARGET_BUILD_CACHE / "binary"
    target_bin.mkdir(parents=True, exist_ok=True)
    chroot_bin = Path("/") / TARGET_BUILD_CACHE / "binary"
    installed: list[tuple[str, str, str, str]] = []
    total = len(plan.packages)
    for position, (package, entry) in enumerate(plan.packages, 1):
        version = str(entry.get("version", ""))
        filename = str(entry.get("file", ""))
        expected_sha = str(entry.get("sha256", ""))
        if not filename or "/" in filename or "\\" in filename or not filename.endswith(".tar.zst"):
            raise InstallerError(f"Invalid binary package file name for {package}: {filename!r}")
        if not expected_sha:
            raise InstallerError(f"Missing checksum for binary package {package}")
        if installed_version(TARGET, package) == version:
            continue
        if progress:
            progress(package, position, total)
        if logger:
            logger(f"Installing prebuilt package ({position}/{total}): {package} {version}")
        local_file = target_bin / filename
        if not local_file.is_file() or _sha256_file(local_file) != expected_sha:
            _fetch_ref_file(_binary_asset_ref(base_ref, filename), local_file, logger)
            actual_sha = _sha256_file(local_file)
            if actual_sha != expected_sha:
                try:
                    local_file.unlink()
                except OSError:
                    pass
                raise InstallerError(f"Checksum mismatch for binary package {package}: {filename}")
        rc = chroot_shell(
            cfg,
            "BIDONOV_PROMPT=0 bidonov install "
            + shlex.quote(str(chroot_bin / filename)),
            logger,
        )
        if rc != 0:
            raise InstallerError(f"Failed to install prebuilt package {package} (exit status {rc}).")
        installed.append((package, version, filename, expected_sha))
        log_line(f"binary install: {package} {version} {filename} {expected_sha}")
    if installed:
        activate_alternatives(cfg, logger)
        audit = TARGET / TARGET_BINARY_LOG
        audit.parent.mkdir(parents=True, exist_ok=True)
        with audit.open("a", encoding="utf-8") as handle:
            for package, version, filename, sha in installed:
                handle.write(f"{package}\t{version}\t{filename}\t{sha}\n")
    return installed


def free_bytes(path: Path) -> int:
    try:
        stats = os.statvfs(path)
        return stats.f_bavail * stats.f_frsize
    except OSError:
        return 0


def required_free_bytes(cfg: Config) -> int:
    return MIN_FREE_BYTES.get(cfg.preset, DEFAULT_MIN_FREE)


def _target_path(rel: str) -> Path:
    return TARGET / rel


def _atomic_write(path: Path, data: str, mode: int = 0o644) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(data, encoding="utf-8")
    os.chmod(tmp, mode)
    os.replace(tmp, path)


def hashed_password(password: str) -> str:
    proc = run(["openssl", "passwd", "-6", "-stdin"], input_text=password + "\n")
    value = proc.stdout.strip().splitlines()[-1].strip() if proc.stdout.strip() else ""
    if not value.startswith("$6$"):
        raise InstallerError("Failed to hash password with openssl passwd -6.")
    return value


def _replace_passwd_field(lines: list[str], name: str, field_index: int, value: str) -> list[str]:
    found = False
    result: list[str] = []
    for line in lines:
        fields = line.split(":")
        if fields and fields[0] == name and len(fields) > field_index:
            fields[field_index] = value
            line = ":".join(fields)
            found = True
        result.append(line)
    if not found:
        raise InstallerError(f"Entry '{name}' is missing from a target account database.")
    return result


def set_root_password(cfg: Config, logger: ServiceLog | None = None) -> None:
    shadow_path = _target_path("etc/shadow")
    if not shadow_path.exists():
        raise InstallerError("Target /etc/shadow is missing; base seed is incomplete.")
    password_hash = hashed_password(cfg.root_password)
    lines = shadow_path.read_text(encoding="utf-8").splitlines()
    lines = _replace_passwd_field(lines, "root", 1, password_hash)
    _atomic_write(shadow_path, "\n".join(lines) + "\n", 0o600)
    log_line("root password set")


def add_user(cfg: Config, logger: ServiceLog | None = None) -> None:
    if not cfg.username:
        return
    username = cfg.username
    if not re.fullmatch(r"[a-z_][a-z0-9_-]{0,31}", username):
        raise InstallerError("Invalid username.")
    if username in {"root", "nobody", "daemon", "bin", "sys", "sync"}:
        raise InstallerError("That username is reserved.")
    passwd_path = _target_path("etc/passwd")
    group_path = _target_path("etc/group")
    shadow_path = _target_path("etc/shadow")
    passwd = passwd_path.read_text(encoding="utf-8").splitlines()
    group = group_path.read_text(encoding="utf-8").splitlines()
    shadow = shadow_path.read_text(encoding="utf-8").splitlines()

    existing_names = {line.split(":", 1)[0] for line in passwd}
    used_gids = {
        int(line.split(":")[2])
        for line in group
        if len(line.split(":")) > 2 and line.split(":")[2].isdigit()
    }
    used_uids = {
        int(line.split(":")[2])
        for line in passwd
        if len(line.split(":")) > 2 and line.split(":")[2].isdigit()
    }
    # Pick the first free regular uid/gid rather than max+1, which could
    # collide with high system IDs such as nobody/nogroup (65534).
    gid = 1000
    while gid in used_gids:
        gid += 1
    uid = 1000
    while uid in used_uids:
        uid += 1

    if username not in existing_names:
        passwd.append(f"{username}:x:{uid}:{gid}:{username}:/home/{username}:/bin/bash")
        group.append(f"{username}:x:{gid}:")
        shadow.append(f"{username}:{hashed_password(cfg.user_password)}:{int(time.time() // 86400)}:0:99999:7:::")
        # Add to common hardware and administration groups when present.
        wanted = {"wheel", "audio", "video", "input", "render", "lp", "scanner", "dialout", "plugdev"}
        new_group: list[str] = []
        for line in group:
            fields = line.split(":")
            if len(fields) > 3 and fields[0] in wanted:
                members = [m for m in fields[3].split(",") if m]
                if username not in members:
                    members.append(username)
                fields[3] = ",".join(members)
                line = ":".join(fields)
            new_group.append(line)
        group = new_group
        _atomic_write(passwd_path, "\n".join(passwd) + "\n")
        _atomic_write(group_path, "\n".join(group) + "\n")
        _atomic_write(shadow_path, "\n".join(shadow) + "\n", 0o600)
        log_line(f"created user {username} ({uid}:{gid})")
    else:
        # Retry path: reuse the existing uid/gid instead of allocating a new one.
        for line in passwd:
            fields = line.split(":")
            if fields[0] == username and len(fields) > 3:
                uid, gid = int(fields[2]), int(fields[3])
                break

    home = TARGET / "home" / username
    home.mkdir(parents=True, exist_ok=True)
    skel = TARGET / "etc" / "skel"
    if skel.is_dir():
        for item in skel.iterdir():
            dest = home / item.name
            if item.is_dir():
                shutil.copytree(item, dest, symlinks=True, dirs_exist_ok=True)
            elif not dest.exists():
                shutil.copy2(item, dest, follow_symlinks=False)
    try:
        os.chown(home, uid, gid)
        for entry in home.rglob("*"):
            try:
                os.lchown(entry, uid, gid)
            except OSError:
                pass
    except OSError as exc:
        log_line(f"warning: could not chown home: {exc}")


def configure_base_system(cfg: Config, logger: ServiceLog | None = None) -> None:
    """Set hostname, timezone, locale, fstab, users, and service links."""
    etc = TARGET / "etc"
    etc.mkdir(parents=True, exist_ok=True)
    hostname = cfg.hostname.strip()
    if not re.fullmatch(r"[A-Za-z0-9]([A-Za-z0-9-]{0,61}[A-Za-z0-9])?", hostname):
        raise InstallerError("Invalid hostname.")
    _atomic_write(etc / "hostname", hostname + "\n")
    _atomic_write(
        etc / "hosts",
        f"127.0.0.1 localhost {hostname}\n"
        f"::1       localhost ip6-localhost ip6-loopback {hostname}\n"
        "ff02::1   ip6-allnodes\n"
        "ff02::2   ip6-allrouters\n",
    )

    tz = cfg.timezone.strip()
    if not re.fullmatch(r"[A-Za-z0-9_+./-]+", tz) or ".." in tz:
        raise InstallerError("Invalid timezone.")
    zone_source = Path("/usr/share/zoneinfo") / tz
    zone_target = TARGET / "usr/share/zoneinfo" / tz
    localtime = etc / "localtime"
    if localtime.exists() or localtime.is_symlink():
        localtime.unlink()
    if zone_source.exists():
        # Prefer a relative symlink so the installed tree stays portable.
        localtime.symlink_to(Path("../usr/share/zoneinfo") / tz)
    elif zone_target.exists():
        localtime.symlink_to(Path("../usr/share/zoneinfo") / tz)
    else:
        # UTC is always valid; fail loudly instead of silently using a wrong zone.
        if tz != "UTC":
            raise InstallerError(f"Timezone data not found for '{tz}'.")
        localtime.symlink_to(Path("../usr/share/zoneinfo/UTC"))

    locale = cfg.locale.strip()
    if locale not in LOCALES:
        raise InstallerError("Unsupported locale selection.")
    _atomic_write(etc / "locale.conf", f"LANG={locale}\n")
    (etc / "vconsole.conf").write_text("KEYMAP=us\n", encoding="utf-8") if not (etc / "vconsole.conf").exists() else None

    # Generate the selected UTF-8 locale in the target when needed.
    if locale not in {"C.UTF-8", "C"} and (TARGET / "usr/bin/localedef").exists():
        lang = locale.split(".", 1)[0]
        run(
            ["chroot", str(TARGET), "/usr/bin/localedef", "-i", lang, "-f", "UTF-8", locale],
            check=False,
            logger=logger,
        )

    # fstab.
    fstab = [
        "# <file system> <mount point> <type> <options> <dump> <pass>",
        f"UUID={cfg.root_uuid} / ext4 defaults,noatime 0 1",
        f"UUID={cfg.esp_uuid} /boot/efi vfat umask=0077 0 2",
    ]
    if cfg.swap_part and cfg.swap_uuid:
        fstab.append(f"UUID={cfg.swap_uuid} none swap defaults 0 0")
    if cfg.firmware == "uefi":
        fstab.append("efivarfs /sys/firmware/efi/efivars efivarfs defaults 0 0")
    _atomic_write(etc / "fstab", "\n".join(fstab) + "\n", 0o644)

    # Ensure directories expected by systemd and desktop login exist.
    for rel, mode in (("var/lib/systemd", 0o755), ("var/log", 0o755), ("run", 0o755), ("tmp", 0o1777)):
        path = TARGET / rel
        path.mkdir(parents=True, exist_ok=True)
        try:
            os.chmod(path, mode)
        except OSError:
            pass

    # Every installation gets its own machine-id so first boot does not prompt
    # for firstboot setup and cloned disks do not share an identity.
    machine_id_path = etc / "machine-id"
    if machine_id_path.exists() or machine_id_path.is_symlink():
        machine_id_path.unlink()
    _atomic_write(machine_id_path, secrets.token_hex(16) + "\n", 0o444)

    set_root_password(cfg, logger)
    add_user(cfg, logger)

    # Copy NetworkManager connection profiles created by the live installer.
    nm_live = Path("/etc/NetworkManager/system-connections")
    nm_target = etc / "NetworkManager" / "system-connections"
    nm_target.mkdir(parents=True, exist_ok=True)
    if nm_live.is_dir():
        for profile in nm_live.glob("*.nmconnection"):
            dest = nm_target / profile.name
            shutil.copy2(profile, dest)
            try:
                os.chown(dest, 0, 0)
            except OSError:
                pass
            os.chmod(dest, 0o600)
            log_line(f"copied NetworkManager profile {profile.name}")
    nm_conf = etc / "NetworkManager" / "NetworkManager.conf"
    if not nm_conf.exists():
        _atomic_write(
            nm_conf,
            "[main]\nplugins=keyfile\n\n[device]\nwifi.scan-rand-mac-address=no\n",
            0o644,
        )

    # Resolver configuration: systemd-resolved is present, but do not create a
    # dangling stub symlink in case the live system did not use resolved. The
    # installer writes a normal resolv.conf and systemd-resolved can replace it.
    resolv = etc / "resolv.conf"
    if not resolv.exists() and not resolv.is_symlink():
        _atomic_write(resolv, "nameserver 1.1.1.1\nnameserver 9.9.9.9\n", 0o644)

    # Enable core services for the installed system.
    enable_unit("NetworkManager.service")
    enable_unit("wpa_supplicant.service")
    enable_unit("systemd-timesyncd.service")
    enable_unit("bluetooth.service")
    enable_unit("fstrim.timer", wants="timers.target")
    enable_unit("systemd-resolved.service")

    log_line("base system configuration written")


def enable_serial_getty(port: str = "ttyS0", logger: ServiceLog | None = None) -> None:
    """Enable the serial getty template instance (password login, not autologin)."""
    template = TARGET / "usr/lib/systemd/system/serial-getty@.service"
    if not template.exists():
        return
    wants_dir = TARGET / "etc/systemd/system/getty.target.wants"
    wants_dir.mkdir(parents=True, exist_ok=True)
    link = wants_dir / f"serial-getty@{port}.service"
    if not link.exists() and not link.is_symlink():
        link.symlink_to("/usr/lib/systemd/system/serial-getty@.service")
        log_line(f"enabled serial-getty@{port}.service")


def configure_post_packages(cfg: Config, logger: ServiceLog | None = None) -> None:
    """Enable services that only exist after preset packages are installed."""
    enable_unit("NetworkManager.service", logger=logger)
    enable_unit("wpa_supplicant.service", logger=logger)
    enable_unit("bluetooth.service", logger=logger)
    enable_unit("systemd-timesyncd.service", logger=logger)
    enable_unit("systemd-resolved.service", logger=logger)
    enable_unit("fstrim.timer", wants="timers.target", logger=logger)
    # A few common optional services from the base for removable media/users.
    enable_unit("systemd-udevd.service", wants="sysinit.target", logger=logger)
    enable_serial_getty(logger=logger)

    if cfg.preset == "base":
        return
    etc = TARGET / "etc"
    for display_unit in ("plasmalogin.service", "sddm.service", "gdm.service"):
        unit = TARGET / "usr/lib/systemd/system" / display_unit
        if unit.exists():
            link = etc / "systemd/system/display-manager.service"
            link.parent.mkdir(parents=True, exist_ok=True)
            if link.exists() or link.is_symlink():
                link.unlink()
            link.symlink_to(f"/usr/lib/systemd/system/{display_unit}")
            default_target = etc / "systemd/system/default.target"
            if default_target.exists() or default_target.is_symlink():
                default_target.unlink()
            default_target.symlink_to("/usr/lib/systemd/system/graphical.target")
            log_line(f"enabled display manager {display_unit}; default target graphical.target")
            if logger:
                logger(f"Enabled display manager: {display_unit} (default target: graphical.target)")
            break
    else:
        log_line("warning: no display manager unit was installed by the desktop preset")
    # Enable the PipeWire user socket stack and WirePlumber for desktop
    # sessions. These links are system-wide user defaults under /etc and apply
    # to every login on the installed target.
    for wants, unit in (
        ("sockets.target", "pipewire.socket"),
        ("sockets.target", "pipewire-pulse.socket"),
        ("pipewire.service", "wireplumber.service"),
    ):
        enable_user_unit(unit, wants=wants, logger=logger)
    for service in (
        "plasma-kwin_wayland.service", "plasma-kwin_x11.service",
        "xdg-desktop-portal.service", "xdg-desktop-portal-kde.service",
    ):
        if (TARGET / "usr/lib/systemd/user" / service).exists():
            log_line(f"user service available: {service}")
    log_line("post-package service configuration complete")


def enable_unit(unit: str, wants: str = "multi-user.target", logger: ServiceLog | None = None) -> None:
    unit_path = TARGET / "usr/lib/systemd/system" / unit
    if not unit_path.exists():
        log_line(f"unit not present, not enabling: {unit}")
        return
    wants_dir = TARGET / "etc/systemd/system" / f"{wants}.wants"
    wants_dir.mkdir(parents=True, exist_ok=True)
    link = wants_dir / unit
    if link.exists() or link.is_symlink():
        return
    link.symlink_to(f"/usr/lib/systemd/system/{unit}")
    log_line(f"enabled {unit} -> {wants}")


def enable_user_unit(unit: str, wants: str = "default.target", logger: ServiceLog | None = None) -> None:
    unit_path = TARGET / "usr/lib/systemd/user" / unit
    if not unit_path.exists():
        log_line(f"user unit not present, not enabling: {unit}")
        return
    wants_dir = TARGET / "etc/systemd/user" / f"{wants}.wants"
    wants_dir.mkdir(parents=True, exist_ok=True)
    link = wants_dir / unit
    if link.exists() or link.is_symlink():
        return
    link.symlink_to(f"/usr/lib/systemd/user/{unit}")
    log_line(f"enabled user {unit} -> {wants}")



def activate_alternatives(cfg: Config, logger: ServiceLog | None = None) -> None:
    """Activate non-BusyBox alternatives parked by bidonov during installs.

    bidonov moves conflicting files from a newly installed package into
    /var/db/bidonov/choices instead of overwriting an existing file. BusyBox
    applets conflict with GNU/core packages, so we activate the preferred
    non-BusyBox provider when the current owner is BusyBox (or when a package
    whose name matches the command, such as gzip, takes over from pigz).
    Already-active real packages are left alone so repeated calls never
    toggle alternatives back and forth.
    """
    root = TARGET
    choices_dir = root / "var/db/bidonov/choices"
    installed_dir = root / "var/db/bidonov/installed"
    if not choices_dir.is_dir() or not installed_dir.is_dir():
        return
    choices: dict[str, list[str]] = {}
    for entry in choices_dir.iterdir():
        name = entry.name
        if ">" not in name:
            continue
        pkg, _sep, rest = name.partition(">")
        path = "/" + rest.replace(">", "/")
        choices.setdefault(path, []).append(pkg)
    if not choices:
        return
    owners: dict[str, str] = {}
    for manifest in installed_dir.glob("*/manifest"):
        pkg = manifest.parent.name
        try:
            lines = manifest.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            continue
        for line in lines:
            if line.startswith("/") and not line.startswith("/var/db/bidonov/"):
                owners[line] = pkg
    activations = 0
    for path in sorted(choices):
        pkgs = [pkg for pkg in choices[path] if pkg != "busybox"]
        if not pkgs:
            continue
        active = owners.get(path)
        base = path.rsplit("/", 1)[-1]
        preferred = base if base in pkgs else sorted(pkgs)[0]
        want = (
            active in (None, "busybox")
            or (preferred == base and active != preferred)
        )
        if not want:
            continue
        script = (
            f"BIDONOV_PROMPT=0 bidonov a {shlex.quote(preferred)} "
            f"{shlex.quote(path)}"
        )
        rc = chroot_shell(cfg, script, logger)
        if rc != 0:
            log_line(f"warning: could not activate {preferred} for {path} (rc={rc})")
        else:
            activations += 1
    if activations:
        log_line(f"activated {activations} non-BusyBox package alternative(s)")
    elif logger:
        logger("No new package alternatives needed activation.")

def targets_mounted() -> bool:
    return any(mountpoint == str(TARGET) for mountpoint, _ in _mounted_under_target())


def _prepare_build_env(cfg: Config) -> dict[str, str]:
    jobs = max(1, int(cfg.parallel_jobs))
    return {
        "HOME": "/root",
        "LOGNAME": "root",
        "USER": "root",
        "SHELL": "/bin/sh",
        "TERM": "dumb",
        "PATH": "/usr/local/sbin:/usr/local/bin:/usr/bin:/usr/sbin:/sbin:/bin",
        "BIDONOV_PATH": f"/{TARGET_REPO}/core:/{TARGET_REPO}/extra:/{TARGET_REPO}/wayland",
        "BIDONOV_PROMPT": "0",
        "BIDONOV_COMPRESS": "zst",
        "CFLAGS": "-march=x86-64 -mtune=generic -pipe -O2",
        "CXXFLAGS": "-march=x86-64 -mtune=generic -pipe -O2",
        "MAKEFLAGS": f"-j{jobs}",
        "NINJAFLAGS": f"-j{jobs}",
        "SAMUFLAGS": f"-j{jobs}",
        "CMAKE_BUILD_PARALLEL_LEVEL": str(jobs),
        "CARGO_BUILD_JOBS": str(jobs),
        "XDG_CACHE_HOME": f"/{TARGET_BUILD_CACHE}",
        "TAR_OPTIONS": "--no-same-owner",
    }


def _resolver_source() -> str:
    for candidate in ("/run/systemd/resolve/resolv.conf", "/etc/resolv.conf"):
        path = Path(candidate)
        try:
            text = path.read_text(encoding="utf-8")
        except OSError:
            continue
        # Ignore a stub-only file; it points at localhost from inside a chroot.
        nameservers = [ln for ln in text.splitlines() if ln.startswith("nameserver ")]
        if nameservers and any("127.0.0.53" not in ln for ln in nameservers):
            return text
    return "nameserver 1.1.1.1\nnameserver 9.9.9.9\n"


def mount_chroot(logger: ServiceLog | None = None) -> None:
    """Mount virtual filesystems needed by package builds and grub-install."""
    if not targets_mounted():
        raise InstallerError("Target filesystem is not mounted.")
    for rel, fstype in (("proc", "proc"), ("sys", "sysfs"), ("dev", "devtmpfs")):
        dest = TARGET / rel
        dest.mkdir(exist_ok=True)
        if not any(mp == str(dest) for mp, _ in _mounted_under_target()):
            if rel == "dev":
                run(["mount", "--rbind", "/dev", str(dest)], logger=logger)
            else:
                run(["mount", "-t", fstype, fstype, str(dest)], check=False, logger=logger)
    # UEFI systems need efivarfs visible inside the chroot for efibootmgr.
    efi_efivars = TARGET / "sys" / "firmware" / "efi" / "efivars"
    if efi_efivars.parent.exists():
        run(["mount", "-t", "efivarfs", "efivarfs", str(efi_efivars)], check=False, logger=logger)
    devpts = TARGET / "dev" / "pts"
    devpts.mkdir(parents=True, exist_ok=True)
    if not any(mp == str(devpts) for mp, _ in _mounted_under_target()):
        run(["mount", "-t", "devpts", "devpts", str(devpts)], check=False, logger=logger)
    # DNS inside the chroot (the live root cannot expose its private /run).
    resolv = TARGET / "etc" / "resolv.conf"
    resolv.parent.mkdir(parents=True, exist_ok=True)
    if resolv.is_symlink():
        resolv.unlink()
    if not any(mp == str(resolv) for mp, _ in _mounted_under_target()):
        resolv.write_text(_resolver_source(), encoding="utf-8")
        os.chmod(resolv, 0o644)
    build_cache = TARGET / TARGET_BUILD_CACHE
    build_cache.mkdir(parents=True, exist_ok=True)


def unmount_chroot(logger: ServiceLog | None = None) -> None:
    for rel in ("sys/firmware/efi/efivars", "dev/pts", "dev", "sys", "proc"):
        dest = str(TARGET / rel)
        for mp, _ in _mounted_under_target():
            if mp == dest:
                run(["umount", "-l", dest], check=False, logger=logger)
                break


def chroot_shell(cfg: Config, script: str, logger: ServiceLog | None = None) -> int:
    env = _prepare_build_env(cfg)
    exports = " ".join(f"{key}={shlex.quote(value)}" for key, value in env.items())
    log_line("chroot: " + script)
    return live_command(
        ["chroot", str(TARGET), "/bin/sh", "-c", f"export {exports}; cd /; {script}"],
        logger,
    )


def build_preset(
    cfg: Config,
    logger: ServiceLog | None = None,
    progress: Callable[[str, int, int], None] | None = None,
) -> None:
    """Install every selected preset package from binary repo or source."""
    if not targets_mounted():
        raise InstallerError("Target filesystem is not mounted.")
    packages = target_packages_to_build(cfg, logger)
    if not packages:
        if logger:
            logger("All packages in the selected preset are already installed.")
        return
    needed = required_free_bytes(cfg)
    available = free_bytes(TARGET)
    if available < needed:
        raise InstallerError(
            f"Not enough free space for the '{cfg.preset}' preset: "
            f"{human_size(available)} available, need at least {human_size(needed)}."
        )
    mount_chroot(logger)
    # Activate already-installed GNU tools before installing/building anything.
    activate_alternatives(cfg, logger)
    env = _prepare_build_env(cfg)
    total = len(packages)
    binary_top_level: set[str] = set()
    binary_repo = None
    try:
        binary_repo = load_binary_repo(cfg, logger)
    except InstallerError as exc:
        log_line(f"warning: binary repository disabled: {exc}")
        if logger:
            logger(f"warning: binary repository disabled: {exc}")
    if binary_repo is not None:
        index, base_ref = binary_repo
        try:
            plan = plan_binary_install(cfg, index, logger=logger)
            if plan.packages:
                if logger:
                    logger(
                        f"Binary repository covers {len(plan.top_level)} top-level package(s) "
                        f"({len(plan.packages)} total packages)."
                    )
                install_binary_plan(cfg, plan, base_ref, logger=logger, progress=progress)
                binary_top_level.update(plan.top_level)
            if plan.source_fallback and logger:
                preview = ", ".join(plan.source_fallback[:8])
                suffix = "..." if len(plan.source_fallback) > 8 else ""
                logger(f"Packages not available prebuilt; will compile from source: {preview}{suffix}")
        except InstallerError as exc:
            log_line(f"warning: binary package installation failed; continuing with source builds: {exc}")
            if logger:
                logger(f"warning: binary package installation failed; continuing with source builds: {exc}")
    for index_num, package in enumerate(packages, 1):
        # An earlier package in this run may have pulled this top-level package
        # in as a dependency, or a resumed run may already have built it.
        recipe = find_recipe(package)
        if recipe and installed_version(TARGET, package) == read_version(recipe / "version"):
            if logger:
                if package in binary_top_level:
                    logger(f"Installed from binary repository: {package}")
                else:
                    logger(f"Already installed after dependency resolution: {package}")
            continue
        if progress:
            progress(package, index_num, total)
        if logger:
            logger(f"Building package {index_num}/{total}: {package}")
        # Use a single explicit package per invocation. This gives the UI a
        # clean progress boundary and lets an interrupted build resume because
        # already-installed dependencies are skipped by bidonov.
        env_prefix = " ".join(
            f"{key}={shlex.quote(value)}" for key, value in env.items()
        )
        # BIDONOV_PROMPT=0 suppresses bidonov's interactive "install?" prompt,
        # so explicitly install the built top-level package after build.
        script = (
            f"cd /var/tmp && {env_prefix} "
            f"BIDONOV_PROMPT=0 bidonov build {shlex.quote(package)} && "
            f"{env_prefix} BIDONOV_PROMPT=0 bidonov install {shlex.quote(package)}"
        )
        rc = live_command(
            ["chroot", str(TARGET), "/bin/sh", "-c", script],
            logger,
        )
        if rc != 0:
            raise InstallerError(
                f"Package build failed: {package} (exit status {rc}). "
                "Choose Retry to resume from installed packages."
            )
        activate_alternatives(cfg, logger)
    if progress:
        progress("done", total, total)
    if logger:
        logger("Selected preset installation completed successfully.")


def cleanup_build_cache(logger: ServiceLog | None = None) -> None:
    cache = TARGET / TARGET_BUILD_CACHE
    if cache.exists():
        if logger:
            logger("Cleaning build cache from target")
        shutil.rmtree(cache, ignore_errors=True)


def kernel_version() -> str:
    versions = sorted(
        (p.name.removeprefix("vmlinuz-") for p in (TARGET / "boot").glob("vmlinuz-*")),
        key=lambda v: [int(x) if x.isdigit() else x for x in re.split(r"(\d+)", v)],
    )
    if not versions:
        # Fall back to installed linux recipe version.
        recipe = find_recipe("linux")
        if recipe:
            value = read_version(recipe / "version").split()
            if value:
                return value[0]
    if not versions:
        raise InstallerError("No installed kernel image found in /boot.")
    return versions[-1]


def grub_cfg(cfg: Config, version: str) -> str:
    # The built-in kernel root= parser (no initramfs) supports PARTUUID= and
    # PARTLABEL=, not filesystem UUID=; use the GPT partition UUID for root.
    root_spec = (
        f"PARTUUID={cfg.root_partuuid}" if cfg.root_partuuid else f"UUID={cfg.root_uuid}"
    )
    cmdline = (
        f"root={root_spec} rw rootfstype={cfg.root_fstype} rootwait "
        "quiet loglevel=4 console=tty0 console=ttyS0,115200"
    )
    return (
        "# Generated by bidona-installer for BidonaOS 1.0.0\n"
        "set default=0\n"
        "set timeout=3\n"
        "insmod part_gpt\n"
        "insmod ext2\n"
        "insmod fat\n"
        "menuentry 'BidonaOS' --class bidonaos --class gnu-linux --class gnu --class os {\n"
        f"    search --no-floppy --fs-uuid --set=root {cfg.root_uuid}\n"
        f"    linux /boot/vmlinuz-{version} {cmdline}\n"
        "}\n"
        "menuentry 'BidonaOS (recovery console)' --class bidonaos {\n"
        f"    search --no-floppy --fs-uuid --set=root {cfg.root_uuid}\n"
        f"    linux /boot/vmlinuz-{version} {cmdline} systemd.unit=rescue.target\n"
        "}\n"
    )


def install_bootloader(cfg: Config, logger: ServiceLog | None = None) -> None:
    if not targets_mounted():
        raise InstallerError("Target filesystem is not mounted.")
    version = kernel_version()
    boot = TARGET / "boot"
    grub_dir = boot / "grub"
    grub_dir.mkdir(parents=True, exist_ok=True)
    grub_cfg_text = grub_cfg(cfg, version)
    root_spec = f"PARTUUID={cfg.root_partuuid}" if cfg.root_partuuid else f"UUID={cfg.root_uuid}"
    _atomic_write(grub_dir / "grub.cfg", grub_cfg_text)
    _atomic_write(
        TARGET / "etc" / "default" / "grub",
        'GRUB_DEFAULT=0\nGRUB_TIMEOUT=3\nGRUB_DISTRIBUTOR="BidonaOS"\n'
        'GRUB_CMDLINE_LINUX_DEFAULT="quiet loglevel=4"\n'
        f'GRUB_CMDLINE_LINUX="root={root_spec} rw rootfstype={cfg.root_fstype} rootwait"\n'
        'GRUB_TERMINAL_OUTPUT="console serial"\n'
        'GRUB_SERIAL_COMMAND="serial --speed=115200 --unit=0 --word=8 --parity=no --stop=1"\n',
    )
    mount_chroot(logger)
    if cfg.firmware == "uefi":
        efi_dir = TARGET / "boot" / "efi" / "EFI" / "BidonaOS"
        boot_dir = TARGET / "boot" / "efi" / "EFI" / "BOOT"
        efi_dir.mkdir(parents=True, exist_ok=True)
        boot_dir.mkdir(parents=True, exist_ok=True)
        cfg_root = "/boot/grub/grub.cfg"
        # grub-mkstandalone embeds a memdisk with grub.cfg and all modules, so
        # the fallback loader works without relying on NVRAM or a prefix path.
        for host_output, chroot_output in (
            (efi_dir / "grubx64.efi", "/boot/efi/EFI/BidonaOS/grubx64.efi"),
            (boot_dir / "BOOTX64.EFI", "/boot/efi/EFI/BOOT/BOOTX64.EFI"),
        ):
            rc = chroot_shell(
                cfg,
                "grub-mkstandalone -O x86_64-efi "
                f"-o {shlex.quote(chroot_output)} "
                f"'boot/grub/grub.cfg={cfg_root}'",
                logger,
            )
            if rc != 0:
                raise InstallerError("grub-mkstandalone failed; see installer log.")
            os.chmod(host_output, 0o644)
        # Add an NVRAM boot entry when efivarfs is writable. Failure is not
        # fatal: the removable /EFI/BOOT/BOOTX64.EFI path is always present.
        if cfg.esp_part:
            esp_number = re.sub(r"^.*[^0-9]([0-9]+)$", r"\1", cfg.esp_part)
            rc = chroot_shell(
                cfg,
                f"efibootmgr -c -d {shlex.quote(cfg.disk)} -p {shlex.quote(esp_number)} "
                "-L 'BidonaOS' -l '\\EFI\\BidonaOS\\grubx64.efi'",
                logger,
            )
            if rc != 0 and logger:
                logger("warning: could not create UEFI NVRAM boot entry; fallback loader is installed")
    else:
        rc = chroot_shell(
            cfg,
            f"grub-install --target=i386-pc --boot-directory=/boot --recheck "
            f"--no-floppy {shlex.quote(cfg.disk)}",
            logger,
        )
        if rc != 0:
            raise InstallerError("GRUB BIOS installation failed; see installer log.")
    log_line(f"bootloader installed for {cfg.firmware} (kernel {version})")
    if logger:
        logger(f"Installed GRUB for {cfg.firmware}; kernel {version}")


def write_install_metadata(cfg: Config, status: str = "complete") -> None:
    packages = parse_preset(cfg.preset)
    binary_packages: list[dict[str, str]] = []
    binary_log = TARGET / TARGET_BINARY_LOG
    if binary_log.is_file():
        for line in binary_log.read_text(encoding="utf-8", errors="replace").splitlines():
            fields = line.split("\t")
            if len(fields) >= 4:
                binary_packages.append({
                    "name": fields[0],
                    "version": fields[1],
                    "file": fields[2],
                    "sha256": fields[3],
                })
    info = {
        "version": "1.0.0",
        "status": status,
        "installed_at": _dt.datetime.now(_dt.timezone.utc).isoformat(),
        "config": cfg.public_dict(),
        "preset": cfg.preset,
        "preset_packages": packages,
        "binary_packages": binary_packages,
        "recipe_snapshot": "/" + TARGET_REPO,
        "recipe_hashes": fingerprint_sources(TARGET / TARGET_REPO, packages),
    }
    _atomic_write(_target_path(TARGET_INFO), json.dumps(info, indent=2) + "\n", 0o600)
    _atomic_write(_target_path(TARGET_STATE), json.dumps({"status": status, "config": cfg.public_dict()}, indent=2) + "\n", 0o600)


def finish_install(cfg: Config, logger: ServiceLog | None = None, cleanup: bool = True) -> None:
    if cleanup:
        cleanup_build_cache(logger)
    write_install_metadata(cfg, "complete")
    # Preserve the installer log in the installed system for post-install review.
    try:
        log_target = TARGET / "var" / "log" / "bidona-installer.log"
        log_target.parent.mkdir(parents=True, exist_ok=True)
        if INSTALL_LOG.exists():
            shutil.copy2(INSTALL_LOG, log_target)
    except OSError:
        pass
    unmount_chroot(logger)
    unmount_target(logger)
    log_line("installation complete")


def network_devices() -> list[dict]:
    """Return NetworkManager devices with type/state/connection."""
    proc = run(
        ["nmcli", "-t", "-f", "DEVICE,TYPE,STATE,CONNECTION", "device", "status"],
        check=False,
    )
    result: list[dict] = []
    for line in proc.stdout.splitlines():
        fields = line.split(":")
        if len(fields) < 4:
            continue
        device, kind, state, connection = fields[:4]
        if device == "lo" or kind in {"loopback", "unavailable"}:
            continue
        result.append(
            {
                "device": device,
                "type": kind,
                "state": state,
                "connection": connection,
            }
        )
    return result


def network_ready() -> bool:
    proc = run(["nmcli", "-t", "-f", "STATE", "general", "status"], check=False)
    return proc.stdout.strip().startswith("connected")


def wifi_networks(device: str | None = None) -> list[dict]:
    args = ["nmcli", "-t", "-f", "SSID,SIGNAL,SECURITY,DEVICE", "device", "wifi", "list", "--rescan", "yes"]
    if device:
        args += ["ifname", device]
    try:
        proc = subprocess.run(
            args,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            timeout=30,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise InstallerError(f"Wi-Fi scan failed: {exc}") from exc
    networks: list[dict] = []
    seen: set[str] = set()
    for line in proc.stdout.splitlines():
        fields = line.split(":")
        if len(fields) < 3:
            continue
        # nmcli -t escapes ':' in field data as '\\:'.
        ssid, signal, security = fields[0].replace("\\:", ":"), fields[1], fields[2]
        if not ssid or ssid in seen:
            continue
        seen.add(ssid)
        try:
            sig = int(signal)
        except ValueError:
            sig = 0
        networks.append({"ssid": ssid, "signal": sig, "security": security or ""})
    return sorted(networks, key=lambda n: n["signal"], reverse=True)


def connect_wifi(ssid: str, password: str, logger: ServiceLog | None = None, device: str | None = None) -> None:
    args = ["nmcli", "device", "wifi", "connect", ssid]
    if password:
        args += ["password", password]
    if device:
        args += ["ifname", device]
    proc = run(args, check=False, logger=logger)
    if proc.returncode != 0:
        # Retry without interface binding (NetworkManager picks a Wi-Fi device).
        detail = (proc.stdout or "").strip().splitlines()[-1] if proc.stdout else "nmcli failed"
        raise InstallerError(f"Could not connect to Wi-Fi '{ssid}': {detail}")
    for _ in range(40):
        if network_ready():
            return
        time.sleep(0.5)
    raise InstallerError("NetworkManager did not reach the connected state after Wi-Fi setup.")


def connect_wired(device: str, logger: ServiceLog | None = None) -> None:
    run(["nmcli", "device", "connect", device], check=False, logger=logger)
    for _ in range(40):
        if network_ready():
            return
        time.sleep(0.5)
    # Create a DHCP profile if no carrier/auto profile was available.
    name = f"bidona-wired-{device}"
    run(
        ["nmcli", "connection", "add", "type", "ethernet", "ifname", device,
         "con-name", name, "ipv4.method", "auto"],
        check=False,
        logger=logger,
    )
    run(["nmcli", "connection", "up", name], check=False, logger=logger)
    for _ in range(40):
        if network_ready():
            return
        time.sleep(0.5)
    raise InstallerError(f"Could not bring up wired device {device}.")


def connectivity_check(url: str = "https://github.com/", logger: ServiceLog | None = None) -> bool:
    proc = run(
        ["curl", "-fsSIL", "--max-time", "20", url],
        check=False,
        logger=logger,
    )
    return proc.returncode == 0


def validate_password_pair(first: str, second: str, *, allow_empty: bool = False) -> str | None:
    if not first and not second:
        if allow_empty:
            return None
        return "A password is required."
    if first != second:
        return "Passwords do not match."
    return None
