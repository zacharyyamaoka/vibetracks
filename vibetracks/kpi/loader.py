"""A track's ``vibe-kpi`` sources read into one ``KpiSet`` (docs/peps/0005, "The producer contract").

    kpi_set(["/home/bam/.local/share/grasp_bench/out/kpi"])                       # a vt-kpi/1 directory
    kpi_set(["ruckig-history:/home/bam/.local/share/bam_ruckig_bench/history.jsonl"])  # an importer

A source is a directory holding ``kpi_catalog.json`` (required), ``kpi_series.jsonl`` and ``runs_table.jsonl``, or
``<importer>:<path>`` for a name in ``IMPORTERS``. Several sources merge into one set: catalog KPIs and gates by id
(the first source wins a clash), series and runs concatenated, every source's roots kept.

Each source is cached on the ``(path, mtime_ns, size)`` of the files it reads, so the home's 10 s poll costs a few
``stat`` calls when nothing changed. A line that is not JSON is skipped and named in ``problems``, never fatal.

Additive to the PEP (its "Addendum (lane K)"): a relative ``items.path`` or ``media[].path`` resolves against the
producer directory, so a committed fixture needs no absolute path.
"""

from __future__ import annotations

import json
import os
import re
import threading
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

CATALOG, SERIES, RUNS = "kpi_catalog.json", "kpi_series.jsonl", "runs_table.jsonl"


@dataclass
class KpiSet:
    catalog: dict[str, Any]
    series: list[dict[str, Any]]
    runs: list[dict[str, Any]]
    #: Directories /media may serve from (each producer directory's parent, an importer file's parent, media_roots).
    roots: list[Path]
    problems: list[str] = field(default_factory=list)
    sources: list[dict[str, str]] = field(default_factory=list)
    #: The run's producer directory (relative item and media paths resolve against it), by run id.
    bases: dict[str, Path] = field(default_factory=dict)
    #: Items an importer holds in memory instead of an item file, by run id.
    inline_items: dict[str, list[dict[str, Any]]] = field(default_factory=dict)
    #: ``catalog.facet_catalogs`` resolved: facet -> (its vt-facet-catalog/1 file, the producer directory).
    facet_files: dict[str, tuple[Path, Path]] = field(default_factory=dict)
    stamp: tuple = ()

    def __post_init__(self) -> None:
        self.runs_by_id = {run.get("run_id"): run for run in self.runs if run.get("run_id") is not None}
        self.kpis = {k["id"]: k for k in self.catalog.get("kpis") or [] if isinstance(k, dict) and k.get("id")}
        for kpi in self.kpis.values():
            # WHY: grasp_bench writes the print format as display.format (contract v5.2); the renderer reads kpi.format
            # (PEP 0005 addendum). Only "percent" changes how a value prints, so only that one is carried over.
            display = kpi.get("display") if isinstance(kpi.get("display"), dict) else {}
            if "format" not in kpi and display.get("format") == "percent":
                kpi["format"] = "percent"
        self.gates = {g["id"]: g for g in self.catalog.get("gates") or [] if isinstance(g, dict) and g.get("id")}


def when(value: Any) -> float | None:
    """An ISO time as epoch seconds; a naive time is read as UTC. None when it is not a time."""

    if not isinstance(value, str) or not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.timestamp()


def _stat(path: Path) -> tuple:
    try:
        st = path.stat()
    except OSError:
        return (str(path), None, None)
    return (str(path), st.st_mtime_ns, st.st_size)


def _jsonl(path: Path, problems: list[str]) -> list[dict[str, Any]]:
    if not path.is_file():
        return []
    rows = []
    with path.open(encoding="utf-8") as handle:
        for number, line in enumerate(handle, 1):
            line = line.strip()
            if not line:
                continue
            try:
                row = json.loads(line)
            except ValueError as error:
                problems.append(f"{path.name}:{number}: not JSON ({error})")
                continue
            if isinstance(row, dict):
                rows.append(row)
            else:
                problems.append(f"{path.name}:{number}: not an object")
    return rows


# ------------------------------------------------------------------------------------------------ a vt-kpi/1 directory


def _directory_files(folder: Path) -> list[Path]:
    return [folder / CATALOG, folder / SERIES, folder / RUNS]


