"""The PEP 0019 fixture: one synthetic track with a spec item of every verb and method, feedback that became spec
items, and iterations of every source and verdict.

    python3 fixtures/iterations/make_iterations.py        (from anywhere; rewrites fixtures/iterations/spaces/)

Everything here is synthetic (this repo is public). The clock is ``context.json``'s, 2026-10-09T18:00Z, the fixtures'
shared calendar. ``tests/test_spec_items.py`` and ``tests/test_iterations.py`` hold ``vt state`` to the results and
verdicts written next to them below by hand.

The track ``t-chart`` (a made-up score chart) reads ``producers/app`` (three KPIs, each point stamped with the commit it
measured, and one issue), ``producers/rig`` (``iterations.jsonl``: three candidates a bench rig measured off main) and
its spec producer ``producers/spec-t-chart`` (release runs of the ``unit`` suite at five commits on main, and one clean
lane run). Its note scores iterations on ``chart_ms``, minimized (``vibe-objective``).

Tests (``unit:tests/…``): A ``test_chart.py::Chart::test_one_dot_per_iteration``, B ``…::test_axis_names_the_score``,
C ``test_peek.py::Peek::test_opens_in_place``, D ``test_demo.py::Demo::test_records_the_flow`` (its marker names
BB-030.1, PEP 0007's ``@proves``).

| run | commit | t | A | B | C | D | chart_ms | fps | bundle_kb |
|---|---|---|---|---|---|---|---|---|---|
| r1 release | a11ce0000001 | Oct 4 09:00 | fail | fail | fail | fail | 410 | 40 | 900 |
| r2 release | a11ce0000002 | Oct 5 09:00 | pass | fail | fail | pass | 380 | 42 | 880 |
| r3 release | a11ce0000003 | Oct 6 09:00 | pass | pass | fail | pass | 240 | 45 | 850 |
| r4 release | a11ce0000004 | Oct 7 09:00 | pass | pass | pass | pass | 230 | 48 | 830 |
| r5 release | a11ce0000005 | Oct 8 09:00 | pass | pass | pass | pass | 260 | 24 | 812 |
| r6 lane (clean) | b0b000000006 | Oct 8 13:00 | pass | pass | pass | pass | 205 | — | — |

Spec items (records; who and when in ``records()``):

| id | verb | verify | evidence | result now |
|---|---|---|---|---|
| BB-010.1 | shall | test | A | pass |
| BB-010.2 | shall | test | B | pass |
| BB-010.3 | shall | kpi | chart_ms <= 250 (latest 205) | pass |
| BB-010.4 | should | kpi | bundle_kb minimize (latest 812) | measured |
| BB-010.5 | shall | kpi | fps between 30 and 60 (latest 24) | fail |
| BB-020.1 | should | test | C | pass |
| BB-020.2 | shall | inspection | none | unverified (and not singular) |
| BB-030.1 | shall | demonstration | D, by its marker | pass |
| BB-030.2 | shall | test | none linked (added by an agent) | unverified |
| BB-040.1 | should | test | deferred | deferred |
| BB-040.2 | shall | test | withdrawn | (not listed) |

Shall % now: 4 of 7 (57.1). Iterations, scored on chart_ms (minimize), shalls first:

| id | candidate | shall % | chart_ms | verdict | best so far |
|---|---|---|---|---|---|
| G1-1 | main a11ce0000001 | 14.3 | 410 | failed (BB-010.1, BB-010.2, BB-010.3, BB-030.1) | — |
| G2-1 | main a11ce0000002 | 42.9 | 380 | failed (BB-010.2, BB-010.3) | — |
| G3-1 | main a11ce0000003 | 71.4 | 240 | kept (the first feasible) | 240 |
| G4-1 | main a11ce0000004 | 71.4 | 230 | kept | 230 |
| G5-1 | rig cfg-a (parent G4-1; measured twice, the latest wins) | 57.1 | 210 | kept | 210 |
| G5-2 | rig cfg-b (parent G4-1) | 57.1 | 225 | discarded | 210 |
| G5-3 | rig cfg-c (sibling of cfg-a) | 42.9 | 190 | failed (BB-010.5: fps 28) | 210 |
| G6-1 | main a11ce0000005 | 42.9 | 260 | failed (BB-010.3, BB-010.5) | 210 |
| G6-2 | declared it-0000c0de at b0b000000006 (parent G5-1; its lane run) | 57.1 | 205 | kept | 205 |

A second declared candidate (it-0000dead) is withdrawn and not listed.

Feedback (state.json's issues): fb-0000b001 became BB-010.2 (closed: red at r2, green from r3, quiet 3 days);
fb-0000b002 became BB-010.1 (green, day 2 of 3, never seen red); the producer's chart:slow-draw, overridden to have
become BB-010.3 (green since the lane commit's point, day 2 of 3); fb-0000b003 became BB-040.2, which is withdrawn
(missing; unguarded); fb-0000b004 became nothing (unguarded, as in PEP 0018).

The second track ``t-plain`` has none of it: its track file carries no spec_items, spec_score or iterations.
"""

