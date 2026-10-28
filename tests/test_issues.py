"""The issue tracker (PEP 0016): issues filed by producers, both states computed, one agent per issue.

    python3 -m pytest -q tests/test_issues.py          (from the repo root)

Zach, 2026-10-28: "Issue Tracker is maybe the more general term: a bug, a failure, a customer etc. Issues are like
feedback from reality." Every expected state below was written by hand from the fixture's own table
(fixtures/issues/make_issues.py) or from the lines a test writes, never read back from ``vt state``.

The lifecycle and the lease are mutation-tested here, not by hand: :class:`MutationTest` rewrites one line of
``vibetracks/core/issues.py`` at a time (a regression never counted, runs before the report counted, a second holder
allowed, no fencing, no lapse, no account limit, ...), loads the mutant as a module, and requires the case tables below
to catch every one.
"""

from __future__ import annotations

import importlib.util
import json
import shutil
import subprocess
import sys
import tempfile
import types
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from vibetracks.core import issues, rules, schema, state

from .test_core_records import TwoMachines

try:
    from jsonschema import Draft202012Validator as Oracle
except ImportError:  # pragma: no cover - the oracle is a test dependency only
    Oracle = None

REPO = Path(__file__).resolve().parents[1]
FIX = REPO / "fixtures" / "issues"
CONTEXT = json.loads((FIX / "context.json").read_text(encoding="utf-8"))
NOW = rules.parse_ts(CONTEXT["now"])
STATIC = REPO / "vibetracks" / "home" / "static"
UTC = timezone.utc
T0 = datetime(2026, 10, 9, 0, 0, tzinfo=UTC)
DAY = timedelta(days=1)


def context(space: Path = FIX / "spaces" / "demo", now: datetime = NOW) -> state.Context:
    return state.Context(now=now, host=CONTEXT["host"], host_name=CONTEXT["host_name"], person=CONTEXT["person"],
                         vt=CONTEXT["vt"], home="demo", spaces=[state.Space("demo", space, CONTEXT["host"])],
                         local_dir=None, hosts=CONTEXT["hosts"])


def at(hours: float) -> datetime:
    return T0 + timedelta(hours=hours)


# ---------------------------------------------------------------- the proof state


#: (name, timeline as (hours after T0, result), reported hour, last_seen hour or None, now hour, expected state)
PROOF_CASES = [
    ("no test is unguarded", None, 0, None, 10, "unguarded"),
    ("a test that never ran is red", [], 0, None, 10, "red"),
    ("red, never green", [(1, "fail"), (2, "fail")], 0, None, 10, "red"),
    ("green, watching", [(1, "fail"), (2, "pass")], 0, None, 10, "green"),
    ("closed after three clean days", [(1, "fail"), (2, "pass")], 0, None, 2 + 72, "closed"),
    ("not closed a minute early", [(1, "fail"), (2, "pass")], 0, None, 2 + 72 - 0.02, "green"),
    ("green, then red: regressed", [(1, "fail"), (2, "pass"), (3, "fail")], 0, None, 10, "regressed"),
    ("closed, then red: regressed", [(1, "pass"), (80, "fail")], 0, None, 90, "regressed"),
    ("an occurrence after the fix went live: regressed", [(1, "fail"), (2, "pass")], 0, 5, 10, "regressed"),
    ("an occurrence before the fix: still green", [(1, "fail"), (2, "pass")], 0, 1.5, 10, "green"),
    ("a pass before it was reported proves nothing", [(1, "pass"), (5, "fail")], 3, None, 10, "red"),
    ("a not-run guard after a pass is not a pass", [(1, "pass"), (2, "not_run")], 0, None, 10, "regressed"),
]


def proof_cases(module) -> list[tuple[str, str, str]]:
    """(case, expected, what ``module.proof_of`` said) for every PROOF_CASES row."""

    out = []
    for name, timeline, reported, seen, now, want in PROOF_CASES:
        got = module.proof_of([(at(h), r) for h, r in timeline or []], guarded=timeline is not None, reported=at(reported),
                              last_seen=at(seen) if seen is not None else None, clean_days=3, now=at(now))
        out.append((name, want, got.state))
    return out


