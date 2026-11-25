"""The vt-*/1 contracts (docs/peps/0011): the schema files, their hand-built cases, read mode, the shared rules, and
`vt check` end to end.

    python3 -m pytest -q tests/test_schemas.py          (from the repo root)

Seeded from the synthetic half of the PEP 0011 scratch suite (221 checks): its hand-built instances, where every
invalid one is a mutation of a valid one; its read-mode cases; and its rule cases, here run against
vibetracks.core.rules instead of the scratch copies. The real-data half (real producer folders, today's notes on main,
the real triage files) lives in the private companion repo: this repo is public.

WHY two validators: the core validates with its own stdlib code (vibetracks.core.schema; PEP 0010 keeps the core at
stdlib plus PyYAML). The `jsonschema` package is the independent oracle: every case runs through both, and a case
passes only when both give the expected verdict.
"""

from __future__ import annotations

import copy
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

import yaml

from vibetracks.core import check, rules, schema

try:
    from jsonschema import Draft202012Validator as Oracle
except ImportError:  # pragma: no cover - the oracle is a test dependency only
    Oracle = None

REPO = Path(__file__).resolve().parents[1]
SCHEMAS = REPO / "schemas"
H1 = "b55e9683-7854-4121-a56a-9bae7c3ab1da"
H2 = "0f1e2d3c-4b5a-4968-8776-5a4b3c2d1e0f"
TS = "2026-10-20T22:41:03.117Z"
NOW = rules.parse_ts("2026-10-21T00:40:00Z")
EXPECTED = {"vt-adapter-1", "vt-bug-1", "vt-bundle-1", "vt-event-1", "vt-issue-1", "vt-iteration-1", "vt-kpi-catalog-1", "vt-kpi-point-1", "vt-live-1", "vt-need-1",
            "vt-record-1", "vt-run-1", "vt-share-1", "vt-spec-history-grid-1", "vt-space-1", "vt-state-1", "vt-state-track-1", "vt-track-1",
            "vt-tree-1"}


def oracle(name: str, mode: str = "strict"):
    strict = json.loads((SCHEMAS / f"{name}.schema.json").read_text(encoding="utf-8"))
    return Oracle(strict if mode == "strict" else schema.relax(strict))


# ---------------------------------------------------------------- hand-built instances (scratch suite §6)

SPACE = {"schema": "vt-space/1", "name": "work", "title": "Work", "owner": "owner@example.com", "owner_hosts": [H1, H2]}
TRACK = yaml.safe_load("""
vibe-track: 1
vibe-id: arm
vibe-title: Arm tracking
vibe-parent: robot
vibe-priority: 2
vibe-goal: Pick up one real object
vibe-done-when: ["gate:twin_gap", "kpi:rungs_green >= 22", "gate:pick in gripper"]
vibe-target: "2026-10-22"
vibe-stall-hours: 48
vibe-kpi: [producers/arm, producers/arm-history]
vibe-headline: twin_gap
vibe-readme: producers/arm/README.md
vibe-tabs: [{title: Matrix, path: tracks/arm/matrix.html}]
vibe-reports: ["tracks/arm/reports/*.html", {repo: github.com/example/robot, path: "reports/arm-*/index.html"}]
vibe-spec:
  repo: github.com/example/robot
  branch: main
  suites:
    twin: {runner: pytest, start: arm/tests, title: Twin tests}
vibe-sessions:
  branches: [claude/arm-*, vt/arm-*]
  titles: [arm tracking]
  repos: [github.com/example/robot]
tags: [vibe-tracks]
""")
CATALOG = {"schema": "vt-kpi-catalog/1", "generated_at": "2026-10-20T22:21:59+00:00",
           "kpis": [{"id": "checks_passing", "level": 0, "direction": "higher", "headline_role": "release"}],
           "gates": [{"id": "twin_gap", "title": "Twin gap", "bound": {"op": "<=", "value": 0.02}, "order": 3,
                      "due": "2026-10-22", "milestone": "First real pick"}]}
NEED = {"schema": "vt-need/1", "id": "bench-window", "t": TS, "created": None, "ask": "Which day is the bench window?",
        "question_md": "Long context " * 400, "recommendation_md": "Thursday morning",
        "options": [{"id": "thu", "label": "Thursday 09:00", "recommended": True}],
        "default": {"text": "Thursday 09:00", "option": "thu", "applies_at": "2026-10-21T16:00:00Z"}, "blocking": True,
        "evidence": ["gate:twin_gap"], "media": [{"kind": "image", "path": "media/bench.png"}],
        "answered": None, "applied_default": None, "closed": None}
EVENT = {"schema": "vt-event/1", "id": "c1f0a9e2b7d4", "ts": TS, "host": H1, "src": "claude-code/status",
         "sid": "claude-code:7c1e", "type": "session.start", "agent": "claude-code", "account": "work",
         "kind": "interactive", "parent": None, "prev": "claude-code:6b0d", "cwd": "/home/me/robot",
         "repo": {"id": "github.com/example/robot", "worktree": None}, "branch": "main", "title": "Run panel",
         "model": "claude-opus-5-5", "open": [{"label": "Resume", "command": "claude --resume 7c1e"}]}
BEAT = {"schema": "vt-event/1", "id": "abcdef12", "ts": TS, "host": H1, "src": "claude-code/log", "sid": "claude-code:7c1e",
        "type": "beat", "t0": "2026-10-20T22:41:05Z", "t1": "2026-10-20T22:41:58Z", "n": 14}
ASK = {"schema": "vt-event/1", "id": "abcdef14", "ts": TS, "host": H1, "src": "claude-code/status", "sid": "claude-code:7c1e",
       "type": "ask.open", "ask": "toolu_01", "kind": "question", "label": "Merge?"}
BIND = {"schema": "vt-event/1", "id": "abcdef15", "ts": TS, "host": H1, "src": "vt/cli", "sid": "claude-code:7c1e",
        "type": "bind", "track": "arm", "by": "human"}
LIVE = {"schema": "vt-live/1", "ts": "2026-10-21T00:39:30Z", "ttl_s": 600, "host": H1, "host_name": "ws", "os": "linux",
        "vt": "0.4.0", "adapters": [
            {"name": "claude-code", "ok": True, "problem": None, "sees_all": True, "open": ["claude-code:a"],
             "unsure": ["claude-code:b"]},
            {"name": "codex", "ok": True, "problem": "hooks not trusted", "sees_all": False, "open": []}]}
STATUS = {"schema": "vt-adapter/1", "name": "claude-code", "ok": True, "problem": None, "sees_all": True,
          "open": ["claude-code:a"], "unsure": [], "session_env": "CLAUDE_CODE_SESSION_ID"}
BY_AGENT = {"person": "owner@example.com", "agent": "claude-code", "model": "claude-opus-5-5", "sid": "claude-code:7c1e",
            "via": "cli"}
BY_HUMAN = {"person": "owner@example.com", "via": "page"}
REC = {"schema": "vt-record/1", "id": "rec-000001", "ts": TS, "host": H1, "track": "arm", "by": BY_AGENT}
MEMORY = {**REC, "type": "memory", "kind": "gotcha", "text": "agent worktrees get swept; never write producer output inside one",
          "why": "a track went blind for four days", "evidence": ["commit:1a2b3c4"]}
CLAIM = {**REC, "type": "claim", "kind": "done", "text": "Twin gap gate passes",
         "target": {"kind": "gate", "id": "twin_gap", "op": "passes"}}
ANSWER = {**REC, "by": BY_HUMAN, "type": "answer", "of": {"kind": "need", "track": "arm", "id": "bench-window"},
          "choice": "recommended"}
EDIT = {**REC, "by": BY_HUMAN, "type": "edit", "key": "vibe-goal", "value": "Pick up ten objects", "base": "a" * 64}
CREATE = {**REC, "type": "create", "track": "arm-sim",
          "note": "---\nvibe-track: 1\nvibe-id: arm-sim\nvibe-title: Arm sim\nvibe-parent: arm\n---\n"}
SHARE = {"schema": "vt-share/1", "id": "public", "title": "Robot", "audience": {"public": True}, "tracks": ["robot", "arm"],
         "include": {"sessions": "none", "needs": "counts", "evidence": "summary"}}
SUMMARY = {"id": "arm", "space": "work", "title": "Arm tracking", "parent": "robot", "children": [], "status": None,
           "priority": 2,
           "state": {"word": "needs_you", "label": "Needs you", "rule": "need", "why": "1 blocking need (bench window)"},
           "health": "yellow", "rollup": None,
           "answer": {"moving": {"word": "still", "worked_s_24h": 0, "worked_s_7d": 5400,
                                 "last_activity": "2026-10-19T00:05:00Z", "why": "no agent time or producer write in 24 h"},
                      "improving": {"word": None, "kpi": "twin_gap", "from": None, "to": 0.031, "window_d": 7,
                                    "why": "one point only"},
                      "waiting": {"count": 1, "blocking": 1, "live": 0, "oldest": None,
                                  "why": "1 blocking need from the arm loop"}},
           "headline": {"kpi": "twin_gap", "title": "Twin gap", "value": 0.031, "unit": "rad", "status": "measured",
                        "t": TS, "delta_7d": None, "direction": "lower", "target": 0.02},
           "destination": {"status": "set", "goal": "Pick up one real object", "due": "2026-10-22", "met": 0, "of": 3},
           "sessions": {"live": 0, "working": 0, "total_7d": 3}, "last_producer_write": TS, "as_of": TS,
           "detail": "tracks/arm.json"}