from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
SPACE = HERE / "spaces" / "demo"
HOST = "b55e9683-7854-4121-a56a-9bae7c3ab1da"     # the synthetic fixture machine (fixtures/expected/context.json)
UTC = timezone.utc
TRACK = "t-chart"
SUITE = "unit"
TESTS = {"A": "tests/test_chart.py::Chart::test_one_dot_per_iteration",
         "B": "tests/test_chart.py::Chart::test_axis_names_the_score",
         "C": "tests/test_peek.py::Peek::test_opens_in_place",
         "D": "tests/test_demo.py::Demo::test_records_the_flow"}
MARKS = {"A": ["BB-010"], "B": ["BB-010"], "C": ["BB-020"], "D": ["BB-030.1"]}
C = {n: f"a11ce000000{n}" for n in range(1, 6)}
LANE = "b0b000000006"
#: (run id, channel, branch, commit, time, {test: pass | fail})
RUNS = [("r1", "release", "main", C[1], "2026-10-04T09:00:00Z", {"A": "fail", "B": "fail", "C": "fail", "D": "fail"}),
        ("r2", "release", "main", C[2], "2026-10-05T09:00:00Z", {"A": "pass", "B": "fail", "C": "fail", "D": "pass"}),
        ("r3", "release", "main", C[3], "2026-10-06T09:00:00Z", {"A": "pass", "B": "pass", "C": "fail", "D": "pass"}),
        ("r4", "release", "main", C[4], "2026-10-07T09:00:00Z", {"A": "pass", "B": "pass", "C": "pass", "D": "pass"}),
        ("r5", "release", "main", C[5], "2026-10-08T09:00:00Z", {"A": "pass", "B": "pass", "C": "pass", "D": "pass"}),
        ("r6", "lane", "lane/lazy-axis", LANE, "2026-10-08T13:00:00Z", {"A": "pass", "B": "pass", "C": "pass", "D": "pass"})]
#: (commit, point time, {kpi: value}); every point names the commit it measured (source.code_sha)
POINTS = [(C[1], "2026-10-04T09:30:00Z", {"chart_ms": 410, "fps": 40, "bundle_kb": 900}),
          (C[2], "2026-10-05T09:30:00Z", {"chart_ms": 380, "fps": 42, "bundle_kb": 880}),
          (C[3], "2026-10-06T09:30:00Z", {"chart_ms": 240, "fps": 45, "bundle_kb": 850}),
          (C[4], "2026-10-07T09:30:00Z", {"chart_ms": 230, "fps": 48, "bundle_kb": 830}),
          (C[5], "2026-10-08T09:30:00Z", {"chart_ms": 260, "fps": 24, "bundle_kb": 812}),
          (LANE, "2026-10-08T13:30:00Z", {"chart_ms": 205})]
CATALOG_APP = {"schema": "vt-kpi-catalog/1", "generated_at": "2026-10-08T13:30:00Z", "unit_of_iteration": "run",
               "title": "Score chart bench",
               "kpis": [{"id": "chart_ms", "title": "Chart draw time", "unit": "ms", "direction": "lower", "level": 0,
                         "description": "Milliseconds to draw the score chart of 500 iterations."},
                        {"id": "fps", "title": "Frames per second while panning", "unit": "fps", "direction": "higher",
                         "level": 1, "description": "Frames per second while the chart pans."},
                        {"id": "bundle_kb", "title": "Page bundle size", "unit": "kB", "direction": "lower", "level": 1,
                         "description": "The page's JavaScript, gzipped."}]}
