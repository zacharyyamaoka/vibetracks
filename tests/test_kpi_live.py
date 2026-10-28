"""A KPI that is live: today's running value, and a producer that is judged on its pace.

    python3 -m pytest -q tests/test_kpi_live.py          (from the repo root)

Zach, 2026-10-28: "the data is now stale!!!! These graphs should feel like system monitor ... real time" and "why are
the KPIs here not automatically updating?". ClaudeParty's producers write every 15 minutes but a finished-days series
only ever holds yesterday; a hand-run producer went stale on Oct 25 and nothing said so.

Every scratch world below is synthetic (fixtures/lines' space, track and share files, a producer written per test), and
every expected number was worked out by hand from the points a test writes, never read back from ``vt state``.
"""

from __future__ import annotations

import json
import shutil
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from vibetracks.core import export, rules, schema, state

REPO = Path(__file__).resolve().parents[1]
LINES = REPO / "fixtures" / "lines"
CONTEXT = json.loads((LINES / "context.json").read_text(encoding="utf-8"))
HOST = CONTEXT["host"]
NOW = rules.parse_ts("2026-10-28T18:00:00Z")
TID = "t-live"
FOLDER = "producers/live"
DAYS = {20: 50, 21: 60, 22: 62, 23: 64, 24: 70, 25: 72, 26: 75, 27: 80}      # finished days, stamped at their midnight


def iso(when: datetime) -> str:
    return when.strftime("%Y-%m-%dT%H:%M:%SZ")


def point(kpi: str, t: str, value: float, **fields) -> dict:
    return {"schema": "vt-kpi-point/1", "kpi": kpi, "t": t, "value": value, **fields}


def finished_days(kpi: str = "green") -> list[dict]:
    return [point(kpi, f"2026-10-{day}T00:00:00Z", value, status="measured") for day, value in DAYS.items()]


def running(t: str, value: float, as_of: str, kpi: str = "green") -> dict:
    return point(kpi, t, value, status="estimate", labels={"partial": True, "as_of": as_of})


class World(unittest.TestCase):
    """A writable demo space whose one track reads ``producers/live``; each test writes that producer's files."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.space = self.root / "spaces" / "demo"
        (self.space / "tracks").mkdir(parents=True)
        (self.space / "shares").mkdir()
        (self.space / "producers" / "live").mkdir(parents=True)
        shutil.copy(LINES / "spaces/demo/space.yaml", self.space / "space.yaml")
        shutil.copy(LINES / "spaces/demo/shares/public.yaml", self.space / "shares" / "public.yaml")
        (self.space / "shares" / "public.yaml").write_text(
            (self.space / "shares" / "public.yaml").read_text(encoding="utf-8").replace("t-parity", TID), encoding="utf-8")
        (self.space / "tracks" / f"{TID}.md").write_text(
            f"---\nvibe-track: 1\nvibe-id: {TID}\nvibe-title: Live\nvibe-priority: 1\nvibe-kpi:\n- {FOLDER}\n---\n\n# Live\n",
            encoding="utf-8")

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def catalog(self, kpis: list[dict] | None = None, **top) -> None:
        kpis = kpis if kpis is not None else [{"id": "green", "title": "Green", "unit": "%", "direction": "higher", "level": 0}]
        doc = {"schema": "vt-kpi-catalog/1", "generated_at": "2026-10-28T17:00:00Z", "unit_of_iteration": "run",
               "title": "Live bench", "kpis": kpis, **top}
        (self.space / FOLDER / "kpi_catalog.json").write_text(json.dumps(doc, indent=1) + "\n", encoding="utf-8")

    def series(self, *lines: dict) -> None:
        (self.space / FOLDER / "kpi_series.jsonl").write_text("".join(json.dumps(line) + "\n" for line in lines),
                                                              encoding="utf-8")

    def append(self, *lines: dict) -> None:
        with (self.space / FOLDER / "kpi_series.jsonl").open("a", encoding="utf-8") as handle:
            for line in lines:
                handle.write(json.dumps(line) + "\n")

    def context(self, now: datetime = NOW) -> state.Context:
        spaces = [state.Space("demo", self.space, HOST)]
        return state.Context(now=now, host=HOST, host_name=CONTEXT["host_name"], person=CONTEXT["person"],
                             vt=CONTEXT["vt"], home="demo", spaces=spaces, local_dir=None, hosts=CONTEXT["hosts"])

    def compute(self, now: datetime = NOW) -> dict:
        return state.compute(self.context(now))

    def doc(self, now: datetime = NOW) -> dict:
        return self.compute(now)["tracks"][TID]

    def stale(self, now: datetime = NOW) -> list[dict]:
        """The built-in stale issues (PEP 0016 §4: a stale producer is an issue now, no longer a need)."""

        return [i for i in (self.compute(now)["state"].get("issues") or {}).get("items", []) if i["kind"] == "stale"]

    def stale_now(self, now: datetime = NOW) -> list[str]:
        """The titles of the stale issues that are open on the producer's pace right now (red or regressed)."""

        return [i["title"] for i in self.stale(now) if i["proof"]["state"] in ("red", "regressed")]