def load_directory(folder: Path) -> KpiSet:
    problems: list[str] = []
    try:
        catalog = json.loads((folder / CATALOG).read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise
    except (OSError, ValueError) as error:
        raise ValueError(f"{folder / CATALOG}: {error}") from error
    if not isinstance(catalog, dict):
        raise ValueError(f"{folder / CATALOG}: not a JSON object")
    series = _jsonl(folder / SERIES, problems)
    runs = _jsonl(folder / RUNS, problems)
    roots = [folder.parent]
    for root in catalog.get("media_roots") or []:
        if isinstance(root, str) and os.path.isabs(root):
            roots.append(Path(root))
    facet_files = {}
    for facet, name in (catalog.get("facet_catalogs") or {}).items():
        if isinstance(facet, str) and isinstance(name, str):
            facet_files[facet] = (Path(name) if os.path.isabs(name) else folder / name, folder)
    return KpiSet(catalog=catalog, series=series, runs=runs, roots=roots, problems=problems,
                  sources=[{"kind": "directory", "path": str(folder)}],
                  bases={run.get("run_id"): folder for run in runs if run.get("run_id") is not None},
                  facet_files=facet_files)


# ------------------------------------------------------------------------------------------------ importers


#: ruckig's headline KPIs, as its own report draws them (bam_ruckig docs/report/build_report.py, history_data): the
#: typical waypoint trajectory length against Pro, then waypoint and point-to-point planning time against Pro.
RUCKIG_HEADLINE = [
    {"id": "wp_duration_ratio_geomean", "title": "Waypoint trajectory length / Pro", "level": 0,
     "description": "Typical case (geometric mean) of our waypoint trajectory's duration over Ruckig Pro's on the same problems.",
     # WHY a clip: the report's own range (build_report.py "clip": [0.975, 1.06]); v1's 1.5x runs read as "↑ value"
     # at the panel top instead of squashing every later run into one line.
     "display": {"clip": [0.975, 1.06]}},
    {"id": "wp_calc_time_ratio", "title": "Waypoint planning time / Pro", "level": 1, "scale": "log",
     "description": "Our waypoint planning time over Ruckig Pro's (log scale)."},
    {"id": "p2p_calc_time_ratio", "title": "Point-to-point planning time / Pro", "level": 1,
     "description": "Our point-to-point planning time over Ruckig Pro's."},
]
_DIRECTION = {"min": "lower", "max": "higher", "lower": "lower", "higher": "higher"}


def ruckig_history(path: Path) -> KpiSet:
    """bam_ruckig's ``history.jsonl`` (``bam-ruckig-bench/1``): each row is one run and one point per KPI.

    The run's tier goes to ``labels.tier`` (quick-tier marks are hollow, the report's convention: ``marks``), its
    branch (``claude/`` dropped) to ``labels.lane``, and ``kpis.<name>.gate`` to a gate line (the latest row's) plus a
    gate evaluation per run (that row's own gate). The first run of each lane after its commit changes carries the
    commit as ``labels.event``. A run's items are its KPI rows (value, gate, pass), so a run opens to what it measured.
    """

    problems: list[str] = []
    rows = _jsonl(path, problems)
    rows.sort(key=lambda row: when(row.get("started_at")) or 0)
    series: list[dict[str, Any]] = []
    runs: list[dict[str, Any]] = []
    inline: dict[str, list[dict[str, Any]]] = {}
    seen: dict[str, dict[str, Any]] = {}
    last_gate: dict[str, tuple[str, float]] = {}
    last_commit: dict[str, str] = {}
    for row in rows:
        run_id = row.get("run_id")
        if not isinstance(run_id, str):
            problems.append("a history row without run_id was skipped")
            continue
        g = row.get("git") or {}
        branch = g.get("branch") or "unknown"
        lane = re.sub(r"^claude/", "", branch)
        sha = (g.get("sha") or "")[:8]
        dirty = len(g.get("dirty_files") or [])
        commit = sha + ("*" if dirty else "")
        event = commit if last_commit.get(lane) != commit else None
        last_commit[lane] = commit
        tier = row.get("tier")
        t = row.get("started_at")
        kpis = row.get("kpis") or {}
        failing = row.get("failing") or []
        labels = {"tier": tier, "lane": lane, **({"event": event} if event else {})}
        source = {"code_sha": sha or None, "branch": branch, "dirty_files": dirty, "run_ids": [run_id]}
        items = []
        for name, entry in kpis.items():
            if not isinstance(entry, dict):
                continue
            direction = _DIRECTION.get(entry.get("direction"), "higher")
            if name not in seen:
                seen[name] = {"id": name, "title": name, "level": 2, "direction": direction, "unit": None}
            value, gate = entry.get("value"), entry.get("gate")
            point = {"schema": "vt-kpi-point/1", "kpi": name, "t": t, "value": value, "n": entry.get("n"),
                     "status": "measured", "labels": dict(labels), "source": source}
            series.append(point)
            passed = None
            if isinstance(gate, (int, float)) and not isinstance(gate, bool):
                op = "<=" if direction == "lower" else ">="
                last_gate[name] = (op, float(gate))
                if isinstance(value, (int, float)) and not isinstance(value, bool):
                    passed = value <= gate if op == "<=" else value >= gate
                series.append({"schema": "vt-kpi-point/1", "kpi": f"gate.{name}", "t": t, "value": value,
                               "pass": passed, "labels": dict(labels), "source": source})
            items.append({"item_id": name, "success": passed, "facets": {"suite": name.split("_", 1)[0]},
                          "value": value, "gate": gate, "direction": direction, "n": entry.get("n")})
        inline[run_id] = items
        runs.append({"schema": "vt-run/1", "run_id": run_id, "t": t,
                     "facets": {"tier": tier, "lane": lane, "branch": branch},
                     "metrics": {"seconds": row.get("seconds"), "kpis": len(kpis), "failing": len(failing)},
                     "labels": {"commit": commit, "ok": row.get("ok"), "failing": failing,
                                "impl": row.get("impl"), "oracle": row.get("oracle")},
                     "items": {"n": len(items), "schema": "bam-ruckig-bench/1 kpis"}})
    headline = {k["id"]: k for k in RUCKIG_HEADLINE}
    kpis_out = []
    for spec in RUCKIG_HEADLINE:
        base = seen.get(spec["id"], {"direction": "lower"})
        kpis_out.append({"unit": "× Pro", "direction": base["direction"], "parent": None, "target": None,
                         "computed_from": "runs", "scale": "linear", "facets": ["tier", "lane"], **spec,
                         "formula": f"history.jsonl kpis.{spec['id']}.value"})
    kpis_out += [{**k, "computed_from": "runs", "scale": "linear", "formula": f"history.jsonl kpis.{k['id']}.value"}
                 for name, k in seen.items() if name not in headline]
    glyph = {"<=": "≤", ">=": "≥"}
    gates = [{"id": f"gate.{name}", "title": f"{name} {glyph[op]} {value:g}", "bound": {"op": op, "value": value},
              "applies_to": name, "description": "the bench's own gate, from history.jsonl"}
             for name, (op, value) in last_gate.items()]
    catalog = {"schema": "vt-kpi-catalog/1", "unit_of_iteration": "run", "title": "bam_ruckig ruler history",
               "kpis": kpis_out, "gates": gates, "links": {},
               "marks": {"shape_by": "lane", "hollow_by": {"label": "tier", "values": ["quick"]},
                         "legend": {"filled": "full tier", "hollow": "quick tier"}}}
    return KpiSet(catalog=catalog, series=series, runs=runs, roots=[path.parent], problems=problems,
                  sources=[{"kind": "ruckig-history", "path": str(path)}],
                  bases={run["run_id"]: path.parent for run in runs}, inline_items=inline)


IMPORTERS: dict[str, Callable[[Path], KpiSet]] = {"ruckig-history": ruckig_history}


# ------------------------------------------------------------------------------------------------ sources -> one set


def parse_source(spec: str) -> tuple[str, Path]:
    """``("directory", path)`` or ``(importer, path)``; ``~`` expands."""

    head, sep, rest = spec.partition(":")
    if sep and head in IMPORTERS:
        return head, Path(rest).expanduser()
    return "directory", Path(spec).expanduser()


def _files(kind: str, path: Path) -> list[Path]:
    return _directory_files(path) if kind == "directory" else [path]


_CACHE: dict[str, tuple[tuple, KpiSet]] = {}
_LOCK = threading.Lock()


def load_source(spec: str) -> KpiSet:
    kind, path = parse_source(spec)
    stamp = tuple(_stat(f) for f in _files(kind, path))
    with _LOCK:
        cached = _CACHE.get(spec)
        if cached and cached[0] == stamp:
            return cached[1]
    loaded = load_directory(path) if kind == "directory" else IMPORTERS[kind](path)
    loaded.stamp = stamp
    with _LOCK:
        _CACHE[spec] = (stamp, loaded)
    return loaded


def kpi_set(specs: list[str]) -> KpiSet:
    """Every source of a track merged into one set (a missing source is a problem, not a failure)."""

    parts: list[KpiSet] = []
    problems: list[str] = []
    for spec in specs:
        try:
            parts.append(load_source(spec))
        except FileNotFoundError as error:
            problems.append(f"{spec}: not found ({error.filename})")
        except (OSError, ValueError) as error:
            problems.append(f"{spec}: {error}")
    if len(parts) == 1 and not problems:
        return parts[0]
    catalog: dict[str, Any] = {"schema": "vt-kpi-catalog/1", "unit_of_iteration": "run", "kpis": [], "gates": [],
                               "links": {}, "media_roots": []}
    kpi_ids, gate_ids = set(), set()
    merged = KpiSet(catalog=catalog, series=[], runs=[], roots=[], problems=problems)
    for part in parts:
        c = part.catalog
        for key in ("unit_of_iteration", "title", "marks"):
            if key in c and key not in catalog:
                catalog[key] = c[key]
        for kpi in c.get("kpis") or []:
            if kpi.get("id") not in kpi_ids:
                kpi_ids.add(kpi.get("id"))
                catalog["kpis"].append(kpi)
        for gate in c.get("gates") or []:
            if gate.get("id") not in gate_ids:
                gate_ids.add(gate.get("id"))
                catalog["gates"].append(gate)
        for key, value in (c.get("links") or {}).items():
            catalog["links"].setdefault(key, value)
        merged.series += part.series
        merged.runs += part.runs
        merged.roots += part.roots
        merged.problems += part.problems
        merged.sources += part.sources
        merged.bases.update(part.bases)
        merged.inline_items.update(part.inline_items)
        for facet, entry in part.facet_files.items():
            merged.facet_files.setdefault(facet, entry)
        merged.stamp += part.stamp
    merged.__post_init__()
    return merged
