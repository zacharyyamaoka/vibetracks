"""The VT-076 fixture: one synthetic space whose track's KPIs draw several lines in one chart.

    python3 fixtures/lines/make_lines.py            (from anywhere; rewrites fixtures/lines/spaces/)

Zach, Oct 23: "we should support multiple lines in a KPI tracker... like I imagine right now putting these 3 lines in
one chart... so more compact than 3". The case is one measure scored on three platforms. Everything here is synthetic
(this repo is public): the numbers below are made up so that each line exercises one rule, and
``tests/test_kpi_lines.py`` holds ``vt state``'s per-line values to the ones written next to them by hand.

What each part exercises (the clock is ``context.json``'s, 2026-10-09T19:00Z, so the 7-day window starts 10-02 19:00Z):

- ``parity`` (level 0, higher is better, ``lines_by: platform``, ``line_values`` linux, macos, windows):
  linux climbs 72.0 → 88.4 (a point before the window is the base: improving, +16.4); macos slips 81.0 → 79.6 (no
  point before the window, so the first inside it is the base: -1.7 %, worse); windows is declared and has one point
  whose value is null, so its line reads "not measured", never 0.
- ``gate.parity_floor`` (``>= 80`` on parity) is evaluated per platform: linux passes, macos fails, windows was never
  evaluated, so the gate reads as its worst line, fail.
- ``build_s`` (level 1, lower is better, ``lines_by`` with no ``line_values``): its lines are discovered from the
  points, in order of first point (linux, then macos); linux improves -13.8 %, macos is flat (-0.96 %).
- ``tests_passed`` (level 1, no ``lines_by``): a whole KPI, drawn exactly as before.
"""

from __future__ import annotations

import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
SPACE = HERE / "spaces" / "demo"
HOST = "b55e9683-7854-4121-a56a-9bae7c3ab1da"     # the synthetic fixture machine (fixtures/expected/context.json)

PARITY = {
    "linux": [("2026-10-01T10:00:00Z", 72.0), ("2026-10-03T10:00:00Z", 78.5), ("2026-10-05T10:00:00Z", 83.0),
              ("2026-10-07T10:00:00Z", 86.2), ("2026-10-09T12:00:00Z", 88.4)],
    "macos": [("2026-10-04T15:00:00Z", 81.0), ("2026-10-06T15:00:00Z", 80.4), ("2026-10-08T15:00:00Z", 79.6)],
    "windows": [("2026-10-07T20:00:00Z", None)],
}
#: gate.parity_floor's evaluations, per platform: (t, pass)
FLOOR = {
    "linux": [("2026-10-01T10:00:00Z", False), ("2026-10-03T10:00:00Z", False), ("2026-10-05T10:00:00Z", True),
              ("2026-10-09T12:00:00Z", True)],
    "macos": [("2026-10-04T15:00:00Z", True), ("2026-10-08T15:00:00Z", False)],
}
BUILD = {
    "linux": [("2026-10-03T10:00:00Z", 412.0), ("2026-10-06T10:00:00Z", 380.0), ("2026-10-09T12:00:00Z", 355.0)],
    "macos": [("2026-10-05T15:00:00Z", 520.0), ("2026-10-08T15:00:00Z", 515.0)],
}
TESTS = [("2026-10-03T10:00:00Z", 180), ("2026-10-06T10:00:00Z", 184), ("2026-10-09T12:00:00Z", 190)]

