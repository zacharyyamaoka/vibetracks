"""The histogram fixture: one synthetic space whose track has a bench and a live-timings producer.

    python3 fixtures/hist/make_hist.py            (from anywhere; rewrites fixtures/hist/spaces/)

Zach, Oct 27: "I can see like a distribution histogram for how long things actually are taking! And then maybe like a
line chart of the median or something... or the p95 value". The first producer is ClaudeParty's live timings
(claude-hub lib/200x/liveTimingsKpi.js). Everything here is synthetic (this repo is public); each number below was
chosen so that one rule shows, and ``tests/test_kpi_hist.py`` holds the reader to the values written next to it.

The clock is ``context.json``'s, 2026-10-09T19:00Z. The track lists ``producers/live`` FIRST, then ``producers/bench``:

- ``producers/live`` declares ``"group": "Live timings"`` and ``"activity": false``. Its KPI ``open_ms`` (level 0 in
  its group, lower is better, ``lines_by: stat``) has a p50 and a p95 line, one point a day; each day's p50 point
  carries ``hist``, the samples of its 7-day window binned on round edges (400, 500, 600, 800, 1000, 1200, 1500 ms):
    - 10-07: 6 samples, all inside the edges;
    - 10-08: 9 samples, two of them under the first edge (a 0 ms click) and one over the last (a 2.4 s one);
    - 10-09: 12 samples, its newest at 18:50, ten minutes before the clock.
  ``open_ms_p50`` (level 2) is the p50 as a whole KPI. Its newest write is 18:50, inside the 15-min gap: read as
  activity, it would make the track "working"; with ``activity: false`` it never does, and its runs are no timeline
  entries.
- ``producers/bench`` (no group) has ``build_s`` (level 0), last written 10-05: the track's headline though the live
  folder is listed first (a grouped folder's level 0 heads its group, never the track), and the only activity, so
  the track reads idle (vibe-stall-hours 200 keeps it from stale).
"""

from __future__ import annotations

import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
SPACE = HERE / "spaces" / "demo"
HOST = "b55e9683-7854-4121-a56a-9bae7c3ab1da"     # the synthetic fixture machine (fixtures/expected/context.json)
EDGES = [400, 500, 600, 800, 1000, 1200, 1500]

#: day -> (t of its newest sample, the window's samples in ms, p50, p95), the percentiles by nearest rank by hand
DAYS = {
    "2026-10-07": ("2026-10-07T17:00:00Z", [420, 450, 480, 510, 640, 900], 480, 900),
    "2026-10-08": ("2026-10-08T16:30:00Z", [0, 0, 420, 450, 480, 510, 640, 900, 2400], 480, 2400),
    "2026-10-09": ("2026-10-09T18:50:00Z", [0, 0, 420, 450, 470, 480, 510, 520, 640, 900, 1100, 2400], 480, 2400),
}


def hist(samples: list[float], t: str) -> dict:
    counts = [0] * (len(EDGES) - 1)
    under = over = 0
    for v in samples:
        if v < EDGES[0]:
            under += 1
        elif v >= EDGES[-1]:
            over += 1
        else:
            counts[max(i for i in range(len(EDGES) - 1) if v >= EDGES[i])] += 1
    day = t[:10]
    start = {"2026-10-07": "2026-09-30T17:00:00Z", "2026-10-08": "2026-10-01T16:30:00Z", "2026-10-09": "2026-10-02T18:50:00Z"}[day]
    return {"edges": EDGES, "counts": counts, "under": under, "over": over, "from": start, "to": t}


LIVE = {
    "schema": "vt-kpi-catalog/1",
    "generated_at": "2026-10-09T18:50:00Z",
    "unit_of_iteration": "action",
    "title": "Live timings (fixture)",
    "group": "Live timings",
    "activity": False,
    "kpis": [
        {"id": "open_ms", "title": "Open a chat", "unit": "ms", "direction": "lower", "level": 0, "parent": None,
         "lines_by": "stat", "line_values": ["p50", "p95"], "facets": ["stat"], "scale": "log",
         "histogram": {"scale": "log", "of": "each open's time, the samples of the point's window"},
         "description": "From the click to the chat on screen, measured as the app is used; one point a day over the 7 "
                        "days to it.",
         "formula": "nearest-rank p50 and p95 of ms over the 7 days to each day's last sample"},
        {"id": "open_ms_p50", "title": "Open a chat, p50", "unit": "ms", "direction": "lower", "level": 2,
         "parent": "open_ms", "description": "The p50 line as a KPI of its own.",
         "formula": "nearest-rank p50 of ms over the 7 days to each day's last sample"},
    ],
    "gates": [],
}