STATE = {"schema": "vt-state/1", "generated_on": {"host": H1, "host_name": "ws", "vt": "0.4.0"},
         "inputs": [{"space": "work", "host": H1, "host_name": "ws", "read_to": TS, "live_ts": TS, "live_fresh": True}],
         "tracks": [SUMMARY], "other_sessions": 12, "problems": []}
DETAIL = {"schema": "vt-state-track/1", "id": "arm", "summary": SUMMARY,
          "destination": {"goal": "Pick up one real object", "due": "2026-10-22",
                          "conditions": [{"cond": "gate:twin_gap", "met": False, "why": "last evaluated fail"},
                                         {"cond": "kpi:rungs_green >= 22", "met": None, "why": "not measured"}],
                          "proposals": [{"record": "rec-000003", "key": "vibe-target", "value": "2026-10-29",
                                         "by": BY_AGENT, "ts": TS}]},
          "kpis": [{"id": "twin_gap", "title": "Twin gap", "level": 0, "unit": "rad", "direction": "lower",
                    "folder": "producers/arm", "latest": {"t": TS, "value": 0.031, "status": "measured", "n": 57},
                    "best": 0.029, "change": -0.002, "trend": None, "target": 0.02,
                    "slices": {"deployment": [{"value": "a", "kpi_value": 0.031, "n_runs": 57}]}, "omitted": 0}],
          "gates": [{"id": "twin_gap", "title": "Twin gap", "pass": False, "t": TS, "order": 3, "due": "2026-10-22",
                     "milestone": "First real pick"}],
          "needs": [{"target": "need:arm/bench-window", "source": "producer", "ask": "Which day is the bench window?",
                     "question_md": "…", "group": "blocking", "created": None, "default": None,
                     "media": ["f/work/self/producers/arm/media/bench.png"], "answer": None}],
          "sessions": [{"sid": "claude-code:7c1e", "agent": "claude-code", "account": "work", "host": H1, "host_name": "ws",
                        "title": "Arm tracking", "branch": "claude/arm-x", "model": "claude-opus-5-5", "word": "idle",
                        "live": True, "as_of": TS, "join": {"by": "branch", "rule": "claude/arm-*"}, "worked_s_24h": 0,
                        "open": [{"label": "Open in Claude", "href": "claude://code/continue?session=local_1"}]}],
          "worked_daily": [{"date": "2026-10-19", "s": 5400}],
          "timeline": [{"ts": TS, "kind": "gate", "text": "twin_gap fail (0.031 > 0.02)",
                        "ref": "f/work/self/producers/arm/kpi_series.jsonl"}],
          "memory": [{"id": "rec-000001", "scope": "ancestor", "track": "robot", "kind": "gotcha", "text": "agent worktrees get swept",
                      "why": None, "by": BY_AGENT, "ts": TS, "evidence": ["commit:1a2b3c4"], "status": "current"}],
          "claims": [{"id": "rec-000002", "kind": "done", "text": "Twin gap gate passes",
                      "target": {"kind": "gate", "id": "twin_gap"}, "verdict": None, "file": None, "by": BY_AGENT,
                      "ts": TS, "check": "disagrees", "why": "gate twin_gap last evaluated fail"}],
          "spec": {"pass": 40, "fail": 1, "notrun": 0, "notests": 2, "sha": "6ca26f2", "branch": "main", "lane_runs": 3,
                   "tree": "f/work/self/producers/spec-arm/tree.json"},
          "refs": {"note": "f/work/self/tracks/arm.md", "readme": "f/work/self/producers/arm/README.md",
                   "kpi": [{"folder": "producers/arm", "catalog": "f/work/self/producers/arm/kpi_catalog.json",
                            "series": "f/work/self/producers/arm/kpi_series.jsonl",
                            "runs": "f/work/self/producers/arm/runs_table.jsonl",
                            "needs": "f/work/self/producers/arm/needs.jsonl", "local_only": False}],
                   "tabs": [], "reports": []}, "problems": []}
BUNDLE = {"schema": "vt-bundle/1", "generated_at": TS, "vt": "0.4.0",
          "audience": {"kind": "share", "space": "work", "share": "public", "public": True},
          "capabilities": {}, "state": "state.json", "as_of": [{"as_of": TS}]}


TREE = {"schema": "vt-tree/1", "pinned": ["kestrel_grasp_agent"], "sections": ["Robots"],
        "tracks": [{"id": "kestrel_grasp_agent", "path": "~/kestrel_grasp_agent"},
                   {"id": "plover_sort_agent", "path": "/data/plover_sort_agent", "parent": "kestrel_grasp_agent",
                    "label": "Plover", "section": "Robots", "archived": True}]}


def mutate(base: dict, path: list, value=None, *, drop: bool = False) -> dict:
    """A deep copy of ``base`` with one value replaced (or dropped) at ``path``."""

    out = copy.deepcopy(base)
    node = out
    for key in path[:-1]:
        node = node[key]
    if drop:
        del node[path[-1]]
    else:
        node[path[-1]] = value
    return out


def without(base: dict, key: str) -> dict:
    return {k: v for k, v in base.items() if k != key}


def exported_detail() -> dict:
    out = copy.deepcopy(DETAIL)
    out["sessions"][0] = {k: v for k, v in out["sessions"][0].items() if k not in ("host", "host_name", "account", "open")}
    out["sessions"][0]["sid"] = "claude-code:9f2c4b1a7e3d"
    return out