class ProofTest(unittest.TestCase):
    def test_every_case(self) -> None:
        for name, want, got in proof_cases(issues):
            with self.subTest(name):
                self.assertEqual(got, want)

    def test_green_says_its_watching_day_and_when_it_closes(self) -> None:
        proof = issues.proof_of([(at(1), "fail"), (at(2), "pass")], guarded=True, reported=at(0), last_seen=None,
                                clean_days=3, now=at(2 + 30))
        self.assertEqual((proof.watching_day, proof.closes, proof.since), (1, at(2 + 72), at(2)))

    def test_red_first_is_remembered(self) -> None:
        never = issues.proof_of([(at(1), "pass")], guarded=True, reported=at(0), last_seen=None, clean_days=3, now=at(2))
        seen = issues.proof_of([(at(1), "fail"), (at(2), "pass")], guarded=True, reported=at(0), last_seen=None,
                               clean_days=3, now=at(3))
        self.assertEqual((never.seen_red, seen.seen_red), (False, True))


class StaleHistoryTest(unittest.TestCase):
    """A producer's write history (PEP 0016 §4): the gaps longer than PEP 0015's stale bound."""

    def test_gaps_past_the_bound_are_intervals_and_now_is_open(self) -> None:
        writes = [at(0), at(1), at(9), at(10)]           # a gap of 8 h; then nothing since 10:00
        spans = issues.stale_intervals(writes, 6 * 3600, at(20))
        self.assertEqual(spans, [(at(7), at(9)), (at(16), None)])

    def test_a_gap_at_the_bound_is_not_stale(self) -> None:
        self.assertEqual(issues.stale_intervals([at(0), at(6)], 6 * 3600, at(7)), [])

    def test_old_gaps_fall_out_of_the_look_back(self) -> None:
        # a day's gap 40 days ago, then a write every 5 h (inside the bound) up to now
        writes = [at(-24 * 40), at(-24 * 39)] + [at(-24 * 39 + 5 * k) for k in range(1, 187)]
        self.assertEqual(issues.stale_intervals(writes, 6 * 3600, at(0)), [])
        # ... but a gap that ended inside the look-back counts, however long ago it began
        self.assertEqual(issues.stale_intervals([at(-24 * 39), at(-1)], 6 * 3600, at(0)), [(at(-24 * 39 + 6), at(-1))])

    def test_the_folder_bound_is_freshness_bound(self) -> None:
        self.assertEqual(rules.stale_after_s(900, False), 5400)
        self.assertEqual(rules.stale_after_s(86400, False), 86400 + 12 * 3600)
        self.assertEqual(rules.stale_after_s(None, True), 36 * 3600)
        self.assertIsNone(rules.stale_after_s(None, False))

    def test_intervals_merge_across_a_folder_and_its_kpis(self) -> None:
        merged = issues.merge_intervals([(at(5), at(9)), (at(1), at(6)), (at(20), None), (at(21), at(22))])
        self.assertEqual(merged, [(at(1), at(9)), (at(20), None)])


# ---------------------------------------------------------------- the lease


def by(who: str, account: str = "work") -> dict:
    return {"person": "owner@example.com", "agent": "fake", "model": "fake-model-1", "sid": f"fake:{who}",
            "account": account, "via": "cli"}


def lease(n: int, hour: float, who: str, issue: str, kind: str = "lease", account: str = "work", **extra) -> dict:
    return {"id": f"rec-{n:06d}", "ts": rules.fmt_ts(at(hour)), "type": "claim", "track": "t", "kind": kind,
            "text": f"{kind} {issue}", "by": by(who, account), "target": {"kind": "issue", "id": issue}, **extra}


def activity(acts: dict[str, list[float]]):
    return lambda sid: [at(h) for h in acts.get((sid or "").removeprefix("fake:"), [])]


