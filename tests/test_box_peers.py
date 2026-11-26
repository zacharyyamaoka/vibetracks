"""Blackbox roster uses actual session joins, source freshness, and native open links."""

import json
from datetime import timedelta
from types import SimpleNamespace

import pytest

from vibetracks.core import box_peers, ingest, rules, state


HOST = "b55e9683-7854-4121-a56a-9bae7c3ab1da"
NOW = rules.parse_ts("2026-11-25T21:00:00Z")


@pytest.fixture
def track(tmp_path, monkeypatch):
    checkout = tmp_path / "box"
    checkout.mkdir()
    context = state.Context(now=NOW, host=HOST, local_dir=tmp_path, home="home")
    monkeypatch.setattr(state, "context_of", lambda _cfg, _now: context)
    monkeypatch.setattr(ingest, "spool_dirs", lambda: [tmp_path / "spool"])
    return SimpleNamespace(config=None, now=NOW), {"box": checkout}, tmp_path


def event(sid, event_type, *, when=NOW, **fields):
    return {"schema": "vt-event/1", "type": event_type, "sid": sid, "host": HOST,
            "src": "vt/log", "ts": rules.fmt_ts(when), "id": f"{sid}-{event_type}", **fields}


def start(sid, checkout, *, kind="interactive", when=NOW, **fields):
    return event(sid, "session.start", agent=sid.partition(":")[0], kind=kind, cwd=str(checkout),
                 title=sid, when=when, **fields)


def beat(sid):
    return event(sid, "beat", t0=rules.fmt_ts(NOW), t1=rules.fmt_ts(NOW), n=1)


