"""A chat that ``vt brief`` bound to a track counts on that track, whatever started it (lane H, 2026-11-25).

Reported by the Agent Activity Agent: a headless ``claude -p`` chat (entrypoint ``sdk-cli``) ran ``vt brief
pick-place-r1`` and ``vt claim pick-place-r1``, its transcript kept moving, and the track still read
``sessions: {live: 0, working: 0}``. Measured on the workstation the same day:

- the adapter saw the chat fine: its session file proved the process alive, its sid was in the live file's ``open``
  list, and the bundle had it live and working, on ``bam-robotics`` by the ``repos`` catch-all;
- its ``vt brief`` never bound it: stderr said "this is a subagent session ... no bind spooled". Claude Code (2.1.3xx)
  now sets ``CLAUDE_CODE_CHILD_SESSION=1`` in EVERY Bash shell it opens, top-level chats included (a desktop chat's
  own ``env`` shows it), so the C-13 rule "the flag means a subagent" refused every bind on this host: one bind event
  reached the log between Nov 12 and Nov 25.

The rule now: the flag alone is no subagent. ``session-env`` says ``child`` only when one of this session's subagents
is running a command now (its transcript ends in a tool call with no result yet) and the shell can't be shown to be
the parent's own (the parent has no command running, or the running shell's command is the subagent's).
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_core_brief import _machine  # noqa: E402
from vt_adapters.claude_code import reader  # noqa: E402
from vt_adapters.claude_code.cli import session_env  # noqa: E402

PARENT = "aaaaaaaa-0000-4000-8000-0000000000a1"
AGENT_ID = "a0123456789abcdef"


def _ts(when: float) -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(when)) + f".{int(when * 1000) % 1000:03d}Z"


def _rows(native: str, *, start: float, entrypoint: str = "sdk-cli", cwd: str = "/scratch/repo",
          pending: dict | None = None, sidechain: bool = False, agent_id: str | None = None) -> list[dict]:
    """A transcript as Claude Code writes one: a prompt, a finished tool call, and ``pending`` (a tool call with no
    result yet: the command running now), or a closing answer when ``pending`` is None."""

    base = {"isSidechain": sidechain, "userType": "external", "entrypoint": entrypoint, "cwd": cwd,
            "sessionId": native, "version": "2.1.330", "gitBranch": "main"}
    if agent_id:
        base["agentId"] = agent_id

    def tool(n: int, name: str, tool_input: dict) -> dict:
        return {**base, "type": "assistant", "uuid": f"u-{n}", "timestamp": _ts(start + n),
                "message": {"model": "claude-opus-5-5", "id": f"msg_{n}", "type": "message", "role": "assistant",
                            "content": [{"type": "tool_use", "id": f"toolu_{native[:8]}_{n}", "name": name,
                                         "input": tool_input}], "stop_reason": "tool_use"}}

    rows = [{**base, "type": "user", "uuid": "u-0", "timestamp": _ts(start), "promptId": "p-1",
             "message": {"role": "user", "content": "Work the track."}},
            tool(1, "Bash", {"command": "git status"}),
            {**base, "type": "user", "uuid": "u-2", "timestamp": _ts(start + 2), "promptId": "p-1",
             "message": {"role": "user", "content": [{"type": "tool_result", "tool_use_id": f"toolu_{native[:8]}_1",
                                                      "content": "clean"}]}}]
    if pending is not None:
        rows.append(tool(3, pending.pop("name", "Bash"), pending))
    else:
        rows.append({**base, "type": "assistant", "uuid": "u-3", "timestamp": _ts(start + 3),
                     "message": {"model": "claude-opus-5-5", "id": "msg_3", "type": "message", "role": "assistant",
                                 "content": [{"type": "text", "text": "done"}], "stop_reason": "end_turn"}})
    return rows


def _write(path: Path, rows: list[dict], mtime: float | None = None) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
    if mtime is not None:
        os.utime(path, (mtime, mtime))
    return path


def _home(root: Path, native: str = PARENT, *, top_pending: dict | None = None, sub_pending: dict | None = None,
          sub_age_s: float = 5.0, entrypoint: str = "sdk-cli") -> Path:
    """``<root>/.claude-x``: one session's transcript, and a subagent of it when ``sub_pending`` is given."""

    home = root / ".claude-x"
    (home / "sessions").mkdir(parents=True, exist_ok=True)
    now = time.time()
    project = home / "projects" / "-scratch-repo"
    _write(project / f"{native}.jsonl", _rows(native, start=now - 60, entrypoint=entrypoint, pending=top_pending))
    if sub_pending is not None:
        _write(project / native / "subagents" / f"agent-{AGENT_ID}.jsonl",
               _rows(native, start=now - 30, entrypoint=entrypoint, pending=sub_pending, sidechain=True,
                     agent_id=AGENT_ID), mtime=now - sub_age_s)
    return home