ISSUES = [{"schema": "vt-issue/1", "id": "chart:slow-draw", "t": "2026-10-03T12:00:00Z", "kind": "failure",
           "title": "The score chart takes 400 ms to draw", "reported": "2026-10-03T12:00:00Z",
           "source": "producers/app/bench/2026-10-03.json", "kpi": "chart_ms", "severity": "degraded"}]
#: the bench rig's candidates (iterations.jsonl): cfg-a is measured twice, and its latest line wins
RIG = [{"schema": "vt-iteration/1", "id": "cfg-a", "t": "2026-10-07T15:00:00Z", "title": "Canvas renderer",
        "parent": f"main:{C[4]}", "kpis": {"chart_ms": 230, "fps": 50},
        "tests": {TESTS["A"]: "pass", TESTS["B"]: "pass"}},
       {"schema": "vt-iteration/1", "id": "cfg-b", "t": "2026-10-07T15:10:00Z", "title": "SVG renderer, pooled nodes",
        "parent": f"main:{C[4]}", "kpis": {"chart_ms": 225, "fps": 41},
        "tests": {TESTS["A"]: "pass", TESTS["B"]: "pass"}},
       {"schema": "vt-iteration/1", "id": "cfg-c", "t": "2026-10-07T15:20:00Z", "title": "Canvas, no frame cap",
        "sibling_of": "cfg-a", "kpis": {"chart_ms": 190, "fps": 28},
        "tests": {TESTS["A"]: "pass", TESTS["B"]: "pass"}},
       {"schema": "vt-iteration/1", "id": "cfg-a", "t": "2026-10-07T16:00:00Z", "title": "Canvas renderer",
        "parent": f"main:{C[4]}", "kpis": {"chart_ms": 210, "fps": 50},
        "tests": {TESTS["A"]: "pass", TESTS["B"]: "pass"},
        "links": [{"name": "rig log", "url": "https://rig.example.com/runs/cfg-a"}]}]

NOTE = f"""---
vibe-track: 1
vibe-id: {TRACK}
vibe-title: Score chart
vibe-priority: 1
vibe-goal: Every iteration on one chart, drawn in under 250 ms
vibe-kpi:
- producers/app
- producers/rig
vibe-objective:
  kpis:
  - {{id: chart_ms, weight: 1, direction: minimize}}
vibe-spec:
  repo: github.com/example/chart
  branch: main
  suites:
    unit: {{runner: unittest, start: tests, title: Unit tests}}
---

# Score chart

A synthetic track for black-box design (PEP 0019): its spec items are verified by tests and KPIs, feedback became some
of them, and its iterations come from commits on main, a bench rig and a declared lane candidate.
"""
PLAIN = """---
vibe-track: 1
vibe-id: t-plain
vibe-title: Plain track
vibe-priority: 2
---

# Plain track

No spec items, no objective, no iterations: its track file is what it would have been before PEP 0019.
"""
SPACE_YAML = f"""schema: vt-space/1
name: demo
title: Demo
owner: owner@example.com
owner_hosts: [{HOST}]
"""
ME = {"person": "owner@example.com", "via": "cli"}
AGENT = {"person": "owner@example.com", "agent": "claude-code", "model": "claude-opus-5-5",
         "sid": "claude-code:cccc3333-0000-4000-8000-000000000003", "via": "cli"}


def jsonl(lines: list[dict]) -> str:
    return "".join(json.dumps(line, ensure_ascii=False) + "\n" for line in lines)


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")


def spec_files() -> tuple[list[dict], dict[str, list[dict]]]:
    runs, items = [], {}
    for run_id, channel, branch, sha, t, results in RUNS:
        rows = []
        for name, result in results.items():
            marks = MARKS[name]
            rows.append({"schema": "vt-spec-check/1", "item_id": f"{SUITE}:{TESTS[name]}",
                         "title": TESTS[name].rsplit("::", 1)[-1], "suite": SUITE, "features": marks,
                         "purposes": {mark: f"{TESTS[name].rsplit('::', 1)[-1].replace('_', ' ')[5:]}" for mark in marks},
                         "status": result, "success": result == "pass", "ran": True})
        items[run_id] = rows
        passed = sum(1 for r in rows if r["success"])
        runs.append({"schema": "vt-run/1", "run_id": run_id, "t": t,
                     "facets": {"suite": SUITE, "channel": channel, "branch": branch, "sha": sha, "dirty": False},
                     "metrics": {"passed": passed, "failed": len(rows) - passed, "skipped": 0},
                     "items": {"path": f"items/{run_id}.jsonl", "n": len(rows)}})
    return runs, items


