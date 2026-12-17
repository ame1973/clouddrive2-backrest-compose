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
                return proc
            good = f"101 100 0:42 / {target}/CloudDrive rw,relatime master:5 - fuse CloudFS rw\n"
            mountinfo.write_text(good)
            run("--verify-mount")
            self.assertIn("mock-restic", run("snapshots").stdout)
            for bad in (
                "",
                good.replace("rw,relatime", "ro,relatime"),
                good.replace("fuse CloudFS", "ext4 LocalFS"),
                good + good,
            ):
                mountinfo.write_text(bad)
                run("--verify-mount", check=False)
                run("snapshots", check=False)
            self.assertIn("mock-restic", run("version").stdout)
            mountinfo.write_text(good)
            (repo / "config").unlink()
            run("--verify-mount", check=False)
            run("--verify-mount", REQUIRE_EXISTING_REPO="false")
            (target / "backup").unlink()
            (target / "backup").symlink_to("wrong-path")
            run("--verify-mount", check=False, REQUIRE_EXISTING_REPO="false")

if __name__ == "__main__":
    unittest.main()
