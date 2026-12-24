#!/bin/sh
# Resume a BidonaOS Plasma installation on a still-mounted /mnt target.
# Run from the live root shell after the installer exits on a build failure.
set -eu

if [ ! -d /mnt/var/lib/bidonaos/repo/extra ]; then
    echo "Target recipe snapshot not found at /mnt/var/lib/bidonaos/repo." >&2
    echo "Keep the target mounted at /mnt and run this from the live installer shell." >&2
    exit 1
fi

BIDONA_TARGET=/mnt PYTHONPATH=/usr/lib/bidona-installer python3 - <<'PY'
import os
import re
import subprocess
import sys
import time
import traceback
from pathlib import Path

os.environ.setdefault("BIDONA_TARGET", "/mnt")
from bidona_installer import core

T = core.TARGET


def out(args):
    try:
        proc = subprocess.run(args, text=True, capture_output=True, timeout=20)
    except Exception:
        return ""
    return proc.stdout.strip() if proc.returncode == 0 else ""


def log(message):
    print(message, flush=True)


try:
    if not core.targets_mounted():
        raise RuntimeError("Target is not mounted at /mnt; cannot resume safely.")

    cfg = core.Config()
    cfg.preset = "plasma"
    cfg.parallel_jobs = min(4, max(1, os.cpu_count() or 1))
    cfg.firmware = "uefi" if Path("/sys/firmware/efi").exists() else "bios"

    hostname = out(["hostname"])
    hostfile = T / "etc" / "hostname"
    if hostfile.is_file():
        value = hostfile.read_text(encoding="utf-8", errors="replace").strip()
        if value:
            hostname = value
    cfg.hostname = hostname or "bidonaos"

    locale_file = T / "etc" / "locale.conf"
    if locale_file.is_file():
        match = re.search(r"^LANG=(.+)$", locale_file.read_text(encoding="utf-8"), re.M)
        if match:
            cfg.locale = match.group(1).strip()

    localtime = T / "etc" / "localtime"
    try:
        target = os.readlink(localtime)
        if "zoneinfo/" in target:
            cfg.timezone = target.split("zoneinfo/", 1)[1]
    except OSError:
        pass

    root_src = out(["findmnt", "-no", "SOURCE", str(T)])
    if not root_src.startswith("/dev/"):
        raise RuntimeError(f"Could not determine mounted root block device for {T} (got {root_src!r}).")
    cfg.root_part = root_src
    pkname = out(["lsblk", "-no", "PKNAME", root_src]).splitlines()
    cfg.disk = f"/dev/{pkname[0].strip()}" if pkname and pkname[0].strip() else root_src
    cfg.root_uuid = core.blkid_uuid(root_src)
    cfg.root_partuuid = (
        out(["blkid", "-s", "PARTUUID", "-o", "value", root_src])
        or out(["lsblk", "-no", "PARTUUID", root_src])
    )
    cfg.root_fstype = out(["findmnt", "-no", "FSTYPE", str(T)]) or "ext4"
    disk_size = out(["blockdev", "--getsize64", cfg.disk])
    cfg.disk_size = int(disk_size) if disk_size.isdigit() else 0

    esp_src = out(["findmnt", "-no", "SOURCE", str(T / "boot" / "efi")])
    if esp_src.startswith("/dev/"):
        cfg.esp_part = esp_src
        cfg.esp_uuid = out(["blkid", "-s", "UUID", "-o", "value", esp_src])

    fstab = T / "etc" / "fstab"
    if fstab.is_file():
        for line in fstab.read_text(encoding="utf-8").splitlines():
            fields = line.split()
            if len(fields) >= 3 and fields[1] == "none" and fields[2] == "swap":
                spec = fields[0]
                if spec.startswith("UUID="):
                    uuid = spec.split("=", 1)[1]
                    dev = out(["blkid", "-U", uuid])
                    if dev.startswith("/dev/"):
                        cfg.swap_part = dev
                        cfg.swap_uuid = uuid
                        size = out(["blockdev", "--getsize64", dev])
                        if size.isdigit():
                            cfg.swap_gib = max(1, int(size) // (1024**3))

    for home in sorted((T / "home").glob("*")):
        if home.is_dir() and not home.name.startswith("."):
            cfg.username = home.name
            break

    log(f"Resuming target at {T}: root={cfg.root_part} disk={cfg.disk} firmware={cfg.firmware}")
    log(f"Preset={cfg.preset} jobs={cfg.parallel_jobs} user={cfg.username or 'unknown'}")

    log("=== Building remaining preset packages ===")
    for attempt in range(4):
        try:
            core.build_preset(cfg, log)
            break
        except Exception as exc:
            try:
                tail = core.INSTALL_LOG.read_text(encoding="utf-8", errors="replace")[-2000:]
            except OSError:
                tail = ""
            if "returned error: 429" in tail and attempt < 3:
                log("Upstream returned HTTP 429 (rate limit); waiting 60 seconds before retrying...")
                time.sleep(60)
                continue
            raise exc
    log("=== Configuring post-package services ===")
    core.configure_post_packages(cfg, log)
    log("=== Installing bootloader ===")
    core.install_bootloader(cfg, log)
    log("=== Finalizing installation ===")
    core.finish_install(cfg, log)
    log("Resume finished successfully. You can reboot now.")
except Exception as exc:
    traceback.print_exc()
    log(f"Resume stopped: {exc}")
    log("Target remains mounted at /mnt. Fix the reported issue and run the resume script again.")
    sys.exit(1)
PY