def kpi(doc: dict, kid: str = "green") -> dict:
    return next(k for k in doc["kpis"] if k["id"] == kid)


class SettleTest(unittest.TestCase):
    """rules.settle: the last line of a key wins where the key has a running line, and nowhere else."""

    def test_a_running_value_is_replaced_by_the_next_line_at_its_key(self) -> None:
        a = running("2026-10-28T00:00:00Z", 10, "2026-10-28T10:00:00Z")
        b = running("2026-10-28T00:00:00Z", 12, "2026-10-28T10:15:00Z")
        other = point("green", "2026-10-27T00:00:00Z", 5)
        self.assertEqual(rules.settle([a, other, b]), [other, b])

    def test_a_finished_line_replaces_its_running_value(self) -> None:
        run = running("2026-10-28T00:00:00Z", 12, "2026-10-28T10:15:00Z")
        done = point("green", "2026-10-28T00:00:00+00:00", 14, status="measured")
        self.assertEqual(rules.settle([run, done]), [done], "the same instant, written two ways, is one key")

    def test_a_key_is_the_kpi_the_instant_the_slice_and_the_role(self) -> None:
        run = running("2026-10-28T00:00:00Z", 12, "2026-10-28T10:15:00Z")
        others = [{**run, "kpi": "red"}, {**run, "t": "2026-10-29T00:00:00Z"}, {**run, "slice": {"os": "linux"}},
                  {**run, "labels": {"partial": True, "role": "release"}}]
        self.assertEqual(rules.settle([run, *others]), [run, *others])

    def test_duplicates_without_a_running_line_are_left_exactly_as_they_were(self) -> None:
        first = point("green", "2026-10-27T00:00:00Z", 5)
        again = point("green", "2026-10-27T00:00:00Z", 6)
        self.assertEqual(rules.settle([first, again]), [first, again])

    def test_a_line_whose_time_does_not_parse_is_left_to_the_readers(self) -> None:
        odd = {"kpi": "green", "t": "yesterday", "value": 1, "labels": {"partial": True}}
        self.assertEqual(rules.settle([odd, odd]), [odd, odd])

    def test_only_true_counts_as_running(self) -> None:
        self.assertFalse(rules.is_partial({"labels": {"partial": "yes"}}))
        self.assertFalse(rules.is_partial({"labels": "partial"}))
        self.assertFalse(rules.is_partial({}))
        self.assertTrue(rules.is_partial({"labels": {"partial": True}}))