def series() -> list[dict]:
    return [{"schema": "vt-kpi-point/1", "kpi": kpi, "t": t, "value": value, "n": 1, "status": "measured",
             "source": {"code_sha": sha}} for sha, t, values in POINTS for kpi, value in values.items()]


def spec(n: int, ts: str, kind: str, sid: str, by: dict = ME, **fields) -> dict:
    return {"schema": "vt-record/1", "host": HOST, "id": f"rec-spec-{n:04d}", "ts": ts, "type": "spec", "track": TRACK,
            "by": by, "kind": kind, "target": {"kind": "spec", "id": sid}, **fields}


def feedback(n: int, ts: str, kind: str, rid: str, **fields) -> dict:
    return {"schema": "vt-record/1", "host": HOST, "id": f"rec-fb-{n:04d}", "ts": ts, "type": "feedback", "track": TRACK,
            "by": ME, "kind": kind, "target": {"kind": "issue", "id": rid}, **fields}


def iteration(n: int, ts: str, kind: str, key: str, **fields) -> dict:
    return {"schema": "vt-record/1", "host": HOST, "id": f"rec-it-{n:04d}", "ts": ts, "type": "iteration",
            "track": TRACK, "by": AGENT, "kind": kind, "target": {"kind": "iteration", "id": key}, **fields}