BENCH = {
    "schema": "vt-kpi-catalog/1",
    "generated_at": "2026-10-05T10:00:00Z",
    "unit_of_iteration": "run",
    "title": "Build bench (fixture)",
    "kpis": [
        {"id": "build_s", "title": "Build time", "unit": "s", "direction": "lower", "level": 0, "parent": None,
         "description": "Wall time of a clean build.", "formula": "one build"},
    ],
    "gates": [],
}

NOTE = """---
vibe-track: 1
vibe-id: t-speed
vibe-title: Speed, measured and in use
vibe-priority: 1
vibe-stall-hours: 200
vibe-kpi:
- producers/live
- producers/bench
---

# Speed, measured and in use

A synthetic track with a build bench and the app's own live timings: the live KPIs are their own group, each day's
p50 carries the distribution of its samples, and a live write is never the track's activity.
"""

SPACE_YAML = f"""schema: vt-space/1
name: demo
title: Demo
owner: owner@example.com
owner_hosts: [{HOST}]
"""


def live() -> tuple[list[dict], list[dict], dict[str, list[dict]]]:
    series, runs, items = [], [], {}
    for day, (t, samples, p50, p95) in DAYS.items():
        rid = f"open@{day}"
        rel = f"items/open/{day}.jsonl"
        own = samples[-3:]          # the day's own samples (the window holds the days before it too)
        items[rel] = [{"item_id": f"{day}-{i}", "t": t, "latency_ms": v, "success": True, "failure_mode": None,
                       "facets": {"profile": "alpha"}} for i, v in enumerate(own)]
        runs.append({"schema": "vt-run/1", "run_id": rid, "t": t, "facets": {"action": "open", "day": day},
                     "metrics": {"samples": len(own), "ok": len(own), "timed": len(own), "ms_sum": sum(own)},
                     "items": {"path": rel, "schema": "claudeparty-timing/1", "n": len(own)}})
        ids = [f"open@{d}" for d in DAYS if d <= day]
        labels = {"window": "7d", "day": day}
        source = {"run_ids": ids, "bench_version": "live-timings/1"}
        n = len(samples)
        series.append({"schema": "vt-kpi-point/1", "kpi": "open_ms", "t": t, "value": p50, "n": n, "status": "measured",
                       "slice": {"stat": "p50"}, "labels": labels,
                       "hist": {**hist(samples, t), "marks": {"p50": p50, "p95": p95}}, "source": source})
        series.append({"schema": "vt-kpi-point/1", "kpi": "open_ms", "t": t, "value": p95, "n": n, "status": "measured",
                       "slice": {"stat": "p95"}, "labels": labels, "source": source})
        series.append({"schema": "vt-kpi-point/1", "kpi": "open_ms_p50", "t": t, "value": p50, "n": n,
                       "status": "measured", "labels": labels, "source": source})
    return series, runs, items


def bench() -> tuple[list[dict], list[dict]]:
    points = [("2026-10-01T10:00:00Z", 412.0), ("2026-10-05T10:00:00Z", 380.0)]
    series = [{"schema": "vt-kpi-point/1", "kpi": "build_s", "t": t, "value": v, "n": 1, "status": "measured",
               "source": {"run_ids": [f"build.{t[:10]}"]}} for t, v in points]
    runs = [{"schema": "vt-run/1", "run_id": f"build.{t[:10]}", "t": t, "facets": {}, "metrics": {"build_s": v}}
            for t, v in points]
    return series, runs


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")


def jsonl(rows: list[dict]) -> str:
    return "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows)


def main() -> None:
    write(SPACE / "space.yaml", SPACE_YAML)
    write(SPACE / "tracks" / "t-speed.md", NOTE)
    series, runs, items = live()
    folder = SPACE / "producers" / "live"
    write(folder / "kpi_catalog.json", json.dumps(LIVE, indent=1, ensure_ascii=False) + "\n")
    write(folder / "kpi_series.jsonl", jsonl(series))
    write(folder / "runs_table.jsonl", jsonl(runs))
    for rel, rows in items.items():
        write(folder / rel, jsonl(rows))
    bseries, bruns = bench()
    folder = SPACE / "producers" / "bench"
    write(folder / "kpi_catalog.json", json.dumps(BENCH, indent=1, ensure_ascii=False) + "\n")
    write(folder / "kpi_series.jsonl", jsonl(bseries))
    write(folder / "runs_table.jsonl", jsonl(bruns))
    print(f"wrote {SPACE.relative_to(HERE.parents[1])}")


if __name__ == "__main__":
    main()