class RunningValueTest(World):
    """A daily KPI with finished days and today's running value (two lines: the later one wins)."""

    def setUp(self) -> None:
        super().setUp()
        self.catalog(unit_of_iteration="day")
        self.series(*finished_days(),
                    running("2026-10-28T00:00:00Z", 40, "2026-10-28T17:30:00Z"),
                    running("2026-10-28T00:00:00Z", 45, "2026-10-28T17:45:00Z"))

    def test_the_latest_is_the_running_value_marked_as_such(self) -> None:
        row = kpi(self.doc())
        self.assertEqual(row["latest"], {"t": "2026-10-28T00:00:00Z", "value": 45, "status": "estimate", "n": None,
                                         "runs": None, "partial": True, "as_of": "2026-10-28T17:45:00Z"})

    def test_best_change_and_trend_read_the_finished_days_only(self) -> None:
        row = kpi(self.doc())
        # base: the latest finished day at or before 7 d ago (10-21 18:00Z) is 10-21 (60); latest finished is 10-27 (80)
        self.assertEqual((row["best"], row["change"], row["trend"]), (80, 20, "improving"))
        self.series(*finished_days())
        bare = kpi(self.doc())
        self.assertEqual((row["best"], row["change"], row["trend"]), (bare["best"], bare["change"], bare["trend"]))
        self.assertNotIn("partial", bare["latest"])
        self.assertNotIn("as_of", bare["latest"])

    def test_the_headline_and_the_answer_carry_the_marker_and_the_finished_comparison(self) -> None:
        doc = self.doc()
        head = doc["summary"]["headline"]
        self.assertEqual((head["value"], head["t"], head["partial"], head["as_of"]),
                         (45, "2026-10-28T00:00:00Z", True, "2026-10-28T17:45:00Z"))
        self.assertEqual(head["delta_7d"], 20)
        improving = doc["summary"]["answer"]["improving"]
        self.assertEqual((improving["word"], improving["from"], improving["to"]), ("improving", 60, 80))

    def test_a_finished_value_for_today_replaces_the_running_one(self) -> None:
        self.append(point("green", "2026-10-28T00:00:00Z", 48, status="measured"))
        doc = self.doc()
        row = kpi(doc)
        self.assertEqual((row["latest"]["value"], row["latest"]["status"]), (48, "measured"))
        self.assertNotIn("partial", row["latest"])
        self.assertNotIn("as_of", row["latest"])
        self.assertNotIn("partial", doc["summary"]["headline"])
        self.assertEqual((row["best"], row["change"]), (80, 48 - 60), "today is now a finished day")

    def test_a_running_value_with_no_time_in_the_schemas_form_carries_no_as_of(self) -> None:
        self.append(running("2026-10-28T00:00:00Z", 46, "today 17:50"))
        latest = kpi(self.doc())["latest"]
        self.assertIs(latest["partial"], True)
        self.assertNotIn("as_of", latest)

    def test_a_track_file_with_running_values_validates(self) -> None:
        result = self.compute()
        self.assertEqual([str(e) for e in schema.validator("vt-state-track-1").errors(result["tracks"][TID])], [])
        self.assertEqual([str(e) for e in schema.validator("vt-state-1").errors(result["state"])], [])

    def test_a_lines_kpi_marks_its_running_line(self) -> None:
        self.catalog([{"id": "green", "title": "Green", "unit": "%", "direction": "higher", "level": 0,
                       "facets": ["os"], "lines_by": "os", "line_values": ["linux"]}], unit_of_iteration="day")
        sliced = [{**p, "slice": {"os": "linux"}} for p in [*finished_days(),
                  running("2026-10-28T00:00:00Z", 40, "2026-10-28T17:30:00Z"),
                  running("2026-10-28T00:00:00Z", 45, "2026-10-28T17:45:00Z")]]
        self.series(*sliced)
        line = kpi(self.doc())["lines"][0]
        self.assertEqual((line["latest"]["value"], line["latest"]["partial"]), (45, True))
        self.assertEqual((line["best"], line["change"], line["trend"]), (80, 20, "improving"))
        self.assertEqual(len(line["points"]), 9, "the running point is drawn once, the earlier running line is gone")