def records() -> list[dict]:
    quote = {"kind": "quote", "text": "I want this concept of Iteration", "ref": "Daily Note Oct 29"}
    return [
        spec(1, "2026-10-03T10:00:00Z", "added", "BB-010.1", feature="BB-010",
             statement="The score chart shall draw one point per iteration", verb="shall", verify="test",
             tests=[TESTS["A"]], sources=[quote]),
        spec(2, "2026-10-03T10:05:00Z", "added", "BB-010.3", feature="BB-010",
             statement="The score chart shall draw 500 iterations within 250 ms", verb="shall", verify="kpi",
             kpi={"id": "chart_ms", "op": "<=", "value": 250},
             sources=[{"kind": "note", "ref": "Vibe Tracks — Score chart (2026-10-02)"}]),
        spec(3, "2026-10-03T10:10:00Z", "added", "BB-010.4", feature="BB-010",
             statement="The page bundle should be as small as possible", verb="should", verify="kpi",
             kpi={"id": "bundle_kb", "op": "minimize"},
             sources=[{"kind": "paper", "ref": "Nielsen, Response Times: The 3 Important Limits (1993)"}]),
        spec(4, "2026-10-03T10:15:00Z", "added", "BB-010.5", feature="BB-010",
             statement="The score chart shall pan at 30 to 60 frames per second", verb="shall", verify="kpi",
             kpi={"id": "fps", "op": "between", "low": 30, "high": 60},
             sources=[{"kind": "url", "ref": "https://example.com/smooth-panning"}]),
        spec(5, "2026-10-03T10:20:00Z", "added", "BB-020.1", feature="BB-020",
             statement="The peek should open in place", verb="should", verify="test", tests=[f"{SUITE}:{TESTS['C']}"],
             sources=[{"kind": "quote", "text": "the drill in should really focus on just that one"}]),
        spec(6, "2026-10-03T10:25:00Z", "added", "BB-020.2", feature="BB-020",
             statement="The peek shall open beside the list and shall keep its width", verb="shall",
             verify="inspection", sources=[{"kind": "note", "ref": "PEP 0016 §5"}]),
        spec(7, "2026-10-03T10:30:00Z", "added", "BB-030.1", feature="BB-030",
             statement="The demo shall record the primary flow", verb="shall", verify="demonstration",
             sources=[{"kind": "quote", "text": "the first media is a short muted, looping hero video"}]),
        spec(8, "2026-10-03T10:35:00Z", "added", "BB-030.2", AGENT, feature="BB-030",
             statement="The demo shall play without sound", verb="shall", verify="test",
             sources=[{"kind": "feedback", "ref": "fb-0000b004"}]),
        spec(9, "2026-10-03T10:40:00Z", "added", "BB-040.1", feature="BB-040",
             statement="The chart should animate between two rulers", verb="should", verify="test", status="deferred",
             sources=[{"kind": "quote", "text": "We can switch what thoose top graphs are"}]),
        spec(10, "2026-10-03T10:45:00Z", "added", "BB-040.2", feature="BB-040",
             statement="The chart shall print", verb="shall", verify="test", sources=[quote]),
        feedback(1, "2026-10-04T12:00:00Z", "filed", "fb-0000b001", polarity="negative",
                 observed="The score chart's y axis says nothing", desired="Label the y axis with what the score is"),
        spec(11, "2026-10-04T13:00:00Z", "added", "BB-010.2", feature="BB-010",
             statement="The score chart shall name its score on the y axis", verb="shall", verify="test",
             tests=[TESTS["B"]], sources=[{"kind": "feedback", "ref": "fb-0000b001"}]),
        feedback(2, "2026-10-04T13:00:00Z", "filed", "fb-0000b001", became="BB-010.2"),
        spec(12, "2026-10-06T08:00:00Z", "edited", "BB-010.1",
             statement="The score chart shall draw one point per iteration, coloured by its verdict"),
        feedback(3, "2026-10-06T10:00:00Z", "override", "chart:slow-draw", became="BB-010.3"),
        feedback(4, "2026-10-07T09:30:00Z", "filed", "fb-0000b003", polarity="negative",
                 observed="The chart cannot be printed", desired="A print view", became="BB-040.2"),
        spec(13, "2026-10-07T10:00:00Z", "edited", "BB-040.2", withdrawn=True),
        feedback(5, "2026-10-07T12:00:00Z", "filed", "fb-0000b002", polarity="positive",
                 observed="Seeing every candidate as a dot is great", desired="Keep one dot per iteration",
                 became="BB-010.1"),
        feedback(6, "2026-10-07T12:30:00Z", "filed", "fb-0000b004", polarity="negative",
                 observed="The demo video plays with sound", desired="Muted, looping"),
        iteration(1, "2026-10-08T12:00:00Z", "added", "it-0000c0de", commits=[LANE], branch="lane/lazy-axis",
                  title="Lazy axis labels", parent="producers/rig#cfg-a"),
        iteration(2, "2026-10-08T14:00:00Z", "added", "it-0000dead", commits=["b0b000000007"], title="Abandoned"),
        iteration(3, "2026-10-08T14:05:00Z", "edited", "it-0000dead", withdrawn=True),
    ]


def main() -> None:
    write(SPACE / "space.yaml", SPACE_YAML)
    write(SPACE / "tracks" / f"{TRACK}.md", NOTE)
    write(SPACE / "tracks" / "t-plain.md", PLAIN)
    app = SPACE / "producers" / "app"
    write(app / "kpi_catalog.json", json.dumps(CATALOG_APP, indent=1) + "\n")
    write(app / "kpi_series.jsonl", jsonl(series()))
    write(app / "issues.jsonl", jsonl(ISSUES))
    write(SPACE / "producers" / "rig" / "iterations.jsonl", jsonl(RIG))
    spec_folder = SPACE / "producers" / f"spec-{TRACK}"
    runs, items = spec_files()
    write(spec_folder / "runs_table.jsonl", jsonl(runs))
    for run_id, rows in items.items():
        write(spec_folder / "items" / f"{run_id}.jsonl", jsonl(rows))
    # PEP 0023: a person's row is a note; an override of a producer's row stays a record
    sys.path.insert(0, str(HERE.parent))
    from feedback_notes_fixture import write_notes  # noqa: PLC0415

    by_day: dict[str, list[dict]] = {}
    for line in write_notes(records(), SPACE / "feedback"):
        by_day.setdefault(line["ts"][:10], []).append(line)
    for day, lines in sorted(by_day.items()):
        write(SPACE / "records" / HOST / f"{day}.jsonl", jsonl(lines))
    print(f"wrote {SPACE.relative_to(HERE.parents[1])}")


if __name__ == "__main__":
    main()