CATALOG = {
    "schema": "vt-kpi-catalog/1",
    "generated_at": "2026-10-09T12:00:00Z",
    "unit_of_iteration": "run",
    "title": "Look-alike bench (fixture)",
    "kpis": [
        {"id": "parity", "title": "Parity", "unit": "%", "direction": "higher", "level": 0, "parent": None,
         "target": 95, "facets": ["platform"], "lines_by": "platform", "line_values": ["linux", "macos", "windows"],
         "description": "How closely the app matches its reference capture, scored on each platform: one line per "
                        "platform in one chart (VT-076).",
         "formula": "weighted mean of the regions' scores"},
        {"id": "build_s", "title": "Build time", "unit": "s", "direction": "lower", "level": 1, "parent": "parity",
         "facets": ["platform"], "lines_by": "platform",
         "description": "Wall time of a clean build per platform; its lines come from the points (no line_values)."},
        {"id": "tests_passed", "title": "Tests passing", "unit": None, "direction": "higher", "level": 1,
         "parent": "parity", "description": "A whole KPI with no lines_by: drawn exactly as before."},
    ],
    "gates": [
        {"id": "gate.parity_floor", "title": "Parity at least 80 % on every platform",
         "bound": {"op": ">=", "value": 80}, "applies_to": "parity", "order": 1},
    ],
}

NOTE = """---
vibe-track: 1
vibe-id: t-parity
vibe-title: Parity on three platforms
vibe-priority: 1
vibe-goal: Look the same on every platform
vibe-done-when:
- gate:gate.parity_floor
vibe-kpi:
- producers/parity
---

# Parity on three platforms

A synthetic track whose headline KPI is one measure scored on three platforms, drawn as three lines in one chart
(VT-076). Windows has not been measured yet; the floor gate holds on Linux and fails on macOS.
"""

SPACE_YAML = f"""schema: vt-space/1
name: demo
title: Demo
owner: owner@example.com
owner_hosts: [{HOST}]
"""

SHARE = """schema: vt-share/1
id: public
title: Parity
audience:
  public: true
tracks: [t-parity]
include:
  sessions: none
  needs: counts
  evidence: summary
"""


def run_id(platform: str, t: str) -> str:
    return f"{platform}.{t[:10].replace('-', '')}T{t[11:13]}"


def lines() -> tuple[list[dict], list[dict]]:
    series, runs = [], []
    for platform, points in PARITY.items():
        for t, value in points:
            rid = run_id(platform, t)
            runs.append({"schema": "vt-run/1", "run_id": rid, "t": t, "facets": {"platform": platform},
                         "metrics": {"parity": value}})
            series.append({"schema": "vt-kpi-point/1", "kpi": "parity", "t": t, "value": value, "n": 1,
                           "status": "measured" if value is not None else "not_measured",
                           "slice": {"platform": platform}, "source": {"run_ids": [rid]}})
    for platform, evaluations in FLOOR.items():
        for t, ok in evaluations:
            series.append({"schema": "vt-kpi-point/1", "kpi": "gate.parity_floor", "t": t, "value": None,
                           "pass": ok, "slice": {"platform": platform}})
    for platform, points in BUILD.items():
        for t, value in points:
            series.append({"schema": "vt-kpi-point/1", "kpi": "build_s", "t": t, "value": value, "n": 1,
                           "status": "measured", "slice": {"platform": platform}})
    for t, value in TESTS:
        series.append({"schema": "vt-kpi-point/1", "kpi": "tests_passed", "t": t, "value": value, "n": 1,
                       "status": "measured"})
    order = lambda line: (line["t"], line.get("kpi", ""), json.dumps(line.get("slice"), sort_keys=True))  # noqa: E731
    return sorted(series, key=order), sorted(runs, key=lambda r: (r["t"], r["run_id"]))


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")


def main() -> None:
    series, runs = lines()
    write(SPACE / "space.yaml", SPACE_YAML)
    write(SPACE / "tracks" / "t-parity.md", NOTE)
    write(SPACE / "shares" / "public.yaml", SHARE)
    folder = SPACE / "producers" / "parity"
    write(folder / "kpi_catalog.json", json.dumps(CATALOG, indent=1, ensure_ascii=False) + "\n")
    write(folder / "kpi_series.jsonl", "".join(json.dumps(line, ensure_ascii=False) + "\n" for line in series))
    write(folder / "runs_table.jsonl", "".join(json.dumps(line, ensure_ascii=False) + "\n" for line in runs))
    print(f"wrote {SPACE.relative_to(HERE.parents[1])}")


if __name__ == "__main__":
    main()