#: (name, lease records, activity hours per agent, now hour, {issue: expected holder or None})
LEASE_CASES = [
    ("one holder: the second agent loses while the first is live",
     [lease(1, 1, "a", "x"), lease(2, 1.2, "b", "x")], {"a": [1.1]}, 1.3, {"x": "fake:a"}),
    ("the lease lapses after 30 min of no activity, and then another agent takes it",
     [lease(1, 1, "a", "x"), lease(2, 1.6, "b", "x")], {}, 1.7, {"x": "fake:b"}),
    ("activity renews it: still the first agent's after an hour",
     [lease(1, 1, "a", "x"), lease(2, 2, "b", "x")], {"a": [1.25, 1.5, 1.75]}, 2.1, {"x": "fake:a"}),
    ("saying it again renews nothing",
     [lease(1, 1, "a", "x"), lease(2, 1.4, "a", "x")], {}, 1.6, {"x": None}),
    ("activity after a lapse does not revive it",
     [lease(1, 1, "a", "x")], {"a": [2.0]}, 2.1, {"x": None}),
    ("a release gives it back at once",
     [lease(1, 1, "a", "x"), lease(2, 1.1, "a", "x", kind="release"), lease(3, 1.2, "b", "x")], {"a": [1.05]}, 1.3,
     {"x": "fake:b"}),
    ("fencing: a lease at an epoch the issue has left loses",
     [lease(1, 1, "a", "x", epoch=0), lease(2, 1.6, "b", "x", epoch=0)], {}, 1.7, {"x": None}),
    ("fencing: the epoch it read wins",
     [lease(1, 1, "a", "x", epoch=0), lease(2, 1.6, "b", "x", epoch=1)], {}, 1.7, {"x": "fake:b"}),
    ("at most two in progress per account: the third is refused",
     [lease(1, 1, "a", "x"), lease(2, 1.1, "a", "y"), lease(3, 1.2, "a", "z")], {"a": [1.15, 1.25]}, 1.3,
     {"x": "fake:a", "y": "fake:a", "z": None}),
    ("... per account, not per agent: another account takes the third",
     [lease(1, 1, "a", "x"), lease(2, 1.1, "a", "y"), lease(3, 1.2, "c", "z", account="personal")], {"a": [1.15]}, 1.3,
     {"x": "fake:a", "y": "fake:a", "z": "fake:c"}),
]


def lease_cases(module) -> list[tuple[str, dict, dict]]:
    """(case, expected holders, holders ``module.fold_leases`` gave) for every LEASE_CASES row."""

    out = []
    for name, records, acts, now, want in LEASE_CASES:
        slots = module.fold_leases(records, activity(acts))
        got = {}
        for issue in want:
            slot = slots.get(("t", issue))
            live = slot is not None and slot.lease is not None and slot.lease.live(at(now), module.LEASE_TTL_S)
            got[issue] = slot.lease.holder["sid"] if live else None
        out.append((name, want, got))
    return out


class LeaseTest(unittest.TestCase):
    def test_every_case(self) -> None:
        for name, want, got in lease_cases(issues):
            with self.subTest(name):
                self.assertEqual(got, want)

    def test_never_two_holders_at_any_record(self) -> None:
        """The invariant itself, over a contested history: at every record's time at most one lease is live."""

        records = [lease(i, 1 + i * 0.05, who, "x") for i, who in enumerate("abcabcabc", 1)]
        acts = activity({"a": [1.0 + k * 0.1 for k in range(20)], "b": [1.0 + k * 0.1 for k in range(20)]})
        holders: list[str] = []
        current: list = []

        def watch(record):
            slots = issues.fold_leases(current + [record], acts)
            slot = slots[("t", "x")]
            when = rules.parse_ts(record["ts"])
            holders.append(slot.lease.holder["sid"] if slot.lease and slot.lease.live(when, issues.LEASE_TTL_S) else "")
            current.append(record)
        for record in records:
            watch(record)
        self.assertEqual(set(holders), {"fake:a"}, "the first holder keeps it while its activity renews it")

    def test_events_say_who_lost_and_why(self) -> None:
        slots = issues.fold_leases([lease(1, 1, "a", "x"), lease(2, 1.2, "b", "x")], activity({"a": [1.1]}))
        self.assertEqual([(e["what"], e["holder"]) for e in slots[("t", "x")].events],
                         [("leased", "fake · fake-model-1"), ("lost", "fake · fake-model-1")])
        self.assertEqual(slots[("t", "x")].events[1]["why"], "fake · fake-model-1 held it")

    def test_one_in_review_frees_its_accounts_slot(self) -> None:
        records = [lease(1, 1, "a", "x"), lease(2, 1.1, "a", "y"), lease(3, 1.3, "a", "z")]
        reviewing = lambda key, l, when: key == ("t", "x") and when >= at(1.2)  # noqa: E731
        slots = issues.fold_leases(records, activity({"a": [1.15, 1.25]}), reviewing=reviewing)
        self.assertEqual(slots[("t", "z")].lease.holder["sid"], "fake:a")


