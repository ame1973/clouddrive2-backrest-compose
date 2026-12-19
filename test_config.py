"""Offline tests for the Compose template. Requires Python 3, PyYAML and POSIX sh."""
from pathlib import Path
import os
import re
import subprocess
import tempfile
import unittest
import yaml

ROOT = Path(__file__).resolve().parent
CONFIG = yaml.safe_load((ROOT / "compose.yaml").read_text())
INIT = CONFIG["services"]["mount-init"]["command"][0].replace("$$", "$")
GUARD = INIT.split("<<'GUARD'\n", 1)[1].split("\nGUARD\n", 1)[0]
HEALTH = CONFIG["services"]["clouddrive2"]["healthcheck"]["test"][1].replace("$$", "$")
ENV = {
    k: v
    for line in (ROOT / ".env.example").read_text().splitlines()
    if line and not line.startswith("#")
    for k, v in [line.split("=", 1)]
}

class Tests(unittest.TestCase):
    def test_environment_variables(self):
        names = set(re.findall(r"(?<!\$)\$\{([A-Z][A-Z0-9_]*)(?=[:}])", (ROOT / "compose.yaml").read_text()))
        self.assertFalse(names - ENV.keys())

    def test_shell_syntax(self):
        for script in (INIT, GUARD, HEALTH):
            subprocess.run(["sh", "-n"], input=script, text=True, check=True)

    def test_mount_init(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            setup = root / "setup"
            setup.mkdir()
            guard = root / "guard"
            guard.mkdir()
            mountinfo = root / "mountinfo"
            mountinfo.touch()
            # Never invoke the system umount, even if a regression attempts it.
            unmount = root / "umount"
            unmount.write_text("#!/bin/sh\necho unexpected-unmount >&2\nexit 1\n")
            unmount.chmod(0o755)
            setup_script, delimiter, wrapper = INIT.partition("<<'GUARD'")
            setup_script = setup_script.replace("/proc/self/mountinfo", str(mountinfo))
            script = (setup_script + delimiter + wrapper).replace("/setup/", f"{setup}/")
            script = script.replace("/guard/", f"{guard}/")

            def initialize(error=None, **overrides):
                result = subprocess.run(
                    ["sh", "-ec", script], capture_output=True, text=True,
                    env={**os.environ, **ENV, **overrides, "PATH": f"{root}:{os.environ['PATH']}"},
                )
                self.assertNotIn("unexpected-unmount", result.stderr)
                if error:
                    self.assertNotEqual(result.returncode, 0)
                    self.assertIn(error, result.stderr)
                else:
                    self.assertEqual(result.returncode, 0, result.stderr)

            initialize("unsafe or empty", CLOUD_BACKUP_DIR="../backup")
            initialize("must differ", BACKUP_ALIAS="CloudDrive")
            mount = setup / "CloudDrive"
            record = f"101 100 0:42 / {mount} rw - fuse CloudFS rw\n"
            mountinfo.write_text(record.replace("fuse CloudFS", "ext4 LocalFS"))
            initialize("unexpected filesystem")
            mountinfo.write_text(record * 2)
            initialize("multiple mounts")
            mountinfo.write_text("")

            fallback = mount / "backup"
            fallback.mkdir(parents=True)
            marker = fallback / "data"
            marker.write_text("keep")
            initialize("local fallback")
            self.assertEqual(marker.read_text(), "keep")
            fallback.rename(root / "saved")
            alias = setup / "backup"
            alias.symlink_to("other")
            initialize("unexpected target")
            self.assertEqual(os.readlink(alias), "other")
            alias.unlink()

            initialize()
            initialize()
            self.assertEqual(os.readlink(alias), "CloudDrive/backup")
            self.assertTrue(os.access(guard / "restic-guard", os.X_OK))
            self.assertEqual((guard / "restic-guard").read_text(), GUARD + "\n")

    def test_mount_guard(self):
        # Use a synthetic mountinfo and temporary directories, never a real repository.
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            target = root / "destination"
            cloud = target / "CloudDrive" / "backup"
            cloud.mkdir(parents=True)
            repo = cloud / "restic-repository"
            repo.mkdir()
            (repo / "config").write_text("test only")
            (target / "backup").symlink_to("CloudDrive/backup")
            mountinfo = root / "mountinfo"
            fake_restic = root / "restic"
            fake_restic.write_text("#!/bin/sh\necho mock-restic\n")
            fake_restic.chmod(0o755)
            script = (
                GUARD.replace("/proc/self/mountinfo", str(mountinfo))
                .replace("/userdata/backup_destination", str(target))
                .replace("/bin/restic", str(fake_restic))
            )
            guard = root / "guard.sh"
            guard.write_text(script)
            health = HEALTH.replace("/proc/self/mountinfo", str(mountinfo)).replace("/CloudNAS", str(target))
            env = dict(os.environ, **ENV)

            def run(*args, check=True, **overrides):
                proc = subprocess.run(
                    ["sh", str(guard), *args],
                    text=True, capture_output=True, env={**env, **overrides}
                )
                if check:
                    self.assertEqual(proc.returncode, 0, proc.stderr)
                else:
                    self.assertNotEqual(proc.returncode, 0, proc.stdout)
                    self.assertNotIn("mock-restic", proc.stdout)
                return proc

            def check_both(ready, **overrides):
                result = subprocess.run(
                    ["sh", "-c", health], env={**env, **overrides}, capture_output=True, text=True
                )
                self.assertEqual(result.returncode == 0, ready, result.stderr)
                run("--verify-mount", check=ready, **overrides)
                run("snapshots", check=ready, **overrides)

            good = f"101 100 0:42 / {target}/CloudDrive rw,relatime master:5 - fuse CloudFS rw\n"
            mountinfo.write_text(good)
            check_both(True)
            self.assertIn("mock-restic", run("snapshots").stdout)
            mountinfo.write_text(good.replace("master:5 ", "").replace("CloudFS rw", "CloudFS rw,user_id=0"))
            check_both(True)
            for bad in (
                "",
                good.replace("rw,relatime", "ro,relatime"),
                good.replace("CloudFS rw", "CloudFS ro,user_id=0"),
                good.replace("fuse CloudFS", "ext4 LocalFS"),
                good + good,
            ):
                with self.subTest(mountinfo=bad):
                    mountinfo.write_text(bad)
                    check_both(False)
            self.assertIn("mock-restic", run("version").stdout)
            mountinfo.write_text(good)
            config = repo / "config"
            for path in (cloud, repo, config):
                with self.subTest(symlink=path.name):
                    saved = path.rename(root / "redirected")
                    path.symlink_to(saved)
                    check_both(False)
                    check_both(False, REQUIRE_EXISTING_REPO="false")
                    path.unlink()
                    saved.rename(path)
            config.write_text("")
            check_both(False)
            config.unlink()
            check_both(False)
            check_both(True, REQUIRE_EXISTING_REPO="false")
            repo.rmdir()
            check_both(True, REQUIRE_EXISTING_REPO="false")
            cloud.rmdir()
            check_both(False, REQUIRE_EXISTING_REPO="false")
            cloud.mkdir()
            (target / "backup").unlink()
            (target / "backup").symlink_to("wrong-path")
            run("--verify-mount", check=False, REQUIRE_EXISTING_REPO="false")

if __name__ == "__main__":
    unittest.main()