# (schema, instance, valid?, why). Every invalid case is a mutation of a valid one above it.
CASES = [
    ("vt-space-1", SPACE, True, "a space"),
    ("vt-space-1", {**SPACE, "owner_hosts": []}, False, "at least one owner host"),
    ("vt-space-1", {**SPACE, "owner_hosts": ["laptop"]}, False, "a host is a uuid"),
    ("vt-space-1", {**SPACE, "owner_hosts": [H1, H1]}, False, "an owner host is listed once (uniqueItems)"),
    ("vt-space-1", {**SPACE, "members": [{"person": "a@example.com", "role": "edit"}]}, False,
     "members wait for the sharing addendum"),
    ("vt-space-1", {**SPACE, "owner": "nobody"}, False, "the owner is an email"),

    ("vt-track-1", TRACK, True, "a full note"),
    ("vt-track-1", {**TRACK, "x-note": "free"}, True, "x-* keys are free"),
    ("vt-track-1", {**TRACK, "vibe-sesions": {}}, False, "a typo in a vibe- key is refused"),
    ("vt-track-1", {**TRACK, "vibe-priority": True}, False, "YAML's `yes` is a boolean, never the integer 1"),
    ("vt-track-1", {**TRACK, "vibe-kpi": "/home/someone/x"}, False, "an absolute path must be a {local} ref"),
    ("vt-track-1", {**TRACK, "vibe-kpi": ["../outside"]}, False, "no '..'"),
    ("vt-track-1", {**TRACK, "vibe-kpi": ["producers/" + "x" * 150]}, False, "relative paths stay under 150 characters"),
    ("vt-track-1", {**TRACK, "vibe-kpi": [{"local": "~/.local/share/bench/kpi"}]}, True, "a local ref"),
    ("vt-track-1", {**TRACK, "vibe-kpi": ["bench_importer:~/.local/share/x"]}, False, "the <importer>:<path> form is retired"),
    ("vt-track-1", {**TRACK, "vibe-id": "Arm"}, False, "an id is lowercase"),
    ("vt-track-1", {**TRACK, "vibe-status": "running"}, False, "running is computed, not declared"),
    ("vt-track-1", {**TRACK, "vibe-done-when": ["rungs_green >= 22"]}, False, "a condition names its kind"),
    ("vt-track-1", {**TRACK, "vibe-done-when": ["gate:pick in Gripper"]}, False, "'in' names a track id"),
    ("vt-track-1", {**TRACK, "vibe-headline": "twin_gap in arm-child"}, True, "a headline from a descendant"),
    ("vt-track-1", {**TRACK, "vibe-sessions": {"repos": ["github.com/example/robot:arm/**"]}}, False,
     "repos are whole repos (path globs never matched)"),
    ("vt-track-1", {**TRACK, "vibe-spec": {"repo": "github.com/example/robot", "suites": {
        "twin": {"runner": "pytest", "start": "t", "command": "rm -rf /"}}}}, False, "a suite never carries a command"),
    ("vt-track-1", {**TRACK, "vibe-spec": {"repo": "github.com/example/robot", "suites": {
        "all": {"runner": "pytest", "start": "t"}}}}, False, "'all' is reserved"),
    ("vt-track-1", {**TRACK, "vibe-spec": {"suites": {"twin": {"runner": "pytest", "start": "t"}}}}, False,
     "a spec names its repo"),
    ("vt-track-1", {**TRACK, "vibe-spec": {"repo": "github.com/example/robot", "suites": {
        "twin": {"runner": "pytest"}}}}, False, "a pytest suite names its start"),
    ("vt-track-1", {**TRACK, "vibe-tabs": [{"title": "Matrix", "path": "tracks/arm/a:b.html"}]}, False,
     "':' is not a Windows name"),
    ("vt-track-1", {**TRACK, "vibe-project": "Robot"}, True, "vibe-project is deprecated (PEP 0011 §14), still read"),
    ("vt-track-1", {**TRACK, "vibe-project": ""}, False, "a deprecated vibe-project still names something"),
    ("vt-track-1", {**TRACK, "vibe-track": "worktrack"}, False, "the old marker is refused"),
    ("vt-track-1", without(TRACK, "vibe-title"), False, "a title is required"),
    ("vt-track-1", {**TRACK, "vibe-stall-hours": 0}, False, "a stall rule is positive"),

    ("vt-kpi-catalog-1", CATALOG, True, "a catalog"),
    ("vt-kpi-catalog-1", {**CATALOG, "gates": [{"id": "twin_gap", "order": -1}]}, False, "order >= 0"),
    ("vt-kpi-catalog-1", {**CATALOG, "kpis": [{"id": "x"}]}, False, "level is required (null = retired)"),
    ("vt-kpi-catalog-1", {**CATALOG, "kpis": [{"id": "x", "level": None}]}, True, "a retired KPI's level is null"),
    ("vt-kpi-catalog-1", {**CATALOG, "kpis": [{"id": "x", "level": 0, "headline_role": "Release Branch"}]}, False,
     "headline_role is a plain label"),
    ("vt-kpi-catalog-1", {**CATALOG, "unknown_but_open": 1}, True, "vt-kpi/1 stays open (PEP 0005)"),
    ("vt-kpi-point-1", {"schema": "vt-kpi-point/1", "kpi": "twin_gap", "t": TS, "value": None, "status": "not_measured"},
     True, "null, never 0"),
    ("vt-kpi-point-1", {"schema": "vt-kpi-point/1", "kpi": "twin_gap", "t": "yesterday", "value": 1}, False,
     "t is RFC 3339"),
    ("vt-kpi-point-1", {"schema": "vt-kpi-point/1", "kpi": "twin_gap", "t": "2026-10-20T22:41:03", "value": 1}, False,
     "t carries an offset"),
    ("vt-kpi-point-1", {"schema": "vt-kpi-point/1", "kpi": "twin_gap", "t": TS, "value": "0.3"}, False,
     "a value is a number"),
    ("vt-run-1", {"schema": "vt-run/1", "run_id": "r1", "t": TS, "metrics": {"attempts": 12}}, True, "a run"),
    ("vt-run-1", {"schema": "vt-run/1", "t": TS}, False, "a run has an id"),

    ("vt-need-1", NEED, True, "a need"),
    ("vt-need-1", {**NEED, "ask": "x" * 301}, False, "an ask is one line (the long text goes in question_md)"),
    ("vt-need-1", without(NEED, "ask"), False, "an ask is required"),
    ("vt-need-1", {**NEED, "evidence": ["the bench photo"]}, False, "evidence names its kind"),
    ("vt-need-1", {**NEED, "closed": "yes"}, False, "closed is a time, true or null"),
    ("vt-need-1", {**NEED, "closed": True}, True, "closed when the producer doesn't know when"),
    ("vt-need-1", {**NEED, "default": {"text": "wait", "applies_when": "after wave 4"}}, True, "an event-shaped default"),
    ("vt-need-1", {**NEED, "default": None}, True, "no default: silence never moves the loop"),
    ("vt-need-1", {**NEED, "options": [{"id": "thu", "label": "Thursday", "extra": 1}]}, False, "options are closed"),

    ("vt-event-1", EVENT, True, "a session.start"),
    ("vt-event-1", {**EVENT, "prompt": "secret"}, False, "no prompt field (metadata only)"),
    ("vt-event-1", {**EVENT, "account": "someone@example.com"}, False, "an account is a label, never an email"),
    ("vt-event-1", {**EVENT, "host": "laptop"}, False, "host is the uuid"),
    ("vt-event-1", without(EVENT, "sid"), False, "every event carries a sid"),
    ("vt-event-1", {**EVENT, "type": "host.alive"}, False, "liveness is the live file, not an event"),
    ("vt-event-1", {**EVENT, "kind": "daemon"}, False, "session kind enum"),
    ("vt-event-1", {**EVENT, "open": [{"label": "Resume", "command": "claude --resume 7c1e", "href": "claude://x"}]}, False,
     "an Open link is a command or an href, never both (oneOf: exactly one)"),
    ("vt-event-1", BEAT, True, "a beat"),
    ("vt-event-1", without(BEAT, "t1"), False, "a beat needs t0 t1 n"),
    ("vt-event-1", {**BEAT, "n": 0}, False, "a beat counts at least one entry"),
    ("vt-event-1", ASK, True, "an ask"),
    ("vt-event-1", {**ASK, "kind": "interactive"}, False, "ask kind enum"),
    ("vt-event-1", {**ASK, "label": "x" * 41}, False, "an ask label is at most 40 characters"),
    ("vt-event-1", BIND, True, "a bind"),
    ("vt-event-1", {**BIND, "by": "schedule"}, False, "bind by human|env|agent"),
    ("vt-event-1", {"schema": "vt-event/1", "id": "abcdef16", "ts": TS, "host": H1, "src": "codex/hook", "sid": "codex:019a",
                    "type": "turn.end", "turn": "t7", "outcome": "error",
                    "error": {"kind": "rate_limit", "resets_at": "2026-10-21T00:20:00Z"}}, True, "an error turn end"),
    ("vt-event-1", {"schema": "vt-event/1", "id": "abcdef16", "ts": TS, "host": H1, "src": "codex/hook", "sid": "codex:019a",
                    "type": "turn.end", "turn": "t7"}, False, "a turn end has its outcome"),

    ("vt-live-1", LIVE, True, "a live file"),
    ("vt-live-1", {**LIVE, "ttl_s": 5}, False, "live ttl >= 30 s"),
    ("vt-live-1", {**LIVE, "adapters": [{"name": "claude-code", "ok": True, "sees_all": True, "open": 41}]}, False,
     "open lists sids, not a count"),
    ("vt-adapter-1", STATUS, True, "an adapter status line"),
    ("vt-adapter-1", {"schema": "vt-adapter/1", "ok": True, "sessions": []}, False, "a status line only"),

    ("vt-record-1", MEMORY, True, "a memory"),
    ("vt-record-1", {**MEMORY, "text": "x" * 281}, False, "memory is one short line"),
    ("vt-record-1", {**MEMORY, "kind": "destination"}, False, "the destination lives in the note"),
    ("vt-record-1", CLAIM, True, "a done claim"),
    ("vt-record-1", without(CLAIM, "target"), False, "a done claim names what it claims"),
    ("vt-record-1", {**CLAIM, "kind": "plan", "steps": [{"text": "a", "status": "todo"}]}, False,
     "no plan steps: not a ticket tracker"),
    ("vt-record-1", {**REC, "type": "claim", "kind": "audit", "text": "Audit round 2", "verdict": "mixed",
                     "file": {"repo": "github.com/example/robot", "path": "reports/audits/2026-10-20-arm-r2.md"},
                     "effort": "xhigh"}, True, "an audit claim"),
    ("vt-record-1", {**REC, "type": "claim", "kind": "audit", "text": "Audit round 2"}, False,
     "an audit claim carries its verdict"),
    ("vt-record-1", {**REC, "type": "need", "item": {"ask": "Which day?"}}, False, "agent needs wait for the addendum"),
    ("vt-record-1", ANSWER, True, "an answer"),
    ("vt-record-1", {**ANSWER, "choice": "other"}, False, "an 'other' answer says what"),
    ("vt-record-1", {**ANSWER, "choice": "other", "text": "Friday, after the demo"}, True, "an 'other' answer with its words"),
    ("vt-record-1", {**ANSWER, "of": {"kind": "record", "id": "rec-000009"}}, False, "an answer answers a need"),
    ("vt-record-1", {**ANSWER, "of": "need:arm/bench-window"}, False,
     "targets are objects (a subagent sid can't be split from a string)"),
    ("vt-record-1", EDIT, True, "an edit"),
    ("vt-record-1", {**EDIT, "why": 'answer a1: "Pause it"\t\u00e9'}, True, "an edit carries the why it was made for (PEP 0029)"),
    ("vt-record-1", {**EDIT, "why": 7}, False, "an edit's why is a string"),
    ("vt-record-1", {**EDIT, "key": "vibe-kpi", "value": [{"local": "~/.ssh"}]}, False, "ref-bearing keys are writer-host only"),
    ("vt-record-1", {**EDIT, "key": "vibe-sessions"}, False, "join rules are writer-host only"),
    ("vt-record-1", without(EDIT, "base"), False, "an edit names the note version it was made against"),
    ("vt-record-1", CREATE, True, "a new note from a non-writer host"),
    ("vt-record-1", without(CREATE, "note"), False, "a create carries its note"),
    ("vt-record-1", {**REC, "by": BY_HUMAN, "type": "accept", "of": {"kind": "record", "id": "rec-000009"}}, True,
     "an accept"),
    ("vt-record-1", {**REC, "by": BY_HUMAN, "type": "accept", "of": {"kind": "need", "track": "arm", "id": "x"}}, False,
     "accept decides a record"),
    ("vt-record-1", {**REC, "by": BY_HUMAN, "type": "ack",
                     "of": {"kind": "ask", "sid": "claude-code:7c1e/agent-a12", "ask": "toolu_01"}}, True,
     "ack a subagent's ask"),
    ("vt-record-1", {**REC, "type": "ack"}, False, "ack names what it dismisses"),
    ("vt-record-1", {**REC, "by": {"agent": "codex"}, "type": "ack", "of": {"kind": "record", "id": "x1234567"}}, False,
     "by always carries the person"),

    ("vt-share-1", SHARE, True, "a public share"),
    ("vt-share-1", {**SHARE, "audience": {"public": True, "emails": ["a@b.co"]}}, False, "public stands alone"),
    ("vt-share-1", {**SHARE, "audience": {"link": True}}, False, "link (bearer) shares wait for the addendum"),
    ("vt-share-1", {**SHARE, "subtree": True}, False, "a public share lists every track; children never join it silently"),
    ("vt-share-1", {**SHARE, "audience": {"domains": ["example.com"]}, "subtree": True}, False, "nor does a domain share"),
    ("vt-share-1", {**SHARE, "id": "me", "audience": {"emails": ["owner@example.com"]}, "subtree": True,
                    "include": {"sessions": "rows", "memory": True, "claims": True, "tabs": True, "reports": True}},
     True, "an email share may follow subtrees"),
    ("vt-share-1", {**SHARE, "include": {"sessions": "all"}}, False, "include levels are fixed"),
    ("vt-share-1", {**SHARE, "audience": {}}, False, "an audience is required"),
    ("vt-share-1", {**SHARE, "audience": {"emails": []}}, False, "an emails audience names someone"),

    ("vt-state-1", STATE, True, "an owner state.json"),
    ("vt-state-1", {"schema": "vt-state/1", "tracks": [SUMMARY]}, True, "an export's state.json: no hosts, no compute time"),
    ("vt-state-1", {**STATE, "generated_at": TS}, False, "compute time lives in bundle.json only"),
    ("vt-state-1", mutate(STATE, ["tracks", 0, "state", "word"], "0"), False, "an unknown state word"),
    ("vt-state-1", mutate(STATE, ["tracks", 0, "total_sessions_all_tracks"], 9), False,
     "no cross-track totals inside a track record"),
    ("vt-state-1", mutate(STATE, ["tracks", 0, "detail"], "/home/someone/x.json"), False, "refs are bundle-relative"),
    ("vt-state-1", mutate(STATE, ["tracks", 0, "answer", "moving", "word"], "running"), False, "moving is moving|still|null"),
    ("vt-state-track-1", DETAIL, True, "a track file"),
    ("vt-state-track-1", mutate(DETAIL, ["claims", 0, "check"], "trusted"), False, "a claim is checked, never trusted"),
    ("vt-state-track-1", mutate(DETAIL, ["sessions", 0, "live"], "yes"), False, "live is true, false or null (unknown)"),
    ("vt-state-track-1", {**DETAIL, "claim_precision": {}}, False, "claim precision waits (later, additive)"),
    ("vt-state-track-1", mutate(DETAIL, ["timeline"], [DETAIL["timeline"][0]] * 201), False, "a timeline holds at most 200"),
    # PEP 0011 §14 (2026-10-25, one concept: a track): memory scope "project" is deprecated, still read in both modes
    ("vt-state-track-1", mutate(mutate(DETAIL, ["memory", 0, "scope"], "project"), ["memory", 0, "track"], drop=True), True,
     "an old file's memory scope project (deprecated) still reads"),
    ("vt-state-track-1", mutate(DETAIL, ["memory", 0, "scope"], "projects"), False, "a scope is ancestor, track or the deprecated project"),
    ("vt-state-track-1", mutate(DETAIL, ["memory", 0, "track"], "Robot"), False, "a memory's track is a track id"),
    ("vt-state-track-1", exported_detail(), True, "an exported session row: hashed sid, no host, account or open links"),

    # PEP 0024: Vibe Tracks' own tree file
    ("vt-tree-1", TREE, True, "a tree: a parent, a pin, a section, a label, an archived box"),
    ("vt-tree-1", {"schema": "vt-tree/1", "pinned": [], "sections": [], "tracks": []}, True, "an empty tree"),
    ("vt-tree-1", {**TREE, "schema": "vt-tree/2"}, False, "the schema is vt-tree/1"),
    ("vt-tree-1", mutate(TREE, ["tracks", 0, "id"], "has space"), False, "an id is a folder name"),
    ("vt-tree-1", mutate(TREE, ["tracks", 0, "path"], drop=True), False, "every entry names its folder"),
    ("vt-tree-1", mutate(TREE, ["tracks", 1, "archived"], "yes"), False, "archived is true or false"),
    ("vt-tree-1", mutate(TREE, ["tracks", 0, "status"], [{"at": TS, "status": "paused"}]), True,
     "an entry takes a key this version does not name (a later one, kept as written: no migration)"),
    ("vt-tree-1", mutate(TREE, ["colour"], "red"), False, "the file itself names only schema, pinned, sections and tracks"),
    ("vt-bundle-1", BUNDLE, True, "a share bundle"),
    ("vt-bundle-1", {**BUNDLE, "capabilities": {"recompute": True}}, False, "no recompute capability, ever"),
    ("vt-bundle-1", {**BUNDLE, "state": "../state.json"}, False, "state is the bundle's own state.json"),
    ("vt-bundle-1", {**BUNDLE, "audience": {"kind": "owner"}, "capabilities": {
        "rerun": True, "stop": True, "rename": True, "answer": True, "edit": True, "open_links": True, "processes": True},
        "as_of": [{"name": "ws", "as_of": TS}]}, True, "an owner bundle"),
]