class WorkTest(unittest.TestCase):
    def test_claimed_then_in_progress_then_in_review_then_done(self) -> None:
        red = issues.Proof("red", since=at(0))
        slot = issues.fold_leases([lease(1, 1, "a", "x")], activity({"a": [1.2]}))[("t", "x")]
        self.assertEqual(issues.work_of(slot, red, None, at(1.1), 1800)["state"], "claimed")
        self.assertEqual(issues.work_of(slot, red, None, at(1.3), 1800)["state"], "in_progress")
        self.assertEqual(issues.work_of(slot, red, at(1.25), at(1.3), 1800)["state"], "in_review")
        self.assertEqual(issues.work_of(slot, issues.Proof("green"), None, at(1.3), 1800)["state"], "done")
        lapsed = issues.work_of(slot, red, None, at(3), 1800)
        self.assertEqual((lapsed["state"], lapsed["holder"]), ("ready", None))
        self.assertIn("lapsed at 2026-10-09T01:42:00Z (no activity for 30 min)", lapsed["why"])

    def test_the_defaults_are_the_designs_and_review_has_no_limit(self) -> None:
        self.assertEqual((issues.LEASE_TTL_S, issues.IN_PROGRESS_PER_ACCOUNT, issues.CLEAN_DAYS), (1800, 2, 3))
        # WHY (Zach, 2026-10-28): "don't limit items for me to review though, they can stack and queue up as long as
        # is needed"
        self.assertFalse(hasattr(issues, "IN_REVIEW_MAX"))
        self.assertFalse(hasattr(issues, "limit_review"))


# ---------------------------------------------------------------- mutation proof


MUTANTS = [
    # the lifecycle
    ("a regression is never counted", 'return Proof("regressed" if i > 0 else "red", since=since, seen_red=seen_red)',
     'return Proof("red", since=since, seen_red=seen_red)', "proof"),
    ("runs before the report count", "marks = [(t, r) for t, r in timeline if t >= reported]",
     "marks = list(timeline)", "proof"),
    ("it closes the moment it is green", "if now >= closes:", "if now >= green:", "proof"),
    ("an occurrence after the fix is ignored", "if last_seen is not None and last_seen > green:", "if False:", "proof"),
    ("a not-run guard counts as a pass", 'if not marks or marks[-1][1] != "pass":', 'if not marks or marks[-1][1] == "fail":',
     "proof"),
    # the lease
    ("two holders: another's live lease is not checked",
     "return current is not None and current.hid != hid and current.live(at, ttl)", "return False", "lease"),
    ("no fencing", "if isinstance(named, int) and not isinstance(named, bool) and named != slot.epoch:", "if False:", "lease"),
    ("a lease never lapses", "if when > at or when - last > bound:", "if when > at:", "lease"),
    ("saying it again renews it",
     "            continue                       # already held: a lease is renewed by activity, never by saying so again",
     "            current.acquired = at\n            continue", "lease"),
    ("no account limit", "if busy >= per_account:", "if False:", "lease"),
    ("a release is ignored", "                current.released = at\n", "                pass\n", "lease"),
]


def mutant(old: str, new: str) -> types.ModuleType:
    source = Path(issues.__file__).read_text(encoding="utf-8")
    assert source.count(old) == 1, f"the mutation's line is not in issues.py exactly once: {old!r}"
    module = types.ModuleType("vibetracks.core._issues_mutant")
    module.__package__ = "vibetracks.core"
    sys.modules[module.__name__] = module      # dataclasses look their module up while the class is made
    try:
        exec(compile(source.replace(old, new), issues.__file__, "exec"), module.__dict__)  # noqa: S102
    finally:
        sys.modules.pop(module.__name__, None)
    return module


class MutationTest(unittest.TestCase):
    """Every mutant of the lifecycle and the lease is caught by the case tables (and the original passes them all)."""

    def test_every_mutant_is_caught(self) -> None:
        for name, old, new, table in MUTANTS:
            with self.subTest(name):
                module = mutant(old, new)
                if table == "proof":
                    wrong = [case for case, want, got in proof_cases(module) if want != got]
                else:
                    wrong = [case for case, want, got in lease_cases(module) if want != got]
                self.assertTrue(wrong, f"the mutant '{name}' survived every case")

    def test_the_original_survives_its_own_ruler(self) -> None:
        unchanged = mutant("CLEAN_DAYS = 3", "CLEAN_DAYS = 3")
        self.assertEqual([c for c, w, g in proof_cases(unchanged) if w != g], [])
        self.assertEqual([c for c, w, g in lease_cases(unchanged) if w != g], [])