class FreshnessTest(World):
    def setUp(self) -> None:
        super().setUp()

    def producer(self, doc: dict) -> dict:
        return next(p for p in doc["producers"] if p["folder"] == FOLDER)

    def test_a_cadence_makes_fresh_late_and_stale(self) -> None:
        self.catalog(cadence_s=900)
        for minutes, word in ((10, "fresh"), (40, "late"), (120, "stale")):
            with self.subTest(minutes=minutes):
                wrote = iso(NOW - timedelta(minutes=minutes))
                self.series(point("green", wrote, 1))
                doc = self.doc()
                self.assertEqual(self.producer(doc), {"folder": FOLDER, "title": "Live bench", "last_write": wrote,
                                                      "cadence_s": 900, "expect": "cadence", "freshness": word})
                self.assertEqual(kpi(doc)["fresh"], {"last_write": wrote, "cadence_s": 900, "state": word})
                self.assertEqual(doc["needs"], [], "a stale producer is an issue, not a need (PEP 0016 §4)")
                self.assertEqual(len(self.stale_now()), 1 if word == "stale" else 0)

    def test_the_bounds_are_two_and_six_cadences(self) -> None:
        self.assertEqual(rules.freshness(iso(NOW - timedelta(seconds=1800)), 900, False, NOW), ("fresh", "cadence"))
        self.assertEqual(rules.freshness(iso(NOW - timedelta(seconds=1801)), 900, False, NOW), ("late", "cadence"))
        self.assertEqual(rules.freshness(iso(NOW - timedelta(seconds=5400)), 900, False, NOW), ("late", "cadence"))
        self.assertEqual(rules.freshness(iso(NOW - timedelta(seconds=5401)), 900, False, NOW), ("stale", "cadence"))

    def test_a_daily_cadence_is_late_at_26_h_and_stale_at_36_h_never_six_days(self) -> None:
        # WHY: declaring "daily" must never be more lenient than declaring nothing under unit_of_iteration: day
        day = 86400
        self.assertEqual(rules.freshness(iso(NOW - timedelta(hours=25)), day, False, NOW), ("fresh", "cadence"))
        self.assertEqual(rules.freshness(iso(NOW - timedelta(hours=27)), day, False, NOW), ("late", "cadence"))
        self.assertEqual(rules.freshness(iso(NOW - timedelta(hours=37)), day, False, NOW), ("stale", "cadence"))
        self.assertEqual(rules.freshness(iso(NOW - timedelta(days=4)), day, False, NOW), ("stale", "cadence"))

    def test_a_finished_day_stamped_at_its_start_counts_as_written_when_the_day_ended(self) -> None:
        self.catalog(unit_of_iteration="day")
        self.series(point("green", "2026-10-26T00:00:00Z", 1, status="measured"))
        # written 10-27 00:00Z: 23 h old at 23:00 on 10-27 (fresh); stamped at its start it would read 47 h (stale)
        doc = self.doc(rules.parse_ts("2026-10-27T23:00:00Z"))
        self.assertEqual(self.producer(doc)["freshness"], "fresh")
        self.assertEqual((self.producer(doc)["expect"], self.producer(doc)["last_write"]), ("daily", "2026-10-27T00:00:00Z"))
        self.assertEqual(doc["needs"], [])
        doc = self.doc(rules.parse_ts("2026-10-28T16:00:00Z"))          # 40 h after it was written
        self.assertEqual(self.producer(doc)["freshness"], "stale")

    def test_the_day_bucket_rule_is_for_midnight_stamps_in_day_catalogs_only(self) -> None:
        noon = point("green", "2026-10-26T12:00:00Z", 1, status="measured")
        self.assertEqual(rules.folder_last_write([noon], [], [], True, NOW), "2026-10-26T12:00:00Z")
        midnight = point("green", "2026-10-26T00:00:00Z", 1, status="measured")
        self.assertEqual(rules.folder_last_write([midnight], [], [], False, NOW), "2026-10-26T00:00:00Z")
        early = point("green", "2026-10-28T00:00:00Z", 1, status="measured")
        self.assertEqual(rules.folder_last_write([early], [], [], True, NOW), iso(NOW), "capped at now")
        offset = point("green", "2026-10-26T00:00:00-07:00", 1, status="measured")
        self.assertEqual(rules.folder_last_write([offset], [], [], True, NOW), "2026-10-27T07:00:00Z",
                         "midnight in the point's own offset")

    def test_a_run_driven_producer_is_never_judged(self) -> None:
        self.catalog()
        self.series(point("green", "2026-09-01T10:00:00Z", 1))
        doc = self.doc()
        self.assertEqual(self.producer(doc), {"folder": FOLDER, "title": "Live bench", "last_write": "2026-09-01T10:00:00Z",
                                              "cadence_s": None, "expect": None, "freshness": "unknown"})
        self.assertEqual(kpi(doc)["fresh"], {"last_write": "2026-09-01T10:00:00Z", "cadence_s": None, "state": "unknown"})
        self.assertEqual(doc["needs"], [])

    def test_a_producer_that_never_wrote_is_unknown(self) -> None:
        self.catalog(cadence_s=900)
        self.series()
        doc = self.doc()
        self.assertEqual((self.producer(doc)["last_write"], self.producer(doc)["freshness"]), (None, "unknown"))
        self.assertEqual(doc["needs"], [])

    def test_a_kpi_with_its_own_cadence_is_judged_on_its_own_lines(self) -> None:
        self.catalog([{"id": "slow", "title": "Slow", "level": 0, "direction": "higher"},
                      {"id": "fast", "title": "Fast", "level": 1, "direction": "higher", "cadence_s": 900}],
                     unit_of_iteration="day")
        recent, old = iso(NOW - timedelta(hours=1)), iso(NOW - timedelta(hours=2))
        self.series(point("slow", recent, 1), point("fast", old, 1))
        doc = self.doc()
        self.assertEqual(kpi(doc, "fast")["fresh"], {"last_write": old, "cadence_s": 900, "state": "stale"})
        self.assertEqual(kpi(doc, "slow")["fresh"], {"last_write": recent, "cadence_s": None, "state": "fresh"},
                         "the folder's own: a day catalog, written an hour ago")
        self.assertEqual(self.producer(doc)["freshness"], "fresh")
        self.assertEqual(self.stale_now(), ["Fast hasn't updated since Oct 28 (expected every 15 min)"])

    def test_one_folder_with_several_stale_kpis_is_one_issue(self) -> None:
        # seen 2026-10-28: native parity's four daily KPIs (cadence on each, none on the catalog) made four needs
        ids = ("parity", "linux", "macos", "windows")
        self.catalog([{"id": i, "title": i.title(), "level": 0 if i == "parity" else 1, "direction": "higher",
                       "cadence_s": 900} for i in ids])
        old = iso(NOW - timedelta(hours=5))
        self.series(*(point(i, old, 1) for i in ids))
        self.assertEqual(self.stale_now(), ["Parity and 3 more KPIs hasn't updated since Oct 28 (expected every 15 min)"])

    def test_a_stale_folder_and_its_stale_kpis_are_one_issue(self) -> None:
        self.catalog([{"id": "a", "title": "A", "level": 0, "direction": "higher", "cadence_s": 900},
                      {"id": "b", "title": "B", "level": 1, "direction": "higher", "cadence_s": 900}], cadence_s=900)
        old = iso(NOW - timedelta(hours=5))
        self.series(point("a", old, 1), point("b", old, 1))
        self.assertEqual(self.stale_now(), ["Live bench (2 KPIs) hasn't updated since Oct 28 (expected every 15 min)"])

    def test_as_of_counts_as_a_write(self) -> None:
        self.catalog(cadence_s=900)
        recent = iso(NOW - timedelta(minutes=5))
        self.series(running("2026-10-28T00:00:00Z", 40, recent))
        doc = self.doc()
        self.assertEqual((self.producer(doc)["last_write"], self.producer(doc)["freshness"]), (recent, "fresh"))
        self.series(running("2026-10-28T00:00:00Z", 40, iso(NOW - timedelta(hours=3))))
        self.assertEqual(self.producer(self.doc())["freshness"], "stale")

    def test_a_runs_or_needs_line_counts_as_a_write(self) -> None:
        self.catalog(cadence_s=900)
        self.series(point("green", iso(NOW - timedelta(hours=5)), 1))
        (self.space / FOLDER / "runs_table.jsonl").write_text(json.dumps({
            "schema": "vt-run/1", "run_id": "r1", "t": iso(NOW - timedelta(minutes=2)), "facets": {}, "metrics": {}}) + "\n",
            encoding="utf-8")
        self.assertEqual(self.producer(self.doc())["freshness"], "fresh")

    def test_a_catalog_cadence_that_is_not_a_positive_number_is_ignored(self) -> None:
        for bad in (0, -5, "900", True, None):
            with self.subTest(bad=bad):
                self.assertIsNone(rules.cadence_of({"cadence_s": bad}))
        self.assertEqual(rules.cadence_of({"cadence_s": 0.5}), 0.5)

    def test_the_documents_validate(self) -> None:
        self.catalog([{"id": "green", "title": "Green", "level": 0, "direction": "higher", "cadence_s": 900}], cadence_s=900)
        self.series(point("green", iso(NOW - timedelta(hours=3)), 1))
        result = self.compute()
        self.assertEqual([str(e) for e in schema.validator("vt-state-track-1").errors(result["tracks"][TID])], [])
        self.assertEqual([str(e) for e in schema.validator("vt-state-1").errors(result["state"])], [])
        catalog = json.loads((self.space / FOLDER / "kpi_catalog.json").read_text(encoding="utf-8"))
        self.assertEqual([str(e) for e in schema.validator("vt-kpi-catalog-1").errors(catalog)], [])
        for broken in ({"cadence_s": 0}, {"cadence_s": "900"}):
            self.assertNotEqual(schema.validator("vt-kpi-catalog-1").errors({**catalog, **broken}), [])


