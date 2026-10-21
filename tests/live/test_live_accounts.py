"""The live suite's account checks (lane I, PEP 0011 §10.4, P8: the bar), on this host's real Claude Code homes.

    VT_LIVE=1 python3 -m pytest -q tests/live/test_live_accounts.py

- **Live sessions, per account, against an independent count.** ``vt-adapter-claude-code poll`` is run the way
  ``vt ingest`` runs it, and its status line's ``open`` list (what becomes ``live.json``, and so every "live" the page
  shows) is compared, account by account, with a count made here without the adapter's code: every
  ``~/.claude*/sessions/<pid>.json`` whose pid is alive in /proc with the start time the file recorded, and whose
  ``pidDomain`` is this machine's.
- **Token totals against ccusage.** Vibe Tracks counts no tokens itself (PEP 0010: it calls a stock tool), so the check
  is that the stock tool sees what the transcripts hold: ccusage's total per account, over whole past days, equals a
  sum made here from the transcripts' ``usage`` fields. It is skipped, with the reason, when ccusage is not installed;
  a test never downloads it. The sum itself is checked on a synthetic transcript every run, so its ruler can fail.

Reads only; prints counts only, never a session's title, path or prompt.
"""

from __future__ import annotations

import collections
import glob
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
HOME = Path.home()
FAKE_HOST = "00000000-0000-4000-8000-000000000000"


# ------------------------------------------------------------------ the independent count (no adapter code)
def _account(home: Path) -> str:
    # the same label the adapter prints (~/.claude-bam -> bam), so the two can be compared; a label, never an email
    return home.name.lstrip(".").removeprefix("claude-") or home.name


def _homes() -> list[Path]:
    """Every Claude Code config dir with a sessions/ folder, once per real folder (~/.claude links to one of them)."""

    out, seen = [], set()
    for path in sorted(HOME.glob(".claude-*")) + [HOME / ".claude"]:
        real = path.resolve()
        if real in seen or not (path / "sessions").is_dir():
            continue
        seen.add(real)
        out.append(path)
    return out


def _pid_domain() -> str | None:
    try:
        machine = Path("/etc/machine-id").read_text(encoding="utf-8").strip()
        return f"linux:{machine}:{os.readlink('/proc/self/ns/pid')}"
    except OSError:
        return None


def _started(pid: int) -> str | None:
    """Field 22 of /proc/<pid>/stat (the start time in clock ticks), or None when no such pid runs."""

    try:
        text = Path(f"/proc/{pid}/stat").read_text(encoding="utf-8")
    except OSError:
        return None
    return text.rsplit(")", 1)[1].split()[19]


def alive_by_account() -> dict[str, set[str]]:
    """account -> the session ids whose session file names a pid alive with the start time the file recorded."""

    domain = _pid_domain()
    out: dict[str, set[str]] = collections.defaultdict(set)
    for home in _homes():
        for path in sorted((home / "sessions").glob("*.json")):
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            pid, sid = data.get("pid"), data.get("sessionId")
            if not isinstance(pid, int) or not isinstance(sid, str):
                continue
            if data.get("pidDomain") and domain and data["pidDomain"] != domain:
                continue                                   # another machine's or namespace's pid: not ours to judge
            if data.get("procStart") is not None and _started(pid) == str(data["procStart"]):
                out[_account(home)].add(sid)
    return dict(out)


