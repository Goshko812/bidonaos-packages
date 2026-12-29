#!/usr/bin/env python3
"""Generate core/linux-firmware/files/firmware.list from kernel modules.

The BidonaOS linux-firmware recipe ships only firmware requested by the
modules of the shipped kernel (plus AMD CPU microcode and license files).
Re-run this script after a kernel update while the matching modules are
installed on the build host:

    scripts/gen-firmware-list.py \
        --modules /path/to/lib/modules/6.18.70 \
        --firmware /path/to/extracted/linux-firmware \
        --output core/linux-firmware/files/firmware.list
"""

from __future__ import annotations

import argparse
import fnmatch
import os
import subprocess
import sys
from pathlib import Path


def module_firmware_patterns(modules_dir: Path) -> set[str]:
    modules = sorted(
        path for path in modules_dir.rglob("*")
        if path.is_file() and (path.name.endswith(".ko") or path.name.endswith(".ko.zst")
                               or path.name.endswith(".ko.xz") or path.name.endswith(".ko.gz"))
    )
    patterns: set[str] = set()
    for start in range(0, len(modules), 80):
        batch = [str(path) for path in modules[start:start + 80]]
        proc = subprocess.run(
            ["modinfo", "-F", "firmware", *batch],
            capture_output=True, text=True, check=False,
        )
        for raw in proc.stdout.splitlines():
            value = raw.strip()
            if not value or " " in value or value.startswith(("filename:", "firmware:")):
                continue
            patterns.add(value)
    if not patterns:
        raise SystemExit(f"no firmware entries found in modules under {modules_dir}")
    return patterns


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--modules", required=True, type=Path,
                        help="kernel modules directory, e.g. /lib/modules/6.18.70")
    parser.add_argument("--firmware", required=True, type=Path,
                        help="extracted linux-firmware source tree")
    parser.add_argument("--output", required=True, type=Path,
                        help="output file list")
    args = parser.parse_args(argv)

    firmware_root = args.firmware.resolve()
    patterns = module_firmware_patterns(args.modules.resolve())

    files: list[str] = []
    for dirpath, _dirnames, filenames in os.walk(firmware_root):
        rel_dir = Path(dirpath).relative_to(firmware_root)
        for name in filenames:
            rel = (rel_dir / name).as_posix()
            files.append(rel)
    files.sort()

    selected: set[str] = set()
    for pattern in patterns:
        if "/" in pattern:
            for rel in files:
                if fnmatch.fnmatch(rel, pattern):
                    selected.add(rel)
        else:
            for rel in files:
                if fnmatch.fnmatch(os.path.basename(rel), pattern):
                    selected.add(rel)

    # Always include AMD CPU microcode and license notices required for kernel
    # builds and auditability.
    for rel in files:
        if rel.startswith("amd-ucode/") or rel in ("WHENCE", "COPYRIGHT") \
                or rel.startswith("LICENSES/"):
            selected.add(rel)

    # Follow symlinks inside the firmware tree so the copied file set is
    # self-contained (the recipe recreates legacy iwlwifi links separately).
    for rel in list(selected):
        path = firmware_root / rel
        if path.is_symlink():
            target = path.resolve()
            try:
                target_rel = target.relative_to(firmware_root).as_posix()
            except ValueError:
                continue
            if target.is_file():
                selected.add(target_rel)

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text("\n".join(sorted(selected)) + "\n", encoding="utf-8")
    total = sum((firmware_root / rel).stat().st_size for rel in selected
                if (firmware_root / rel).is_file())
    print(f"wrote {args.output}: {len(selected)} files, {total / 1024 / 1024:.1f} MiB")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