class StaleIssueTest(World):
    """The Oct 25 case: a hand-run daily producer stops, and the track says so: a built-in issue of kind stale, with the
    lifecycle of any issue (PEP 0016 §4; it replaced PEP 0015's stale need)."""

    def setUp(self) -> None:
        super().setUp()
        self.catalog([{"id": "green", "title": "Green", "level": 0, "direction": "higher"}], unit_of_iteration="day",
                     title="Native parity")
        self.now = rules.parse_ts("2026-10-28T12:00:00Z")
        self.series(point("green", "2026-10-24T00:00:00Z", 70, status="measured"))     # written 10-25 00:00Z: 84 h old

    TITLE = "Native parity hasn't updated since Oct 25 (expected daily)"
    ID = "stale-producers-live"

    def test_a_stale_daily_producer_files_one_red_issue_and_no_need(self) -> None:
        result = self.compute(self.now)
        doc = result["tracks"][TID]
        [issue] = result["state"]["issues"]["items"]
        self.assertEqual((issue["id"], issue["kind"], issue["title"], issue["filed_as"], issue["track"]),
                         (self.ID, "stale", self.TITLE, "core", TID))
        self.assertEqual((issue["proof"]["state"], issue["proof"]["why"]), ("red", "its producer has been stale since Oct 26"))
        self.assertEqual(issue["tests"], [{"id": "freshness:producers/live", "title": "Native parity writes daily",
                                           "result": "fail", "sha": None, "t": "2026-10-25T00:00:00Z"}])
        self.assertEqual((issue["work"]["state"], issue["work"]["holder"]), ("ready", None))
        # WHY no need (PEP 0016 §4): one fact, one object; the issue is claimable and closes on evidence
        self.assertEqual(doc["needs"], [])
        self.assertEqual(doc["summary"]["answer"]["waiting"]["count"], 0)
        self.assertEqual([str(e) for e in schema.validator("vt-state-track-1").errors(doc)], [])
        self.assertEqual([str(e) for e in schema.validator("vt-state-1").errors(result["state"])], [])

    def test_the_issue_line_is_exactly_this(self) -> None:
        run = state.State(self.context(self.now))
        run.compute()
        line = {k: v for k, v in run.stale_issues(run.tracks[TID])[0].items() if not k.startswith("_")}
        self.assertEqual(line, {"id": self.ID, "kind": "stale", "title": self.TITLE, "source": FOLDER, "kpi": None,
                                "reported": "2026-10-26T12:00:00Z", "last_seen": "2026-10-26T12:00:00Z", "occurrences": 1,
                                "severity": "degraded", "clean_days": 3, "test": "freshness:producers/live",
                                "feature": None, "folder": FOLDER,
                                "repro": "Run its producer again, or declare a slower cadence_s in its kpi_catalog.json "
                                         "if this pace is expected."})

    def test_it_watches_once_written_again_then_regresses_with_the_same_id(self) -> None:
        self.append(point("green", "2026-10-27T00:00:00Z", 71, status="measured"))        # written 10-28 00:00Z
        [issue] = self.stale(self.now)
        self.assertEqual((issue["id"], issue["proof"]["state"], issue["work"]["state"]), (self.ID, "green", "done"))
        self.assertEqual(issue["proof"]["why"], "its producer writes again since Oct 28; watching, day 1 of 3 "
                                                "(closes Oct 31 if it stays quiet)")
        self.assertEqual(issue["title"], "Native parity went stale (expected daily)")
        later = rules.parse_ts("2026-10-30T12:00:00Z")                                    # 60 h after its last write
        [again] = self.stale(later)
        self.assertEqual((again["id"], again["proof"]["state"], again["occurrences"]), (self.ID, "regressed", 2))
        self.assertEqual(again["title"], "Native parity hasn't updated since Oct 28 (expected daily)")

    def test_it_closes_after_three_quiet_days(self) -> None:
        self.append(*(point("green", f"2026-10-{day}T00:00:00Z", 71, status="measured") for day in (27, 28, 29, 30)))
        [issue] = self.stale(rules.parse_ts("2026-10-31T06:00:00Z"))                     # green since 10-28 00:00Z
        self.assertEqual((issue["proof"]["state"], issue["proof"]["since"]), ("closed", "2026-10-31T00:00:00Z"))

    def test_a_cadence_is_named_in_plain_words(self) -> None:
        self.catalog([{"id": "green", "title": "Green", "level": 0, "direction": "higher"}], title="Bench")
        for cadence, words in ((900, "every 15 min"), (7200, "every 2 h"), (5400, "every 1.5 h"), (86400, "daily")):
            with self.subTest(cadence=cadence):
                self.catalog([{"id": "green", "title": "Green", "level": 0, "direction": "higher"}], title="Bench",
                             cadence_s=cadence)
                self.series(point("green", iso(self.now - timedelta(seconds=cadence * 7)), 1))
                titles = self.stale_now(self.now)
                self.assertEqual(len(titles), 1)
                self.assertTrue(titles[0].startswith("Bench hasn't updated since Oct "), titles)
                self.assertTrue(titles[0].endswith(f"(expected {words})"), titles)

    def test_the_title_falls_back_to_the_folders_last_part(self) -> None:
        self.catalog([{"id": "green", "title": "Green", "level": 0, "direction": "higher"}], unit_of_iteration="day")
        catalog = json.loads((self.space / FOLDER / "kpi_catalog.json").read_text(encoding="utf-8"))
        del catalog["title"]
        (self.space / FOLDER / "kpi_catalog.json").write_text(json.dumps(catalog), encoding="utf-8")
        self.assertTrue(self.stale_now(self.now)[0].startswith("live hasn't updated"))

    def test_a_late_producer_files_no_issue(self) -> None:
        self.catalog(cadence_s=900)
        self.series(point("green", iso(self.now - timedelta(minutes=40)), 1))
        self.assertEqual(self.stale(self.now), [])
        self.assertIsNone(self.compute(self.now)["state"].get("issues"), "no issue: state.json is as it was")