# ---------------------------------------------------------------- vt state over the fixture


#: fixtures/issues/make_issues.py's table: id -> (kind, proof, work, holder's name or None, filed as)
FIXTURE = {
    "cart:total-rounds-down": ("bug", "closed", "done", None, "vt-bug/1"),
    "login:timeout-on-slow-network": ("failure", "red", "in_progress", "claude-code · claude-opus-5-5", "vt-issue/1"),
    "search:empty-query-crash": ("regression", "regressed", "ready", None, "vt-issue/1"),
    "export:csv-missing-header": ("customer", "unguarded", "claimed", "codex · gpt-6.1-sol", "vt-issue/1"),
    "onboarding:too-many-steps": ("feedback", "green", "done", None, "vt-issue/1"),
    "cart:discount-applied-twice": ("bug", "red", "in_review", "claude-code · claude-opus-5-5", "vt-issue/1"),
    "stale-producers-nightly": ("stale", "red", "ready", None, "core"),
    "stale-producers-app": ("stale", "green", "done", None, "core"),
}


class FixtureTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.result = state.compute(context())
        cls.block = cls.result["state"]["issues"]
        cls.rows = {row["id"]: row for row in cls.block["items"]}

    def test_every_issue_in_its_states(self) -> None:
        got = {i: (r["kind"], r["proof"]["state"], r["work"]["state"], (r["work"]["holder"] or {}).get("name"),
                   r["filed_as"]) for i, r in self.rows.items()}
        self.assertEqual(got, FIXTURE)

    def test_solved_counts_closed_only(self) -> None:
        counts = self.block["counts"]
        self.assertEqual((counts["total"], counts["solved"], counts["open"]), (8, 1, 7))
        self.assertEqual(counts["kinds"], {"bug": 2, "customer": 1, "failure": 1, "feedback": 1, "regression": 1, "stale": 2})
        self.assertEqual(self.block["rules"], {"clean_days": 3, "lease_ttl": 1800, "in_progress_per_account": 2})

    def test_spec_items_and_tests_on_main(self) -> None:
        row = self.rows["login:timeout-on-slow-network"]
        self.assertEqual(row["spec"], [{"id": "APP-003", "title": None, "from": "issue"}])
        self.assertEqual(row["tests"], [{"id": "tests/test_login.py::Login::test_retries_on_slow_network",
                                         "title": "test_retries_on_slow_network", "result": "fail", "sha": "e5f6a7b",
                                         "t": "2026-10-09T09:00:00Z"}])
        self.assertEqual(row["proof"]["why"], "its test fails on main (e5f6a7b, 2026-10-09T09:00:00Z)")
        closed = self.rows["cart:total-rounds-down"]
        self.assertEqual(closed["proof"]["why"], "its test passes on main since Oct 6 and it stayed quiet for 3 days")

    def test_the_lease_and_who_lost_the_race(self) -> None:
        work = self.rows["login:timeout-on-slow-network"]["work"]
        self.assertEqual(work["lease"], {"holder": "claude-code · claude-opus-5-5", "acquired": "2026-10-09T16:30:00Z",
                                         "renewed": "2026-10-09T17:40:00Z", "ttl": 1800, "epoch": 1,
                                         "expires": "2026-10-09T18:10:00Z"})
        self.assertEqual([(e["what"], e["holder"]) for e in work["history"]],
                         [("leased", "claude-code · claude-opus-5-5"), ("lost", "codex · gpt-6.1-sol")])
        lapsed = self.rows["search:empty-query-crash"]["work"]
        self.assertEqual(lapsed["why"], "codex · gpt-6.1-sol's lease lapsed at 2026-10-09T10:50:00Z (no activity for 30 min)")

    def test_a_done_claim_on_an_issue_is_checked_against_main(self) -> None:
        claims = self.result["tracks"]["t-app"]["claims"]
        self.assertEqual([(c["kind"], c["target"], c["check"]) for c in claims],
                         [("done", {"kind": "issue", "id": "cart:discount-applied-twice"}, "disagrees")],
                         "leases are the issue's work state, never listed as claims")

    def test_the_documents_validate_with_both_validators(self) -> None:
        docs = [(json.loads(state.dumps_doc(self.result["state"])), "vt-state-1")]
        docs += [(json.loads(state.dumps_doc(d)), "vt-state-track-1") for d in self.result["tracks"].values()]
        for doc, name in docs:
            with self.subTest(name):
                self.assertEqual([str(e) for e in schema.validator(name).errors(doc)], [])
                if Oracle is not None:
                    strict = json.loads((REPO / "schemas" / f"{name}.schema.json").read_text(encoding="utf-8"))
                    self.assertEqual([e.message for e in Oracle(strict).iter_errors(doc)], [])

    def test_a_bundle_with_no_issue_has_no_issues_key(self) -> None:
        golden = json.loads((REPO / "fixtures" / "expected" / "bundle" / "state.json").read_text(encoding="utf-8"))
        self.assertNotIn("issues", golden)