class SchemaFilesTest(unittest.TestCase):
    def test_the_fifteen_schemas_are_there(self) -> None:
        # PEP 0024 adds vt-tree-1 (Vibe Tracks' own tree file over the boxes)
        self.assertEqual({p.name.removesuffix(".schema.json") for p in SCHEMAS.glob("*.schema.json")}, EXPECTED)
        self.assertEqual(set(schema.names()), EXPECTED)

    def test_every_file_is_json_dumps_indent_2(self) -> None:
        # build.py writes json.dumps(doc, indent=2, ensure_ascii=False) + "\n"; a hand edit that breaks the form shows here.
        for path in sorted(SCHEMAS.glob("*.schema.json")):
            text = path.read_text(encoding="utf-8")
            with self.subTest(path.name):
                self.assertEqual(text, json.dumps(json.loads(text), indent=2, ensure_ascii=False) + "\n")

    def test_every_schema_loads_in_both_modes_with_supported_keywords_only(self) -> None:
        for name in sorted(EXPECTED):
            with self.subTest(name):
                schema.validator(name, "strict")
                schema.validator(name, "read")
                self.assertEqual(schema.load(name)["$id"], f"https://vibetracks.dev/schemas/{name}.schema.json")

    @unittest.skipIf(Oracle is None, "jsonschema not installed")
    def test_every_schema_is_a_valid_draft_2020_12_schema(self) -> None:
        for name in sorted(EXPECTED):
            with self.subTest(name):
                Oracle.check_schema(schema.load(name))

    def test_an_unsupported_keyword_is_refused_when_a_schema_loads(self) -> None:
        with self.assertRaises(schema.SchemaError):
            schema.Validator({"type": "object", "dependentRequired": {"a": ["b"]}})
        with self.assertRaises(schema.SchemaError):
            schema.Validator({"$ref": "other.schema.json#/x"})

    def test_read_schemas_are_generated_never_kept(self) -> None:
        for name in sorted(EXPECTED):
            read = schema.relax(schema.load(name))
            self.assertNotIn('"additionalProperties": false', json.dumps(read))
        self.assertEqual(sorted(p.name for p in SCHEMAS.iterdir()), sorted(f"{n}.schema.json" for n in EXPECTED))

    def test_the_schemas_carry_no_private_paths_or_emails(self) -> None:
        for path in sorted(SCHEMAS.glob("*.schema.json")):
            with self.subTest(path.name):
                self.assertEqual(check._hits(path.read_text(encoding="utf-8"), [], []), [])


class CaseTest(unittest.TestCase):
    """Every hand-built case through both validators. Every invalid case is a mutation, and every one is refused."""

    def test_cases(self) -> None:
        self.assertGreaterEqual(len(CASES), 120)
        for name, instance, expect, why in CASES:
            with self.subTest(f"{name} {'valid' if expect else 'invalid'}: {why}"):
                ours = schema.validator(name).errors(instance)
                self.assertEqual(not ours, expect, ours[:2] or "unexpectedly valid")
                if Oracle is not None:
                    theirs = list(oracle(name).iter_errors(instance))
                    self.assertEqual(not theirs, expect, f"the oracle disagrees: {theirs[:1]}")

    def test_every_invalid_case_is_refused(self) -> None:
        refused = [why for name, instance, expect, why in CASES if not expect and not schema.validator(name).is_valid(instance)]
        invalid = [why for _n, _i, expect, why in CASES if not expect]
        self.assertEqual(refused, invalid)
        self.assertGreaterEqual(len(invalid), 70)

    def test_json_equality_is_not_python_equality(self) -> None:
        # const 1 must not accept true: Python says True == 1, JSON doesn't.
        self.assertFalse(schema.validator("vt-track-1").is_valid({**TRACK, "vibe-track": True}))
        self.assertTrue(schema.json_equal(1, 1.0))
        self.assertFalse(schema.json_equal([True], [1]))


