#!/usr/bin/env python3
"""Unit tests for the non-interactive installer backend and ISO helpers."""

from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "installer"))

from bidona_installer import core  # noqa: E402


def load_script(name: str):
    path = REPO / "iso" / name
    spec = importlib.util.spec_from_file_location(name.replace(".", "_"), path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class GeometryTests(unittest.TestCase):
    def test_swap_layout_partition_numbers(self) -> None:
        size = 32 * 1024**3
        script, layout, parts = core.sfdisk_script(size, 4)
        self.assertEqual(parts["bios"], "1")
        self.assertEqual(parts["esp"], "2")
        self.assertEqual(parts["swap"], "3")
        self.assertEqual(parts["root"], "4")
        self.assertEqual(layout["esp_bytes"], 512 * 1024**2)
        self.assertEqual(layout["swap_bytes"], 4 * 1024**3)
        self.assertGreater(layout["root_bytes"], 4 * 1024**3)
        self.assertIn(core.GPT_ESP, script)
        self.assertIn(core.GPT_SWAP, script)
        self.assertIn("label: gpt", script)
        # Every partition must stay inside the disk (last MiB reserved for GPT).
        end = layout["root_start"] + layout["root_bytes"]
        self.assertEqual(end, size - 1024**2)

    def test_no_swap_layout(self) -> None:
        size = 16 * 1024**3
        _script, layout, parts = core.sfdisk_script(size, 0)
        self.assertNotIn("swap", parts)
        self.assertEqual(parts["root"], "3")
        self.assertEqual(layout["swap_bytes"], 0)
        self.assertEqual(layout["root_start"], layout["esp_start"] + layout["esp_bytes"])

    def test_disk_too_small(self) -> None:
        with self.assertRaises(core.InstallerError):
            core.disk_partition_bytes(4 * 1024**3, 0)


class PresetTests(unittest.TestCase):
    def test_include_dedupe_and_comments(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            (base / "base.list").write_text("# comment\nbash\nlinux\n")
            (base / "plasma.list").write_text(
                "include base.list\n\n# desktop\nbash\nplasma-desktop # trailing\n"
            )
            packages = core.parse_preset("plasma", base)
            self.assertEqual(packages, ["bash", "linux", "plasma-desktop"])

    def test_cycle_is_bounded(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            (base / "a.list").write_text("include b.list\npkg-a\n")
            (base / "b.list").write_text("include a.list\npkg-b\n")
            self.assertEqual(core.parse_preset("a", base), ["pkg-b", "pkg-a"])

    def test_invalid_inputs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            (base / "bad.list").write_text("bad;package\n")
            with self.assertRaises(core.InstallerError):
                core.parse_preset("bad", base)
            with self.assertRaises(core.InstallerError):
                core.parse_preset("../outside", base)
            with self.assertRaises(core.InstallerError):
                core.parse_preset("missing", base)

    def test_repository_presets_parse(self) -> None:
        presets = core.list_presets(REPO / "presets")
        names = [name for name, _desc in presets]
        self.assertIn("base", names)
        self.assertIn("plasma", names)
        base = core.parse_preset("base", REPO / "presets")
        self.assertIn("linux", base)
        self.assertIn("networkmanager", base)
        for package in base:
            self.assertIsNotNone(core.find_recipe(package, REPO), f"missing base recipe {package}")
        plasma = core.parse_preset("plasma", REPO / "presets")
        self.assertEqual(plasma[: len(base)], base)
        self.assertIn("plasma-desktop", plasma)
        for package in plasma:
            self.assertIsNotNone(core.find_recipe(package, REPO), f"missing plasma recipe {package}")

    def test_recipe_dependencies_exist_and_are_acyclic(self) -> None:
        recipes: dict[str, list[str]] = {}
        for top in ("core", "extra", "wayland"):
            for recipe in (REPO / top).iterdir():
                if not recipe.is_dir() or not (recipe / "version").exists():
                    continue
                deps: list[str] = []
                depends = recipe / "depends"
                if depends.exists():
                    for line in depends.read_text(encoding="utf-8").splitlines():
                        fields = line.split("#", 1)[0].split()
                        if fields:
                            deps.append(fields[0])
                recipes[recipe.name] = deps
        for package, deps in recipes.items():
            for dep in deps:
                self.assertIn(dep, recipes, f"{package} depends on missing recipe {dep}")
        color: dict[str, int] = {}
        stack: list[str] = []
        cycle: list[str] | None = None

        def visit(name: str) -> bool:
            nonlocal cycle
            color[name] = 1
            stack.append(name)
            for dep in recipes.get(name, []):
                if dep not in recipes:
                    continue
                if color.get(dep, 0) == 0:
                    if visit(dep):
                        return True
                elif color.get(dep) == 1:
                    cycle = stack[stack.index(dep):] + [dep]
                    return True
            stack.pop()
            color[name] = 2
            return False

        for package in recipes:
            if color.get(package, 0) == 0 and visit(package):
                break
        self.assertIsNone(cycle, f"recipe dependency cycle: {cycle}")


class AccountTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / "etc").mkdir()
        (self.root / "etc" / "passwd").write_text(
            "root:x:0:0:root:/root:/bin/sh\nnobody:x:99:99:nobody:/dev/null:/bin/false\n"
        )
        (self.root / "etc" / "group").write_text(
            "root:x:0:\nwheel:x:4:\naudio:x:12:\nvideo:x:13:\ninput:x:25:\nnogroup:x:99:\n"
        )
        (self.root / "etc" / "shadow").write_text("root:!:14871::::::\n")
        self.old_target = core.TARGET
        core.TARGET = self.root

    def tearDown(self) -> None:
        core.TARGET = self.old_target
        self.tmp.cleanup()

    def test_root_password_and_user(self) -> None:
        cfg = core.Config(
            root_password="correct horse",
            username="alice",
            user_password="battery staple",
        )
        core.set_root_password(cfg)
        shadow = (self.root / "etc" / "shadow").read_text()
        self.assertRegex(shadow, r"^root:\$6\$")
        core.add_user(cfg)
        passwd = (self.root / "etc" / "passwd").read_text()
        self.assertIn("alice:x:1000:1000:alice:/home/alice:/bin/bash", passwd)
        group = (self.root / "etc" / "group").read_text()
        self.assertIn("wheel:x:4:alice", group)
        self.assertIn("alice:x:1000:", group)
        shadow = (self.root / "etc" / "shadow").read_text()
        alice_line = [line for line in shadow.splitlines() if line.startswith("alice:")][0]
        self.assertTrue(alice_line.startswith("alice:$6$"))
        self.assertTrue((self.root / "home" / "alice").is_dir())
        self.assertEqual(oct((self.root / "etc" / "shadow").stat().st_mode & 0o777), "0o600")

    def test_invalid_username_rejected(self) -> None:
        cfg = core.Config(root_password="x", username="Bad Name", user_password="y")
        with self.assertRaises(core.InstallerError):
            core.add_user(cfg)

    def test_password_pair_validation(self) -> None:
        self.assertIsNone(core.validate_password_pair("a", "a"))
        self.assertIsNotNone(core.validate_password_pair("a", "b"))
        self.assertIsNone(core.validate_password_pair("", "", allow_empty=True))


class BuildEnvironmentTests(unittest.TestCase):
    def test_parallel_jobs_are_honoured(self) -> None:
        env = core._prepare_build_env(core.Config(parallel_jobs=12))
        self.assertEqual(env["MAKEFLAGS"], "-j12")
        self.assertEqual(env["NINJAFLAGS"], "-j12")
        self.assertEqual(env["SAMUFLAGS"], "-j12")
        self.assertEqual(env["CMAKE_BUILD_PARALLEL_LEVEL"], "12")
        self.assertEqual(env["CARGO_BUILD_JOBS"], "12")

    def test_parallel_jobs_have_minimum_one(self) -> None:
        env = core._prepare_build_env(core.Config(parallel_jobs=0))
        self.assertEqual(env["MAKEFLAGS"], "-j1")
        self.assertEqual(env["CMAKE_BUILD_PARALLEL_LEVEL"], "1")


class ServiceConfigurationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        units = self.root / "usr" / "lib" / "systemd" / "system"
        units.mkdir(parents=True)
        for unit in ("NetworkManager.service", "wpa_supplicant.service",
                     "plasmalogin.service", "serial-getty@.service"):
            (units / unit).write_text("[Unit]\n")
        user_units = self.root / "usr" / "lib" / "systemd" / "user"
        user_units.mkdir(parents=True)
        for unit in ("pipewire.socket", "pipewire-pulse.socket", "wireplumber.service"):
            (user_units / unit).write_text("[Unit]\n")
        self.old_target = core.TARGET
        core.TARGET = self.root

    def tearDown(self) -> None:
        core.TARGET = self.old_target
        self.tmp.cleanup()

    def test_plasma_services_enabled_after_packages(self) -> None:
        core.configure_post_packages(core.Config(preset="plasma"))
        wants = self.root / "etc/systemd/system/multi-user.target.wants"
        self.assertTrue((wants / "NetworkManager.service").is_symlink())
        self.assertTrue((wants / "wpa_supplicant.service").is_symlink())
        dm = self.root / "etc/systemd/system/display-manager.service"
        self.assertTrue(dm.is_symlink())
        self.assertEqual(dm.readlink().as_posix(), "/usr/lib/systemd/system/plasmalogin.service")
        default_target = self.root / "etc/systemd/system/default.target"
        self.assertTrue(default_target.is_symlink())
        self.assertEqual(default_target.readlink().as_posix(), "/usr/lib/systemd/system/graphical.target")
        serial = self.root / "etc/systemd/system/getty.target.wants/serial-getty@ttyS0.service"
        self.assertTrue(serial.is_symlink())
        self.assertEqual(serial.readlink().as_posix(), "/usr/lib/systemd/system/serial-getty@.service")
        for wants, unit in (
            ("sockets.target", "pipewire.socket"),
            ("sockets.target", "pipewire-pulse.socket"),
            ("pipewire.service", "wireplumber.service"),
        ):
            link = self.root / "etc/systemd/user" / f"{wants}.wants" / unit
            self.assertTrue(link.is_symlink(), link)
            self.assertEqual(link.readlink().as_posix(), f"/usr/lib/systemd/user/{unit}")

    def test_base_preset_does_not_enable_display_manager(self) -> None:
        core.configure_post_packages(core.Config(preset="base"))
        self.assertFalse((self.root / "etc/systemd/system/display-manager.service").exists())
        self.assertFalse((self.root / "etc/systemd/user").exists())


class AlternativeActivationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.old_target = core.TARGET
        self.old_shell = core.chroot_shell
        core.TARGET = self.root
        base = self.root / "var/db/bidonov"
        (base / "choices").mkdir(parents=True)
        for name in ("gzip>usr>bin>gzip", "tar>usr>bin>tar", "tzdata>usr>bin>zic",
                     "busybox>usr>bin>grep"):
            (base / "choices" / name).write_text("x")
        manifests = {
            "busybox": ["/usr/bin/tar", "/usr/bin/zic", "/usr/bin/grep"],
            "pigz": ["/usr/bin/gzip"],
            "gzip": ["/var/db/bidonov/choices/gzip>usr>bin>gzip"],
            "tar": ["/var/db/bidonov/choices/tar>usr>bin>tar"],
            "tzdata": ["/var/db/bidonov/choices/tzdata>usr>bin>zic"],
        }
        for pkg, lines in manifests.items():
            d = base / "installed" / pkg
            d.mkdir(parents=True)
            (d / "manifest").write_text("\n".join(lines) + "\n")
        self.calls: list[str] = []

    def tearDown(self) -> None:
        core.TARGET = self.old_target
        core.chroot_shell = self.old_shell
        self.tmp.cleanup()

    def test_prefers_busybox_replacements_and_exact_name(self) -> None:
        def fake_shell(cfg, script, logger=None):
            self.calls.append(script)
            return 0
        core.chroot_shell = fake_shell
        core.activate_alternatives(core.Config())
        joined = "\n".join(self.calls)
        self.assertIn("bidonov a gzip /usr/bin/gzip", joined)
        self.assertIn("bidonov a tar /usr/bin/tar", joined)
        self.assertIn("bidonov a tzdata /usr/bin/zic", joined)
        self.assertNotIn("/usr/bin/grep", joined)


class MediaHelperTests(unittest.TestCase):
    def test_fat_image(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            source = tmp_path / "BOOTX64.EFI"
            source.write_bytes(b"MZ" + os.urandom(10000))
            image = tmp_path / "efi.img"
            spec = importlib.util.spec_from_file_location("mkfat", REPO / "iso" / "mkfat.py")
            assert spec and spec.loader
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            old_argv = sys.argv
            try:
                sys.argv = ["mkfat.py", str(image), str(source), "EFI/BOOT/BOOTX64.EFI"]
                self.assertEqual(module.main(), 0)
            finally:
                sys.argv = old_argv
            # The EFI image must be right-sized (old format used a fixed 64 MiB).
            self.assertGreater(image.stat().st_size, 1_000_000)
            self.assertLess(image.stat().st_size, 8 * 1024 * 1024)
            fsck = shutil.which("fsck.fat")
            if fsck:
                proc = subprocess.run([fsck, "-vn", str(image)], text=True,
                                      stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
                self.assertEqual(proc.returncode, 0, proc.stdout)
                self.assertIn("4 files", proc.stdout)

    def test_cpio_archive(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            root = tmp_path / "root"
            (root / "etc").mkdir(parents=True)
            (root / "etc" / "hello").write_text("hello\n")
            (root / "etc" / "link").symlink_to("hello")
            (root / "proc").mkdir()
            (root / "proc" / "ignored").write_text("runtime")
            out = tmp_path / "initramfs.cpio"
            mkcpio = load_script("mkcpio.py")
            old_argv = sys.argv
            try:
                sys.argv = [
                    "mkcpio.py", str(root), "--output", str(out),
                    "--add-char-dev", "console:5:1",
                ]
                self.assertEqual(mkcpio.main(), 0)
            finally:
                sys.argv = old_argv
            data = out.read_bytes()
            self.assertTrue(data.startswith(b"070701"))
            self.assertIn(b"TRAILER!!!", data)
            self.assertIn(b"etc/hello", data)
            self.assertIn(b"etc/link", data)
            self.assertIn(b"dev/console", data)
            self.assertNotIn(b"proc/ignored", data)
            self.assertEqual(len(data) % 512, 0)


class BinaryRepoTests(unittest.TestCase):
    def test_parse_depends_text(self) -> None:
        deps = core.parse_depends_text("# comment\nglibc\npkgconf make\n# x\n")
        self.assertEqual(deps, [("glibc", False), ("pkgconf", True)])

    def test_load_binary_repo_local_and_missing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            (repo / "index.json").write_text(json.dumps({
                "format": 1,
                "packages": {"demo": [{"version": "1.0 1", "file": "demo@1.0-1.tar.zst", "sha256": "abc"}]},
            }))
            cfg = core.Config(binary_repo=str(repo))
            self.assertTrue(core.binary_repo_ready(cfg))
            loaded = core.load_binary_repo(cfg)
            self.assertIsNotNone(loaded)
            index, base = loaded
            self.assertEqual(base, str(repo))
            self.assertIsNotNone(core.find_binary_entry(index, "demo", "1.0 1"))
            self.assertIsNone(core.find_binary_entry(index, "demo", "2.0 1"))
            missing = core.Config(binary_repo=str(repo / "does-not-exist"))
            self.assertFalse(core.binary_repo_ready(missing))
            with self.assertRaises(core.InstallerError):
                core.load_binary_repo(missing)

    def test_plan_binary_install_dependency_order_and_fallback(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            repo_root = root / "var/lib/bidonaos/repo"
            presets = root / "presets"
            presets.mkdir()
            (presets / "plasma.list").write_text("app\nfallback\n")
            for pkg, version, deps in (
                ("app", "1.0 1", ["lib", "gcc make"]),
                ("fallback", "1.0 1", ["missing-dep"]),
                ("lib", "2.0 1", ["glibc"]),
                ("glibc", "2.44 1", []),
            ):
                recipe = repo_root / "extra" / pkg
                recipe.mkdir(parents=True)
                (recipe / "version").write_text(version + "\n")
                if deps:
                    (recipe / "depends").write_text("\n".join(deps) + "\n")
            index = {
                "format": 1,
                "packages": {
                    "app": [{"version": "1.0 1", "file": "app@1.0-1.tar.zst", "sha256": "a", "depends": ["lib", "gcc make"]}],
                    "fallback": [{"version": "1.0 1", "file": "fallback@1.0-1.tar.zst", "sha256": "b", "depends": ["missing-dep"]}],
                    "lib": [{"version": "2.0 1", "file": "lib@2.0-1.tar.zst", "sha256": "c", "depends": ["glibc"]}],
                    "glibc": [{"version": "2.44 1", "file": "glibc@2.44-1.tar.zst", "sha256": "d", "depends": []}],
                },
            }
            old_presets = core.PRESET_SOURCE
            core.PRESET_SOURCE = presets
            try:
                plan = core.plan_binary_install(
                    core.Config(preset="plasma"), index,
                    repo_root=repo_root, target=root,
                )
            finally:
                core.PRESET_SOURCE = old_presets
            self.assertEqual([name for name, _entry in plan.packages], ["glibc", "lib", "app"])
            self.assertEqual(plan.top_level, ["app"])
            self.assertEqual(plan.source_fallback, ["fallback"])

    def test_plan_binary_install_memoizes_shared_dependencies(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            repo_root = root / "var/lib/bidonaos/repo"
            presets = root / "presets"
            presets.mkdir()
            (presets / "plasma.list").write_text("top0\ntop1\n")
            packages: dict[str, list[dict]] = {}
            names = ["top0", "top1"]
            levels = 18
            for level in range(levels):
                left, right = f"n{level}a", f"n{level}b"
                names.extend([left, right])
            for name in names:
                recipe = repo_root / "extra" / name
                recipe.mkdir(parents=True)
                (recipe / "version").write_text(f"1.0 1\n")
                if name in ("top0", "top1"):
                    deps = ["n0a", "n0b"]
                elif name.startswith("n") and name[1:2].isdigit():
                    level = int(name[1:-1])
                    deps = [f"n{level + 1}a", f"n{level + 1}b"] if level + 1 < levels else []
                else:
                    deps = []
                if deps:
                    (recipe / "depends").write_text("\n".join(deps) + "\n")
                packages[name] = [{
                    "version": "1.0 1",
                    "file": f"{name}@1.0-1.tar.zst",
                    "sha256": name,
                    "depends": deps,
                }]
            old_presets = core.PRESET_SOURCE
            core.PRESET_SOURCE = presets
            try:
                start = time.monotonic()
                plan = core.plan_binary_install(
                    core.Config(preset="plasma"),
                    {"format": 1, "packages": packages},
                    repo_root=repo_root, target=root,
                )
                elapsed = time.monotonic() - start
            finally:
                core.PRESET_SOURCE = old_presets
            self.assertLess(elapsed, 2.0)
            self.assertEqual(len(plan.packages), len(names))
            self.assertEqual(plan.source_fallback, [])

    def test_install_binary_plan_verifies_and_records(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            repo = root / "repo"
            (repo / "packages").mkdir(parents=True)
            package = repo / "packages/demo@1.0-1.tar.zst"
            package.write_bytes(b"fake-tarball")
            digest = hashlib.sha256(package.read_bytes()).hexdigest()
            entry = {"version": "1.0 1", "file": "demo@1.0-1.tar.zst", "sha256": digest, "depends": []}
            plan = core.BinaryPlan(packages=[("demo", entry)], top_level=["demo"])
            old_target = core.TARGET
            old_shell = core.chroot_shell
            calls: list[str] = []
            core.TARGET = root / "target"
            core.TARGET.mkdir()
            def fake_shell(_cfg, script, logger=None):
                calls.append(script)
                return 0
            core.chroot_shell = fake_shell
            try:
                installed = core.install_binary_plan(core.Config(), plan, str(repo))
            finally:
                core.TARGET = old_target
                core.chroot_shell = old_shell
            self.assertEqual(len(installed), 1)
            self.assertEqual(installed[0][0], "demo")
            self.assertTrue(calls and "bidonov install" in calls[0])
            self.assertTrue((root / "target/var/cache/bidonaos-builder/binary/demo@1.0-1.tar.zst").is_file())
            audit = (root / "target/var/lib/bidonaos/binary-packages.list").read_text()
            self.assertIn("demo\t1.0 1\tdemo@1.0-1.tar.zst", audit)

    def test_build_binary_repo_script(self) -> None:
        if not shutil.which("zstd"):
            self.skipTest("zstd not installed")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            repo = root / "repo"
            presets = repo / "presets"
            cache = root / "cache"
            (repo / "core").mkdir(parents=True)
            (repo / "wayland").mkdir()
            presets.mkdir(parents=True)
            cache.mkdir()
            (presets / "base.list").write_text("lib\n")
            (presets / "test.list").write_text("include base.list\napp\n")
            for pkg, version, deps in (
                ("app", "1.0 1", "lib\ngcc make\n"),
                ("lib", "2.0 1", ""),
            ):
                recipe = repo / "extra" / pkg
                recipe.mkdir(parents=True)
                (recipe / "version").write_text(version + "\n")
                (recipe / "depends").write_text(deps)
                stage = root / f"stage-{pkg}"
                meta = stage / "var/db/bidonov/installed" / pkg
                meta.mkdir(parents=True)
                (meta / "version").write_text(version + "\n")
                (meta / "depends").write_text(deps)
                tarball = cache / f"{pkg}@{version.replace(' ', '-')}.tar.zst"
                subprocess.run(
                    ["tar", "--use-compress-program=zstd", "-cf", str(tarball), "-C", str(stage), "."],
                    check=True,
                )
            out = root / "out"
            proc = subprocess.run(
                [
                    sys.executable, str(REPO / "scripts/build-binary-repo.py"),
                    "--cache", str(cache), "--output", str(out),
                    "--repo", str(repo), "--preset", "test",
                ],
                capture_output=True, text=True, check=False,
            )
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            index = json.loads((out / "index.json").read_text())
            self.assertEqual(set(index["packages"]), {"app", "lib"})
            self.assertEqual(index["packages"]["app"][0]["depends"], ["lib", "gcc make"])
            self.assertTrue((out / "packages/app@1.0-1.tar.zst").is_file())
            self.assertTrue((out / "packages/lib@2.0-1.tar.zst").is_file())

            seed = root / "seed"
            lib_meta = seed / "var/db/bidonov/installed/lib"
            lib_meta.mkdir(parents=True)
            (lib_meta / "version").write_text("2.0 1\n")
            out_seed = root / "out-seed"
            proc = subprocess.run(
                [
                    sys.executable, str(REPO / "scripts/build-binary-repo.py"),
                    "--cache", str(cache), "--output", str(out_seed),
                    "--repo", str(repo), "--preset", "test",
                    "--exclude-installed", str(seed),
                ],
                capture_output=True, text=True, check=False,
            )
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            index_seed = json.loads((out_seed / "index.json").read_text())
            self.assertEqual(set(index_seed["packages"]), {"app"})
            self.assertFalse((out_seed / "packages/lib@2.0-1.tar.zst").exists())


if __name__ == "__main__":
    unittest.main(verbosity=2)
