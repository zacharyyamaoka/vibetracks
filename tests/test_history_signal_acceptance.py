"""Acceptance: time to signal counts live runs only. FROZEN: builders may not edit this file.

Found on real data (bam_ruckig, 2026-10-25): after `vt spec backfill` replayed 19 old landings, time_to_signal_min read
14,965 minutes, because each commit's first counted run was a replay days later. A replay is history, not signal.
Rule (PEP 0012 §2.2, amended): time to signal is measured from a commit to its first LIVE counted run, a release run
carrying no `facets.run_t`. A commit whose counted runs are all historical has no signal time and is left out of the
median; with no live run in the window the KPI is null ("not measured"), never days of replay lag.
The other health KPIs are unchanged: a historical run still decides a commit's state.
"""

import statistics
import unittest
from datetime import datetime, timedelta

from vibetracks.spec import grid as grid_mod

from .test_history_grid_acceptance import fixture, kpis

T = "2026-10-25T12:00:00+00:00"


def historical(cs: list[dict], runs: list[dict], keep_live: set[int]) -> list[dict]:
    """Make every release run historical (t = its commit's time, the real start nine days later in facets.run_t, as
    `vt spec backfill` writes them), except the runs of the commits numbered in keep_live, which stay live."""
    commit_t = {c["sha"]: c["t"] for c in cs}
    out = []
    for run in runs:
        run = {**run, "facets": dict(run["facets"])}
        i = int(run["facets"]["sha"][:2])
        if run["facets"]["channel"] == "release" and i not in keep_live:
            run["facets"]["run_t"] = (datetime.fromisoformat(run["t"]) + timedelta(days=9)).isoformat()
            run["t"] = commit_t[run["facets"]["sha"]]
        out.append(run)
    return out


class SignalAcceptance(unittest.TestCase):
    def test_all_historical_means_not_measured(self):
        cs, runs, items = fixture()
        grid = grid_mod.build_grid(cs, historical(cs, runs, keep_live=set()), items, window=30)
        values = kpis(grid_mod.health_points(grid, T))
        self.assertIsNone(values["time_to_signal_min"], "replays days later are history, not signal")
        self.assertAlmostEqual(values["main_green"], 0.5, msg="historical runs still decide each commit's state")
        self.assertAlmostEqual(values["red_broken"], 0.4)

    def test_only_live_runs_count_toward_the_median(self):
        cs, runs, items = fixture()
        grid = grid_mod.build_grid(cs, historical(cs, runs, keep_live={9, 10, 11, 12}), items, window=30)
        values = kpis(grid_mod.health_points(grid, T))
        self.assertAlmostEqual(values["time_to_signal_min"], statistics.median([22, 24, 26, 28]))

    def test_a_live_run_after_a_replay_is_the_signal(self):
        cs, runs, items = fixture()
        runs = historical(cs, runs, keep_live=set(range(1, 13)) - {12})   # c12's own run is a replay ...
        c12 = datetime.fromisoformat(cs[11]["t"])
        live = {"schema": "vt-run/1", "run_id": "r12live", "t": (c12 + timedelta(minutes=95)).isoformat(),
                "facets": {"suite": "tests", "channel": "release", "sha": cs[11]["sha"], "dirty": False, "branch": "main"},
                "metrics": {}}
        items["r12live"] = items["r12"]
        grid = grid_mod.build_grid(cs, runs + [live], items, window=30)   # ... and a live run lands after it
        values = kpis(grid_mod.health_points(grid, T))
        self.assertAlmostEqual(values["time_to_signal_min"], statistics.median([10, 12, 14, 16, 18, 20, 22, 24, 26, 95]))


if __name__ == "__main__":
    unittest.main()
