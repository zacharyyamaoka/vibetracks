"""Acceptance for the multi-computer layer (vibetracks/remote/): frozen BEFORE the build, never edited by the builder.

    python3 -m pytest -q tests/test_remote_acceptance.py      (from the repo root)

The contract these pin:
- A machine shares its loop files by mirroring them into ``hosts/<host>/`` of a git "share" and syncing (sync.py).
- The hub sees each file with the WORKER's modification time, because the dashboard's freshness/stall rule reads mtime
  and a git checkout would otherwise stamp every file with the pull time.
- A machine only ever commits its own ``hosts/<host>/`` folder (one writer per folder, so merges never conflict).
- The hub server answers only loopback Host headers unless told otherwise, and shows an edit made on another machine
  within seconds, attributed to that machine.
- A Claude Code hook records the session's Remote Control link so the hub can offer "talk to this agent".
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

PAST = 1767268800  # 2026-01-01T12:00:00Z, a worker write time nowhere near "now"


def git(cwd: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(cwd), *args], check=True, capture_output=True, text=True).stdout


def make_share(root: Path, *hosts: str) -> tuple[Path, dict[str, Path]]:
    """A bare origin (stand-in for GitHub) with one seeded commit, and one clone per host."""

    origin = root / "origin.git"
    subprocess.run(["git", "init", "--bare", "-q", "-b", "main", str(origin)], check=True)
    seed = root / "seed"
    subprocess.run(["git", "clone", "-q", str(origin), str(seed)], check=True, capture_output=True)
    git(seed, "config", "user.name", "seed")
    git(seed, "config", "user.email", "seed@example.invalid")
    (seed / "README.md").write_text("share\n")
    git(seed, "add", "README.md")
    git(seed, "commit", "-q", "-m", "seed")
    git(seed, "push", "-q", "origin", "HEAD:main")
    clones = {}
    for host in hosts:
        clone = root / host
        subprocess.run(["git", "clone", "-q", str(origin), str(clone)], check=True, capture_output=True)
        git(clone, "config", "user.name", host)
        git(clone, "config", "user.email", f"{host}@example.invalid")
        clones[host] = clone
    return origin, clones


def config(host: str, share: Path, mirror: list[dict]) -> dict:
    return {"host": host, "share": str(share), "interval_s": 1, "heartbeat_s": 1, "mirror": mirror}


class SyncAcceptance(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="vt-remote-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)

    def test_worker_mtime_survives_the_trip_to_the_hub(self) -> None:
        from vibetracks.remote import sync

        origin, clones = make_share(self.tmp, "win-a", "hub")
        local = self.tmp / "win-a-local"
        local.mkdir()
        events = local / "loop_events.jsonl"
        events.write_text('{"event": "tick"}\n')
        os.utime(events, (PAST, PAST))

        result = sync.sync_once(config("win-a", clones["win-a"], [{"key": "kinsim_events", "path": str(events)}]))
        self.assertIsNone(result["error"], result)
        self.assertTrue(result["committed"])
        self.assertTrue(result["pushed"])

        changed = sync.pull_and_restore(clones["hub"])
        landed = [path for path in changed if path.startswith("hosts/win-a/") and path.endswith("loop_events.jsonl")]
        self.assertEqual(len(landed), 1, changed)
        hub_file = clones["hub"] / landed[0]
        self.assertEqual(hub_file.read_text(), '{"event": "tick"}\n')
        self.assertAlmostEqual(hub_file.stat().st_mtime, PAST, delta=1.0)

        manifest = json.loads((clones["hub"] / "hosts/win-a/sources.json").read_text())
        self.assertEqual((clones["hub"] / "hosts/win-a" / manifest["kinsim_events"]).resolve(), hub_file.resolve())
        self.assertTrue((clones["hub"] / "hosts/win-a/host.json").is_file())

    def test_a_machine_only_ever_commits_its_own_folder(self) -> None:
        from vibetracks.remote import sync

        origin, clones = make_share(self.tmp, "win-a")
        status = self.tmp / "status.json"
        status.write_text("{}")
        (clones["win-a"] / "stray.txt").write_text("not mine to share")
        (clones["win-a"] / "hosts" / "win-b").mkdir(parents=True)
        (clones["win-a"] / "hosts" / "win-b" / "host.json").write_text("{}")

        result = sync.sync_once(config("win-a", clones["win-a"], [{"key": "kinsim_status", "path": str(status)}]))
        self.assertIsNone(result["error"], result)

        tracked = git(origin, "ls-tree", "-r", "--name-only", "HEAD").split()
        self.assertIn("README.md", tracked)
        foreign = [path for path in tracked if path != "README.md" and not path.startswith("hosts/win-a/")]
        self.assertEqual(foreign, [])


class SessionHookAcceptance(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="vt-hook-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)

    def test_records_the_remote_control_link_and_never_fails_the_hook(self) -> None:
        from vibetracks.remote import session_hook

        stdin = json.dumps({"session_id": "6f0c2d1e-aaaa-bbbb-cccc-000000000001", "cwd": "/home/bam/bam_ws",
                            "hook_event_name": "UserPromptSubmit"})
        env = {"CLAUDE_CODE_BRIDGE_SESSION_ID": "session_01TestBridge", "CLAUDE_CONFIG_DIR": "/home/bam/.claude-bam"}
        code = session_hook.main(["--share", str(self.tmp), "--host", "win-a", "--track", "kinsim"], stdin, env)
        self.assertEqual(code, 0)
        card = json.loads((self.tmp / "hosts/win-a/sessions/6f0c2d1e-aaaa-bbbb-cccc-000000000001.json").read_text())
        self.assertEqual(card["url"], "https://claude.ai/code/session_01TestBridge")
        self.assertEqual(card["host"], "win-a")
        self.assertEqual(card["track"], "kinsim")

        no_link = json.dumps({"session_id": "6f0c2d1e-aaaa-bbbb-cccc-000000000002", "cwd": "/x",
                              "hook_event_name": "Stop"})
        self.assertEqual(session_hook.main(["--share", str(self.tmp), "--host", "win-a"], no_link, {}), 0)
        card = json.loads((self.tmp / "hosts/win-a/sessions/6f0c2d1e-aaaa-bbbb-cccc-000000000002.json").read_text())
        self.assertIsNone(card["url"])

        self.assertEqual(session_hook.main(["--share", str(self.tmp), "--host", "win-a"], "not json", {}), 0)


if __name__ == "__main__":
    unittest.main()
