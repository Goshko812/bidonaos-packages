#!/usr/bin/env python3
"""Create a minimal FAT16 EFI System Partition image without mtools/mount.

Usage: mkfat.py OUTPUT EFI_FILE [TARGET_PATH]
Defaults TARGET_PATH to EFI/BOOT/BOOTX64.EFI.
"""

from __future__ import annotations

import argparse
import struct
import sys
from pathlib import Path

SECTOR = 512
RESERVED = 1
FATS = 2
ROOT_ENTRIES = 512
ATTR_DIR = 0x10
ATTR_ARCHIVE = 0x20
ATTR_VOLUME = 0x08


def short_name(name: str) -> bytes:
    if name in (".", ".."):
        return name.ljust(11).encode("ascii")
    base, _, ext = name.upper().partition(".")
    if len(base) > 8 or len(ext) > 3 or not base:
        raise ValueError(f"not an 8.3 filename: {name}")
    return base.ljust(8).encode("ascii") + ext.ljust(3).encode("ascii")


def dir_entry(name: str, *, attr: int, cluster: int, size: int) -> bytes:
    entry = bytearray(32)
    entry[0:11] = short_name(name)
    entry[11] = attr
    # Timestamps left as 1980-00-00 (valid empty values on most firmware).
    struct.pack_into("<H", entry, 20, cluster >> 16)
    struct.pack_into("<H", entry, 26, cluster & 0xFFFF)
    struct.pack_into("<I", entry, 28, size)
    return bytes(entry)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("efi_file", type=Path)
    parser.add_argument("target", nargs="?", default="EFI/BOOT/BOOTX64.EFI")
    args = parser.parse_args(argv)

    payload = args.efi_file.read_bytes()
    target_parts = [part for part in args.target.split("/") if part]
    if not target_parts or any(part in (".", "..") for part in target_parts):
        raise SystemExit("invalid target path")
    if len(target_parts) > 3:
        raise SystemExit("only up to three path components are supported")

    root_dir_sectors = (ROOT_ENTRIES * 32 + SECTOR - 1) // SECTOR
    # Pick the smallest FAT16-compatible layout that holds the payload and
    # directory hierarchy. FAT16 requires at least 4085 clusters; using one
    # sector per cluster keeps the minimum image around 2 MiB instead of the
    # historical fixed 64 MiB.
    directory_count = max(0, len(target_parts) - 1)
    spc = 1
    while True:
        cluster_bytes = spc * SECTOR
        payload_clusters = (len(payload) + cluster_bytes - 1) // cluster_bytes
        needed_clusters = payload_clusters + directory_count
        clusters = max(4085, needed_clusters)
        if clusters > 65524:
            if spc >= 128:
                raise SystemExit("EFI payload too large for FAT16 layout")
            spc *= 2
            continue
        fat_sectors = ((clusters + 2) * 2 + SECTOR - 1) // SECTOR
        if fat_sectors > 255:
            if spc >= 128:
                raise SystemExit("image too large for FAT16 layout")
            spc *= 2
            continue
        total_sectors = RESERVED + FATS * fat_sectors + root_dir_sectors + clusters * spc
        break

    # Allocate clusters sequentially for directories and the payload file.
    next_cluster = 2

    # Build the directory hierarchy from the bottom up, allocating clusters.
    # Each node: {"name", "dirs": {}, "files": [(name, bytes)]}
    root: dict = {"dirs": {}, "files": []}
    node = root
    for part in target_parts[:-1]:
        node = node["dirs"].setdefault(part, {"dirs": {}, "files": []})
    node["files"].append((target_parts[-1], payload))

    fat: list[int] = [0] * (clusters + 2)
    fat[0] = 0xFFF8
    fat[1] = 0xFFFF
    cluster_data: dict[int, bytes] = {}
    dir_cluster: dict[int, int] = {}

    def alloc_chain(data: bytes) -> int:
        nonlocal next_cluster
        if not data:
            return 0
        count = (len(data) + cluster_bytes - 1) // cluster_bytes
        if next_cluster + count > clusters + 2:
            raise SystemExit("EFI file does not fit in the FAT image")
        first = next_cluster
        for i in range(count):
            cur = next_cluster
            next_cluster += 1
            fat[cur] = cur + 1 if i + 1 < count else 0xFFFF
            chunk = data[i * cluster_bytes:(i + 1) * cluster_bytes]
            cluster_data[cur] = chunk
        return first

    def build_dir(name: str, tree: dict, parent_cluster: int, is_root: bool) -> int:
        # The root directory lives in its fixed FAT16 region, not in a cluster.
        nonlocal next_cluster
        if is_root:
            cluster = 0
        else:
            cluster = next_cluster
            next_cluster += 1
            fat[cluster] = 0xFFFF
            dir_cluster[id(tree)] = cluster
        entries = bytearray()
        if not is_root:
            entries += dir_entry(".", attr=ATTR_DIR, cluster=cluster, size=0)
            entries += dir_entry("..", attr=ATTR_DIR, cluster=parent_cluster, size=0)
        for child_name, child_tree in tree["dirs"].items():
            child_cluster = build_dir(child_name, child_tree, cluster, False)
            entries += dir_entry(child_name, attr=ATTR_DIR, cluster=child_cluster, size=0)
        for file_name, data in tree["files"]:
            file_cluster = alloc_chain(data)
            entries += dir_entry(file_name, attr=ATTR_ARCHIVE, cluster=file_cluster, size=len(data))
        if len(entries) > cluster_bytes:
            raise SystemExit(f"directory {name} exceeds one cluster ({len(entries)} bytes)")
        if not is_root:
            cluster_data[cluster] = bytes(entries).ljust(cluster_bytes, b"\0")
        return cluster

    root_dir_bytes = build_dir("", root, 0, True)

    # Root directory entries: volume label + top-level directories/files.
    root_entries = bytearray()
    label = bytearray(32)
    label[0:11] = b"BIDONAOS100"
    label[11] = ATTR_VOLUME
    root_entries += bytes(label)
    for child_name, child_tree in root["dirs"].items():
        # Child clusters are recorded when build_dir allocated them.
        cluster = None
        # Find child directory's cluster by matching its tree object.
        # build_dir stored it in dir_cluster using the object id.
        cluster = dir_cluster.get(id(child_tree))
        if cluster is None:
            raise SystemExit(f"internal error: no cluster for {child_name}")
        root_entries += dir_entry(child_name, attr=ATTR_DIR, cluster=cluster, size=0)
    for file_name, data in root["files"]:
        # Root-level files are not currently used; support them anyway.
        entries_tmp = None
        raise SystemExit("root-level files are not supported in the EFI image")
    root_region = bytes(root_entries).ljust(root_dir_sectors * SECTOR, b"\0")

    image = bytearray(SECTOR)
    image[0:3] = b"\xeb\x3c\x90"
    image[3:11] = b"BIDONAOS"
    struct.pack_into("<HBHBHHBHHHII", image, 11,
                     SECTOR, spc, RESERVED, FATS, ROOT_ENTRIES,
                     total_sectors if total_sectors < 65536 else 0,
                     0xF8, fat_sectors, 63, 255, 0,
                     total_sectors if total_sectors >= 65536 else 0)
    # Extended BIOS Parameter Block at offset 36.
    struct.pack_into("<BBBI11s8s", image, 36,
                     0x80, 0, 0x29, 0x10002026, b"BIDONAOS100", b"FAT16   ")
    image[510:512] = b"\x55\xaa"

    fat_bytes = bytearray(fat_sectors * SECTOR)
    for idx in range(min(len(fat), clusters + 2)):
        struct.pack_into("<H", fat_bytes, idx * 2, fat[idx] & 0xFFFF)
    # Unused FAT entries beyond the computed cluster range stay zero.
    root_start = (RESERVED + FATS * fat_sectors) * SECTOR
    data_start = root_start + root_dir_sectors * SECTOR

    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("wb") as out:
        out.truncate(total_sectors * SECTOR)
        out.write(image)
        for i in range(FATS):
            out.seek((RESERVED + i * fat_sectors) * SECTOR)
            out.write(fat_bytes)
        out.seek(root_start)
        out.write(root_region)
        for cluster, data in cluster_data.items():
            out.seek(data_start + (cluster - 2) * cluster_bytes)
            out.write(data)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