class ReadModeTest(unittest.TestCase):
    """A newer peer's lines are kept in read mode: unknown fields ignored, unknown types skipped and counted."""

    NEWER = {**BEAT, "tokens": 1234}

    def test_an_unknown_field_is_refused_strict_and_kept_in_read_mode(self) -> None:
        self.assertFalse(schema.validator("vt-event-1", "strict").is_valid(self.NEWER))
        self.assertTrue(schema.validator("vt-event-1", "read").is_valid(self.NEWER))
        if Oracle is not None:
            self.assertFalse(oracle("vt-event-1").is_valid(self.NEWER))
            self.assertTrue(oracle("vt-event-1", "read").is_valid(self.NEWER))

    def test_read_mode_still_refuses_what_is_wrong(self) -> None:
        for broken in (without(self.NEWER, "sid"), {**self.NEWER, "host": "laptop"}, {**self.NEWER, "n": "many"}):
            self.assertFalse(schema.validator("vt-event-1", "read").is_valid(broken))

    def test_an_unknown_type_is_newer_than_me(self) -> None:
        self.assertNotIn("tool.span", schema.known_types("vt-event-1"))
        self.assertIn("beat", schema.known_types("vt-event-1"))
        # feedback: a person's row of a track's Feedback table (PEP 0018); spec and iteration: a requirement of the
        # track's black box and a declared candidate (PEP 0019)
        self.assertEqual(schema.known_types("vt-record-1"),
                         {"memory", "claim", "answer", "edit", "create", "accept", "reject", "ack", "feedback", "spec",
                          "iteration", "relation"})

    def test_an_unknown_vibe_key_is_refused_strict_and_loads_in_read_mode(self) -> None:
        newer = {**TRACK, "vibe-budget": 3}
        self.assertFalse(schema.validator("vt-track-1", "strict").is_valid(newer))
        self.assertTrue(schema.validator("vt-track-1", "read").is_valid(newer))

    def test_an_unknown_major_version_is_refused_plainly(self) -> None:
        name, why = schema.contract_for("vt-event/2")
        self.assertIsNone(name)
        self.assertIn("upgrade vt", why)
        self.assertEqual(schema.contract_for("vt-event/1"), ("vt-event-1", None))


# ---------------------------------------------------------------- the rules (scratch suite §5, synthetic data)


def point(kpi: str, t: str, value, role: str | None = "champion", **extra) -> dict:
    return {"schema": "vt-kpi-point/1", "kpi": kpi, "t": t, "value": value,
            **({"labels": {"role": role}} if role else {}), **extra}


class RulesTest(unittest.TestCase):
    SERIES = [point("sppm", "2026-10-10T09:00:00Z", 9.0, "reference"),
              point("sppm", "2026-10-12T09:00:00Z", 10.0, "champion"),
              point("sppm", "2026-10-13T09:00:00Z", 4.0, "candidate"),
              point("sppm", "2026-10-14T09:00:00Z", 11.0, "champion", slice={"env": "a"}),
              point("sppm", "2026-10-15T09:00:00Z", None, "champion", status="not_measured"),
              point("sppm", "2026-10-16T09:00:00Z", 12.0, "champion")]

    def test_headline_points_drop_reference_slices_and_nulls(self) -> None:
        mixed = rules.headline_points(self.SERIES, "sppm")
        self.assertEqual([(p["labels"]["role"], p["value"]) for p in mixed], [("champion", 10.0), ("candidate", 4.0),
                                                                              ("champion", 12.0)])

    def test_headline_role_keeps_the_champion_only(self) -> None:
        champ = rules.headline_points(self.SERIES, "sppm", "champion")
        self.assertEqual([p["value"] for p in champ], [10.0, 12.0])
        # WHY the role: with the candidate in, "improving" flips with every weak candidate.
        now = rules.parse_ts("2026-10-16T12:00:00Z")
        self.assertEqual(rules.improving(champ, now)["word"], "improving")

    def test_a_frozen_folder_is_unknown_never_flat(self) -> None:
        frozen = [point("rungs_green", "2026-10-01T10:00:00Z", 15), point("rungs_green", "2026-10-04T19:03:00Z", 19)]
        out = rules.improving(frozen, NOW)
        self.assertIsNone(out["word"])
        self.assertEqual(out["why"], "no measurement in the last 7 d")
        live = frozen + [point("rungs_green", "2026-10-20T10:00:00Z", 21)]
        self.assertEqual(rules.improving(live, NOW)["word"], "improving")
        self.assertEqual((rules.improving(live, NOW)["from"], rules.improving(live, NOW)["to"]), (19, 21))

    def test_improving_reads_direction_and_the_flat_band(self) -> None:
        lower = [point("gap", "2026-10-12T00:00:00Z", 0.04), point("gap", "2026-10-20T00:00:00Z", 0.03)]
        self.assertEqual(rules.improving(lower, NOW, "lower")["word"], "improving")
        self.assertEqual(rules.improving(lower, NOW, "higher")["word"], "worse")
        flat = [point("x", "2026-10-12T00:00:00Z", 100.0), point("x", "2026-10-20T00:00:00Z", 100.5)]
        self.assertEqual(rules.improving(flat, NOW)["word"], "flat")
        self.assertEqual(rules.improving(flat[-1:], NOW)["why"], "one point only")
        self.assertIsNone(rules.improving([], NOW)["word"])

    def test_improving_compares_with_the_latest_point_at_or_before_the_window(self) -> None:
        pts = [point("x", "2026-10-10T00:00:00Z", 10.0), point("x", "2026-10-13T00:00:00Z", 20.0),
               point("x", "2026-10-20T00:00:00Z", 19.0)]
        out = rules.improving(pts, NOW)          # cut = Oct 14 00:40: the base is Oct 13's 20, not Oct 10's 10
        self.assertEqual((out["from"], out["word"]), (20.0, "worse"))

    def test_generated_at_is_never_a_producer_write(self) -> None:
        catalog = {**CATALOG, "generated_at": "2026-10-21T00:30:00Z"}
        series = [point("x", "2026-10-04T19:03:00Z", 19)]
        runs = [{"schema": "vt-run/1", "run_id": "r1", "t": "2026-10-04T18:00:00Z"}]
        needs = [{**NEED, "t": "2026-10-03T00:00:00Z"}]
        last = rules.last_producer_write(series, runs, needs)
        self.assertEqual(last, "2026-10-04T19:03:00Z")
        self.assertLess(rules.parse_ts(last), rules.parse_ts(catalog["generated_at"]))
        # re-running a converter on frozen data leaves "moving" still: its newest t is the source's
        self.assertLess(rules.parse_ts(last), NOW - timedelta(hours=24))
        self.assertIsNone(rules.last_producer_write([], [], []))

    def test_need_groups_first_match_wins(self) -> None:
        base = {"schema": "vt-need/1", "id": "n", "t": TS, "ask": "?", "default": {"text": "go"}}
        cases = [
            ({**base, "closed": True, "answered": True}, "done"),
            ({**base, "answered": "2026-10-20T00:00:00Z", "blocking": True}, "answered"),
            ({**base, "applied_default": True, "blocking": True}, "defaulted"),
            ({**base, "default": {"text": "go", "applies_at": "2026-10-20T00:00:00Z"}, "blocking": True}, "defaulted"),
            ({**base, "default": {"text": "go", "applies_at": "2026-10-22T00:00:00Z"}, "blocking": True}, "blocking"),
            ({**base, "default": None}, "no_default"),
            (base, "waiting"),
        ]
        for need, group in cases:
            with self.subTest(group=group, need=need):
                self.assertEqual(rules.need_group(need, NOW), group)
        self.assertEqual(rules.need_group(base, NOW, answered_by_person=True), "answered")
        counts = rules.need_counts([need for need, _ in cases], NOW)
        self.assertEqual(counts["waiting_on_you"], 3)
        self.assertEqual((counts["blocking"], counts["no_default"], counts["waiting"]), (1, 1, 1))

    def test_the_latest_need_line_per_id_wins(self) -> None:
        lines = [{**NEED, "t": "2026-10-20T00:00:00Z"}, {**NEED, "t": "2026-10-20T01:00:00Z", "closed": True},
                 {**NEED, "id": "other", "t": "2026-10-19T00:00:00Z"}]
        latest = rules.latest_needs(lines)
        self.assertEqual([(n["id"], bool(n.get("closed"))) for n in latest], [("other", False), ("bench-window", True)])

    def test_gate_verdicts_take_the_latest_evaluation_in_order(self) -> None:
        catalog = {"schema": "vt-kpi-catalog/1", "kpis": [],
                   "gates": [{"id": "b", "order": 2}, {"id": "a", "order": 1}, {"id": "c"}]}
        series = [point("a", "2026-10-19T00:00:00Z", 0.4) | {"pass": False},
                  point("a", "2026-10-20T00:00:00Z", 0.6) | {"pass": True},
                  point("b", "2026-10-20T00:00:00Z", 0.1) | {"pass": False}]
        verdicts = rules.gate_verdicts(catalog, series)
        self.assertEqual([(g["id"], g["pass"]) for g in verdicts], [("a", True), ("b", False), ("c", None)])

    def test_liveness_is_a_list_never_a_history(self) -> None:
        self.assertEqual([rules.liveness(s, LIVE, NOW) for s in ("claude-code:a", "claude-code:b", "claude-code:c", "codex:x")],
                         [True, None, False, None])
        self.assertIsNone(rules.liveness("claude-code:a", LIVE, NOW + timedelta(minutes=11)), "a stale file is unknown")
        self.assertIsNone(rules.liveness("claude-code:a", None, NOW))
        resumed = {**LIVE, "adapters": [{**LIVE["adapters"][0], "open": ["claude-code:c"]}]}
        self.assertTrue(rules.liveness("claude-code:c", resumed, NOW), "a resumed session is live again once listed")

    def test_worked_time_from_one_beat_per_minute_equals_the_entry_rule(self) -> None:
        # Entries every 2 min from 11:31 to 11:57, the t-waiting fixture's shape: 26 min of gaps <= 15 min.
        start = datetime(2026, 10, 9, 18, 31, tzinfo=timezone.utc)
        entries = [start + timedelta(minutes=2 * i) for i in range(14)]
        beats = [(t, t) for t in entries]                      # one entry per closed minute: t0 == t1
        from_beats = rules.worked_seconds([t for beat in beats for t in beat], start - timedelta(days=1))
        self.assertEqual(from_beats, rules.worked_seconds(entries, start - timedelta(days=1)))
        self.assertEqual(from_beats, 1560)
        gap = [start, start + timedelta(minutes=16)]
        self.assertEqual(rules.worked_seconds(gap, start), 0, "a gap over 15 min is not worked time")


