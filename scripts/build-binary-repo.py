#!/usr/bin/env python3
"""Build a BidonaOS binary package repository from bidonov build cache files.

The repository layout is:

    OUTPUT/
      index.json             package metadata, versions and SHA-256 digests
      index.json.asc         optional detached GPG signature (with --sign-key)
      release-key.asc        project verification key (if present in repo)
      packages/<name>@<ver>-<rel>.tar.zst

The installer consumes the same layout from /live/packages, a local directory,
or an HTTP(S) base URL.
"""

from __future__ import annotations

import argparse
import datetime as _dt
import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

DEFAULT_REPO = Path(__file__).resolve().parent.parent


def read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def read_version(path: Path) -> str:
    return " ".join(read_text(path).split())


def find_recipe(repo: Path, package: str) -> Path | None:
    for sub in ("core", "extra", "wayland"):
        candidate = repo / sub / package
        if candidate.is_dir():
            return candidate
    return None


def parse_preset(name: str, presets_dir: Path, seen: set[str] | None = None) -> list[str]:
    if seen is None:
        seen = set()
    if name in seen:
        return []
    if not name or "/" in name or "\\" in name or name in (".", ".."):
        raise SystemExit(f"invalid preset name: {name!r}")
    if name.endswith(".list"):
        name = name[:-5]
    seen.add(name)
    path = presets_dir / f"{name}.list"
    if not path.is_file():
        raise SystemExit(f"missing preset: {path}")
    packages: list[str] = []
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        if line.startswith("include "):
            packages.extend(parse_preset(line.split(None, 1)[1].strip(), presets_dir, seen))
            continue
        token = line.split()[0]
        if not token.replace("-", "").replace("_", "").replace("+", "").replace(".", "").isalnum():
            raise SystemExit(f"invalid package name in preset {name}: {token!r}")
        packages.append(token)
    return list(dict.fromkeys(packages))


def recipe_dependencies(recipe: Path) -> list[str]:
    depends = recipe / "depends"
    if not depends.is_file():
        return []
    deps: list[str] = []
    for raw in read_text(depends).splitlines():
        fields = raw.split("#", 1)[0].split()
        if fields:
            deps.append(fields[0])
    return deps


def expected_filename(package: str, version_string: str) -> str:
    fields = version_string.split()
    if len(fields) < 2:
        return f"{package}@{fields[0]}-1.tar.zst" if fields else ""
    return f"{package}@{fields[0]}-{fields[1]}.tar.zst"


def read_tar_member(tar_path: Path, member: str) -> str | None:
    for candidate in (f"./{member}", member):
        proc = subprocess.run(
            ["tar", "--use-compress-program=zstd", "-xOf", str(tar_path), candidate],
            capture_output=True,
            text=True,
        )
        if proc.returncode == 0:
            return proc.stdout
    return None


