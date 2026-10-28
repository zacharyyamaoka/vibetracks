"""The PEP 0016 fixture: one synthetic space whose track has an issue of every kind, in every proof and work state.

    python3 fixtures/issues/make_issues.py            (from anywhere; rewrites fixtures/issues/spaces/)

Everything here is synthetic (this repo is public). The clock is ``context.json``'s, 2026-10-09T18:00Z: the fixtures'
shared calendar (``vt check --strict fixtures`` runs at ``fixtures/expected/context.json``'s 19:00, so nothing here is
later). Each issue exercises one rule, and ``tests/test_issues.py`` holds ``vt state``'s states to the ones written next
to them by hand.

The track ``t-app`` (a made-up checkout app) reads ``producers/app`` (hourly KPI writes, ``issues.jsonl`` and an older
``bugs.jsonl``), ``producers/nightly`` (a daily bench that stopped) and its spec producer ``producers/spec-t-app``
(five release runs of the ``unit`` suite on main, r1 Oct 5 09:00 … r5 Oct 9 09:00).

| issue | kind | file | its test on main (r1 … r5) | proof | work |
|---|---|---|---|---|---|
| cart:total-rounds-down | bug | bugs.jsonl (vt-bug/1) | fail, pass, pass, pass, pass | closed (green Oct 6 08:00 + 3 d) | done |
| login:timeout-on-slow-network | failure | issues.jsonl | (reported Oct 7 12:00) fail, fail | red | in progress: A, renewed by its beats; B lost the race |
| search:empty-query-crash | regression | issues.jsonl | (reported Oct 6 12:00) pass, pass, fail | regressed | ready: B's lease lapsed at 10:50 |
| export:csv-missing-header | customer | issues.jsonl | no test | unguarded | claimed: B, no activity since |
| onboarding:too-many-steps | feedback | issues.jsonl | (reported Oct 7 09:00) fail, pass, pass | green, day 2 of 3 | done |
| cart:discount-applied-twice | bug | issues.jsonl | fail × 5 | red | in review: A said done at 15:00 |
| stale-producers-nightly | stale | (vt state) | last write Oct 7 00:00 (day-end), stale past 36 h | red | ready |
| stale-producers-app | stale | (vt state) | a 8 h gap on Oct 7 (02:00-09:00, bound 6 h) | green, day 3 of 3 | done |

Agents (sessions in ``events/``): A ``claude-code`` (account work) beats every 20 min from 11:00 to 17:40; B ``codex``
(account personal) beats at 10:00, 10:20 and 17:00.
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
SPACE = HERE / "spaces" / "demo"
HOST = "b55e9683-7854-4121-a56a-9bae7c3ab1da"     # the synthetic fixture machine (fixtures/expected/context.json)
UTC = timezone.utc
NOW = datetime(2026, 10, 9, 18, 0, tzinfo=UTC)
A = {"sid": "claude-code:aaaa1111-0000-4000-8000-000000000001", "agent": "claude-code", "model": "claude-opus-5-5",
     "account": "work"}
B = {"sid": "codex:bbbb2222-0000-4000-8000-000000000002", "agent": "codex", "model": "gpt-6.1-sol", "account": "personal"}
SUITE = "unit"
TESTS = {"cents": "tests/test_cart.py::Cart::test_total_keeps_cents", "login": "tests/test_login.py::Login::test_retries_on_slow_network",
         "search": "tests/test_search.py::Search::test_empty_query", "steps": "tests/test_onboarding.py::Onboarding::test_three_steps",
         "discount": "tests/test_cart.py::Cart::test_discount_once"}
FEATURES = {"cents": ["APP-012"], "login": ["APP-003"], "search": ["APP-020"], "steps": ["APP-031"], "discount": ["APP-012"]}
#: the release runs: (run id, time, sha, {test: pass | fail})
RUNS = [("r1", "2026-10-05T09:00:00Z", "a1b2c3d", {"cents": "fail", "login": "fail", "search": "pass", "discount": "fail"}),
        ("r2", "2026-10-06T08:00:00Z", "b2c3d4e", {"cents": "pass", "login": "fail", "search": "pass", "discount": "fail"}),
        ("r3", "2026-10-07T10:00:00Z", "c3d4e5f", {"cents": "pass", "login": "fail", "search": "pass", "steps": "fail",
                                                   "discount": "fail"}),
        ("r4", "2026-10-08T09:00:00Z", "d4e5f6a", {"cents": "pass", "login": "fail", "search": "pass", "steps": "pass",
                                                   "discount": "fail"}),
        ("r5", "2026-10-09T09:00:00Z", "e5f6a7b", {"cents": "pass", "login": "fail", "search": "fail", "steps": "pass",
                                                   "discount": "fail"})]

BUGS = [{"schema": "vt-bug/1", "id": "cart:total-rounds-down", "t": "2026-10-05T08:00:00Z", "kpi": "checkout_errors",
         "title": "The cart total drops the cents", "reported": "2026-10-04T20:00:00Z",
         "source": "producers/app/incidents/2026-10-04.json", "feature": "APP-012", "severity": "blocking",
         "occurrences": 3, "last_seen": "2026-10-05T07:30:00Z", "test": TESTS["cents"],
         "repro": "A cart of 3 items at 19.99 shows 59.00."}]
ISSUES = [
    {"kind": "failure", "id": "login:timeout-on-slow-network", "t": "2026-10-07T12:00:00Z", "kpi": "login_failures",
     "title": "Login times out on a slow network", "reported": "2026-10-07T12:00:00Z", "source": "producers/app/incidents/2026-10-07.json",
     "feature": "APP-003", "severity": "degraded", "occurrences": 14, "last_seen": "2026-10-09T08:10:00Z", "test": TESTS["login"]},
    {"kind": "regression", "id": "search:empty-query-crash", "t": "2026-10-09T09:30:00Z", "kpi": "search_errors",
     "title": "An empty search query crashes the results page", "reported": "2026-10-06T12:00:00Z",
     "source": "producers/app/incidents/2026-10-06.json", "feature": "APP-020", "severity": "blocking", "occurrences": 2,
     "last_seen": "2026-10-06T11:40:00Z", "test": TESTS["search"]},
    {"kind": "customer", "id": "export:csv-missing-header", "t": "2026-10-09T14:00:00Z", "kpi": None,
     "title": "A customer's CSV export has no header row", "reported": "2026-10-09T14:00:00Z", "source": "support/tickets/1042",
     "feature": None, "severity": "degraded", "test": None},
    {"kind": "feedback", "id": "onboarding:too-many-steps", "t": "2026-10-07T09:00:00Z", "kpi": "onboarding_drop",
     "title": "Onboarding asks for too many steps", "reported": "2026-10-07T09:00:00Z", "source": "feedback/2026-10-07.md",
     "feature": "APP-031", "severity": "cosmetic", "test": TESTS["steps"]},
    {"kind": "bug", "id": "cart:discount-applied-twice", "t": "2026-10-05T06:00:00Z", "kpi": "checkout_errors",
     "title": "A discount code is applied twice", "reported": "2026-10-05T06:00:00Z", "source": "producers/app/incidents/2026-10-05.json",
     "feature": "APP-012", "severity": "degraded", "occurrences": 5, "last_seen": "2026-10-05T05:50:00Z", "test": TESTS["discount"]},
]

CATALOG_APP = {"schema": "vt-kpi-catalog/1", "generated_at": "2026-10-09T17:00:00Z", "unit_of_iteration": "run",
               "title": "Checkout app", "cadence_s": 3600,
               "kpis": [{"id": "checkout_errors", "title": "Checkout errors", "unit": "count", "direction": "lower", "level": 0,
                         "description": "Checkout errors in the last hour."}]}
CATALOG_NIGHTLY = {"schema": "vt-kpi-catalog/1", "generated_at": "2026-10-06T23:00:00Z", "unit_of_iteration": "day",
                   "title": "Nightly bench",
                   "kpis": [{"id": "bench_score", "title": "Bench score", "unit": "%", "direction": "higher", "level": 1,
                             "description": "The nightly bench's score."}]}

NOTE = """---
vibe-track: 1
vibe-id: t-app
vibe-title: Checkout app
vibe-priority: 1
vibe-goal: Every checkout completes
vibe-kpi:
- producers/app
- producers/nightly
vibe-spec:
  repo: github.com/example/app
  branch: main
  suites:
    unit: {runner: unittest, start: tests, title: Unit tests}
