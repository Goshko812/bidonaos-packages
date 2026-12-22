#!/usr/bin/env python3
"""Create a Linux initramfs (newc cpio) archive without host cpio.

Used by the BidonaOS 0.3.0 ISO builder. Ownership is normalized to 0:0 so the
archive can be built by an unprivileged user namespace and still produces a
root-owned live root when unpacked by the kernel.
"""

from __future__ import annotations

import argparse
import os
import stat
import sys
from pathlib import Path

S_IFMT = 0o170000
S_IFDIR = 0o040000
S_IFREG = 0o100000
S_IFLNK = 0o120000
S_IFCHR = 0o020000
S_IFBLK = 0o060000
S_IFIFO = 0o010000
S_IFSOCK = 0o140000


def pad4(out) -> None:
    while out.tell() % 4:
        out.write(b"\0")


def write_entry(out, name: str, *, ino: int, mode: int, uid: int = 0, gid: int = 0,
                nlink: int = 1, rdevmajor: int = 0, rdevminor: int = 0,
                data: bytes = b"") -> None:
    namez = name.encode("utf-8") + b"\0"
    # newc header order: ino, mode, uid, gid, nlink, mtime, filesize,
    # devmajor, devminor, rdevmajor, rdevminor, namesize, check.
    fields = [
        ino, mode, uid, gid, nlink, 0, len(data),
        0, 0, rdevmajor, rdevminor, len(namez), 0,
    ]
    header = b"070701" + b"".join(f"{value:08x}".encode("ascii") for value in fields)
    out.write(header)
    out.write(namez)
    pad4(out)
    out.write(data)
    pad4(out)


def add_tree(out, root: Path, *, exclude_top: set[str]) -> None:
    inode = 1
    entries: list[tuple[str, Path]] = []
    # Deterministic lexical order, parents before children.
    for dirpath, dirnames, filenames in os.walk(root, topdown=True, followlinks=False):
        rel_dir = Path(dirpath).relative_to(root)
        if rel_dir == Path("."):
            dirnames[:] = sorted(d for d in dirnames if d not in exclude_top)
        else:
            dirnames.sort()
        filenames.sort()
        if rel_dir != Path("."):
            entries.append((rel_dir.as_posix(), Path(dirpath)))

    # Root directory itself.
    root_mode = stat.S_IMODE(root.lstat().st_mode) | S_IFDIR
    write_entry(out, ".", ino=inode, mode=root_mode, nlink=2)
    inode += 1
    for rel, path in entries:
        st = path.lstat()
        mode = st.st_mode
        ftype = mode & S_IFMT
        if ftype == S_IFDIR:
            nlink = 2 + sum(1 for _ in os.scandir(path))
            write_entry(out, rel, ino=inode, mode=stat.S_IMODE(mode) | S_IFDIR, nlink=nlink)
        elif ftype == S_IFLNK:
            target = os.readlink(path).encode("utf-8", "surrogateescape")
            write_entry(out, rel, ino=inode, mode=stat.S_IMODE(mode) | S_IFLNK, data=target)
        elif ftype == S_IFREG:
            # NUL bytes are valid in cpio file data; read without newline conversion.
            data = path.read_bytes()
            write_entry(out, rel, ino=inode, mode=stat.S_IMODE(mode) | S_IFREG, data=data)
        elif ftype in (S_IFCHR, S_IFBLK):
            major = os.major(st.st_rdev)
            minor = os.minor(st.st_rdev)
            devmode = S_IFCHR if ftype == S_IFCHR else S_IFBLK
            write_entry(out, rel, ino=inode, mode=stat.S_IMODE(mode) | devmode,
                        rdevmajor=major, rdevminor=minor)
        elif ftype == S_IFIFO:
            write_entry(out, rel, ino=inode, mode=stat.S_IMODE(mode) | S_IFIFO)
        elif ftype == S_IFSOCK:
            # Unix sockets are runtime objects and must not be shipped.
            continue
        else:
            continue
        inode += 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("-o", "--output", type=Path, required=True)
    parser.add_argument("--exclude-top", action="append", default=[])
    parser.add_argument("--add-char-dev", action="append", default=[],
                        help="Add a synthetic character device NAME:MAJOR:MINOR under root/dev")
    args = parser.parse_args(argv)
    excludes = set(args.exclude_top) | {"proc", "sys", "dev", "run"}
    # The directories themselves are still included by walking root; os.walk
    # only skips their contents.
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("wb") as out:
        # Walk everything including empty mountpoint directories. os.walk will
        # descend into excluded directories unless pruned; we want the top
        # directory entries but none of their runtime contents.
        add_tree_with_pruned_dirs(out, args.root, excludes, args.add_char_dev)
        write_entry(out, "TRAILER!!!", ino=0, mode=0, nlink=1)
        pad4(out)
        # cpio newc archives are usually padded to 512 bytes for block devices.
        remainder = out.tell() % 512
        if remainder:
            out.write(b"\0" * (512 - remainder))
    return 0