def package_depends_text(package: str, tar_path: Path, repo: Path) -> str:
    text = read_tar_member(tar_path, f"var/db/bidonov/installed/{package}/depends")
    if text is not None:
        return text
    recipe = find_recipe(repo, package)
    if recipe:
        depends = recipe / "depends"
        if depends.is_file():
            return depends.read_text(encoding="utf-8", errors="replace")
    return ""


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def normalize_depends(text: str) -> list[str]:
    lines: list[str] = []
    for raw in text.splitlines():
        fields = raw.split("#", 1)[0].split()
        if fields:
            lines.append(" ".join(fields[:2]) if len(fields) > 1 and fields[1] == "make" else fields[0])
    return lines


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", required=True, type=Path,
                        help="directory containing bidonov .tar.zst package tarballs")
    parser.add_argument("--output", required=True, type=Path,
                        help="output binary repository directory")
    parser.add_argument("--repo", type=Path, default=DEFAULT_REPO,
                        help="BidonaOS recipe repository (default: parent of scripts/)")
    parser.add_argument("--preset", action="append", default=[],
                        help="limit repository to the closure of this preset (repeatable)")
    parser.add_argument("--exclude-installed", type=Path, default=None,
                        help="skip packages already installed at the same version in this root")
    parser.add_argument("--sign-key", default="",
                        help="GPG key ID for detached index.json.asc signature")
    parser.add_argument("--link", action="store_true",
                        help="hard-link package files instead of copying when possible")
    args = parser.parse_args(argv)

    cache = args.cache.resolve()
    repo = args.repo.resolve()
    output = args.output.resolve()
    if not cache.is_dir():
        raise SystemExit(f"cache directory not found: {cache}")
    if not (repo / "core").is_dir():
        raise SystemExit(f"recipe repository not found: {repo}")

    cache_files: dict[str, Path] = {}
    for path in sorted(cache.glob("*.tar.zst")):
        stem = path.name[:-len(".tar.zst")]
        if "@" not in stem:
            continue
        package = stem.split("@", 1)[0]
        cache_files[package] = path

    installed_at: dict[str, str] = {}
    if args.exclude_installed is not None:
        installed_db = args.exclude_installed.resolve() / "var/db/bidonov/installed"
        if not installed_db.is_dir():
            raise SystemExit(f"installed package database not found: {installed_db}")
        for meta in installed_db.iterdir():
            version_file = meta / "version"
            if version_file.is_file():
                installed_at[meta.name] = read_version(version_file)

    selected: dict[str, Path] = {}
    missing: list[str] = []
    skipped_installed: set[str] = set()

    def select_recipe_package(package: str) -> bool:
        if package in selected:
            return True
        recipe = find_recipe(repo, package)
        if not recipe:
            return False
        version = read_version(recipe / "version")
        if installed_at.get(package) == version:
            skipped_installed.add(package)
            return True
        filename = expected_filename(package, version)
        candidate = cache / filename
        if not candidate.is_file():
            # Fall back to any cached tarball for that package if the cache has
            # a different filename convention; metadata will be validated below.
            candidate = cache_files.get(package, Path())
        if not candidate.is_file():
            if package not in missing:
                missing.append(package)
            return False
        selected[package] = candidate
        return True

    if args.preset:
        recipe_closure: list[str] = []
        seen: set[str] = set()
        stack: list[str] = []
        for preset_name in args.preset:
            stack.extend(parse_preset(preset_name, repo / "presets"))
        while stack:
            package = stack.pop()
            if package in seen:
                continue
            seen.add(package)
            recipe_closure.append(package)
            recipe = find_recipe(repo, package)
            if recipe:
                stack.extend(recipe_dependencies(recipe))
        for package in sorted(recipe_closure):
            select_recipe_package(package)
        # Expand dependencies that pkg_fix_deps added to package metadata at
        # build time (these may not appear in the recipe depends files).
        changed = True
        while changed:
            changed = False
            for package, path in list(selected.items()):
                depends_text = package_depends_text(package, path, repo)
                for line in normalize_depends(depends_text):
                    dep = line.split()[0]
                    if dep not in selected and dep not in missing and dep not in skipped_installed:
                        if select_recipe_package(dep):
                            changed = True
    else:
        for package in sorted(cache_files):
            recipe = find_recipe(repo, package)
            if recipe:
                version = read_version(recipe / "version")
                expected = cache / expected_filename(package, version)
                if expected.is_file():
                    selected[package] = expected
            else:
                selected[package] = cache_files[package]

    if not selected:
        raise SystemExit("no packages selected from cache")

    packages_dir = output / "packages"
    packages_dir.mkdir(parents=True, exist_ok=True)
    index: dict = {
        "format": 1,
        "generated_at": _dt.datetime.now(_dt.timezone.utc).isoformat(),
        "presets": sorted(args.preset),
        "packages": {},
    }
    checksum_lines: list[str] = []
    copied_bytes = 0
    for package in sorted(selected):
        source = selected[package]
        recipe = find_recipe(repo, package)
        version_text = read_tar_member(
            source, f"var/db/bidonov/installed/{package}/version"
        )
        if version_text is None and recipe:
            version_text = read_version(recipe / "version")
        version = (version_text or "").strip()
        if recipe:
            recipe_version = read_version(recipe / "version")
            if version and version != recipe_version:
                print(
                    f"warning: skipping {package} {version}: recipe expects {recipe_version}",
                    file=sys.stderr,
                )
                continue
        depends_text = package_depends_text(package, source, repo)
        filename = source.name
        dest = packages_dir / filename
        if not dest.exists() or dest.stat().st_size != source.stat().st_size:
            if args.link:
                try:
                    os.link(source, dest)
                except OSError:
                    shutil.copy2(source, dest)
            else:
                shutil.copy2(source, dest)
        digest = sha256_file(dest)
        size = dest.stat().st_size
        copied_bytes += size
        entry = {
            "version": version,
            "file": filename,
            "size": size,
            "sha256": digest,
            "depends": normalize_depends(depends_text),
        }
        index["packages"].setdefault(package, []).append(entry)
        checksum_lines.append(f"{digest}  packages/{filename}")

    if not index["packages"]:
        raise SystemExit("no package metadata produced")

    index_path = output / "index.json"
    index_path.write_text(json.dumps(index, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    checksum_lines.append(f"{sha256_file(index_path)}  index.json")
    (output / "SHA256SUMS").write_text("\n".join(checksum_lines) + "\n", encoding="utf-8")

    key_source = repo / "signing" / "bidonaos-release-key.asc"
    if key_source.is_file():
        shutil.copy2(key_source, output / "release-key.asc")

    if args.sign_key:
        gpg = shutil.which("gpg")
        if not gpg:
            raise SystemExit("gpg is required for --sign-key")
        subprocess.run(
            [
                gpg, "--batch", "--yes", "--armor",
                "--local-user", args.sign_key,
                "--detach-sign", "--output", str(output / "index.json.asc"),
                str(index_path),
            ],
            check=True,
        )

    print(
        f"Built binary repository at {output}: "
        f"{len(index['packages'])} packages, {copied_bytes / (1024 * 1024):.1f} MiB"
    )
    if skipped_installed:
        print(
            f"skipped {len(skipped_installed)} package(s) already installed in the seed root "
            f"at the same version"
        )
    if missing:
        print(
            f"warning: {len(missing)} recipe(s) in selected preset closure had no cached tarball "
            f"(they remain source-built): {', '.join(missing[:12])}"
            + (" ..." if len(missing) > 12 else ""),
            file=sys.stderr,
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
