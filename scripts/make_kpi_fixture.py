#!/usr/bin/env python3
"""Write the synthetic vt-kpi/1 fixture (docs/peps/0005): a made-up grasp bench, three weeks of scoreboard builds.

    python3 scripts/make_kpi_fixture.py      (from the repo root; rewrites tests/fixtures/kpi/, byte-identical)

Everything is invented and deterministic (``random.Random(14)``); this repo is public, so no real bench number goes
in. What it holds, under ``tests/fixtures/kpi/``:

- ``synthetic/`` a producer directory:
  - ``kpi_catalog.json``: L0 ``sppm`` = quotient(success_rate, compute_mean_s, 60); L1 ``success_rate`` (ratio
    successes / attempts, stratified by env), ``compute_mean_s`` (ratio compute_s_sum / attempts), ``compute_p95_s``
    (no aggregate); one gate on success_rate; facets env / tier / object_class; ``item_metrics``; ``facet_catalogs``.
  - ``kpi_series.jsonl``: 40 builds from Sep 23 to Oct 14 2026 across bench v1 / v2 / v3 and three lanes, each build a
    point per KPI computed from its three runs (one per env), plus gate evaluations, events, a null p95 (not
    measured), and the oracle as ``labels.role: "reference"`` points (whole bench and per env).
  - Lane K2's cases: the oracle is slow (its computation time ~40 s, far off the champion's ~2 s axis; its p95 sits
    inside that panel's axis and changes with the bench, so it steps), a second
    reference model (``M1.oracle``, labels as published) beside the catalog's ``reference.primary``; ``sppm`` per env as
    slices (the "moving slices"); and the champion's sealed header reading as a ``{"bench_version": "v2"}`` slice
    during bench v3, which is a slice value and never a bench change. The catalog adds ``reference`` (``is_bound``
    false on SPPM and computation time, true on success rate) and static ``reference_lines`` (one inside SPPM's axis,
    one far outside computation time's).
  - ``runs_table.jsonl``: 120 runs with additive metrics; ``items/<run_id>.jsonl``: 8 to 14 items each (success,
    compute_s, facets, failure_mode, media); ``media/scene-*.png``: six small generated PNGs ("objects on a belt").
  - ``models_catalog.json``, ``envs_catalog.json`` (vt-facet-catalog/1) and ``pages/*.html``.
- ``ruckig_history_sample.jsonl``: ten rows shaped like bam_ruckig's ``history.jsonl`` for the importer test.

Paths inside the producer directory are relative (they resolve against it; PEP 0005's lane K addendum).
"""

from __future__ import annotations

import json
import math
import random
import shutil
import struct
import zlib
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "tests" / "fixtures" / "kpi"
OUT = ROOT / "synthetic"
PDT = timezone(timedelta(hours=-7))
START = datetime(2026, 9, 23, 9, 0, tzinfo=PDT)
ENVS = ["graspnet1b/seen", "graspnet1b/novel", "clutter6d/hard"]
CLASSES = ["bottle", "can", "carton", "cup", "bag"]
FAILURES = ["slip", "collision", "no_grasp_found"]
LANES = ["models", "envs", "ruler"]
#: (first build, bench version, its event); the bench gets harder, and the KPI should hold.
BENCH = [(0, "v1", None), (13, "v2", "bench v2: harder clutter"), (27, "v3", "bench v3: novel objects")]
#: (first build, champion, its event)
CHAMPIONS = [(0, "M1.base", None), (9, "M2.hill", "champion → M2.hill"), (22, "M3.dense", "champion → M3.dense"),
             (34, "M4.dense-ft", "champion → M4.dense-ft")]
ORACLE = "M1.oracle_exact"
#: The second reference model: the labels as published (lane K2: the line follows the catalog's reference.primary).
ORACLE_PUBLISHED = "M1.oracle"
#: The oracle's computation time, s: slow on purpose (lane K2: it must never stretch the champion's ~2 s axis).
ORACLE_COMPUTE = 40.0


def iso(dt: datetime) -> str:
    return dt.isoformat(timespec="seconds")


# ------------------------------------------------------------------------------------------------ a stdlib PNG


def png(width: int, height: int, background: tuple[int, int, int], boxes: list[tuple[int, int, int, int, tuple]]) -> bytes:
    rows = []
    for y in range(height):
        row = bytearray([0])
        for x in range(width):
            colour = background
            for x0, y0, x1, y1, fill in boxes:
                if x0 <= x < x1 and y0 <= y < y1:
                    colour = fill
            row += bytes(colour)
        rows.append(bytes(row))
    raw = b"".join(rows)

    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)

    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b"")


