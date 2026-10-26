"""The share Worker (worker/, core lane G; PEP 0011 §4) inside the Python gate.

- ``worker/wrangler.toml`` keeps ``workers_dev`` and ``preview_urls`` off (a route Access doesn't cover would skip it)
  and runs the Worker before any asset;
- ``node --test worker/test/worker.test.ts`` passes: the stand-in bucket, the Access token boundary, ``..`` and
  ``%2e%2e``, Range and ETag, and the mutation that drops the token check and must go red (skipped, and said so, on a
  machine without Node 22.18+, which runs TypeScript's erasable syntax natively);
- ``worker/build_app.py`` lays the page out where the Worker and the page's own relative URLs look for it.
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
    def test_no_route_skips_access(self) -> None:
        config = tomllib.loads((WORKER / "wrangler.toml").read_text(encoding="utf-8"))
        self.assertIs(config["workers_dev"], False)
        self.assertIs(config["preview_urls"], False)
        self.assertIs(config["assets"]["run_worker_first"], True)
        self.assertTrue((WORKER / config["main"]).is_file())
        # PEP 0011a: the one route is vibetracks.dev itself (the account page); no workers.dev, no preview, no wildcard
        self.assertEqual(config["routes"], [{"pattern": "vibetracks.dev", "custom_domain": True}])

    def test_the_committed_worker_reads_no_bucket_and_signs_in_over_https(self) -> None:
        """PEP 0011a: the account page reads each person's data in their own browser session, so the Worker binds no
        bucket until a share goes live (vt share apply prints the block), and its accounts server is an https origin."""

        config = tomllib.loads((WORKER / "wrangler.toml").read_text(encoding="utf-8"))
        self.assertNotIn("r2_buckets", config)
        self.assertRegex(config["vars"]["ACCOUNTS_SERVER"], r"^https://[a-z0-9.-]+$")
        self.assertEqual(config["vars"]["SHARES"], "{}")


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
                                     str(out)], capture_output=True, text=True, timeout=120)
            self.assertEqual(result.returncode, 0, result.stderr)
            app = out / "app" / "0.0.0-test"
            self.assertIn('src="static/app.js"', (app / "index.html").read_text(encoding="utf-8"))
            self.assertTrue((app / "static" / "bundle.js").is_file())
            self.assertTrue((app / "static" / "vendor" / "echarts").is_dir())
            # PEP 0011a: the account page's own two files, which the Worker adds to the page at / only
            self.assertEqual(sorted(p.name for p in (app / "account").iterdir()), ["account.css", "account.js"])
            # pivot.js resolves ../../vendor/perspective/ from /app/<version>/static/pivot.js
            self.assertTrue((out / "app" / "vendor" / "perspective").is_dir())
            self.assertFalse(list(app.rglob("*.woff2")), "a local-only font must never ship")


if __name__ == "__main__":
    unittest.main()