class WorldTest(unittest.TestCase):
    """A writable copy of the fixture, for what one more line changes."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.space = Path(self._tmp.name) / "demo"
        shutil.copytree(FIX / "spaces" / "demo", self.space)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def rows(self, now: datetime = NOW) -> dict[str, dict]:
        block = state.compute(context(self.space, now))["state"].get("issues") or {"items": []}
        return {row["id"]: row for row in block["items"]}

    def add_records(self, *lines: dict) -> None:
        path = self.space / "records" / CONTEXT["host"] / "2026-10-09.jsonl"
        with path.open("a", encoding="utf-8") as handle:
            for line in lines:
                handle.write(json.dumps({"schema": "vt-record/1", "host": CONTEXT["host"], **line}) + "\n")

    def test_review_has_no_limit(self) -> None:
        # Zach, 2026-10-28: "don't limit items for me to review though, they can stack and queue up as long as is
        # needed". An agent of another account takes and finishes four more after A's lease lapsed at 18:10.
        later = rules.parse_ts("2026-10-09T23:00:00Z")
        lines = []
        for n, issue in enumerate(("login:timeout-on-slow-network", "search:empty-query-crash", "export:csv-missing-header",
                                   "stale-producers-nightly")):
            base = 19 + n
            lines.append({**lease(100 + 2 * n, 0, "c", issue, account="max"), "track": "t-app",
                          "ts": f"2026-10-09T{base}:00:00Z"})
            lines.append({**lease(101 + 2 * n, 0, "c", issue, kind="done", account="max"), "track": "t-app",
                          "ts": f"2026-10-09T{base}:10:00Z", "text": "fixed"})
        self.add_records(*lines)
        rows = self.rows(later)
        reviewing = sorted(i for i, r in rows.items() if r["work"]["state"] == "in_review")
        self.assertEqual(reviewing, ["cart:discount-applied-twice", "export:csv-missing-header", "login:timeout-on-slow-network",
                                     "search:empty-query-crash", "stale-producers-nightly"])
        self.assertFalse(any("full" in r["work"]["why"] for r in rows.values()))

    def test_bugs_jsonl_is_still_read_and_an_issues_line_wins_a_tie(self) -> None:
        app = self.space / "producers" / "app"
        bug = json.loads((app / "bugs.jsonl").read_text(encoding="utf-8").splitlines()[0])
        self.assertEqual(self.rows()[bug["id"]]["kind"], "bug")
        with (app / "issues.jsonl").open("a", encoding="utf-8") as handle:
            handle.write(json.dumps({**bug, "schema": "vt-issue/1", "kind": "regression", "title": "Rounds down again"}) + "\n")
        row = self.rows()[bug["id"]]
        self.assertEqual((row["kind"], row["title"], row["filed_as"]), ("regression", "Rounds down again", "vt-issue/1"))

    def test_an_unknown_kind_is_kept_as_written_and_a_bad_line_is_skipped(self) -> None:
        with (self.space / "producers" / "app" / "issues.jsonl").open("a", encoding="utf-8") as handle:
            handle.write(json.dumps({"schema": "vt-issue/1", "id": "ops:pager-noise", "t": "2026-10-09T10:00:00Z",
                                     "kind": "ops", "title": "The pager fires twice", "reported": "2026-10-09T10:00:00Z",
                                     "source": "pager"}) + "\n")
            handle.write(json.dumps({"schema": "vt-issue/1", "id": "Bad Id", "t": "2026-10-09T10:00:00Z", "title": "x"}) + "\n")
            handle.write("{torn")
        rows = self.rows()
        self.assertEqual(rows["ops:pager-noise"]["kind"], "ops")
        self.assertNotIn("Bad Id", rows)

    def test_a_new_occurrence_after_the_fix_regresses_a_closed_issue(self) -> None:
        bugs = self.space / "producers" / "app" / "bugs.jsonl"
        bug = json.loads(bugs.read_text(encoding="utf-8").splitlines()[0])
        with bugs.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps({**bug, "t": "2026-10-09T12:00:00Z", "occurrences": 4,
                                     "last_seen": "2026-10-09T11:55:00Z"}) + "\n")
        row = self.rows()[bug["id"]]
        self.assertEqual((row["proof"]["state"], row["occurrences"]), ("regressed", 4))
        self.assertEqual(row["proof"]["why"], "it came back on Oct 9, after its fix went live on Oct 6")


# ---------------------------------------------------------------- the contracts


ISSUE = {"schema": "vt-issue/1", "id": "login:timeout", "t": "2026-10-09T10:00:00Z", "kind": "failure",
         "title": "Login times out", "reported": "2026-10-09T09:00:00Z", "source": "incidents/1.json", "kpi": "login_failures",
         "test": "tests/test_login.py::test_retries", "feature": "APP-003", "severity": "degraded", "occurrences": 2}
LEASE = {"schema": "vt-record/1", "id": "rec-000001", "ts": "2026-10-09T10:00:00Z",
         "host": "b55e9683-7854-4121-a56a-9bae7c3ab1da", "type": "claim", "track": "arm",
         "by": {"person": "owner@example.com", "agent": "claude-code", "sid": "claude-code:7c1e", "via": "cli"},
         "kind": "lease", "text": "Leased issue login:timeout", "target": {"kind": "issue", "id": "login:timeout"}, "epoch": 0}


class SchemaTest(unittest.TestCase):
    def check(self, name: str, doc: dict, valid: bool) -> None:
        self.assertEqual(schema.validator(name).errors(doc) == [], valid, schema.validator(name).errors(doc))
        if Oracle is not None:
            strict = json.loads((REPO / "schemas" / f"{name}.schema.json").read_text(encoding="utf-8"))
            self.assertEqual(not list(Oracle(strict).iter_errors(doc)), valid)

    def test_vt_issue_1(self) -> None:
        self.check("vt-issue-1", ISSUE, True)
        self.check("vt-issue-1", {**ISSUE, "kind": "customer", "kpi": None, "test": None}, True)
        self.check("vt-issue-1", {**ISSUE, "kind": "some-new-word"}, True)
        for broken in ({"kind": None}, {"kind": "Bad Kind"}, {"id": "Has Spaces"}, {"schema": "vt-bug/1"}):
            with self.subTest(broken=broken):
                self.check("vt-issue-1", {**ISSUE, **broken}, False)
        without = {k: v for k, v in ISSUE.items() if k != "kind"}
        self.check("vt-issue-1", without, False)

    def test_vt_bug_1_is_superseded_but_still_valid(self) -> None:
        bug = {k: v for k, v in ISSUE.items() if k != "kind"} | {"schema": "vt-bug/1"}
        self.check("vt-bug-1", bug, True)
        self.assertIn("Superseded by vt-issue/1",
                      json.loads((REPO / "schemas" / "vt-bug-1.schema.json").read_text(encoding="utf-8"))["description"])

    def test_a_lease_record(self) -> None:
        self.check("vt-record-1", LEASE, True)
        self.check("vt-record-1", {**LEASE, "kind": "release", "text": "Released"}, True)
        self.check("vt-record-1", {k: v for k, v in LEASE.items() if k != "target"}, False)
        self.check("vt-record-1", {**LEASE, "target": {"kind": "test", "id": "x"}}, False)
        self.check("vt-record-1", {**LEASE, "epoch": -1}, False)
        self.check("vt-record-1", {**LEASE, "kind": "done", "target": {"kind": "issue", "id": "login:timeout"}}, True)


class LeaseVerbTest(TwoMachines):
    def test_vt_claim_lease_and_release(self) -> None:
        line = self.ws.json("claim", "arm", "lease", "--target", "issue:login:timeout", "--epoch", "0", agent="s-1")
        self.assertEqual((line["kind"], line["target"], line["epoch"], line["text"], line["by"]["sid"]),
                         ("lease", {"kind": "issue", "id": "login:timeout"}, 0, "Leased issue login:timeout", "fake:s-1"))
        gone = self.ws.json("claim", "arm", "release", "--target", "issue:login:timeout", agent="s-1")
        self.assertEqual((gone["kind"], gone["text"]), ("release", "Released issue login:timeout"))
        done = self.ws.json("claim", "arm", "done", "It retries now", "--target", "issue:login:timeout", agent="s-1")
        self.assertEqual(done["target"], {"kind": "issue", "id": "login:timeout"})
        for bad in (("claim", "arm", "lease"), ("claim", "arm", "lease", "--target", "test:x"),
                    ("claim", "arm", "release", "--target", "issue:x", "--epoch", "1")):
            with self.subTest(bad=bad):
                self.assertEqual(self.ws.vt(*bad, agent="s-1").returncode, 1)
        self.drain(self.ws)
        check = self.ws.vt("check", "--strict", str(self.work))
        self.assertEqual(check.returncode, 0, check.stdout)


# ---------------------------------------------------------------- the page's seam: the .base and the dataset


def base_reader():
    spec = importlib.util.spec_from_file_location("data_ui_base", STATIC / "vendor" / "data-ui" / "python" / "data_ui_base.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def dataset(doc: dict) -> dict:
    code = ("const m = require(process.argv[1]); let s = ''; process.stdin.on('data', (b) => { s += b });"
            "process.stdin.on('end', () => process.stdout.write(JSON.stringify(m.issuesDataset(JSON.parse(s)))))")
    out = subprocess.run(["node", "-e", code, str(STATIC / "issues.js")], input=json.dumps(doc), capture_output=True,
                         text=True, check=True)
    return json.loads(out.stdout)


class PageSeamTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.base = base_reader().loads((STATIC / "issues.base").read_text(encoding="utf-8"))
        cls.views = {v["name"]: v for v in cls.base["views"]}
        cls.state = state.compute(context())["state"]

    def test_one_list_two_views_table_and_board(self) -> None:
        self.assertEqual({k: v["type"] for k, v in self.views.items()}, {"Table": "table", "Board": "kanban"})
        board = self.views["Board"]
        self.assertEqual(board["groupBy"], {"property": "work"})
        self.assertEqual(board["groupOrder"], ["Ready", "Claimed", "In progress", "In review", "Done"])
        self.assertNotIn("editable", json.dumps(self.base), "both states are computed: nothing on the page moves an issue")
        self.assertEqual(self.base["open"], {"mode": "side", "splitAt": 1000})

    def test_the_detail_shows_spec_tests_proof_and_holder(self) -> None:
        for name, view in self.views.items():
            with self.subTest(view=name):
                shown = {p for s in view["record"]["sections"] for p in s["properties"]}
                self.assertLessEqual({"proof", "proof_why", "spec", "tests", "work", "holder", "lease"}, shown)

    @unittest.skipUnless(shutil.which("node"), "no node")
    def test_every_property_named_is_one_the_dataset_writes(self) -> None:
        data = dataset(self.state)
        named = set(self.base.get("properties") or {})
        for view in self.views.values():
            named |= set(view.get("order") or []) | set((view.get("display") or {})) | set(view.get("columnSize") or {})
            named.add((view.get("groupBy") or {}).get("property"))
            named |= {p for s in (view.get("record") or {}).get("sections", []) for p in s["properties"]}
        named.discard(None)
        self.assertEqual(named - set(data["properties"]), set())

    @unittest.skipUnless(shutil.which("node"), "no node")
    def test_the_dataset_is_vt_states_states_renamed_never_decided(self) -> None:
        data = dataset(self.state)
        rows = {r["issue"]: r for r in data["rows"]}
        self.assertEqual(len(rows), 8)
        for issue, (kind, proof, work, holder, _filed) in FIXTURE.items():
            with self.subTest(issue):
                row = rows[issue]
                self.assertEqual((row["proof_state"], row["work_state"], row["holder"]), (proof, work, holder))
                self.assertEqual(row["solved"], proof == "closed")
        self.assertEqual(rows["login:timeout-on-slow-network"]["lease"],
                         "epoch 1 · acquired 16:30 · renewed 17:40 · expires 18:10 UTC")
        self.assertEqual(rows["login:timeout-on-slow-network"]["tests"],
                         ["test_retries_on_slow_network fails at e5f6a7b"])
        self.assertEqual(rows["onboarding:too-many-steps"]["proof"], "Green · watching")
        self.assertEqual(dataset({"tracks": []})["rows"], [], "no issues key: an empty list, never an error")


if __name__ == "__main__":
    unittest.main()