def _proc(root: Path, chain: list[tuple[int, str]]) -> Path:
    """A fake /proc: ``chain`` is [(pid, argv joined by NUL)] from this process up; each one's parent is the next."""

    proc = root / "proc"
    for index, (pid, argv) in enumerate(chain):
        parent = chain[index + 1][0] if index + 1 < len(chain) else 1
        folder = proc / str(pid)
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "stat").write_text(f"{pid} (proc {pid}) S {parent} 1 1 0 -1 0 0 0 0 0 0 0 0 20 0 1 0 5000{pid} 0 0\n")
        (folder / "cmdline").write_bytes(argv.encode("utf-8") + b"\0")
    return proc


def _shell(command: str) -> str:
    """The argv of Claude Code's Bash tool shell for ``command``, as measured on 2.1.3xx (``bash -c`` with the command
    single-quoted inside an ``eval``)."""

    quoted = command.replace("'", "'\"'\"'")
    return "\0".join(["/bin/bash", "-c", f"source /home/x/.claude/shell-snapshots/snapshot.sh 2>/dev/null || true && "
                                         f"eval '{quoted}' < /dev/null && pwd -P >| /tmp/claude-cwd"])


class SessionEnvChildTest(unittest.TestCase):
    """The adapter's ``session-env``: ``child`` only on evidence that a subagent, not the chat itself, is running."""

    def setUp(self) -> None:
        temporary = tempfile.TemporaryDirectory(prefix="vt-laneH-")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)

    def env(self, home: Path, **extra: str) -> dict:
        return {"CLAUDE_CODE_SESSION_ID": PARENT, "CLAUDE_CODE_CHILD_SESSION": "1", "CLAUDE_CONFIG_DIR": str(home),
                "CLAUDE_PID": "50", **extra}

    def ask(self, home: Path, chain: list[tuple[int, str]] | None = None, **extra: str) -> dict:
        proc = _proc(self.root, chain) if chain else self.root / "no-proc"
        return session_env(self.env(home, **extra), proc_root=proc, pid=chain[0][0] if chain else 300)

    def test_a_headless_chat_with_the_flag_and_no_subagent_is_no_child(self) -> None:
        # the reported case: claude -p (sdk-cli), its own Bash shell, CLAUDE_CODE_CHILD_SESSION=1 set by Claude Code
        home = _home(self.root, top_pending={"command": "vt brief pick-place-r1"})
        info = self.ask(home, CLAUDE_CODE_ENTRYPOINT="sdk-cli")
        self.assertEqual(info["sid"], f"claude-code:{PARENT}")
        self.assertNotIn("child", info)

    def test_a_desktop_chat_with_the_flag_and_no_subagent_is_no_child(self) -> None:
        home = _home(self.root, top_pending={"command": "vt brief t-claim"}, entrypoint="claude-desktop")
        self.assertNotIn("child", self.ask(home, CLAUDE_CODE_ENTRYPOINT="claude-desktop"))

    def test_a_subagent_running_a_command_under_a_waiting_parent_is_a_child(self) -> None:
        # C-13 stays true: the parent waits on its Agent call, the subagent's Bash runs vt brief
        home = _home(self.root, top_pending={"name": "Agent", "prompt": "build lane B", "description": "lane B"},
                     sub_pending={"command": "vt brief t-lane"})
        self.assertIs(self.ask(home)["child"], True)

    def test_when_both_run_a_command_the_shell_says_whose_it_is(self) -> None:
        home = _home(self.root, top_pending={"command": "cd /scratch/repo && vt brief t-claim 2>&1 | head -80"},
                     sub_pending={"command": "python3 -m pytest -q 'tests/test it.py'"})
        adapter = (300, "\0".join([sys.executable, "-m", "vt_adapters.claude_code", "session-env"]))
        vt = (200, "\0".join([sys.executable, "-m", "vibetracks", "brief", "t-claim"]))
        claude = (50, "\0".join(["/home/x/.local/bin/claude", "-p"]))
        parents = self.ask(home, [adapter, vt, (100, _shell("cd /scratch/repo && vt brief t-claim 2>&1 | head -80")),
                                  claude])
        self.assertNotIn("child", parents, "the running shell is the parent's own command")
        lanes = self.ask(home, [adapter, vt, (100, _shell("python3 -m pytest -q 'tests/test it.py'")), claude])
        self.assertIs(lanes["child"], True, "the running shell is the subagent's command (quotes and all)")
        self.assertIs(self.ask(home)["child"], True, "no /proc to tell them apart: never rebind the parent")

    def test_an_old_subagent_is_not_running(self) -> None:
        home = _home(self.root, top_pending={"command": "vt brief t-claim"}, sub_pending={"command": "sleep 1"},
                     sub_age_s=3 * 3600)
        self.assertNotIn("child", self.ask(home))

    def test_a_subagent_with_no_command_running_is_not_this_shell(self) -> None:
        home = _home(self.root, top_pending={"command": "vt brief t-claim"}, sub_pending=None)
        _write(home / "projects" / "-scratch-repo" / PARENT / "subagents" / f"agent-{AGENT_ID}.jsonl",
               _rows(PARENT, start=time.time() - 30, sidechain=True, agent_id=AGENT_ID))
        self.assertNotIn("child", self.ask(home))

    def test_without_the_flag_nothing_is_read_and_nothing_is_a_child(self) -> None:
        home = _home(self.root, top_pending={"name": "Agent", "prompt": "x", "description": "x"},
                     sub_pending={"command": "vt brief t-lane"})
        env = self.env(home)
        env.pop("CLAUDE_CODE_CHILD_SESSION")
        self.assertNotIn("child", session_env(env, proc_root=self.root / "no-proc", pid=300))

    def test_the_cli_mode_reads_its_proc_root(self) -> None:
        home = _home(self.root, top_pending={"command": "vt brief t-claim"})
        env = {k: v for k, v in os.environ.items() if not k.startswith(("CLAUDE", "VT_"))}
        env.update(self.env(home), PYTHONPATH=str(Path(__file__).resolve().parents[1]))
        done = subprocess.run([sys.executable, "-m", "vt_adapters.claude_code", "session-env", "--proc-root",
                               str(self.root / "no-proc")], env=env, capture_output=True, text=True, timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertNotIn("child", json.loads(done.stdout))


@unittest.skipUnless(Path("/proc/self/stat").is_file(), "the live proof reads /proc (Linux)")
class HeadlessBriefEndToEndTest(unittest.TestCase):
    """``vt brief`` inside a headless chat -> its bind -> ``vt ingest`` (the real adapter over a scratch Claude home)
    -> ``vt state``: the bound track counts the chat live and working; an ended chat bound the same way does not."""

    NATIVE = "bbbbbbbb-0000-4000-8000-0000000000b1"

    def setUp(self) -> None:
        self.base = Path(tempfile.mkdtemp(prefix="vt-laneH-e2e-")).resolve()
        self.addCleanup(shutil.rmtree, self.base, True)
        self.env, self.local = _machine(self.base)
        self.claude = Path(self.env["HOME"]) / ".claude-headless"
        (self.claude / "sessions").mkdir(parents=True)
        self.transcript = self.claude / "projects" / "-scratch-repo" / f"{self.NATIVE}.jsonl"

    def vt(self, *args: str, env: dict | None = None) -> subprocess.CompletedProcess:
        done = subprocess.run([sys.executable, "-m", "vibetracks", *args], env=env or self.env, cwd=str(self.base),
                              capture_output=True, text=True, timeout=300)
        self.assertEqual(done.returncode, 0, f"vt {' '.join(args)}: {done.stderr[-2000:]}")
        return done

    def live_process(self) -> subprocess.Popen:
        sleeper = subprocess.Popen(["sleep", "600"])
        self.addCleanup(sleeper.wait)
        self.addCleanup(sleeper.kill)
        started = time.time() - 120
        (self.claude / "sessions" / f"{sleeper.pid}.json").write_text(json.dumps({
            "pid": sleeper.pid, "sessionId": self.NATIVE, "cwd": "/scratch/repo", "startedAt": int(started * 1000),
            "procStart": reader.proc_start(sleeper.pid), "version": "2.1.330", "kind": "interactive",
            "entrypoint": "sdk-cli", "pidDomain": reader.my_pid_domain(), "status": "busy",
            "updatedAt": int(started * 1000), "statusUpdatedAt": int(started * 1000)}))
        return sleeper

    def brief_inside_the_chat(self) -> subprocess.CompletedProcess:
        inside = dict(self.env, CLAUDE_CODE_SESSION_ID=self.NATIVE, CLAUDE_CODE_CHILD_SESSION="1", CLAUDECODE="1",
                      CLAUDE_CODE_ENTRYPOINT="sdk-cli", CLAUDE_CONFIG_DIR=str(self.claude))
        done = self.vt("brief", "t-claim", env=inside)
        self.assertNotIn("subagent", done.stderr)
        return done

    def state_of(self, track: str) -> tuple[dict, dict]:
        self.vt("ingest", "--once", "--flush")
        out = self.base / "bundle"
        self.vt("state", "--out", str(out))
        row = next(t for t in json.loads((out / "state.json").read_text())["tracks"] if t["id"] == track)
        detail = json.loads((out / "tracks" / f"{track}.json").read_text())
        mine = [s for s in detail.get("sessions") or [] if s.get("sid") == f"claude-code:{self.NATIVE}"]
        return row, (mine[0] if mine else {})

    def test_a_headless_chat_bound_by_brief_is_live_and_working(self) -> None:
        self.live_process()
        now = time.time()
        _write(self.transcript, _rows(self.NATIVE, start=now - 90, pending={"command": "vt brief t-claim"}))
        self.brief_inside_the_chat()
        row, session = self.state_of("t-claim")
        self.assertEqual(session.get("join", {}).get("by"), "bind:agent", session)
        self.assertEqual(session.get("kind"), "headless", session)
        self.assertIs(session.get("live"), True, session)
        self.assertEqual((row["sessions"]["live"], row["sessions"]["working"]), (1, 1), row["sessions"])

    def test_a_brief_whose_reader_closed_the_pipe_still_binds(self) -> None:
        # `vt brief x | head -40`: the reader may be gone before the brief is written; the bind is spooled first
        _write(self.transcript, _rows(self.NATIVE, start=time.time() - 90, pending={"command": "vt brief t-claim"}))
        inside = dict(self.env, CLAUDE_CODE_SESSION_ID=self.NATIVE, CLAUDE_CODE_CHILD_SESSION="1",
                      CLAUDE_CONFIG_DIR=str(self.claude))
        read_end, write_end = os.pipe()
        os.close(read_end)
        try:
            subprocess.run([sys.executable, "-m", "vibetracks", "brief", "t-claim", "--full"], env=inside,
                           cwd=str(self.base), stdout=write_end, stderr=subprocess.DEVNULL, timeout=300)
        finally:
            os.close(write_end)
        spooled = [json.loads(line) for path in (self.local / "spool").glob("*.jsonl")
                   for line in path.read_text().splitlines()]
        self.assertEqual([(b["sid"], b["track"]) for b in spooled if b.get("type") == "bind"],
                         [(f"claude-code:{self.NATIVE}", "t-claim")])

    def test_a_stale_bound_chat_is_neither_live_nor_working(self) -> None:
        # the same bind, but the chat ended three hours ago (no session file: Claude Code deletes it on exit)
        old = time.time() - 3 * 3600
        _write(self.transcript, _rows(self.NATIVE, start=old), mtime=old + 10)
        self.brief_inside_the_chat()
        row, session = self.state_of("t-claim")
        self.assertEqual(session.get("join", {}).get("by"), "bind:agent", "it joins the track it bound")
        self.assertIs(session.get("live"), False, session)
        self.assertEqual((row["sessions"]["live"], row["sessions"]["working"]), (0, 0), row["sessions"])


if __name__ == "__main__":
    unittest.main()