---

# Checkout app

A synthetic track for the issue tracker (PEP 0016): its producers file issues of every kind, its spec producer's
release runs prove them, and two agents hold leases on them.
"""

SPACE_YAML = f"""schema: vt-space/1
name: demo
title: Demo
owner: owner@example.com
owner_hosts: [{HOST}]
"""


def ts(when: datetime) -> str:
    return when.strftime("%Y-%m-%dT%H:%M:%SZ")


def app_series() -> list[dict]:
    """Hourly writes from Oct 5 00:00 to Oct 9 17:00, but none from Oct 7 02:00 to 08:00 (a gap of 8 h)."""

    out, when = [], datetime(2026, 10, 5, 0, 0, tzinfo=UTC)
    while when <= datetime(2026, 10, 9, 17, 0, tzinfo=UTC):
        if not (datetime(2026, 10, 7, 2, 0, tzinfo=UTC) <= when < datetime(2026, 10, 7, 9, 0, tzinfo=UTC)):
            out.append({"schema": "vt-kpi-point/1", "kpi": "checkout_errors", "t": ts(when), "value": (when.hour * 7) % 5,
                        "n": 1, "status": "measured"})
        when += timedelta(hours=1)
    return out


def nightly_series() -> list[dict]:
    days = [datetime(2026, 9, 26, tzinfo=UTC) + timedelta(days=i) for i in range(11)]       # Sep 26 … Oct 6
    return [{"schema": "vt-kpi-point/1", "kpi": "bench_score", "t": ts(day), "value": 60 + day.day % 7, "n": 1,
             "status": "measured"} for day in days]


def spec_files() -> tuple[list[dict], dict[str, list[dict]]]:
    runs, items = [], {}
    for run_id, t, sha, results in RUNS:
        rows = [{"schema": "vt-spec-check/1", "item_id": f"{SUITE}:{TESTS[name]}", "title": TESTS[name].rsplit("::", 1)[-1],
                 "suite": SUITE, "features": FEATURES[name], "status": result, "success": result == "pass", "ran": True}
                for name, result in results.items()]
        items[run_id] = rows
        passed = sum(1 for r in rows if r["success"])
        runs.append({"schema": "vt-run/1", "run_id": run_id, "t": t,
                     "facets": {"suite": SUITE, "channel": "release", "branch": "main", "sha": sha, "dirty": False},
                     "metrics": {"passed": passed, "failed": len(rows) - passed, "skipped": 0},
                     "items": {"path": f"items/{run_id}.jsonl", "n": len(rows)}})
    return runs, items


def event(sid: str, when: str, type_: str, **fields) -> dict:
    eid = hashlib.sha256(f"{sid} {when} {type_}".encode()).hexdigest()[:16]
    return {"schema": "vt-event/1", "id": eid, "ts": when, "host": HOST,
            "src": f"{sid.split(':', 1)[0]}/log", "sid": sid, "type": type_, **fields}


def events() -> list[dict]:
    out = []
    for who, start in ((A, "2026-10-09T10:55:00Z"), (B, "2026-10-09T09:55:00Z")):
        out.append(event(who["sid"], start, "session.start", agent=who["agent"], account=who["account"],
                         kind="interactive", parent=None, cwd="/home/fix/app", branch="claude/t-app-issues",
                         title="Issue work", model=who["model"]))
    beats = [(A, datetime(2026, 10, 9, 11, 0, tzinfo=UTC) + timedelta(minutes=20 * i)) for i in range(21)]
    beats += [(B, datetime(2026, 10, 9, 10, 0, tzinfo=UTC)), (B, datetime(2026, 10, 9, 10, 20, tzinfo=UTC)),
              (B, datetime(2026, 10, 9, 17, 0, tzinfo=UTC))]
    for who, when in beats:
        out.append(event(who["sid"], ts(when + timedelta(seconds=30)), "beat", t0=ts(when), t1=ts(when), n=1))
    return sorted(out, key=lambda e: (e["ts"], e["sid"], e["type"]))


def record(n: int, when: str, who: dict, kind: str, issue: str, text: str, **fields) -> dict:
    by = {"person": "owner@example.com", "agent": who["agent"], "model": who["model"], "sid": who["sid"],
          "account": who["account"], "via": "cli"}
    return {"schema": "vt-record/1", "host": HOST, "id": f"rec-issue-{n:04d}", "ts": when, "type": "claim", "track": "t-app",
            "by": by, "kind": kind, "text": text, "target": {"kind": "issue", "id": issue}, **fields}


def records() -> list[dict]:
    return [
        record(1, "2026-10-09T10:00:00Z", B, "lease", "search:empty-query-crash", "Leased issue search:empty-query-crash", epoch=0),
        record(2, "2026-10-09T11:00:00Z", A, "lease", "cart:discount-applied-twice", "Leased issue cart:discount-applied-twice"),
        record(3, "2026-10-09T15:00:00Z", A, "done", "cart:discount-applied-twice", "The discount applies once"),
        record(4, "2026-10-09T16:30:00Z", A, "lease", "login:timeout-on-slow-network", "Leased issue login:timeout-on-slow-network",
               epoch=0),
        record(5, "2026-10-09T17:00:00Z", B, "lease", "login:timeout-on-slow-network", "Leased issue login:timeout-on-slow-network",
               epoch=0),
        record(6, "2026-10-09T17:30:00Z", B, "lease", "export:csv-missing-header", "Leased issue export:csv-missing-header"),
    ]


def jsonl(lines: list[dict]) -> str:
    return "".join(json.dumps(line, ensure_ascii=False) + "\n" for line in lines)


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")


def main() -> None:
    write(SPACE / "space.yaml", SPACE_YAML)
    write(SPACE / "tracks" / "t-app.md", NOTE)
    app = SPACE / "producers" / "app"
    write(app / "kpi_catalog.json", json.dumps(CATALOG_APP, indent=1) + "\n")
    write(app / "kpi_series.jsonl", jsonl(app_series()))
    write(app / "bugs.jsonl", jsonl(BUGS))
    write(app / "issues.jsonl", jsonl([{"schema": "vt-issue/1", **line} for line in ISSUES]))
    nightly = SPACE / "producers" / "nightly"
    write(nightly / "kpi_catalog.json", json.dumps(CATALOG_NIGHTLY, indent=1) + "\n")
    write(nightly / "kpi_series.jsonl", jsonl(nightly_series()))
    spec = SPACE / "producers" / "spec-t-app"
    runs, items = spec_files()
    write(spec / "runs_table.jsonl", jsonl(runs))
    for run_id, rows in items.items():
        write(spec / "items" / f"{run_id}.jsonl", jsonl(rows))
    write(SPACE / "events" / HOST / "2026-10-09.jsonl", jsonl(events()))
    write(SPACE / "records" / HOST / "2026-10-09.jsonl", jsonl(records()))
    print(f"wrote {SPACE.relative_to(HERE.parents[1])}")


if __name__ == "__main__":
    main()