def reference_join(session: dict, notes: dict, parents: dict) -> tuple[str | None, str]:
    """PEP 0011 §2.4's order on synthetic notes. Core lane A's join.py replaces this reference with the real one; these
    cases are the ones it must keep (WHY branch before parent: a lane agent launched from a dispatcher bound to its own
    track joins the track its branch names)."""

    import fnmatch

    if session.get("bind"):
        return session["bind"], "bind"
    for track, rules_ in notes.items():
        if any(fnmatch.fnmatch(session.get("branch") or "", b) for b in rules_.get("branches", [])):
            return track, "branch"
    if session.get("parent") in parents:
        return parents[session["parent"]], "parent"
    for track, rules_ in notes.items():
        if any(t.lower() in (session.get("title") or "").lower() for t in rules_.get("titles", [])):
            return track, "title"
    for track, rules_ in notes.items():
        if (session.get("repo") or "") in rules_.get("repos", []):
            return track, "repo"
    return None, "other"


class JoinOrderTest(unittest.TestCase):
    NOTES = {"tooling": {"branches": ["claude/tooling-*", "vt/tooling-*"], "repos": ["github.com/example/tooling"]},
             "arm": {"branches": ["claude/arm-*", "vt/arm-*"], "titles": ["arm tracking"]},
             "vision": {"branches": ["vt/vision-*"], "titles": ["vision bench"]},
             "robot": {"repos": ["github.com/example/robot"]}}
    PARENTS = {"claude-code:dispatcher": "tooling"}

    def test_cases(self) -> None:
        cases = [
            ({"parent": "claude-code:dispatcher", "branch": "vt/arm-producer", "repo": "github.com/example/robot"},
             ("arm", "branch"), "a lane subagent joins its branch's track, not its dispatcher's"),
            ({"parent": "claude-code:dispatcher", "branch": "main", "repo": "github.com/example/tooling"},
             ("tooling", "parent"), "a scout in the dispatcher's own checkout stays with the dispatcher"),
            ({"branch": "main", "title": "Vision bench · environments", "repo": "github.com/example/robot"},
             ("vision", "title"), "a loop joins by title before the project catch-all"),
            ({"branch": "main", "title": "Something else", "repo": "github.com/example/robot"},
             ("robot", "repo"), "an unmatched session joins the project by repo"),
            ({"branch": "main", "title": "Something else", "repo": "local/elsewhere"}, (None, "other"),
             "otherwise Other sessions"),
            ({"bind": "vision", "branch": "vt/arm-producer"}, ("vision", "bind"), "a bind wins over everything"),
        ]
        for session, expect, why in cases:
            with self.subTest(why):
                self.assertEqual(reference_join(session, self.NOTES, self.PARENTS), expect)


# ---------------------------------------------------------------- vt check end to end


def write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def jsonl(*lines: dict) -> str:
    return "".join(json.dumps(line) + "\n" for line in lines)


def note(track_id: str, **keys) -> str:
    data = {"vibe-track": 1, "vibe-id": track_id, "vibe-title": track_id.title(), **keys}
    return "---\n" + yaml.safe_dump(data, sort_keys=False) + "---\n\nREADME.\n"


class CheckCommandTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.space = self.tmp / "work"
        write(self.space / "space.yaml", yaml.safe_dump(SPACE))
        write(self.space / ".folder-sync.toml", 'project = "work"\nbucket = "folder-sync"\npeers_dir = "hosts"\n')
        write(self.space / "tracks" / "robot.md", note("robot", **{"vibe-done-when": ["kpi:picks >= 1 in arm"]}))
        write(self.space / "tracks" / "arm.md", note("arm", **{"vibe-parent": "robot", "vibe-kpi": ["producers/arm"]}))
        write(self.space / "producers" / "arm" / "kpi_catalog.json", json.dumps(
            {**CATALOG, "kpis": [{"id": "picks", "level": 0, "direction": "higher"}]}))
        write(self.space / "producers" / "arm" / "kpi_series.jsonl", jsonl(point("picks", "2026-10-20T10:00:00Z", 1)))
        write(self.space / "events" / H1 / "2026-10-20.jsonl", jsonl({**BEAT, "id": "beat-0001"}))
        self.env = mock.patch.dict(os.environ, {"HOME": str(self.tmp / "home"), "USERPROFILE": str(self.tmp / "home"),
                                                "VT_HOME": str(self.tmp / "home" / ".vibetracks")})
        self.env.start()

    def tearDown(self) -> None:
        self.env.stop()
        self._tmp.cleanup()

    def vt(self, *argv: str) -> tuple[int, check.Report]:
        with redirect_stdout(io.StringIO()):
            code, report, _ = check.run([*argv, "--now", "2026-10-21T00:40:00Z"])
        return code, report

    def assertProblem(self, report: check.Report, level: str, fragment: str) -> None:
        found = [p for p in report.problems if p.level == level and fragment in p.what]
        self.assertTrue(found, f"no {level} with {fragment!r} in {[(p.level, p.what) for p in report.problems]}")

    def test_a_clean_space_passes(self) -> None:
        code, report = self.vt(str(self.space))
        self.assertEqual(code, 0, [p.as_dict() for p in report.problems])
        self.assertEqual(report.count("error"), 0)
        self.assertGreaterEqual(report.files, 6)

    def test_exit_1_on_any_error(self) -> None:
        write(self.space / "events" / H1 / "2026-10-20.jsonl", jsonl({**BEAT, "id": "beat-0001", "n": "many"}))
        code, report = self.vt(str(self.space))
        self.assertEqual(code, 1)
        self.assertProblem(report, "error", "n: expected integer")

    def test_strict_refuses_an_unknown_field_in_own_files_and_the_default_shows_it(self) -> None:
        write(self.space / "events" / H1 / "2026-10-20.jsonl", jsonl({**BEAT, "id": "beat-0001", "tokens": 3}))
        code, report = self.vt(str(self.space), "--strict")
        self.assertEqual(code, 1)
        self.assertProblem(report, "error", "tokens: unknown field")
        code, report = self.vt(str(self.space))
        self.assertEqual(code, 0, "without --strict it is shown, never silent, and never fatal")
        self.assertProblem(report, "warning", "tokens: unknown field (--strict refuses it)")

    def test_a_newer_peers_line_is_kept_in_read_mode(self) -> None:
        peer = self.space / "hosts" / H2 / "events" / H2 / "2026-10-20.jsonl"
        write(peer, jsonl({**BEAT, "id": "beat-0002", "host": H2, "tokens": 3},
                          {**BEAT, "id": "span-0001", "host": H2, "type": "tool.span"}))
        for flags in ((), ("--strict",)):
            code, report = self.vt(str(self.space), *flags)
            self.assertEqual(code, 0, [p.as_dict() for p in report.problems])
            self.assertEqual(report.newer, 1, "the unknown type is skipped and counted, never fatal")
            self.assertEqual(report.lines, 4)
            self.assertFalse([p for p in report.problems if p.level != "note" and H2 in p.where], report.problems)
        # the same two lines as this host's own are refused by --strict
        write(self.space / "events" / H1 / "2026-10-20.jsonl", jsonl({**BEAT, "id": "beat-0002", "tokens": 3},
                                                                    {**BEAT, "id": "span-0001", "type": "tool.span"}))
        code, report = self.vt(str(self.space), "--strict")
        self.assertEqual(code, 1)
        self.assertProblem(report, "error", "tokens: unknown field")
        self.assertProblem(report, "error", "unknown vt-event/1 type 'tool.span'")

    def test_own_unknown_type_is_an_error_under_strict(self) -> None:
        write(self.space / "events" / H1 / "2026-10-20.jsonl", jsonl({**BEAT, "id": "span-0001", "type": "tool.span"}))
        self.assertEqual(self.vt(str(self.space), "--strict")[0], 1)
        code, report = self.vt(str(self.space))
        self.assertEqual(code, 0)
        self.assertProblem(report, "warning", "unknown vt-event/1 type 'tool.span' (--strict refuses it)")

    def test_pep_0010s_old_event_path_is_refused(self) -> None:
        write(self.space / "hosts" / H1 / "events" / "2026-10-20.jsonl", jsonl({**BEAT, "id": "beat-0009"}))
        code, report = self.vt(str(self.space))
        self.assertEqual(code, 1)
        self.assertProblem(report, "error", "PEP 0010's old path")

    def test_line_rules(self) -> None:
        write(self.space / "events" / H1 / "2026-10-20.jsonl", jsonl(
            {**BEAT, "id": "beat-0001", "host": H2},                       # host differs from its folder
            {**BEAT, "id": "beat-0002", "ts": "2026-10-21T01:00:00Z"},     # 20 min in the future
            {**BEAT, "id": "beat-0003"}, {**BEAT, "id": "beat-0003"}) + '{"schema": "vt-event/1", "id": "torn')
        code, report = self.vt(str(self.space))
        self.assertEqual(code, 1)
        self.assertProblem(report, "error", f"must equal its folder {H1}")
        self.assertProblem(report, "error", "more than 2 minutes in the future")
        self.assertProblem(report, "warning", "repeats")
        self.assertProblem(report, "warning", "no newline")
        self.assertEqual(report.torn, 1)

    def test_a_torn_last_line_alone_is_not_an_error(self) -> None:
        path = self.space / "events" / H1 / "2026-10-20.jsonl"
        write(path, path.read_text(encoding="utf-8") + '{"schema": "vt-ev')
        code, report = self.vt(str(self.space))
        self.assertEqual((code, report.torn), (0, 1))

    def test_a_broken_line_before_the_last_is_an_error(self) -> None:
        # Only the last line may be torn (a write in progress); a broken line with good lines after it is damage.
        path = self.space / "events" / H1 / "2026-10-20.jsonl"
        good = path.read_text(encoding="utf-8")
        write(path, good + '{"schema": "vt-ev\n' + good)
        code, report = self.vt(str(self.space))
        self.assertEqual((code, report.torn), (1, 0))
        self.assertProblem(report, "error", "not JSON")

    def test_an_unmeasured_point_is_null_never_0(self) -> None:
        write(self.space / "producers" / "arm" / "kpi_series.jsonl",
              jsonl(point("picks", "2026-10-20T10:00:00Z", 0, status="not_measured")))
        code, report = self.vt(str(self.space))
        self.assertEqual(code, 1)
        self.assertProblem(report, "error", "null, never 0")

    def test_retired_keys_are_named(self) -> None:
        write(self.space / "tracks" / "arm.md", note("arm", **{"vibe-parent": "robot", "vibe-audits": ["x/*.md"]}))
        code, report = self.vt(str(self.space / "tracks" / "arm.md"), "--strict")
        self.assertEqual(code, 1)
        self.assertProblem(report, "error", "vibe-audits is retired: use audit claims")
        self.assertFalse([p for p in report.problems if "vibe-audits: unknown field" in p.what], "named once, not twice")
        code, report = self.vt(str(self.space / "tracks" / "arm.md"))
        self.assertEqual(code, 0, "without --strict a retired key is a warning")
        self.assertProblem(report, "warning", "vibe-audits is retired")

    def test_a_deprecated_vibe_project_is_read_as_the_parent_and_warned_never_refused(self) -> None:
        """PEP 0011 §14 (Zach, Oct 25: "one concept. that of a track"): an old note naming its project by title loads as a
        sub-track of the track it names, even under --strict, and vt check says so as a warning."""

        write(self.space / "tracks" / "arm.md", note("arm", **{"vibe-project": "Robot", "vibe-kpi": ["producers/arm"]}))
        for strict in ((), ("--strict",)):
            code, report = self.vt(str(self.space), *strict)
            self.assertEqual(code, 0, [p.as_dict() for p in report.problems])
            self.assertProblem(report, "warning", "vibe-project 'Robot' is deprecated and read as vibe-parent: robot")
            self.assertFalse([p for p in report.problems if p.level == "error"], "a deprecated key is never an error")
            # the tree reads it as robot's sub-track: robot's ` in arm` condition is inside its subtree
            self.assertFalse([p for p in report.problems if "not inside this track's subtree" in p.what])
        # beside a vibe-parent it is ignored, and said so; naming nothing, the track stays top-level, said so
        write(self.space / "tracks" / "arm.md", note("arm", **{"vibe-parent": "robot", "vibe-project": "Robot"}))
        code, report = self.vt(str(self.space), "--strict")
        self.assertEqual(code, 0)
        self.assertProblem(report, "warning", "is deprecated and ignored: vibe-parent robot says where this track sits")
        write(self.space / "tracks" / "arm.md", note("arm", **{"vibe-project": "No Such Thing"}))
        code, report = self.vt(str(self.space / "tracks"), "--strict")
        self.assertProblem(report, "warning", "names no track in this space: shown at top level")
        self.assertProblem(report, "error", "'arm' is not inside this track's subtree")   # robot's ` in arm`, now true

    def test_an_old_bundles_project_memory_scope_is_a_warning(self) -> None:
        bundle = self.tmp / "bundle"
        doc = mutate(mutate(DETAIL, ["memory", 0, "scope"], "project"), ["memory", 0, "track"], drop=True)
        write(bundle / "tracks" / "arm.json", json.dumps(doc))
        for strict in ((), ("--strict",)):
            code, report = self.vt(str(bundle / "tracks" / "arm.json"), *strict)
            self.assertEqual(report.count("error"), 0, [p.as_dict() for p in report.problems])
            self.assertProblem(report, "warning", 'memory[0].scope: "project": Deprecated 2026-10-25')

    def test_a_typo_inside_a_nested_key_is_never_silent(self) -> None:
        write(self.space / "tracks" / "arm.md", note("arm", **{"vibe-parent": "robot",
                                                              "vibe-sessions": {"brances": ["vt/arm-*"]}}))
        code, report = self.vt(str(self.space))
        self.assertEqual(code, 0)
        self.assertProblem(report, "warning", "vibe-sessions.brances: unknown field (--strict refuses it)")
        self.assertEqual(self.vt(str(self.space), "--strict")[0], 1)

    def test_an_old_note_is_refused_with_its_marker_named(self) -> None:
        write(self.space / "tracks" / "old.md", "---\nvibe-track: worktrack\nvibe-id: old\nvibe-title: Old\n"
                                                 "vibe-adapter: x\n---\n")
        code, report = self.vt(str(self.space / "tracks" / "old.md"))
        self.assertEqual(code, 1)
        self.assertProblem(report, "error", "retired marker")
        self.assertProblem(report, "error", "vibe-adapter is retired")

    def test_the_id_is_the_file_name(self) -> None:
        write(self.space / "tracks" / "arm.md", note("arm2", **{"vibe-parent": "robot"}))
        code, report = self.vt(str(self.space))
        self.assertProblem(report, "error", "must equal the file name 'arm'")

    def test_the_tree(self) -> None:
        write(self.space / "tracks" / "arm.md", note("arm", **{"vibe-parent": "nowhere"}))
        write(self.space / "tracks" / "a.md", note("a", **{"vibe-parent": "b"}))
        write(self.space / "tracks" / "b.md", note("b", **{"vibe-parent": "a"}))
        code, report = self.vt(str(self.space))
        self.assertEqual(code, 1)
        self.assertProblem(report, "error", "vibe-parent 'nowhere' is not a track in this space")
        self.assertProblem(report, "error", "vibe-parent cycle")
        self.assertProblem(report, "error", "'arm' is not inside this track's subtree")

    def test_ids_are_unique_across_spaces(self) -> None:
        home = self.tmp / "home-space"
        write(home / "space.yaml", yaml.safe_dump({**SPACE, "name": "home-space"}))
        write(home / "tracks" / "arm.md", note("arm"))
        code, report = self.vt(str(self.space), str(home))
        self.assertEqual(code, 1)
        self.assertProblem(report, "error", "unique across spaces")

    @unittest.skipIf(os.name == "nt", "Windows cannot make these names (a colon, case twins): the check exists so "
                                      "another OS never syncs them to a Windows machine")
    def test_names_that_differ_only_in_case_and_illegal_names(self) -> None:
        write(self.space / "tracks" / "arm" / "Matrix.html", "<p>")
        write(self.space / "tracks" / "arm" / "matrix.html", "<p>")
        write(self.space / "tracks" / "arm" / "a:b.html", "<p>")
        write(self.space / "tracks" / "arm" / "con.txt", "x")
        code, report = self.vt(str(self.space))
        self.assertEqual(code, 1)
        # WHY probed: on a case-insensitive filesystem (a Mac's default) the second write overwrote the first, so
        # there is no pair to find; the illegal names below still are
        folder = self.space / "tracks" / "arm"
        (folder / "CaseProbe").write_text("x", encoding="utf-8")
        sensitive = not (folder / "caseprobe").exists()
        (folder / "CaseProbe").unlink()
        if sensitive:
            self.assertProblem(report, "error", "differ only in case")
        self.assertProblem(report, "error", "'a:b.html' is not a legal file name on Windows")
        self.assertProblem(report, "error", "'con.txt' is not a legal file name on Windows")

    def test_host_local_refs_are_warnings_only(self) -> None:
        write(self.space / "tracks" / "arm.md", note("arm", **{"vibe-parent": "robot", "vibe-kpi": [
            "producers/arm", {"local": "~/.local/share/bench/kpi"}], "vibe-readme": {"repo": "github.com/example/robot",
                                                                                 "path": "README.md"}}))
        code, report = self.vt(str(self.space))
        self.assertEqual(code, 0, [p.as_dict() for p in report.problems])
        self.assertProblem(report, "warning", "resolves only on the host that has it")
        self.assertProblem(report, "warning", "resolves only on hosts whose config.toml [repos] maps that repo")

    def test_a_missing_relative_ref_is_shown(self) -> None:
        write(self.space / "tracks" / "arm.md", note("arm", **{"vibe-parent": "robot", "vibe-kpi": ["producers/amr"]}))
        code, report = self.vt(str(self.space))
        self.assertEqual(code, 0)
        self.assertProblem(report, "warning", "'producers/amr' is not in this space")

    def test_a_producer_held_by_two_machines_is_warned(self) -> None:
        write(self.space / "hosts" / H2 / "producers" / "arm" / "kpi_series.jsonl",
              jsonl(point("picks", "2026-10-20T11:00:00Z", 2)))
        code, report = self.vt(str(self.space))
        self.assertEqual(code, 0)
        self.assertProblem(report, "warning", "held by 2 machines")

    def test_shares(self) -> None:
        write(self.space / "shares" / "public.yaml", yaml.safe_dump({**SHARE, "tracks": ["robot"]}))
        code, report = self.vt(str(self.space))
        self.assertEqual(code, 0)
        self.assertProblem(report, "warning", "has a child 'arm' this share does not list")
        write(self.space / "shares" / "other.yaml", yaml.safe_dump({**SHARE, "tracks": ["robot", "arm"]}))
        code, report = self.vt(str(self.space))
        self.assertProblem(report, "error", "share id 'public' must equal the file name 'other'")

    def test_sync_rules(self) -> None:
        write(self.space / ".folder-sync.toml", 'project = "work"\nbucket = "folder-sync"\npeers_dir = "peers"\n')
        code, report = self.vt(str(self.space), "--sync")
        self.assertEqual(code, 1)
        self.assertProblem(report, "error", "peers_dir is 'peers'")
        self.assertProblem(report, "note", "single-writer rule not checked")

    def test_the_single_writer_rule(self) -> None:
        home = self.tmp / "home"
        write(home / ".folder-sync" / "host.json", json.dumps({"schema": "folder-sync-host/1", "id": H2, "name": "laptop",
                                                                "created_at": TS}))
        write(home / ".vibetracks" / "config.toml", f'person = "owner@example.com"\n[spaces.work]\npath = "{self.space.as_posix()}"\n'
                                                     f'writer = "{H1}"\n')
        code, report = self.vt(str(self.space), "--sync")
        self.assertEqual(code, 1)
        self.assertProblem(report, "error", "propose a note with `vt new`, change one with `vt set`")
        write(home / ".vibetracks" / "config.toml", f'[spaces.work]\npath = "{self.space.as_posix()}"\nwriter = "{H2}"\n')
        self.assertEqual(self.vt(str(self.space), "--sync")[0], 0)

    def test_summary(self) -> None:
        write(self.space / "producers" / "arm" / "kpi_catalog.json", json.dumps(
            {**CATALOG, "generated_at": "2026-10-21T00:30:00Z",
             "kpis": [{"id": "picks", "level": 0, "direction": "higher"}, {"id": "rate", "level": 1}]}))
        write(self.space / "producers" / "arm" / "kpi_series.jsonl", jsonl(
            point("picks", "2026-10-10T10:00:00Z", 1), point("picks", "2026-10-20T10:00:00Z", 2),
            point("rate", "2026-10-20T10:00:00Z", 0.5), point("twin_gap", "2026-10-20T10:00:00Z", 0.03) | {"pass": False}))
        write(self.space / "producers" / "arm" / "needs.jsonl", jsonl(NEED, {**NEED, "id": "n2", "default": None,
                                                                            "blocking": False,
                                                                            "t": "2026-10-20T12:00:00Z"}))
        code, report = self.vt(str(self.space / "producers" / "arm"), "--summary")
        self.assertEqual(code, 0, [p.as_dict() for p in report.problems])
        (summary,) = report.summaries
        self.assertEqual(summary["newest_t"], "2026-10-20T22:41:03.117Z", "never generated_at")
        self.assertEqual([(k["id"], k["latest"]["value"], k["points"], k["points_7d"]) for k in summary["kpis"]],
                         [("picks", 2, 2, 1), ("rate", 0.5, 1, 1)])
        self.assertEqual([(g["id"], g["pass"]) for g in summary["gates"]], [("twin_gap", False)])
        self.assertEqual((summary["needs"]["blocking"], summary["needs"]["no_default"], summary["needs"]["waiting_on_you"]),
                         (1, 1, 2))
        out = io.StringIO()
        with redirect_stdout(out):
            check.main([str(self.space / "producers" / "arm"), "--summary", "--now", "2026-10-21T00:40:00Z"])
        self.assertIn("L0 picks", out.getvalue())
        self.assertIn("never generated_at", out.getvalue())

    def test_json_report(self) -> None:
        out = io.StringIO()
        with redirect_stdout(out):
            code = check.main([str(self.space), "--json", "--now", "2026-10-21T00:40:00Z"])
        doc = json.loads(out.getvalue())
        self.assertEqual((code, doc["ok"], doc["errors"]), (0, True, 0))
        self.assertEqual(set(doc), {"ok", "errors", "warnings", "files", "lines", "newer", "torn", "problems", "summaries"})


class PublishableTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.home = self.tmp / "person"
        self.repo = self.tmp / "repo"
        self.repo.mkdir()
        self.env = mock.patch.dict(os.environ, {"HOME": str(self.home), "USERPROFILE": str(self.home),
                                                "VT_HOME": str(self.home / ".vibetracks"), "GIT_AUTHOR_NAME": "Someone", "GIT_AUTHOR_EMAIL": "someone@example.com",
                                                "GIT_COMMITTER_NAME": "Someone",
                                                "GIT_COMMITTER_EMAIL": "someone@example.com"})
        self.env.start()
        self.git("init", "-q")
        write(self.repo / "README.md", "Synthetic: /home/fix/space and owner@example.com only.\n")
        self.commit("first")

    def tearDown(self) -> None:
        self.env.stop()
        self._tmp.cleanup()

    def git(self, *args: str) -> None:
        subprocess.run(["git", "-C", str(self.repo), *args], check=True, capture_output=True)

    def commit(self, message: str) -> None:
        self.git("add", "-A")
        self.git("-c", "commit.gpgsign=false", "commit", "-q", "-m", message)

    def vt(self) -> tuple[int, check.Report]:
        with redirect_stdout(io.StringIO()):
            code, report, _ = check.run([str(self.repo), "--publishable"])
        return code, report

    def test_a_clean_tree_and_history_pass(self) -> None:
        code, report = self.vt()
        self.assertEqual(code, 0, [p.as_dict() for p in report.problems])

    def test_this_machines_home_path_fails_in_the_tree(self) -> None:
        write(self.repo / "notes.md", f"see {self.home}/vt/work\n")
        code, report = self.vt()
        self.assertEqual(code, 1)
        self.assertTrue(any("home path" in p.what for p in report.problems))

    def test_a_private_term_deleted_from_the_tree_still_fails_in_history(self) -> None:
        write(self.home / ".vibetracks" / "publishable-deny.txt", "# private repos\nsecret-robot-repo\n")
        write(self.repo / "plan.md", "lives in secret-robot-repo\n")
        self.commit("leak")
        (self.repo / "plan.md").unlink()
        self.commit("remove")
        code, report = self.vt()
        self.assertEqual(code, 1)
        self.assertTrue(all("history" in p.what for p in report.problems if p.level == "error"))

    def test_emails_outside_example_domains_fail(self) -> None:
        write(self.repo / "a.md", "mail someone.real@gmail.com\n")
        self.assertEqual(self.vt()[0], 1)
        write(self.home / ".vibetracks" / "publishable-allow.txt", "someone.real@gmail.com\n")
        self.assertEqual(self.vt()[0], 0)


class CliTest(unittest.TestCase):
    def test_python_m_vibetracks_check_exits_0_and_1(self) -> None:
        with tempfile.TemporaryDirectory() as name:
            good = write(Path(name) / "producers" / "x" / "kpi_series.jsonl", jsonl(point("x", TS, 1.0)))
            bad = write(Path(name) / "bad" / "kpi_series.jsonl", jsonl(point("x", "yesterday", 1.0)))
            run = [sys.executable, "-m", "vibetracks", "check"]
            env = {**os.environ, "PYTHONPATH": str(REPO)}
            ok = subprocess.run([*run, str(good.parent)], capture_output=True, text=True, cwd=REPO, env=env)
            self.assertEqual(ok.returncode, 0, ok.stdout + ok.stderr)
            self.assertIn("0 errors", ok.stdout)
            ko = subprocess.run([*run, str(bad.parent)], capture_output=True, text=True, cwd=REPO, env=env)
            self.assertEqual(ko.returncode, 1, ko.stdout + ko.stderr)
            self.assertIn("does not match the allowed form", ko.stdout)


if __name__ == "__main__":
    unittest.main()