PALETTE = [(42, 120, 214), (208, 59, 59), (250, 178, 25), (47, 122, 74), (137, 135, 129), (110, 80, 160)]


def scenes(rng: random.Random) -> list[str]:
    names = []
    (OUT / "media").mkdir(parents=True, exist_ok=True)
    for index in range(6):
        boxes = []
        for _ in range(rng.randint(2, 4)):
            w, h = rng.randint(18, 46), rng.randint(14, 36)
            x, y = rng.randint(4, 160 - w - 4), rng.randint(14, 120 - h - 14)
            boxes.append((x, y, x + w, y + h, PALETTE[rng.randrange(len(PALETTE))]))
        name = f"scene-{index + 1}.png"
        (OUT / "media" / name).write_bytes(png(160, 120, (58, 58, 56), [(0, 10, 160, 110, (74, 74, 70))] + boxes))
        names.append(name)
    return names


# ------------------------------------------------------------------------------------------------ the bench


def at(table: list[tuple], build: int) -> tuple:
    return [row for row in table if row[0] <= build][-1]


def wilson(successes: int, attempts: int, z: float = 1.96) -> list[float] | None:
    if attempts <= 0:
        return None
    p = successes / attempts
    centre = (p + z * z / (2 * attempts)) / (1 + z * z / attempts)
    half = z * math.sqrt(p * (1 - p) / attempts + z * z / (4 * attempts * attempts)) / (1 + z * z / attempts)
    return [centre - half, centre + half]


def p95(values: list[float]) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    return ordered[max(0, math.ceil(0.95 * len(ordered)) - 1)]


