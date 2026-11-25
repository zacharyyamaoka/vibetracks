"""Core lane D (PEP 0011 §1, §3, §7, §8): the machine id, config.toml, vt init, the spaces, vt ingest, vt tick.

Every test runs in a throwaway HOME and VT_HOME, so nothing here reads or writes this machine's real
``~/.folder-sync``, ``~/.vibetracks`` or spaces.
"""

from __future__ import annotations

import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import textwrap
import threading
import time
import types
import unittest
from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

from vibetracks.core import check, config as cfg, ingest, init as vt_init, schema, service, space

try:
    from .executables import script
except ImportError:  # imported as a top-level module by a sibling (tests/test_release_channels.py does)
    from executables import script

REPO = Path(__file__).resolve().parents[1]
T0 = datetime(2026, 10, 20, 12, 0, 0, tzinfo=timezone.utc)


def ts(when: datetime) -> str:
    return when.strftime("%Y-%m-%dT%H:%M:%SZ")


def git(cwd: Path, *args: str) -> str:
    done = subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", "-C", str(cwd), *args],
                          capture_output=True, text=True, check=True)
    return done.stdout.strip()


def event(host: str, kind: str, when: datetime, sid: str = "fake:s1", key: str | None = None, **extra) -> dict:
    line = {"schema": "vt-event/1", "id": key or f"{kind}-{sid}-{when.timestamp():.0f}".replace(":", "-").replace(".", "-"),
            "ts": ts(when), "host": host, "src": "fake/log", "sid": sid, "type": kind}
    if kind == "session.start":
        line.update(agent="fake", kind="interactive")
    if kind == "beat":
        line.update(t0=ts(when - timedelta(minutes=1)), t1=ts(when), n=1)
    if kind == "ask.open":
        line.update(ask="a1", kind="permission", label="run tests")
    return {**line, **extra}


def record(track: str, when: datetime, key: str, **extra) -> dict:
    return {"schema": "vt-record/1", "id": key, "ts": ts(when), "type": "claim", "track": track, "kind": "note",
            "text": "a note", "by": {"person": "owner@example.com"}, **extra}


class Machine:
    """A fake machine: its own HOME (so its own ~/.folder-sync/host.json) and VT_HOME."""

    def __init__(self, base: Path, name: str) -> None:
        self.home = base / name
        self.home.mkdir(parents=True, exist_ok=True)
        self.tmp = self.home / "tmp"
        self.tmp.mkdir(exist_ok=True)
        # WHY TMPDIR too: ingest drains <tempdir>/vt-spool-<user> (the sandboxed sessions' fallback spool), so a fake
        # machine that kept the real temp dir drained a real session's spool file (fix round C-16).
        self.env = {"HOME": str(self.home), "VT_HOME": str(self.home / ".vibetracks"), "USERPROFILE": str(self.home),
                    "TMPDIR": str(self.tmp), "TEMP": str(self.tmp), "TMP": str(self.tmp)}

    def __enter__(self) -> "Machine":
        self.patch = mock.patch.dict(os.environ, self.env)
        self.patch.start()
        os.environ.pop("VT_SPOOL", None)
        os.environ.pop("VIBETRACKS_WORKSPACE", None)
        # WHY: a fake machine is not inside this process's agent session, and its adapters (the bundled ones too,
        # C-14) must read its own HOME, never the agent homes the real environment names (CLAUDE_CONFIG_DIR, ...)
        for var in [k for k in os.environ if k.startswith(("CLAUDE", "CODEX", "VT_CLAUDE", "VIBETRACKS_CODEX",
                                                           "AI_AGENT"))]:
            os.environ.pop(var)
        self._tempdir = tempfile.tempdir
        tempfile.tempdir = str(self.tmp)          # gettempdir() caches; reset it to the sandbox, restored on exit
        return self

    def __exit__(self, *exc) -> None:
        tempfile.tempdir = self._tempdir
        self.patch.stop()

    @property
    def host(self) -> str:
        return cfg.load_host(self.home / ".folder-sync" / "host.json")["id"]

    def init(self, **kwargs) -> dict:
        kwargs.setdefault("person", "owner@example.com")
        kwargs.setdefault("no_scan", True)
        return vt_init.init(**kwargs)


class TempCase(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="vt-laneD-")).resolve()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.addCleanup(ingest.DayLog._cache.clear)


# ------------------------------------------------------------------------------------------------ the machine id