class ExportTest(World):
    def test_the_new_keys_survive_a_share_export(self) -> None:
        self.catalog([{"id": "green", "title": "Green", "unit": "%", "direction": "higher", "level": 0}],
                     unit_of_iteration="day", cadence_s=900)
        self.series(*finished_days(), running("2026-10-28T00:00:00Z", 45, "2026-10-28T17:45:00Z"))
        ctx = self.context()
        shares, _problems = export.load_shares(ctx)
        share = export.find_share(shares, "public")
        built = export.build(ctx, share)
        self.assertEqual(built.findings, [], "the leak scan passes")
        doc = json.loads(built.files[f"tracks/{TID}.json"])
        row = kpi(doc)
        self.assertEqual((row["latest"]["partial"], row["latest"]["as_of"]), (True, "2026-10-28T17:45:00Z"))
        self.assertEqual(row["fresh"], {"last_write": "2026-10-28T17:45:00Z", "cadence_s": 900, "state": "fresh"})
        self.assertEqual(doc["producers"], [{"folder": FOLDER, "title": "Live bench", "last_write": "2026-10-28T17:45:00Z",
                                             "cadence_s": 900, "expect": "cadence", "freshness": "fresh"}])
        head = doc["summary"]["headline"]
        self.assertEqual((head["partial"], head["as_of"]), (True, "2026-10-28T17:45:00Z"))
        self.assertEqual(export.outside(doc, export._track_spec(share)), [])
        state_doc = json.loads(built.files["state.json"])
        self.assertEqual(state_doc["tracks"][0]["headline"]["partial"], True)
        self.assertEqual(export.outside(state_doc, {"schema": None, "tracks": [export._summary_spec(share)]}), [])


if __name__ == "__main__":
    unittest.main()