def main() -> None:
    rng = random.Random(14)
    if ROOT.exists():
        shutil.rmtree(ROOT)
    (OUT / "items").mkdir(parents=True)
    (OUT / "pages").mkdir(parents=True)
    scene_names = scenes(rng)

    # Build times: irregular gaps over three weeks, ending Oct 14 17:20 PDT.
    gaps = [rng.uniform(0.6, 1.4) for _ in range(39)]
    span = (datetime(2026, 10, 14, 17, 20, tzinfo=PDT) - START).total_seconds()
    times = [START]
    for gap in gaps:
        times.append(times[-1] + timedelta(seconds=span * gap / sum(gaps)))
    times[-1] = datetime(2026, 10, 14, 17, 20, tzinfo=PDT)

    series: list[dict] = []
    runs: list[dict] = []
    for build, t in enumerate(times):
        _, bench, bench_event = at(BENCH, build)
        start, model, champion_event = at(CHAMPIONS, build)
        bench_level = [row[1] for row in BENCH].index(bench)
        lane = "envs" if bench_event and build == at(BENCH, build)[0] else LANES[rng.randrange(3)]
        tier = "quick" if build % 5 == 3 else "full"
        skill = 0.5 + 0.08 * [row[1] for row in CHAMPIONS].index(model) + 0.006 * (build - start)
        compute = 2.6 - 0.25 * [row[1] for row in CHAMPIONS].index(model) + 0.15 * bench_level
        run_ids = []
        totals = {"attempts": 0, "successes": 0, "compute_s_sum": 0.0}
        strata = []
        per_env: list[tuple[str, float]] = []
        computes: list[float] = []
        for env_index, env in enumerate(ENVS):
            run_id = f"r{build + 1:02d}-{env.replace('/', '-')}"
            run_t = t - timedelta(minutes=12 - 4 * env_index)
            attempts = rng.randint(8, 14)
            difficulty = 0.06 * env_index + 0.09 * bench_level
            items = []
            successes, compute_sum = 0, 0.0
            # WHY a drawn count and not a coin per item: with ~11 items a run, per-item coins bury the trend in noise.
            rate = max(0.05, min(0.97, skill - difficulty + rng.uniform(-0.03, 0.03)))
            wins = set(rng.sample(range(attempts), max(0, min(attempts, round(rate * attempts)))))
            for index in range(attempts):
                success = index in wins
                seconds = round(max(0.3, rng.gauss(compute, 0.2)), 3)
                successes += success
                compute_sum += seconds
                computes.append(seconds)
                items.append({"item_id": f"{index + 1:02d}", "success": success, "compute_s": seconds,
                              "facets": {"object_class": CLASSES[rng.randrange(len(CLASSES))], "env": env},
                              "failure_mode": None if success else FAILURES[rng.randrange(3)],
                              "media": [{"kind": "image", "path": f"media/{scene_names[rng.randrange(6)]}",
                                         "caption": f"{env} · episode {index + 1}"}]})
            compute_sum = round(compute_sum, 3)
            (OUT / "items" / f"{run_id}.jsonl").write_text("".join(json.dumps(i, ensure_ascii=False) + "\n" for i in items),
                                                          encoding="utf-8")
            runs.append({"schema": "vt-run/1", "run_id": run_id, "t": iso(run_t),
                         "facets": {"env": env, "tier": tier, "model": model, "lane": lane, "bench_version": bench},
                         "metrics": {"attempts": attempts, "successes": successes, "compute_s_sum": compute_sum},
                         "items": {"path": f"items/{run_id}.jsonl", "schema": "synthetic-episode/1", "n": attempts},
                         "media": [{"kind": "image", "path": f"media/{scene_names[env_index]}", "caption": f"{env} overview"}]})
            run_ids.append(run_id)
            totals["attempts"] += attempts
            totals["successes"] += successes
            totals["compute_s_sum"] += compute_sum
            strata.append(successes / attempts)
            per_env.append((env, 60 * (successes / attempts) / (compute_sum / attempts)))
        success_rate = sum(strata) / len(strata)
        compute_mean = totals["compute_s_sum"] / totals["attempts"]
        sppm = 60 * success_rate / compute_mean
        ci = wilson(totals["successes"], totals["attempts"])
        event = champion_event if build == start and champion_event else bench_event if build == at(BENCH, build)[0] else None
        labels = {"model": model, "role": "champion", "lane": lane, "tier": tier, **({"event": event} if event else {})}
        source = {"code_sha": f"{rng.getrandbits(32):08x}", "bench_version": bench, "run_ids": run_ids}
        status = "estimate" if tier == "quick" else "measured"
        common = {"schema": "vt-kpi-point/1", "t": iso(t), "status": status, "labels": labels, "source": source}
        series.append({**common, "kpi": "sppm", "value": sppm, "ci": [60 * ci[0] / compute_mean, 60 * ci[1] / compute_mean],
                       "n": totals["attempts"]})
        series.append({**common, "kpi": "success_rate", "value": success_rate, "ci": ci, "n": totals["attempts"]})
        series.append({**common, "kpi": "compute_mean_s", "value": compute_mean, "n": totals["attempts"]})
        series.append({**common, "kpi": "compute_p95_s", "value": None if build == 17 else p95(computes),
                       "n": totals["attempts"]})
        series.append({**common, "kpi": "gate.success_floor", "value": success_rate, "pass": success_rate >= 0.55})
        # SPPM per env, as the producer emits its L2 slices: the "moving slices" the peek lists (lane K2).
        for env, value in per_env:
            series.append({**common, "kpi": "sppm", "value": value, "slice": {"env": env}, "n": None})
        if build == 33:
            # The champion's sealed header reading, from the bench v2 ledger while v3 runs: a SLICE value (lane K2),
            # never a bench change; a separator comes only from source.bench_version on whole-bench points.
            sealed = {"schema": "vt-kpi-point/1", "t": iso(t + timedelta(minutes=5)), "status": "sealed", "n": None,
                      "slice": {"bench_version": "v2"}, "labels": {"model": model, "role": "champion", "lane": "ruler"},
                      "source": {"code_sha": source["code_sha"], "bench_version": "v2", "run_ids": []}}
            series.append({**sealed, "kpi": "sppm", "value": round(sppm * 0.95, 2)})
            series.append({**sealed, "kpi": "success_rate", "value": round(success_rate * 0.97, 4)})
        if build == at(BENCH, build)[0]:
            # The oracle (exact grasps from ground truth) on this bench version: the ceiling the champion climbs toward.
            reference = {"schema": "vt-kpi-point/1", "t": iso(t - timedelta(minutes=30)), "status": "measured",
                         "labels": {"model": ORACLE, "role": "reference", "lane": "ruler"},
                         "source": {"code_sha": source["code_sha"], "bench_version": bench, "run_ids": []}}
            oracle_rates = [round(0.97 - 0.03 * env_index - 0.02 * bench_level, 4) for env_index in range(3)]
            oracle_rate = sum(oracle_rates) / 3
            oracle_compute = ORACLE_COMPUTE + 2 * bench_level
            series.append({**reference, "kpi": "success_rate", "value": oracle_rate, "n": None})
            series.append({**reference, "kpi": "compute_mean_s", "value": oracle_compute, "n": None})
            # an oracle inside its panel's axis that changes with the bench: a line that steps where it changed
            series.append({**reference, "kpi": "compute_p95_s", "value": round(2.6 + 0.1 * bench_level, 2), "n": None})
            series.append({**reference, "kpi": "sppm", "value": 60 * oracle_rate / oracle_compute, "n": None})
            published = {**reference, "labels": {**reference["labels"], "model": ORACLE_PUBLISHED}}
            series.append({**published, "kpi": "sppm", "value": 60 * (oracle_rate - 0.05) / compute_mean, "n": None})
            for env, rate in zip(ENVS, oracle_rates):
                series.append({**reference, "kpi": "success_rate", "value": rate, "slice": {"env": env}, "n": None})

    def reference(is_bound: bool) -> dict:
        return {"primary": ORACLE, "is_bound": is_bound,
                "models": {ORACLE: "exact grasps from ground truth", ORACLE_PUBLISHED: "the labels as published"},
                "meaning": "the success ceiling" if is_bound else "the oracle's own number, drawn for scale: not a bound"}

    catalog = {
        "schema": "vt-kpi-catalog/1", "unit_of_iteration": "run", "title": "Synthetic grasp bench (fixture)",
        "kpis": [
            {"id": "sppm", "title": "Successful picks per minute", "unit": "picks/min", "direction": "higher", "level": 0,
             "parent": None, "target": None, "computed_from": "runs", "scale": "linear",
             "description": "Sequential success rate over computation time; one pick per computation, no robot travel.",
             "formula": "60 × success_rate / compute_mean_s", "facets": ["env", "tier", "object_class"],
             "aggregate": {"op": "quotient", "num": "success_rate", "den": "compute_mean_s", "times": 60},
             "reference": reference(False), "reference_lines": [{"value": 30.0, "label": "one robot at a 2 s cycle"}]},
            {"id": "success_rate", "title": "Grasp success rate", "unit": "", "direction": "higher", "level": 1,
             "parent": "sppm", "target": 0.8, "computed_from": "runs", "scale": "linear", "format": "percent",
             "description": "Successful grasps over attempts, the mean over environments (each env weighs the same).",
             "formula": "mean over env of Σ successes / Σ attempts", "facets": ["env", "tier", "object_class"],
             "aggregate": {"op": "ratio", "num": "successes", "den": "attempts", "times": 1, "stratify_by": "env"},
             "reference": reference(True)},
            {"id": "compute_mean_s", "title": "Grasp computation time", "unit": "s", "direction": "lower", "level": 1,
             "parent": "sppm", "target": None, "computed_from": "runs", "scale": "linear",
             "description": "Mean time to compute one grasp.", "formula": "Σ compute_s / Σ attempts",
             "facets": ["env", "tier", "object_class"],
             "aggregate": {"op": "ratio", "num": "compute_s_sum", "den": "attempts", "times": 1, "stratify_by": None},
             "reference": reference(False), "reference_lines": [{"value": 600.0, "label": "a person sorting by hand"}]},
            {"id": "compute_p95_s", "title": "Computation time p95", "unit": "s", "direction": "lower", "level": 1,
             "parent": "compute_mean_s", "target": None, "computed_from": "items", "scale": "linear",
             "description": "95th percentile of per-item computation time (no aggregate: shown as emitted).",
             "formula": "p95 of item compute_s", "facets": [], "reference": reference(False)},
        ],
        "gates": [{"id": "gate.success_floor", "title": "Success rate ≥ 55 %", "bound": {"op": ">=", "value": 0.55},
                   "applies_to": "success_rate", "description": "Below this the picks are not worth timing."}],
        "links": {"run": "https://example.invalid/bench/#/runs/{run_id}",
                  "item": "https://example.invalid/bench/#/runs/{run_id}/items/{item_id}"},
        "item_metrics": {"attempts": "1", "successes": "success", "compute_s_sum": "compute_s"},
        "facet_catalogs": {"model": "models_catalog.json", "env": "envs_catalog.json"},
        "media_roots": [],
    }
    (OUT / "kpi_catalog.json").write_text(json.dumps(catalog, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    (OUT / "kpi_series.jsonl").write_text("".join(json.dumps(p, ensure_ascii=False) + "\n" for p in series), encoding="utf-8")
    (OUT / "runs_table.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in runs), encoding="utf-8")

    def page(title: str, body: str) -> str:
        return (f"<!doctype html><meta charset=utf-8><title>{title}</title>"
                f"<body style=\"font:14px system-ui;margin:16px\"><h1 style=\"font-size:16px\">{title}</h1><p>{body}</p>\n")

    models = []
    for _, model, _ in CHAMPIONS + [(0, ORACLE, None)]:
        slug = model.lower().replace(".", "-")
        (OUT / "pages" / f"{slug}.html").write_text(page(model, "A made-up model of the synthetic fixture."), encoding="utf-8")
        models.append({"id": model, "family": "oracle" if model == ORACLE else model.split(".")[0],
                       "title": model, "summary": "exact grasps from ground truth: the ceiling" if model == ORACLE
                       else "a made-up grasp model", "image": "media/scene-1.png", "page": f"pages/{slug}.html"})
    envs = []
    for index, env in enumerate(ENVS):
        slug = env.replace("/", "-")
        (OUT / "pages" / f"{slug}.html").write_text(page(env, "A made-up environment of the synthetic fixture."), encoding="utf-8")
        envs.append({"id": env, "family": env.split("/")[0], "title": env, "summary": "a made-up environment",
                     "image": f"media/scene-{index + 1}.png", "page": f"pages/{slug}.html"})
    for name, entries in (("models_catalog.json", models), ("envs_catalog.json", envs)):
        (OUT / name).write_text(json.dumps({"schema": "vt-facet-catalog/1", "entries": entries}, indent=1) + "\n",
                                encoding="utf-8")

    ruckig_sample(random.Random(86))


def ruckig_sample(rng: random.Random) -> None:
    """Ten rows shaped like bam_ruckig's history.jsonl (bam-ruckig-bench/1), values invented."""

    rows = []
    t = datetime(2026, 10, 11, 21, 0, tzinfo=timezone.utc)
    branches = ["claude/waypoint-lane"] * 4 + ["claude/kernel-lane"] * 3 + ["main"] * 3
    shas = ["aaaa1111", "aaaa1111", "bbbb2222", "bbbb2222", "cccc3333", "cccc3333", "dddd4444", "eeee5555",
            "eeee5555", "eeee5555"]
    for index in range(10):
        t += timedelta(minutes=37)
        tier = "full" if index % 3 == 2 else "quick"
        kpis = {
            "wp_duration_ratio_geomean": {"value": round(1.4 - 0.045 * index, 5), "gate": 1.0, "direction": "min", "n": 240},
            "wp_calc_time_ratio": {"value": round(0.01 * (1.6 ** index), 5), "gate": 1.0, "direction": "min", "n": 240},
            "p2p_calc_time_ratio": {"value": round(1.2 - 0.02 * index, 5), "gate": 1.0, "direction": "min", "n": 3000},
            "p2p_valid": {"value": 1.0, "gate": 1.0, "direction": "max", "n": 3000},
            "wp_win_rate": {"value": round(0.3 + 0.05 * index, 4), "gate": None, "direction": "max", "n": 240},
        }
        failing = [name for name, k in kpis.items() if k["gate"] is not None and
                   (k["value"] > k["gate"] if k["direction"] == "min" else k["value"] < k["gate"])]
        rows.append({"schema": "bam-ruckig-bench/1", "run_id": f"2026101{1 + index // 6}T{index:02d}-{tier}-{shas[index]}",
                     "tier": tier, "started_at": t.strftime("%Y-%m-%dT%H:%M:%SZ"),
                     "finished_at": (t + timedelta(seconds=48)).strftime("%Y-%m-%dT%H:%M:%SZ"), "seconds": 48.0,
                     "git": {"sha": shas[index] + "0" * 32, "branch": branches[index],
                             "dirty_files": ["src/x.cpp"] if index == 1 else []},
                     "kpis": kpis, "ok": not failing, "failing": failing, "impl": "synthetic", "oracle": "synthetic",
                     "self_test": True})
    (ROOT / "ruckig_history_sample.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")


if __name__ == "__main__":
    main()