# ------------------------------------------------------------------ what Vibe Tracks sees: the adapter, as ingest runs it
def poll(state_dir: Path) -> tuple[dict, dict[str, str]]:
    """(the vt-adapter/1 status line, sid -> account from its session.start lines)."""

    done = subprocess.run([sys.executable, "-m", "vt_adapters.claude_code", "poll", "--backfill", "--state-dir", str(state_dir),
                           "--host", FAKE_HOST], cwd=REPO, capture_output=True, text=True, timeout=600,
                          env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
    if done.returncode != 0:
        raise AssertionError(f"poll exited {done.returncode}: {done.stderr[-2000:]}")
    lines = [json.loads(line) for line in done.stdout.splitlines() if line.strip()]
    status = lines[-1]
    account = {line["sid"]: line["account"] for line in lines[:-1] if line.get("type") == "session.start" and line.get("account")}
    return status, account


@unittest.skipUnless(_homes(), "no Claude Code home with a sessions/ folder on this machine")
class LiveSessionsPerAccountTest(unittest.TestCase):
    def test_open_sessions_equal_the_alive_session_files_account_by_account(self) -> None:
        for _ in range(3):
            before = alive_by_account()
            with tempfile.TemporaryDirectory() as state:
                status, account = poll(Path(state))
            if alive_by_account() == before:
                break
        else:
            self.skipTest("sessions kept starting or stopping during the poll; no stable count in 3 tries")
        self.assertEqual(status["schema"], "vt-adapter/1")
        self.assertTrue(status["ok"], status.get("problem"))
        self.assertTrue(status["sees_all"], "every home has sessions/, so the adapter must say it sees every session")
        # top-level sessions only: a subagent's sid (claude-code:<parent>/<agent>) has no session file of its own
        opened = {sid.split(":", 1)[1] for sid in status["open"] if "/" not in sid}
        owner = {sid: acct for acct, sids in before.items() for sid in sids}
        got: dict[str, set[str]] = collections.defaultdict(set)
        for native in opened:
            got[owner.get(native, "(no alive session file)")].add(native)
        counts = {acct: (len(before.get(acct, ())), len(got.get(acct, ()))) for acct in sorted(set(before) | set(got))}
        print(f"\n[live] alive session files vs the adapter's open, per account: {counts}")
        self.assertEqual({acct: sorted(s) for acct, s in got.items()}, {acct: sorted(s) for acct, s in before.items()})
        # and the adapter's own attribution agrees, wherever it printed a session.start for an open session
        wrong = {native: (account[f"claude-code:{native}"], owner[native]) for native in opened
                 if f"claude-code:{native}" in account and account[f"claude-code:{native}"] != owner.get(native)}
        self.assertEqual(wrong, {}, "a live session the adapter put under another account")

    def test_the_count_can_fail(self) -> None:
        # Mutation guard: a session file whose recorded start time is not its pid's is not counted alive.
        me = os.getpid()
        self.assertIsNotNone(_started(me))
        self.assertNotEqual(_started(me), str(int(_started(me)) + 1))
        self.assertIsNone(_started(2 ** 22 + 7))           # above any pid_max: never running


# ------------------------------------------------------------------ token totals: ccusage against the transcripts
TOKEN_KEYS = ("input_tokens", "output_tokens", "cache_creation_input_tokens", "cache_read_input_tokens")


def transcript_tokens(files: list[Path], first: date, last: date) -> int:
    """Every assistant message's usage, counted once per (message id, request id), whose local date is in
    [first, last]. WHY that key: a streamed message is written several times with one id; ccusage counts it once."""

    seen: set[tuple[str, str]] = set()
    total = 0
    for path in files:
        try:
            handle = open(path, encoding="utf-8", errors="replace")
        except OSError:
            continue
        with handle:
            for raw in handle:
                if '"usage"' not in raw:
                    continue
                try:
                    line = json.loads(raw)
                except ValueError:
                    continue
                message = line.get("message") if isinstance(line, dict) else None
                usage = message.get("usage") if isinstance(message, dict) else None
                if not isinstance(usage, dict) or not line.get("timestamp"):
                    continue
                try:
                    when = datetime.fromisoformat(str(line["timestamp"]).replace("Z", "+00:00")).astimezone().date()
                except ValueError:
                    continue
                if not first <= when <= last:
                    continue
                key = (str(message.get("id") or ""), str(line.get("requestId") or ""))
                if all(key):
                    if key in seen:
                        continue
                    seen.add(key)
                total += sum(int(usage.get(k) or 0) for k in TOKEN_KEYS)
    return total


class TranscriptTokensRulerTest(unittest.TestCase):
    """The independent sum, on a synthetic transcript: a streamed message counts once, another day not at all."""

    def test_the_sum_dedupes_and_windows(self) -> None:
        today = date.today()
        noon = datetime.combine(today, datetime.min.time()).replace(hour=12).astimezone()
        rows = [
            {"timestamp": noon.isoformat(), "requestId": "r1", "message": {"id": "m1", "usage": {"input_tokens": 10, "output_tokens": 5}}},
            {"timestamp": noon.isoformat(), "requestId": "r1", "message": {"id": "m1", "usage": {"input_tokens": 10, "output_tokens": 5}}},
            {"timestamp": noon.isoformat(), "requestId": "r2", "message": {"id": "m2", "usage": {"cache_read_input_tokens": 100}}},
            {"timestamp": (noon - timedelta(days=3)).isoformat(), "requestId": "r3", "message": {"id": "m3", "usage": {"input_tokens": 7}}},
        ]
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "t.jsonl"
            path.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
            self.assertEqual(transcript_tokens([path], today, today), 115)
            self.assertEqual(transcript_tokens([path], today - timedelta(days=3), today), 122)
            self.assertNotEqual(transcript_tokens([path], today, today), 130, "the duplicate line was counted twice")


@unittest.skipUnless(shutil.which("ccusage"), "ccusage is not installed on this machine (PEP 0010: Vibe Tracks counts no "
                     "tokens itself, it reads a stock tool); install it to run this check, a test never downloads it")
class TokenTotalsTest(unittest.TestCase):
    """NOT YET RUN on any machine: ccusage was absent where this was written (Oct 21). Its first run may need the
    flags below adjusted to the installed ccusage; a mismatch it reports is still a finding, never a reason to loosen."""

    def test_ccusage_total_equals_the_transcripts_sum_per_account(self) -> None:
        last = date.today() - timedelta(days=1)            # whole past days only: today is still being written
        first = last - timedelta(days=2)
        differ = {}
        for home in _homes():
            files = [Path(p) for p in glob.glob(str(home / "projects" / "**" / "*.jsonl"), recursive=True)]
            mine = transcript_tokens(files, first, last)
            done = subprocess.run(["ccusage", "daily", "--json", "--offline", "--since", first.strftime("%Y%m%d"),
                                   "--until", last.strftime("%Y%m%d")], capture_output=True, text=True, timeout=600,
                                  env={**os.environ, "CLAUDE_CONFIG_DIR": str(home)})
            self.assertEqual(done.returncode, 0, done.stderr[-2000:])
            report = json.loads(done.stdout)
            theirs = int((report.get("totals") or {}).get("totalTokens") or 0)
            if mine != theirs:
                differ[_account(home)] = (mine, theirs)
        print(f"\n[live] accounts whose ccusage total differs from the transcripts' sum: {sorted(differ)}")
        self.assertEqual(differ, {})


if __name__ == "__main__":
    unittest.main()
