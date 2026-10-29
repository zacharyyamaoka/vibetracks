"""The vibetracks.dev Worker (worker/; PEP 0011 §4 shares; the one account at /fs/, folder-sync PEP 0003) inside the
Python gate.

- ``worker/wrangler.toml`` keeps ``workers_dev`` and ``preview_urls`` off (a route Access doesn't cover would skip it),
  runs the Worker before any asset, binds folder-sync-accounts as ``FOLDER_SYNC`` (the one account, mounted at /fs/),
  binds no bucket and no database, and holds no secret and no storage key (sign-in and keys are folder-sync's);
- ``node --test worker/test/worker.test.ts`` passes: /fs/* reaches the account service unchanged, the retired sign-in
  and key routes answer 410, shares behind Access, the page and its policy, and the mutation that must turn the share
  boundary red (skipped, and said so, on a machine without Node 22.18+);
- ``worker/build_app.py`` lays the page, its site/ scripts and the installers out where the Worker looks for them.
"""

from __future__ import annotations

import re
import shutil
import subprocess
import tempfile
import tomllib
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
WORKER = REPO / "worker"
#: what this Worker must never hold now that the account is folder-sync's (PEP 0003): a sign-in secret or a storage key
SECRETS = ("BETTER_AUTH_SECRET", "GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET", "R2_PARENT_ACCESS_KEY_ID", "SIGN_UP_EMAILS",
           "R2_PARENT_SECRET_ACCESS_KEY", "R2_ACCOUNT_ID", "SYNC_BUCKET")


def node_version() -> tuple[int, ...] | None:
    node = shutil.which("node")
    if node is None:
        return None
    try:
        out = subprocess.run([node, "--version"], capture_output=True, text=True, timeout=20).stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        return None
    match = re.match(r"v(\d+)\.(\d+)", out)
    return (int(match.group(1)), int(match.group(2))) if match else None


class WranglerConfigTest(unittest.TestCase):
    def setUp(self) -> None:
        self.config = tomllib.loads((WORKER / "wrangler.toml").read_text(encoding="utf-8"))

    def test_no_route_skips_access(self) -> None:
        self.assertIs(self.config["workers_dev"], False)
        self.assertIs(self.config["preview_urls"], False)
        self.assertIs(self.config["assets"]["run_worker_first"], True)
        self.assertTrue((WORKER / self.config["main"]).is_file())
        self.assertEqual(self.config["routes"], [{"pattern": "vibetracks.dev", "custom_domain": True}])

    def test_the_one_account_is_bound_and_nothing_of_it_is_held_here(self) -> None:
        """folder-sync PEP 0003 (one identity, 2026-10-27): /fs/* goes to folder-sync-accounts through a service binding;
        this Worker has no database, no bucket, no sign-in secret and no storage key."""

        self.assertEqual(self.config["services"], [{"binding": "FOLDER_SYNC", "service": "folder-sync-accounts"}])
        self.assertNotIn("d1_databases", self.config)
        self.assertNotIn("r2_buckets", self.config)
        variables = self.config["vars"]
        for name in SECRETS:
            self.assertNotIn(name, variables, f"{name} is folder-sync-accounts', never this Worker's")
        self.assertEqual(variables["SHARES"], "{}")
        self.assertFalse((WORKER / "migrations").exists(), "no database of its own")
        for gone in ("auth.ts", "creds.ts", "signup.ts", "me.ts", "s3-bucket.ts"):
            self.assertFalse((WORKER / "src" / gone).exists(), f"worker/src/{gone} is retired")