def write_lines(path, *rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")


def adapter(agent, *open_sids, ok=True, sees_all=True, unsure=()):
    return {"name": agent, "ok": ok, "sees_all": sees_all, "open": list(open_sids), "unsure": list(unsure)}


def live(path, when, *adapters):
    path.write_text(json.dumps({"schema": "vt-live/1", "host": HOST, "ts": rules.fmt_ts(when),
                                "ttl_s": 600, "adapters": adapters}), encoding="utf-8")


def blocker(sid):
    return event(sid, "ask.open", ask="wait-1", kind="permission", label="Waiting for permission")


def test_joins_explicit_registrations_and_inferred_checkout_peers(track):
    ctx, listed, folder = track
    write_lines(folder / "pending.jsonl",
                start("codex:working", listed["box"], open=[{"label": "Open", "href": "codex://threads/working"},
                                                           {"label": "Resume", "command": "codex resume working"},
                                                           {"label": "Open", "href": "javascript:alert(1)"}]),
                beat("codex:working"), start("claude-code:blocked", folder), blocker("claude-code:blocked"),
                start("codex:idle", listed["box"]), start("codex:ended", listed["box"]),
                start("codex:other", folder), start("codex:working/sub", listed["box"], kind="subagent"),
                start("codex:uncertain", listed["box"]))
    write_lines(folder / "spool" / "bind.jsonl",
                event("claude-code:blocked", "bind", track="box", by="agent"))
    live(folder / "live.json", NOW,
         adapter("codex", "codex:working", "codex:idle", "codex:other", "codex:working/sub",
                 unsure=("codex:uncertain",)), adapter("claude-code", "claude-code:blocked"))

    report = box_peers.observation(ctx, listed, "box")
    assert (report["status"], report["coverage"], report["observed_at"], report["fresh_until"]) == (
        "current", "complete", "2026-11-25T21:00:00Z", "2026-11-25T21:10:00Z")
    roster = {row["sid"]: row for row in report["agents"]}
    assert {sid: row["status"] for sid, row in roster.items()} == {
        "codex:working": "working", "claude-code:blocked": "blocked", "codex:idle": "idle",
        "codex:ended": "done", "codex:uncertain": "unknown",
    }
    assert roster["claude-code:blocked"]["registered"] is True
    assert roster["codex:working"]["registered"] is False
    assert roster["codex:working"]["last_activity"] == "2026-11-25T21:00:00Z"
    assert roster["codex:working"]["open"] == [{"label": "Open", "href": "codex://threads/working"}]
    assert [row["sid"] for row in box_peers.active(ctx, listed, "box", "codex:new")] == ["codex:working"]


def test_stale_or_failed_adapters_do_not_report_working_or_blocked(track):
    ctx, listed, folder = track
    sid = "codex:waiting"
    write_lines(folder / "pending.jsonl", start(sid, listed["box"]), blocker(sid))
    live(folder / "live.json", NOW - timedelta(minutes=11), adapter("codex", sid))
    report = box_peers.observation(ctx, listed, "box")
    assert report["status"] == "stale"
    assert report["observed_at"] == "2026-11-25T20:49:00Z"
    assert report["agents"][0]["status"] == "unknown"

    live(folder / "live.json", NOW, adapter("codex", sid, ok=False))
    report = box_peers.observation(ctx, listed, "box")
    assert report["status"] == "unavailable"
    assert report["agents"][0]["status"] == "unknown"


def test_current_partial_poll_and_a_newer_bind_are_indeterminate(track):
    ctx, listed, folder = track
    sid = "codex:just-joined"
    write_lines(folder / "spool" / "bind.jsonl", event(sid, "bind", track="box", by="agent"))
    before_bind = NOW - timedelta(seconds=15)
    live(folder / "live.json", before_bind, adapter("codex"), adapter("claude-code", sees_all=False))
    report = box_peers.observation(ctx, listed, "box")
    assert report["status"] == "current"
    assert report["coverage"] == "partial"
    assert report["agents"][0]["status"] == "unknown"
    assert report["agents"][0]["observed_at"] == rules.fmt_ts(before_bind)


def test_missing_telemetry_is_distinct_from_an_observed_empty_roster(track):
    ctx, listed, folder = track
    assert box_peers.observation(ctx, listed, "box") == {
        "status": "unavailable", "observed_at": None, "fresh_until": None, "coverage": "unknown", "agents": [],
    }

    live(folder / "live.json", NOW, adapter("codex"), adapter("claude-code"))
    report = box_peers.observation(ctx, listed, "box")
    assert report["status"] == "current" and report["coverage"] == "complete" and report["agents"] == []


def test_explicit_turn_evidence_overrides_recent_activity_heuristics(track):
    ctx, listed, folder = track
    finished, resumed = "codex:finished-turn", "codex:resumed-after-error"
    earlier = NOW - timedelta(minutes=1)
    write_lines(folder / "pending.jsonl",
                start(finished, listed["box"], when=earlier), beat(finished),
                event(finished, "turn.end", turn="task", outcome="done"),
                start(resumed, listed["box"], when=earlier),
                event(resumed, "turn.end", turn="prior-task", outcome="error", when=earlier),
                event(resumed, "turn.start", turn="new-task"))
    live(folder / "live.json", NOW, adapter("codex", finished, resumed))
    assert {row["sid"]: row["status"] for row in box_peers.observation(ctx, listed, "box")["agents"]} == {
        finished: "idle", resumed: "working",
    }


def test_priority_roster_keeps_old_bind_chains_and_does_not_hide_completed_history(track):
    ctx, listed, folder = track
    old = "codex:prior-session"
    current = "codex:current-session"
    ended = "claude-code:completed-session"
    previous_month = NOW - timedelta(days=30)
    write_lines(folder / "pending.jsonl",
                start(old, folder, when=previous_month), event(old, "bind", track="box", by="agent", when=previous_month),
                start(current, folder, prev=old), beat(current), start(ended, listed["box"]), beat(ended))
    live(folder / "live.json", NOW, adapter("codex", current), adapter("claude-code"))

    preview = box_peers.observations(ctx, listed, live_first=True)["box"]
    assert preview["history_pending"] and preview["coverage"] == "partial"
    assert [(row["sid"], row["status"]) for row in preview["agents"]] == [(current, "working")]

    complete = box_peers.observations(ctx, listed)["box"]
    assert "history_pending" not in complete and complete["coverage"] == "complete"
    assert {row["sid"]: row["status"] for row in complete["agents"]} == {current: "working", ended: "done"}


def test_native_archive_event_overrides_a_lingering_live_process_until_restored(track):
    ctx, listed, folder = track
    sid = "codex:archived-session"
    archive_at = NOW - timedelta(seconds=10)
    archived = event(sid, "session.update", when=archive_at, archived=True, archive_observed_at=rules.fmt_ts(archive_at))
    pending = folder / "pending.jsonl"
    base = (start(sid, listed["box"], when=archive_at - timedelta(seconds=5)), beat(sid), archived)
    write_lines(pending, *base)
    live(folder / "live.json", NOW, adapter("codex", sid))
    row = box_peers.observation(ctx, listed, "box")["agents"][0]
    assert (row["status"], row["observed_at"]) == ("archived", rules.fmt_ts(archive_at))
    assert box_peers.active(ctx, listed, "box", "codex:joining") == []

    restored = event(sid, "session.update", archived=False, archive_observed_at=rules.fmt_ts(NOW))
    restored["id"] += "-restored"
    write_lines(pending, *base, restored)
    assert box_peers.observation(ctx, listed, "box")["agents"][0]["status"] == "working"
    assert box_peers.active(ctx, listed, "box", "codex:joining")[0]["sid"] == sid


def test_codex_live_poll_detects_archive_and_unarchive_once_without_rereading_the_rollout(tmp_path, monkeypatch, capsys):
    from vt_adapters.codex import cli, poll

    thread = "01a014f1-0005-7000-8000-0000000000c1"
    sid = f"codex:{thread}"
    home = tmp_path / "codex"
    active = home / "sessions" / "2026" / "11" / "25" / f"rollout-2026-11-25T20-59-00-{thread}.jsonl"
    archived = home / "archived_sessions" / active.name
    archived.parent.mkdir(parents=True)
    started = rules.fmt_ts(NOW - timedelta(minutes=1))
    write_lines(active, {"timestamp": started, "type": "session_meta",
                         "payload": {"id": thread, "timestamp": started, "cwd": str(tmp_path),
                                     "originator": "Codex Desktop", "source": "vscode"}})
    # A genuine archiving operation may leave the same app server PID alive after the rollout moved.
    monkeypatch.setattr(poll, "status", lambda *args, **kwargs: SimpleNamespace(
        why=[], problem=None, sees_all=False, open=[sid], unsure=[], processes=[], unaccounted=[]))

    def sample(at, *extra):
        assert cli.main(["poll", "--codex-home", str(home), "--state", str(tmp_path / "state"), "--host", HOST,
                         "--now", rules.fmt_ts(at), *extra]) == 0
        *events, status = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
        return events, status

    first, status = sample(NOW)
    assert [x["type"] for x in first] == ["session.start"]
    assert status["open"] == [sid]
    active.rename(archived)
    archived_at = NOW + timedelta(seconds=10)
    events, status = sample(archived_at)
    assert [(x["type"], x["archived"], x["archive_observed_at"]) for x in events] == [
        ("session.update", True, rules.fmt_ts(archived_at))]
    assert status["open"] == []
    assert sample(NOW + timedelta(seconds=20))[0] == []

    historical, _ = sample(NOW + timedelta(seconds=30), "--since", started)
    assert all("archived" not in event for event in historical)
    archived.rename(active)
    events, status = sample(NOW + timedelta(seconds=40))
    assert [(x["type"], x["archived"]) for x in events] == [("session.update", False)]
    assert status["open"] == [sid]
    assert sample(NOW + timedelta(seconds=50))[0] == []


def test_native_index_observes_compressed_archives_and_restores_without_decompressing(track):
    import sqlite3

    from vibetracks.core import schema
    from vt_adapters.codex.poll import Poller

    ctx, listed, folder = track
    home = folder / "codex"
    (home / "sessions").mkdir(parents=True)
    database = home / "state_5.sqlite"
    thread = "01a014f1-0005-7000-8000-0000000000c2"
    child = "01a014f1-0005-7000-8000-0000000000c3"
    with sqlite3.connect(database) as db:
        db.execute("CREATE TABLE threads (id TEXT, archived INTEGER, archived_at INTEGER, source TEXT, cwd TEXT, "
                   "title TEXT, git_branch TEXT, git_origin_url TEXT)")
        db.executemany("INSERT INTO threads VALUES (?, ?, ?, ?, ?, ?, ?, ?)", [
            (thread, 1, int(NOW.timestamp()), "vscode", str(listed["box"]), "Archived work", "main", None),
            (child, 1, int(NOW.timestamp()), '{"subagent": {}}', str(listed["box"]), "Archived subagent", None, None),
        ])
    before = database.read_bytes()

    def sample(at):
        return Poller([home], folder / "cursor", HOST, at, proc_root=str(folder), observe_archives=True).run().events

    archived = sample(NOW)
    assert database.read_bytes() == before
    assert [line["sid"] for line in archived] == [f"codex:{thread}"]
    assert schema.validator("vt-event-1").is_valid(archived[0])
    write_lines(folder / "pending.jsonl", *archived)
    row = box_peers.observation(ctx, listed, "box")["agents"][0]
    assert (row["title"], row["status"], row["open"][0]["href"]) == (
        "Archived work", "archived", f"codex://threads/{thread}")
    assert sample(NOW + timedelta(seconds=10)) == []

    with sqlite3.connect(database) as db:
        db.execute("UPDATE threads SET archived = 0, archived_at = NULL WHERE id = ?", (thread,))
    restored = sample(NOW + timedelta(seconds=20))
    assert [(row["sid"], row["archived"]) for row in restored] == [(f"codex:{thread}", False)]
    assert sample(NOW + timedelta(seconds=30)) == []