def add_tree_with_pruned_dirs(out, root: Path, exclude_contents: set[str],
                              char_devs: list[str]) -> None:
    """Like add_tree, but keeps top-level excluded dirs as empty directories."""
    inode = 1
    entries: list[tuple[str, Path | dict]] = []
    for dirpath, dirnames, filenames in os.walk(root, topdown=True, followlinks=False):
        rel_dir = Path(dirpath).relative_to(root)
        if rel_dir == Path("."):
            pruned = []
            for d in sorted(dirnames):
                if d in exclude_contents:
                    entries.append((d, {"type": "empty-dir"}))
                    pruned.append(d)
                else:
                    entries.append((d, Path(dirpath) / d))
            dirnames[:] = [d for d in sorted(dirnames) if d not in pruned]
        else:
            dirnames.sort()
            for d in dirnames:
                entries.append(((rel_dir / d).as_posix(), Path(dirpath) / d))
        for f in sorted(filenames):
            entries.append(((rel_dir / f).as_posix(), Path(dirpath) / f))

    # The kernel's rootfs already provides the root directory; emitting a "."
    # entry can confuse the initramfs unpacker, so entries start at children.
    inode = 1

    # Insert synthetic device nodes in sorted position by path.
    synthetic: list[tuple[str, dict]] = []
    for spec in char_devs:
        try:
            name, major_s, minor_s = spec.split(":")
            major, minor = int(major_s), int(minor_s)
        except ValueError as exc:
            raise SystemExit(f"invalid --add-char-dev {spec!r}") from exc
        synthetic.append((f"dev/{name}", {"type": "char", "major": major, "minor": minor}))
    entries.extend(synthetic)
    entries.sort(key=lambda item: item[0])

    for rel, item in entries:
        if isinstance(item, dict):
            kind = item["type"]
            if kind == "empty-dir":
                write_entry(out, rel, ino=inode, mode=0o755 | S_IFDIR, nlink=2)
            elif kind == "char":
                write_entry(out, rel, ino=inode, mode=0o600 | S_IFCHR,
                            rdevmajor=item["major"], rdevminor=item["minor"])
            inode += 1
            continue
        path = item
        try:
            st = path.lstat()
        except FileNotFoundError:
            continue
        mode = st.st_mode
        ftype = mode & S_IFMT
        if ftype == S_IFDIR:
            try:
                nlink = 2 + sum(1 for _ in os.scandir(path))
            except OSError:
                nlink = 2
            write_entry(out, rel, ino=inode, mode=stat.S_IMODE(mode) | S_IFDIR, nlink=nlink)
        elif ftype == S_IFLNK:
            target = os.readlink(path).encode("utf-8", "surrogateescape")
            write_entry(out, rel, ino=inode, mode=stat.S_IMODE(mode) | S_IFLNK, data=target)
        elif ftype == S_IFREG:
            write_entry(out, rel, ino=inode, mode=stat.S_IMODE(mode) | S_IFREG,
                        data=path.read_bytes())
        elif ftype in (S_IFCHR, S_IFBLK):
            devmode = S_IFCHR if ftype == S_IFCHR else S_IFBLK
            write_entry(out, rel, ino=inode, mode=stat.S_IMODE(mode) | devmode,
                        rdevmajor=os.major(st.st_rdev), rdevminor=os.minor(st.st_rdev))
        elif ftype == S_IFIFO:
            write_entry(out, rel, ino=inode, mode=stat.S_IMODE(mode) | S_IFIFO)
        elif ftype == S_IFSOCK:
            continue
        else:
            continue
        inode += 1


if __name__ == "__main__":
    raise SystemExit(main())