class WorkerTest(unittest.TestCase):
    def test_node_suite(self) -> None:
        version = node_version()
        if version is None or version < (22, 18):
            self.skipTest(f"Node 22.18+ is needed to run worker/test (found {version})")
        # WHY the tap reporter named: Node 24's default prints "ℹ pass 9", Node 22's (off a terminal) "# pass 9"
        result = subprocess.run(["node", "--test", "--test-reporter=tap", "test/worker.test.ts"], cwd=WORKER,
                                capture_output=True, text=True, timeout=300)
        tail = "\n".join((result.stdout + result.stderr).splitlines()[-30:])
        self.assertEqual(result.returncode, 0, tail)
        self.assertRegex(result.stdout, r"# pass (\d+)")
        self.assertIn("# fail 0", result.stdout, tail)
        self.assertFalse(list((WORKER / "src").glob(".mutant-*")), "the mutation test left its mutant behind")

    def test_build_app_lays_out_the_page(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            result = subprocess.run(["python3", str(WORKER / "build_app.py"), "--version", "0.0.0-test", "--out",
                                     str(out), "--no-engine"], capture_output=True, text=True, timeout=120)
            self.assertEqual(result.returncode, 0, result.stderr)
            app = out / "app" / "0.0.0-test"
            self.assertIn('src="static/app.js"', (app / "index.html").read_text(encoding="utf-8"))
            self.assertTrue((app / "static" / "bundle.js").is_file())
            # the landing page a signed-out visitor gets at / (worker/src/app.ts landingPage), as it is in site/landing/
            self.assertEqual((app / "landing" / "index.html").read_bytes(),
                             (REPO / "site" / "landing" / "index.html").read_bytes())
            self.assertTrue((app / "static" / "vendor" / "echarts").is_dir())
            # the account script and its style, which the Worker adds to the page (sign-in and the device page are the
            # account service's own, at /fs/signin and /fs/device)
            self.assertEqual(sorted(p.name for p in (app / "site").iterdir()), ["account.css", "account.js"])
            self.assertTrue((out / "app" / "vendor" / "perspective").is_dir())
            self.assertFalse(list(app.rglob("*.woff2")), "a local-only font must never ship")
            # the installers are served at /install.sh and /install.cmd. With no wheel published here they never fall
            # back to PyPI's `vibetracks`, a name nobody owns yet (build_app.py, UNPUBLISHED)
            sh, cmd = (out / "dl" / "install.sh").read_text(encoding="utf-8"), (out / "dl" / "install.cmd").read_text(encoding="utf-8")
            self.assertNotIn("VT_INSTALL_FROM:-vibetracks}", sh)
            self.assertIn('from="${VT_INSTALL_FROM:?Vibe Tracks is not published on this site yet', sh)
            self.assertNotIn('set "VT_INSTALL_FROM=vibetracks"', cmd)
            self.assertIn("if not defined VT_INSTALL_FROM (echo vibetracks: Vibe Tracks is not published", cmd)
            self.assertIn("goto :failed)", cmd)
            # WHY CRLF: cmd.exe reads labels and goto across LF-only lines unreliably
            self.assertIn(b"\r\n", (out / "dl" / "install.cmd").read_bytes())

    def test_a_deploy_build_needs_the_engine(self) -> None:
        """A deploy replaces every asset: a build without --engine would take /dl/folder-sync/ off the site."""

        with tempfile.TemporaryDirectory() as tmp:
            result = subprocess.run(["python3", str(WORKER / "build_app.py"), "--version", "0.0.0-test", "--out", tmp],
                                    capture_output=True, text=True, timeout=120)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("--engine DIR is required", result.stderr)
            self.assertFalse((Path(tmp) / "app").exists(), "nothing is built when the engine is missing")

    def test_unpublished_installer_refuses_before_running_anything(self) -> None:
        """The served install.sh with no wheel and no VT_INSTALL_FROM stops at its first line of work: uv is never run,
        so nothing is fetched from any index. With VT_INSTALL_FROM it runs uv with exactly that source."""

        with tempfile.TemporaryDirectory() as tmp:
            out, bin_dir, calls = Path(tmp) / "out", Path(tmp) / "bin", Path(tmp) / "uv-calls"
            result = subprocess.run(["python3", str(WORKER / "build_app.py"), "--version", "0.0.0-test", "--out",
                                     str(out), "--no-engine"], capture_output=True, text=True, timeout=120)
            self.assertEqual(result.returncode, 0, result.stderr)
            bin_dir.mkdir()
            fake_uv = bin_dir / "uv"
            fake_uv.write_text(f'#!/bin/sh\nprintf "%s\\n" "$*" >> "{calls}"\n', encoding="utf-8")
            fake_uv.chmod(0o755)
            env = {"PATH": f"{bin_dir}:/usr/bin:/bin", "HOME": tmp, "VT_NO_MODIFY_PATH": "1"}
            refused = subprocess.run(["sh", str(out / "dl" / "install.sh")], env=env, capture_output=True, text=True,
                                     timeout=60)
            self.assertNotEqual(refused.returncode, 0)
            self.assertIn("Vibe Tracks is not published on this site yet", refused.stderr)
            self.assertFalse(calls.exists(), "uv ran although nothing named what to install")
            given = subprocess.run(["sh", str(out / "dl" / "install.sh")], env={**env, "VT_INSTALL_FROM": "/x/vt.whl"},
                                   capture_output=True, text=True, timeout=60)
            self.assertEqual(given.returncode, 0, given.stderr)
            self.assertEqual(calls.read_text(encoding="utf-8").splitlines(),
                             ["tool run --from /x/vt.whl vibetracks install --from /x/vt.whl"])

    def test_build_app_points_the_installers_at_a_published_wheel(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out, wheel = Path(tmp) / "out", Path(tmp) / "vibetracks-0.4.0-py3-none-any.whl"
            wheel.write_bytes(b"PK\x03\x04 not really a wheel")
            result = subprocess.run(["python3", str(WORKER / "build_app.py"), "--version", "0.0.0-test", "--out",
                                     str(out), "--wheel", str(wheel), "--no-engine"], capture_output=True, text=True,
                                    timeout=120)
            self.assertEqual(result.returncode, 0, result.stderr)
            url = "https://vibetracks.dev/dl/vibetracks-0.4.0-py3-none-any.whl"
            self.assertIn(f"VT_INSTALL_FROM:-{url}}}", (out / "dl" / "install.sh").read_text(encoding="utf-8"))
            self.assertIn(f'set "VT_INSTALL_FROM={url}"', (out / "dl" / "install.cmd").read_text(encoding="utf-8"))
            self.assertTrue((out / "dl" / wheel.name).is_file())


if __name__ == "__main__":
    unittest.main()