class HostFileTest(TempCase):
    def test_minted_in_folder_sync_format_and_never_reminted(self) -> None:
        path = self.tmp / ".folder-sync" / "host.json"
        host, minted = cfg.ensure_host(path)
        self.assertTrue(minted)
        raw = path.read_bytes()
        # Go's json.MarshalIndent(h, "", "  ") + "\n", fields in host.go's struct order
        self.assertEqual(raw, ('{\n  "schema": "folder-sync-host/1",\n  "id": "%s",\n  "name": "%s",\n'
                               '  "created_at": "%s"\n}\n' % (host["id"], host["name"], host["created_at"])).encode())
        self.assertRegex(host["id"], cfg.HOST_ID)
        self.assertRegex(host["created_at"], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")
        if os.name != "nt":  # WHY: Windows has no POSIX mode bits (the profile folder's ACL keeps it private there)
            self.assertEqual(path.parent.stat().st_mode & 0o777, 0o700)
        again, minted_again = cfg.ensure_host(path)
        self.assertFalse(minted_again)
        self.assertEqual(again["id"], host["id"])
        self.assertEqual(path.read_bytes(), raw, "an existing host.json is never rewritten")
        self.assertEqual([p.name for p in path.parent.iterdir()], ["host.json"], "the temp file is removed")

    def test_a_corrupt_file_is_an_error_not_a_new_id(self) -> None:
        path = self.tmp / "host.json"
        path.write_text('{"id": "not-a-uuid"}')
        with self.assertRaises(cfg.ConfigError):
            cfg.ensure_host(path)
        self.assertEqual(path.read_text(), '{"id": "not-a-uuid"}')

    def test_go_escapes(self) -> None:
        text = cfg.encode_host({"schema": "s", "id": "i", "name": "a<b>&c\u2028é", "created_at": "t"}).decode()
        self.assertIn('"a\\u003cb\\u003e\\u0026c\\u2028é"', text)


# ------------------------------------------------------------------------------------------------ config.toml + init


class ConfigTest(TempCase):
    def test_render_reads_back_and_keeps_unknown_keys(self) -> None:
        text = textwrap.dedent('''\
            # my header
            person = "owner@example.com"
            home = "home"
            extra = [1, 2]

            [spaces.home]
            path = "/x/home"
            writer = "b55e9683-7854-4121-a56a-9bae7c3ab1da"

            [repos]
            "github.com/o/n" = "/x/n"

            [ingest]
            spools = ["/x/s"]
            ''')
        path = self.tmp / "config.toml"
        path.write_text(text)
        loaded = cfg.read_config(path)
        self.assertEqual(cfg.render_config(loaded.data, loaded.header), text)
        self.assertFalse(cfg.write_config(loaded), "unchanged content is never rewritten")
        loaded.set_space("work", Path("/x/work"), "0f1e2d3c-4b5a-4968-8776-5a4b3c2d1e0f")
        self.assertTrue(cfg.write_config(loaded))
        self.assertEqual(cfg.read_config(path).spaces["work"].writer, "0f1e2d3c-4b5a-4968-8776-5a4b3c2d1e0f")
        self.assertEqual(cfg.read_config(path).data["extra"], [1, 2])

    def test_resolve_space_order(self) -> None:
        with Machine(self.tmp, "m") as machine:
            with self.assertRaises(cfg.ConfigError):
                cfg.resolve_space()
            machine.init()
            self.assertEqual(cfg.resolve_space(), machine.home / "vt" / "home")
            self.assertEqual(cfg.resolve_space("home"), machine.home / "vt" / "home")
            self.assertEqual(cfg.resolve_space(self.tmp / "elsewhere"), self.tmp / "elsewhere")
            other = self.tmp / "other-vt-home"
            other.mkdir()
            # WHY json.dumps: a TOML basic string is JSON's, so a Windows path's backslashes are escaped, not read as \U
            (other / "config.toml").write_text(f'home = "w"\n[spaces.w]\npath = {json.dumps(str(self.tmp / "w"))}\n')
            with mock.patch.dict(os.environ, {"VT_HOME": str(other)}):
                self.assertEqual(cfg.resolve_space(), self.tmp / "w", "$VT_HOME/config.toml wins over ~/.vibetracks")

    def test_legacy_workspace(self) -> None:
        with mock.patch.dict(os.environ, {"VIBETRACKS_WORKSPACE": str(self.tmp)}):
            self.assertEqual(cfg.legacy_workspace(), self.tmp)
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("VIBETRACKS_WORKSPACE", None)
            self.assertEqual(cfg.legacy_workspace(), REPO / "workspace")

    def test_no_workspace_default_is_computed_from_a_modules_own_place(self) -> None:
        hits = []
        for path in (REPO / "vibetracks").rglob("*.py"):
            text = path.read_text(encoding="utf-8")
            if 'parents[2] / "workspace"' in text and path.name != "config.py":
                hits.append(str(path.relative_to(REPO)))
        self.assertEqual(hits, [], "one data-path resolver: vibetracks/core/config.py")
        api = (REPO / "vibetracks" / "home" / "api.py").read_text(encoding="utf-8")
        self.assertNotIn("FONT_DIRS =", api, "no literal font folders: config.font_dirs() lists them")
        self.assertNotIn(str(Path.home()) + "/", api, "no path into this machine's home")


class InitTest(TempCase):
    def test_init_is_idempotent_and_writes_a_valid_space(self) -> None:
        with Machine(self.tmp, "m") as machine:
            first = machine.init()
            self.assertTrue(first["host_minted"])
            config_bytes = (machine.home / ".vibetracks" / "config.toml").read_bytes()
            root = machine.home / "vt" / "home"
            space_yaml = (root / "space.yaml").read_bytes()
            second = machine.init()
            self.assertFalse(second["host_minted"])
            self.assertEqual(second["changes"], [])
            self.assertEqual((machine.home / ".vibetracks" / "config.toml").read_bytes(), config_bytes)
            self.assertEqual((root / "space.yaml").read_bytes(), space_yaml)
            config = cfg.read_config()
            self.assertEqual(config.person, "owner@example.com")
            self.assertEqual(config.home, "home")
            self.assertEqual(config.spaces["home"].writer, machine.host, "the first machine pins itself as writer")
            self.assertEqual(check.main([str(root), "--strict"]), 0, "vt check --strict passes on the new space")

    def test_repos_from_remotes_by_realpath(self) -> None:
        with Machine(self.tmp, "m") as machine:
            code = self.tmp / "code"
            (code / "alpha").mkdir(parents=True)
            git(code / "alpha", "init", "-q", "-b", "main")
            git(code / "alpha", "remote", "add", "origin", "git@github.com:Example/alpha.git")
            (code / "beta").mkdir()
            git(code / "beta", "init", "-q", "-b", "main")
            (code / "beta" / "f").write_text("x")
            git(code / "beta", "add", "f")
            git(code / "beta", "commit", "-q", "-m", "x")
            git(code / "beta", "worktree", "add", "-q", "--detach", str(code / "beta-lane"))
            os.symlink(code / "beta", code / "beta-link")
            result = machine.init(no_scan=False, scan=[str(code)])
            repos = cfg.read_config().repos
            self.assertEqual(repos["github.com/Example/alpha"], (code / "alpha").resolve())
            self.assertEqual(repos["local/beta"], (code / "beta").resolve(),
                             "a worktree and a symlink give the main checkout's id")
            self.assertEqual(len(repos), 2, repos)
            self.assertEqual(result["repos"], 2)
            before = (machine.home / ".vibetracks" / "config.toml").read_bytes()
            machine.init(no_scan=False, scan=[str(code)])
            self.assertEqual((machine.home / ".vibetracks" / "config.toml").read_bytes(), before)

    def test_the_cli_routes_init_by_its_flags(self) -> None:
        with Machine(self.tmp, "m") as machine:
            out = io.StringIO()
            with redirect_stdout(out), self.assertRaises(SystemExit) as done:
                from vibetracks.cli import main  # noqa: PLC0415

                main(["init", "--person", "owner@example.com", "--no-scan"])
            self.assertEqual(done.exception.code, 0)
            self.assertIn("home space home", out.getvalue())
            self.assertTrue((machine.home / ".folder-sync" / "host.json").is_file())

    def test_doctor_names_what_is_missing(self) -> None:
        with Machine(self.tmp, "m") as machine:
            rows = vt_init.doctor()
            self.assertEqual([r["level"] for r in rows if r["what"] == "machine"], ["fail"])
            machine.init()
            # no adapter at all: none on PATH and none bundled beside the package (C-14's fallback off)
            with mock.patch.dict(os.environ, {"PATH": str(self.tmp / "empty")}), mock.patch.object(ingest, "BUNDLED", {}):
                rows = {r["what"]: r for r in vt_init.doctor()}
            self.assertEqual(rows["machine"]["level"], "ok")
            self.assertIn("not synced", rows["space home"]["text"])
            self.assertIn("no vt-adapter-*", rows["adapters"]["text"])
            # from a checkout with nothing on PATH, the bundled adapters are found and asked (python -m)
            with mock.patch.dict(os.environ, {"PATH": str(self.tmp / "empty")}):
                rows = {r["what"]: r for r in vt_init.doctor()}
            self.assertEqual({"adapter claude-code", "adapter codex"} - set(rows), set())


# ------------------------------------------------------------------------------------------------ ingest


class IngestTest(TempCase):
    def setUp(self) -> None:
        super().setUp()
        self.machine = Machine(self.tmp, "m").__enter__()
        self.addCleanup(self.machine.__exit__)
        self.machine.init()
        self.host = self.machine.host
        self.root = self.machine.home / "vt" / "home"
        self.local = self.machine.home / ".vibetracks"

    def day(self, kind: str = "events", day: str = "2026-10-20") -> Path:
        return self.root / kind / self.host / f"{day}.jsonl"

    def lines(self, path: Path) -> list[dict]:
        return [json.loads(l) for l in path.read_text().splitlines() if l.strip()] if path.exists() else []

    def test_spool_to_log_then_batched_flush(self) -> None:
        ingest.spool([event(self.host, "session.start", T0), event(self.host, "beat", T0 + timedelta(minutes=1))],
                     now=T0)
        first = ingest.run_once(now=T0, poll=False)
        self.assertEqual(first.spooled_events, 2)
        self.assertEqual(first.flushed, 2, "the first pass flushes")
        self.assertEqual([l["type"] for l in self.lines(self.day())], ["session.start", "beat"])
        self.assertEqual(list((self.local / "spool").glob("*.jsonl")), [], "a drained spool file is deleted")
        # 10 s later: an ordinary beat waits for the minute
        ingest.spool([event(self.host, "beat", T0 + timedelta(minutes=2))], now=T0)
        second = ingest.run_once(now=T0 + timedelta(seconds=10), poll=False)
        self.assertEqual((second.pending_added, second.flushed), (1, 0))
        self.assertEqual(len(self.lines(self.local / "pending.jsonl")), 1, "it is in pending.jsonl for local views")
        # an ask goes out on the next poll
        ingest.spool([event(self.host, "ask.open", T0 + timedelta(minutes=3))], now=T0)
        third = ingest.run_once(now=T0 + timedelta(seconds=20), poll=False)
        self.assertEqual(third.flushed, 2)
        self.assertEqual(self.lines(self.local / "pending.jsonl"), [])
        # and the minute rule flushes the rest
        ingest.spool([event(self.host, "beat", T0 + timedelta(minutes=4))], now=T0)
        self.assertEqual(ingest.run_once(now=T0 + timedelta(seconds=50), poll=False).flushed, 0)
        self.assertEqual(ingest.run_once(now=T0 + timedelta(seconds=81), poll=False).flushed, 1)
        self.assertEqual(check.main([str(self.root), "--strict", "--now", ts(T0 + timedelta(hours=1))]), 0)

    def test_records_go_to_the_space_of_their_track(self) -> None:
        work = self.tmp / "work"
        config = cfg.read_config()
        config.set_space("work", work, self.host)
        cfg.write_config(config)
        (work / "tracks").mkdir(parents=True)
        (work / "tracks" / "arm.md").write_text("---\nvibe-track: 1\nvibe-id: arm\nvibe-title: Arm\n---\n")
        ingest.spool([record("arm", T0, "rec-arm-0001")], now=T0)
        ingest.spool([record("nowhere", T0, "rec-none-0001")], now=T0)
        ingest.spool([record("nowhere", T0, "rec-routed-01")], space="work", now=T0)
        result = ingest.run_once(now=T0, poll=False)
        self.assertEqual(result.records_written, 3)
        work_ids = [l["id"] for l in self.lines(work / "records" / self.host / "2026-10-20.jsonl")]
        home_ids = [l["id"] for l in self.lines(self.day("records"))]
        self.assertEqual(sorted(work_ids), ["rec-arm-0001", "rec-routed-01"])
        self.assertEqual(home_ids, ["rec-none-0001"])
        self.assertNotIn("spool_space", (work / "records" / self.host / "2026-10-20.jsonl").read_text())

    def test_a_kill_between_append_and_delete_adds_no_line_on_the_next_drain(self) -> None:
        path = ingest.spool([event(self.host, "session.start", T0), record("x", T0, "rec-kill-0001")], now=T0)
        script = textwrap.dedent(f'''
            import os, sys
            from datetime import datetime, timezone
            from vibetracks.core import ingest
            ingest._after_append = lambda path: os._exit(9)
            ingest.run_once(now=datetime(2026, 10, 20, 12, 0, tzinfo=timezone.utc), poll=False)
            ''')
        env = {**os.environ, "PYTHONPATH": str(REPO), "PYTHONDONTWRITEBYTECODE": "1"}
        done = subprocess.run([sys.executable, "-c", script], env=env, cwd=str(self.tmp), capture_output=True, text=True)
        self.assertEqual(done.returncode, 9, done.stderr)
        self.assertTrue(path.exists(), "killed before the delete: the spool file is still there")
        pending = (self.local / "pending.jsonl").read_bytes()
        records = self.day("records").read_bytes()
        self.assertEqual(len(pending.splitlines()), 1)
        self.assertEqual(len(records.splitlines()), 1)
        ingest.DayLog._cache.clear()
        again = ingest.run_once(now=T0, poll=False)
        self.assertFalse(path.exists(), "the next drain finishes the file")
        self.assertEqual(again.pending_added, 0)
        self.assertEqual(again.records_written, 0)
        self.assertEqual(self.day("records").read_bytes(), records, "0 lines added")
        self.assertEqual(len(self.lines(self.day())), 1, "flushed once, never twice")

    def test_a_stale_lock_file_never_blocks_and_a_live_holder_does(self) -> None:
        (self.local / "ingest.lock").write_text("pid 999999 since 2026-01-01T00:00:00Z\n")
        self.assertIsNotNone(ingest.run_once(now=T0, poll=False), "a lock file nobody holds is just a file")
        holder = subprocess.Popen([sys.executable, "-c", textwrap.dedent(f'''
            import sys, time
            sys.path.insert(0, {str(REPO)!r})
            from vibetracks import oslock
            handle = open({str(self.local / "ingest.lock")!r}, "a+")
            oslock.lock(handle)
            print("held", flush=True)
            time.sleep(30)
            ''')], stdout=subprocess.PIPE, text=True)
        try:
            self.assertEqual(holder.stdout.readline().strip(), "held")
            with self.assertRaises(ingest.Busy):
                ingest.run_once(now=T0, poll=False)
            err = io.StringIO()
            with redirect_stderr(err):
                self.assertEqual(ingest.main(["--once", "--no-adapters"]), ingest.BUSY_EXIT)
            self.assertIn("another vt ingest", err.getvalue())
        finally:
            holder.kill()
            holder.wait()
            holder.stdout.close()
        self.assertIsNotNone(ingest.run_once(now=T0, poll=False), "the kernel released it with the process")

    def test_day_files_roll_and_a_torn_line_stays_one_bad_line(self) -> None:
        folder = self.root / "events" / self.host
        folder.mkdir(parents=True)
        torn = folder / "2026-10-20.jsonl"
        good = json.dumps(event(self.host, "session.start", T0, key="first-line-01"), separators=(",", ":"))
        torn.write_text(good + "\n" + '{"schema": "vt-event/1", "id": "half')
        read = space.read_log(self.root)
        self.assertEqual((len(read.lines), read.torn), (1, 1), "a torn last line is skipped and counted")
        ingest.spool([event(self.host, "beat", T0, key="after-torn-01")], now=T0)
        ingest.run_once(now=T0, poll=False)
        read = space.read_log(self.root)
        self.assertEqual([l["id"] for l in read.lines], ["first-line-01", "after-torn-01"])
        self.assertEqual((read.torn, read.bad), (0, 1), "the torn fragment became one bad line, the new one intact")
        with mock.patch.object(ingest, "ROLL_BYTES", torn.stat().st_size + 10):
            ingest.spool([event(self.host, "beat", T0 + timedelta(minutes=5), key="rolled-line-01")], now=T0)
            ingest.run_once(now=T0 + timedelta(minutes=2), poll=False)
        self.assertTrue((folder / "2026-10-20.1.jsonl").is_file(), "past the size, <date>.1.jsonl")
        self.assertEqual([l["id"] for l in space.read_log(self.root).lines][-1], "rolled-line-01")

    def test_lines_land_in_their_utc_day(self) -> None:
        late = datetime(2026, 10, 20, 23, 59, 30, tzinfo=timezone.utc)
        ingest.spool([event(self.host, "beat", late, key="day-one-0001"),
                      event(self.host, "beat", late + timedelta(minutes=1), key="day-two-0001")], now=late)
        ingest.run_once(now=late + timedelta(minutes=2), poll=False)
        self.assertEqual([l["id"] for l in self.lines(self.day(day="2026-10-20"))], ["day-one-0001"])
        self.assertEqual([l["id"] for l in self.lines(self.day(day="2026-10-21"))], ["day-two-0001"])

    def test_bad_and_foreign_lines_never_reach_the_log(self) -> None:
        folder = self.local / "spool"
        folder.mkdir(parents=True, exist_ok=True)
        other = "0f1e2d3c-4b5a-4968-8776-5a4b3c2d1e0f"
        (folder / "20261020T120000000000Z-1-aaaa.jsonl").write_text(
            json.dumps(event(self.host, "beat", T0, key="good-line-0001")) + "\n"
            + json.dumps(event(other, "beat", T0, key="foreign-0001")) + "\n" + "not json\n")
        result = ingest.run_once(now=T0, poll=False)
        self.assertEqual((result.spooled_events, result.bad_lines, result.bad_files), (1, 2, 1))
        self.assertTrue((folder / "bad" / "20261020T120000000000Z-1-aaaa.jsonl").is_file(), "kept, never deleted")
        self.assertEqual([l["id"] for l in self.lines(self.day())], ["good-line-0001"])

    def test_vt_spool_and_the_temp_fallback_are_drained(self) -> None:
        sandbox = self.tmp / "sandbox-spool"
        with mock.patch.dict(os.environ, {"VT_SPOOL": str(sandbox)}):
            written = ingest.spool([event(self.host, "beat", T0, key="from-vt-spool")], now=T0)
            self.assertEqual(written.parent, sandbox)
            fallback = self.tmp / "tmpdir"
            with mock.patch.object(ingest, "fallback_spool", return_value=fallback):
                fallback.mkdir()
                (fallback / "20261020T120000000000Z-1-bbbb.jsonl").write_text(
                    json.dumps(event(self.host, "beat", T0, key="from-fallback")) + "\n")
                ingest.run_once(now=T0, poll=False)
        self.assertEqual(sorted(l["id"] for l in self.lines(self.day())), ["from-fallback", "from-vt-spool"])

    def test_an_id_minted_at_spool_time_never_changes(self) -> None:
        path = ingest.spool([{"schema": "vt-event/1", "src": "fake/hook", "sid": "fake:s9", "type": "beat",
                              "t0": ts(T0), "t1": ts(T0), "n": 1, "ts": ts(T0)}], now=T0)
        minted = json.loads(path.read_text())["id"]
        ingest.run_once(now=T0, poll=False)
        self.assertEqual([l["id"] for l in self.lines(self.day())], [minted])
        with self.assertRaises(ValueError):
            ingest.spool([{"schema": "vt-event/1", "type": "beat"}])   # a beat with no times is no line

    def test_adapters_on_path_feed_events_and_the_live_file(self) -> None:
        bin_dir = self.tmp / "bin"
        bin_dir.mkdir()
        state = self.tmp / "open.json"
        state.write_text(json.dumps(["fake:s1"]))
        script(bin_dir / "vt-adapter-fake", textwrap.dedent(f'''\
            import json, os, sys
            assert sys.argv[1:] == ["poll"]
            host = os.environ["VT_HOST_ID"]
            line = {json.dumps(json.dumps(event("HOST", "session.start", T0, key="adapter-start")))}
            print(line.replace("HOST", host))
            opened = json.load(open({str(state)!r}))
            print(json.dumps({{"schema": "vt-adapter/1", "name": "fake", "ok": True, "sees_all": True,
                               "open": opened, "unsure": [], "session_env": "FAKE_SESSION"}}))
            '''))
        script(bin_dir / "vt-adapter-broken", "import sys\nprint('boom', file=sys.stderr)\nsys.exit(3)\n")
        with mock.patch.dict(os.environ, {"PATH": str(bin_dir)}):   # only these adapters, never a real one
            first = ingest.run_once(now=T0)
            local_live = json.loads((self.local / "live.json").read_text())
            synced = self.root / "events" / self.host / "live.json"
            self.assertTrue(first.live_copied)
            by_name = {a["name"]: a for a in local_live["adapters"]}
            self.assertEqual(by_name["fake"]["open"], ["fake:s1"])
            self.assertFalse(by_name["broken"]["ok"])
            self.assertIn("exited 3", by_name["broken"]["problem"])
            self.assertEqual(schema.validator("vt-live-1").errors(local_live), [])
            self.assertEqual(json.loads((self.local / "adapters.json").read_text())["fake"]["session_env"],
                             "FAKE_SESSION")
            # 10 s later, nothing changed: the synced copy waits for the minute
            second = ingest.run_once(now=T0 + timedelta(seconds=10))
            self.assertFalse(second.live_copied)
            self.assertEqual(second.pending_added, 0, "a re-emitted line is deduped")
            # an open list changes: copied on this poll
            state.write_text(json.dumps([]))
            third = ingest.run_once(now=T0 + timedelta(seconds=20))
            self.assertTrue(third.live_copied)
            synced_now = {a["name"]: a for a in json.loads(synced.read_text())["adapters"]}
            self.assertEqual(synced_now["fake"]["open"], [])
        self.assertEqual([l["id"] for l in self.lines(self.day())], ["adapter-start"])

    def test_a_failed_append_stays_in_the_spool_and_shows_after_three_passes(self) -> None:
        blocker = self.root / "records"
        blocker.write_text("not a folder")                  # records/<host>/ can't be made: every append fails
        path = ingest.spool([record("x", T0, "rec-retry-0001")], now=T0)
        with mock.patch.dict(os.environ, {"PATH": str(self.tmp / "no-bin")}):
            for attempt in range(3):
                result = ingest.run_once(now=T0 + timedelta(seconds=10 * attempt))
                self.assertTrue(result.failures, "the append failed")
                self.assertTrue(path.exists(), "the spool file stays for the next pass")
            live = json.loads((self.local / "live.json").read_text())
            entry = {a["name"]: a for a in live["adapters"]}["ingest"]
            self.assertFalse(entry["ok"])
            self.assertIn("3 passes failed", entry["problem"])
            self.assertEqual(schema.validator("vt-live-1").errors(live), [])
            blocker.unlink()
            healed = ingest.run_once(now=T0 + timedelta(seconds=40))
        self.assertEqual((healed.failures, healed.records_written), ([], 1))
        self.assertFalse(path.exists())
        self.assertNotIn("ingest", {a["name"] for a in json.loads((self.local / "live.json").read_text())["adapters"]})

    def test_no_poll_never_refreshes_the_live_file(self) -> None:
        ingest.run_once(now=T0, poll=False)
        self.assertFalse((self.local / "live.json").exists())

    # -- an idle pass writes nothing (vt serve passes every 10 s; vibetracks_agent's S1.5 compares HOME by content)

    def steady_adapter(self) -> Path:
        """One adapter that reports the same open session on every poll, with a session_env (adapters.json)."""

        bin_dir = self.tmp / "bin"
        bin_dir.mkdir(exist_ok=True)
        script(bin_dir / "vt-adapter-steady", textwrap.dedent('''\
            import json, sys
            assert sys.argv[1:] == ["poll"]
            print(json.dumps({"schema": "vt-adapter/1", "name": "steady", "ok": True, "sees_all": True,
                              "open": ["steady:s1"], "unsure": [], "session_env": "STEADY_SESSION"}))
            '''))
        return bin_dir

    def home_bytes(self) -> dict[str, str]:
        """Every file under this machine's HOME (but its temp dir), by content, temp files included."""

        out = {}
        for path in sorted(self.machine.home.rglob("*")):
            rel = path.relative_to(self.machine.home)
            if path.is_file() and rel.parts[0] != "tmp":
                out[rel.as_posix()] = hashlib.sha256(path.read_bytes()).hexdigest()
        return out

    def test_an_idle_pass_leaves_home_byte_for_byte(self) -> None:
        with mock.patch.dict(os.environ, {"PATH": str(self.steady_adapter())}):
            ingest.run_once(now=T0)
            ingest.run_once(now=T0 + timedelta(seconds=5))
            before = self.home_bytes()
            for seconds in (10, 20, 30, 40):          # vt serve's cadence: a pass every 10 s, nothing new
                ingest.run_once(now=T0 + timedelta(seconds=5 + seconds))
                after = self.home_bytes()
                changed = sorted(k for k in set(before) | set(after) if before.get(k) != after.get(k))
                self.assertEqual(changed, [], f"an idle pass {5 + seconds} s in rewrote {changed}")

    def test_an_idle_minute_refreshes_the_live_file_and_the_last_pass(self) -> None:
        with mock.patch.dict(os.environ, {"PATH": str(self.steady_adapter())}):
            ingest.run_once(now=T0)
            ingest.run_once(now=T0 + timedelta(seconds=30))
            self.assertEqual(json.loads((self.local / "live.json").read_text())["ts"], ts(T0), "30 s: still the first")
            ingest.run_once(now=T0 + timedelta(seconds=61))
            live = json.loads((self.local / "live.json").read_text())
            self.assertEqual(live["ts"], ts(T0 + timedelta(seconds=61)), "a minute on: fresh again, well inside its ttl")
            self.assertLess(ingest.LIVE_REFRESH_S * 2, live["ttl_s"])
            state = json.loads((self.local / "cursors" / "ingest.json").read_text())
            self.assertEqual(state["last_pass"], ts(T0 + timedelta(seconds=61)))

    def test_a_change_in_the_live_file_is_written_at_once(self) -> None:
        bin_dir = self.steady_adapter()
        with mock.patch.dict(os.environ, {"PATH": str(bin_dir)}):
            ingest.run_once(now=T0)
            script(bin_dir / "vt-adapter-steady", textwrap.dedent('''\
                import json
                print(json.dumps({"schema": "vt-adapter/1", "name": "steady", "ok": True, "sees_all": True,
                                  "open": [], "unsure": []}))
                '''))
            ingest.run_once(now=T0 + timedelta(seconds=10))
        live = json.loads((self.local / "live.json").read_text())
        self.assertEqual((live["ts"], live["adapters"][0]["open"]), (ts(T0 + timedelta(seconds=10)), []))

    def test_the_lock_holder_line_is_one_per_process(self) -> None:
        with mock.patch.object(ingest, "_now", return_value=T0), ingest.ingest_lock(self.local):
            first = (self.local / "ingest.lock").read_text()
        with mock.patch.object(ingest, "_now", return_value=T0 + timedelta(seconds=10)), ingest.ingest_lock(self.local):
            second = (self.local / "ingest.lock").read_text()
        self.assertEqual(first, second, "the same process holding it again rewrites nothing")
        self.assertTrue(first.startswith(f"pid {os.getpid()} "), first)
        (self.local / "ingest.lock").write_text("pid 999999 since 2026-01-01T00:00:00Z\n")
        with ingest.ingest_lock(self.local):
            self.assertEqual((self.local / "ingest.lock").read_text(), first, "another holder's line is replaced")


class TwoHostsTest(TempCase):
    """Two fake machines in folder-sync's layout: each writes only its own folder; peers' copies land under hosts/."""

    def sync(self, source: Path, source_host: str, target: Path) -> None:
        """What folder-sync does for one machine's folder: its files, minus hosts/ and .folder-sync.toml, land
        read-only at <target>/hosts/<source_host>/."""

        dest = target / "hosts" / source_host
        if dest.exists():
            shutil.rmtree(dest)
        shutil.copytree(source, dest, ignore=shutil.ignore_patterns("hosts", ".folder-sync.toml"))

    def test_two_hosts_give_one_deduped_log(self) -> None:
        roots, hosts = {}, {}
        for name in ("a", "b"):
            with Machine(self.tmp, name) as machine:
                machine.init(home_path=str(self.tmp / f"space-{name}"))
                roots[name], hosts[name] = self.tmp / f"space-{name}", machine.host
                (roots[name] / ".folder-sync.toml").write_text('project = "home"\npeers_dir = "hosts"\n')
                for minute in range(3):
                    ingest.spool([event(machine.host, "beat", T0 + timedelta(minutes=minute), sid=f"fake:{name}",
                                        key=f"{name}-beat-{minute:04d}")], now=T0)
                ingest.run_once(now=T0, poll=False)
                # a backfill re-emits two of the same lines: readers keep the first
                ingest.spool([event(machine.host, "beat", T0, sid=f"fake:{name}", key=f"{name}-beat-0000"),
                              event(machine.host, "beat", T0 + timedelta(minutes=9), sid=f"fake:{name}",
                                    key=f"{name}-beat-0009")], now=T0)
                ingest.run_once(now=T0 + timedelta(minutes=2), poll=False)
        self.sync(roots["a"], hosts["a"], roots["b"])
        self.sync(roots["b"], hosts["b"], roots["a"])
        # a torn last line on one peer's copy, as a pull caught mid-file
        copy = roots["a"] / "hosts" / hosts["b"] / "events" / hosts["b"] / "2026-10-20.jsonl"
        copy.write_bytes(copy.read_bytes() + b'{"schema":"vt-event/1","id":"b-torn')
        seen = {}
        for name in ("a", "b"):
            read = space.read_log(roots[name])
            seen[name] = sorted((l["host"], l["id"]) for l in read.lines)
            self.assertEqual(read.dup, 0, "ingest never wrote a duplicate")
        self.assertEqual(seen["a"], seen["b"], "both machines read one log")
        self.assertEqual(len(seen["a"]), 8, "4 lines per host: 0-2 and 9, the re-emitted 0 once")
        self.assertEqual(space.read_log(roots["a"]).torn, 1)
        self.assertEqual(space.read_log(roots["b"]).torn, 0)
        # a peer's copy holding a third machine's events is never read
        stray = roots["a"] / "hosts" / hosts["b"] / "events" / "11111111-2222-4333-8444-555555555555"
        stray.mkdir()
        (stray / "2026-10-20.jsonl").write_text(json.dumps(event("11111111-2222-4333-8444-555555555555", "beat", T0,
                                                                 key="stray-line-01")) + "\n")
        self.assertEqual(len(space.read_log(roots["a"]).lines), 8)
        with Machine(self.tmp, "b"):
            self.assertEqual(check.main([str(roots["b"]), "--strict", "--now", ts(T0 + timedelta(hours=1))]), 0)


class WriterTest(TempCase):
    def test_join_then_move_the_writer_by_copying(self) -> None:
        shared = self.tmp / "shared"
        with Machine(self.tmp, "a") as a:
            a.init(home_path=str(shared / "a"))
            host_a = a.host
            notes = shared / "a" / "tracks"
            (notes / "arm.md").write_text("---\nvibe-track: 1\nvibe-id: arm\nvibe-title: Arm\n---\n")
        with Machine(self.tmp, "b") as b:
            b.init(home="laptop", home_path=str(self.tmp / "b-home"))
            host_b = b.host
            root = self.tmp / "b-work"
            shutil.copytree(shared / "a", root / "hosts" / host_a)        # folder-sync pulled a's folder
            joined = space.join(root, host_a, name="work")
            self.assertEqual((joined["space"], joined["writer"], joined["writer_is_me"]), ("work", host_a, False))
            self.assertEqual(space.find_track("arm")[1], root / "hosts" / host_a / "tracks" / "arm.md")
            self.assertEqual(space.join(root, host_a, name="work")["config_changed"], False, "idempotent")
            # move the writer to b: b adopts a's notes, space.yaml and shares, copied
            moved = space.set_writer("self", ["work"])
            self.assertEqual(moved[0]["changed"], True, moved)
            self.assertIn("tracks/arm.md", moved[0]["copied"])
            self.assertTrue((root / "hosts" / host_a / "tracks" / "arm.md").is_file(), "copied, never moved")
            self.assertEqual((root / "tracks" / "arm.md").read_bytes(),
                             (root / "hosts" / host_a / "tracks" / "arm.md").read_bytes())
            self.assertIn(host_b, (root / "space.yaml").read_text(), "the new writer is an owner host")
            self.assertEqual(cfg.read_config().spaces["work"].writer, host_b)
            self.assertEqual(space.find_track("arm")[1], root / "tracks" / "arm.md")
            # a differing own copy is a conflict, never overwritten
            space.set_writer(host_a, ["work"])
            (root / "tracks" / "arm.md").write_text("---\nvibe-track: 1\nvibe-id: arm\nvibe-title: Mine\n---\n")
            refused = space.set_writer("self", ["work"])
            self.assertIn("error", refused[0])
            self.assertEqual(cfg.read_config().spaces["work"].writer, host_a)
            self.assertIn("Mine", (root / "tracks" / "arm.md").read_text())


class BundledAdapterTest(TempCase):
    """Fix round C-14: run from a checkout, with no vt-adapter-* on PATH, ingest still finds and polls the adapters
    that ship beside the package (``python -m``), and never imports them."""

    def test_off_path_the_bundled_adapters_are_found_and_polled(self) -> None:
        with Machine(self.tmp, "m") as machine, mock.patch.dict(os.environ, {"PATH": str(self.tmp / "no-bin")}):
            for var in [k for k in os.environ if k.startswith(("CLAUDE", "CODEX", "VT_CLAUDE", "VIBETRACKS_CODEX"))]:
                os.environ.pop(var)                       # this test may itself run inside an agent session
            os.environ["CODEX_HOME"] = str(machine.home / ".codex")
            machine.init()
            found = ingest.find_adapters()
            self.assertEqual(sorted(found), ["claude-code", "codex", "notes"])
            for name, path in found.items():
                with self.subTest(name):
                    self.assertTrue(ingest.is_bundled(path), path)
                    self.assertEqual(ingest.adapter_command(path, "poll")[:2], [sys.executable, "-m"])
            shutil.copytree(REPO / "tests" / "fixtures" / "home" / "claude-fixa", machine.home / ".claude-fixa")
            result = ingest.run_once(now=T0, flush=True)
            statuses = {a["name"]: a for a in result.adapters}
            self.assertEqual(statuses["claude-code"]["ok"], True, statuses)
            self.assertGreater(result.adapter_events, 0, statuses)
            day = machine.home / "vt" / "home" / "events" / machine.host
            lines = [json.loads(line) for path in day.glob("*.jsonl") for line in path.read_text().splitlines()]
            self.assertTrue(any(line["sid"].startswith("claude-code:11111111-") for line in lines))

    def test_path_wins_and_the_config_still_limits_the_set(self) -> None:
        with Machine(self.tmp, "m") as machine, mock.patch.dict(os.environ, {"PATH": str(self.tmp / "bin")}):
            machine.init()
            (self.tmp / "bin").mkdir()
            exe = script(self.tmp / "bin" / "vt-adapter-codex", "raise SystemExit(0)\n")
            found = ingest.find_adapters()
            self.assertEqual(found["codex"], exe, "an executable on PATH comes first")
            self.assertTrue(ingest.is_bundled(found["claude-code"]))
            config = cfg.read_config()
            config.data["ingest"] = {"adapters": ["codex"]}
            cfg.write_config(config)
            self.assertEqual(sorted(ingest.find_adapters()), ["codex"])


class ReservedSpaceNameTest(TempCase):
    def test_vt_init_and_vt_space_join_refuse_local(self) -> None:
        # contract B: f/local/<key> is the owner bundle's host-local ref; a space named local would shadow it
        with Machine(self.tmp, "m") as machine:
            with self.assertRaisesRegex(cfg.ConfigError, "reserved"):
                machine.init(home="local")
            machine.init()
            with self.assertRaisesRegex(cfg.ConfigError, "reserved"):
                space.join(self.tmp / "other", "self", name="local")
            self.assertFalse((self.tmp / "other").exists(), "refused before any folder is made")
            self.assertNotIn("local", cfg.read_config().spaces)


class SandboxTest(TempCase):
    def test_every_spool_ingest_drains_is_inside_the_sandbox(self) -> None:
        # WHY (fix round C-16): ingest also drains <tempdir>/vt-spool-<user>; a Machine that left TMPDIR alone drained,
        # or moved to bad/, a real sandboxed session's spool file during the gate.
        with Machine(self.tmp, "m"):
            for folder in ingest.spool_dirs():
                with self.subTest(str(folder)):
                    self.assertTrue(Path(folder).resolve().is_relative_to(self.tmp), folder)
        self.assertFalse(Path(ingest.fallback_spool()).is_relative_to(self.tmp), "restored on exit")

    def test_the_gate_itself_never_reaches_the_real_temp_spool(self) -> None:
        # tests/conftest.py: any test that runs ingest outside a Machine still drains only the gate's own temp dir
        self.assertTrue(os.environ.get("VT_GATE_TMP"), "tests/conftest.py gave the gate a temp dir of its own")
        self.assertTrue(ingest.fallback_spool().is_relative_to(os.environ["VT_GATE_TMP"]), ingest.fallback_spool())


class TickTest(TempCase):
    def test_tick_runs_ingest_and_calls_each_built_step(self) -> None:
        with Machine(self.tmp, "m") as machine, mock.patch.dict(os.environ, {"PATH": str(self.tmp / "no-bin")}):
            machine.init()
            ingest.spool([event(machine.host, "beat", T0, key="tick-beat-001")], now=T0)
            calls = []
            fake = types.ModuleType("vt_fake_state")
            fake.tick = lambda *, config, now: calls.append(now) or {"tracks": 0}
            with mock.patch.dict(sys.modules, {"vt_fake_state": fake}), \
                    mock.patch.object(service, "STEPS", (("apply", "vt_absent_apply_module", "F"),
                                                         ("state", "vt_fake_state", "A"))):
                rows = service.tick(now=T0)
            by = {r["step"]: r for r in rows}
            self.assertEqual(by["ingest"]["status"], "done")
            self.assertEqual(by["ingest"]["detail"]["flushed"], 1, "tick flushes, so the synced log is complete")
            self.assertEqual(by["apply"]["status"], "not built")
            self.assertEqual(by["state"], {"step": "state", "status": "done", "detail": {"tracks": 0}})
            self.assertEqual(calls, [T0])

    # -- the unmocked twins (fix round C-01): the real apply and state steps, on the golden spaces

    FIXTURE_HOST = "b55e9683-7854-4121-a56a-9bae7c3ab1da"          # fixtures/expected/context.json: ws, the writer
    FIXTURE_NOW = datetime(2026, 10, 9, 19, 0, 0, tzinfo=timezone.utc)

    def fixture_machine(self, machine: Machine) -> Path:
        """This machine is the golden spaces' writer (ws): its host.json, then a config pinning copies of both."""

        (machine.home / ".folder-sync").mkdir(parents=True)
        (machine.home / ".folder-sync" / "host.json").write_bytes(cfg.encode_host(
            {"schema": cfg.HOST_SCHEMA, "id": self.FIXTURE_HOST, "name": "ws", "created_at": "2026-10-01T00:00:00Z"}))
        spaces = self.tmp / "spaces"
        shutil.copytree(REPO / "fixtures" / "spaces", spaces)
        config = cfg.read_config()
        config.data.update(person="owner@example.com", home="home", tz="UTC", ingest={"adapters": []})
        for name in ("home", "work"):
            config.set_space(name, spaces / name, self.FIXTURE_HOST)
        cfg.write_config(config)
        return spaces

    def test_tick_computes_the_owner_bundle_unmocked(self) -> None:
        with Machine(self.tmp, "m") as machine:
            self.fixture_machine(machine)
            rows = {r["step"]: r for r in service.tick(now=self.FIXTURE_NOW)}
            self.assertEqual(rows["state"]["status"], "done", rows["state"])
            self.assertEqual(rows["apply"]["status"], "done", rows["apply"])
            bundle = Path(os.environ["VT_HOME"]) / "bundle"
            state = json.loads((bundle / "state.json").read_text(encoding="utf-8"))
            golden = json.loads((REPO / "fixtures" / "expected" / "bundle" / "state.json").read_text(encoding="utf-8"))
            self.assertEqual([t["id"] for t in state["tracks"]], [t["id"] for t in golden["tracks"]])
            self.assertEqual(rows["state"]["detail"]["tracks"], len(golden["tracks"]))
            self.assertTrue((bundle / "tracks" / "t-busy.json").is_file())
            self.assertEqual(json.loads((bundle / "bundle.json").read_text())["generated_at"], ts(self.FIXTURE_NOW))

    def test_an_owner_edit_reaches_the_bundle_in_the_same_pass(self) -> None:
        with Machine(self.tmp, "m") as machine:
            spaces = self.fixture_machine(machine)
            note = spaces / "work" / "tracks" / "t-busy.md"
            base = hashlib.sha256(note.read_bytes()).hexdigest()
            ingest.spool([{"schema": "vt-record/1", "type": "edit", "track": "t-busy", "key": "vibe-title",
                           "value": "Renamed by the owner", "base": base,
                           "by": {"person": "owner@example.com", "via": "cli"}}], now=self.FIXTURE_NOW)
            said: list[str] = []
            with mock.patch.object(service, "_now", lambda: self.FIXTURE_NOW):
                code = service.run_service(interval=0, passes=1, say=said.append)
            self.assertEqual(code, 0, said)
            self.assertIn("Renamed by the owner", note.read_text(encoding="utf-8"), said)
            doc = json.loads((Path(os.environ["VT_HOME"]) / "bundle" / "tracks" / "t-busy.json").read_text())
            self.assertEqual(doc["summary"]["title"], "Renamed by the owner", "applied before state, in one pass")

    def test_a_pass_that_finds_the_ingest_lock_held_writes_nothing(self) -> None:
        with Machine(self.tmp, "m") as machine:
            self.fixture_machine(machine)
            said: list[str] = []
            with ingest.ingest_lock(cfg.local_dir()):
                done = threading.Thread(target=service.loop, args=(threading.Event(),),
                                        kwargs={"interval": 0, "say": said.append, "passes": 1,
                                                "steps": ("ingest", "apply", "state")})
                done.start()
                done.join(30)
            self.assertIn("ingest skipped", said[0])
            self.assertFalse((Path(os.environ["VT_HOME"]) / "bundle").exists(), said)

    def test_service_run_passes(self) -> None:
        with Machine(self.tmp, "m") as machine, mock.patch.dict(os.environ, {"PATH": str(self.tmp / "no-bin")}):
            machine.init()
            said = []
            ingest.spool([event(machine.host, "ask.open", T0, key="svc-ask-0001")], now=T0)
            with mock.patch.object(service, "STEPS", ()):
                code = service.run_service(interval=0.05, passes=2, say=said.append)
            self.assertEqual(code, 0)
            self.assertEqual(len(said), 2)
            day = machine.home / "vt" / "home" / "events" / machine.host
            self.assertEqual(sum(1 for p in day.glob("*.jsonl") for _ in p.read_text().splitlines()), 1)


if __name__ == "__main__":
    unittest.main()
