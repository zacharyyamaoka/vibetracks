"""The KPI read API and the media route, the old ``/kpi`` and ``/media`` mounts (their HTTP mount went with the plugin
backend; spec/api.py reuses ``parse_range`` and ``_stream``; the rest is kept for the PEP 0011 §9 deletions).

    GET /kpi/doc?track=<id>[&kpis=a,b]      -> {track, catalog, series, summary, sources, problems}
    GET /kpi/runs?track=&ids=a,b | &from=&to=&f.<facet>=<value>  -> {track, runs, total}
    GET /kpi/items?track=&run=&offset=&limit= -> {track, run, total, offset, items}
    GET /kpi/slice?track=&kpi=&by=<facet>&from=&to= | &ids=a,b    -> {track, kpi, by, rows, whole}
    GET /kpi/facets?track=<id>              -> {facet: {id: entry}}, image and page as ../media URLs
    GET /media?track=<id>&path=<abs>        -> the file, with Range (206) for video

The contract is docs/peps/0005 ("The read API"); what this adds is in its "Addendum (lane K)":

- ``/kpi/doc`` carries the series of L0 and L1 KPIs and of the gates on them (a producer may declare hundreds of L2
  KPIs: ruckig has ~200 per run); ``&kpis=a,b`` adds others. ``summary`` covers the same KPIs.
- ``/kpi/slice`` also takes ``ids`` (a point's ``source.run_ids``), and answers ``whole``: the KPI on every selected
  run with its formula parts, which the page prints as "computed from N runs: 60 × 0.71 / 1.84".
- ``/kpi/facets`` reads the catalog's ``facet_catalogs`` (``vt-facet-catalog/1`` files beside it): the data the
  model and env hover cards show.
- A slice by a facet only items carry (grasping's object class) is computed from the items when the catalog says how
  an item counts toward each run metric (``item_metrics``).

And in its "Addendum (lane K2)":

- ``/kpi/doc`` answers a strong ``ETag`` (the sources' paths, mtimes and sizes) and ``304 Not Modified``, no body, to
  a matching ``If-None-Match``: the page polls it every 30 s and grasping's doc is ~1.8 MB.
- ``/kpi/doc`` carries ``activity``: one ``{run_id, t, lane, counted}`` per run with a time, the progress chart's
  run strip (a whole-bench KPI moves only when a model completes the bench; the strip shows every run behind it).
- ``summary[kpi].reference`` is the latest point of the catalog's ``reference.primary`` model when it has one.

A track's sources are its note's ``vibe-kpi`` (vibetracks/dashboard/registry.py), read through ``loader.kpi_set``.
Answers: 400 for a malformed query, 404 for an unknown track or one with no ``vibe-kpi`` (the page then keeps its
adapter tiles), 422 for a slice of a KPI with no ``aggregate``, 503 when every source failed to read.

``/media`` serves only files under the roots the track declares (each ``vibe-kpi`` directory's parent, an importer
file's parent, the catalog's ``media_roots``), and only media-like types. A ``..`` part, a relative path, a path
outside every root and a symlink resolving outside every root all answer 403. GET only. Stdlib only.
"""

from __future__ import annotations

import hashlib
import json
import mimetypes
import os
import re
import threading
import time
from pathlib import Path
from typing import Any, Iterable, Iterator, Mapping
from urllib.parse import quote

from . import aggregate
from .loader import KpiSet, kpi_set, when
from ..core.config import legacy_workspace

#: The doc's default levels: the headline and its drivers (PEP: "One panel per L0 and L1 KPI").
DOC_LEVELS = (0, 1)
ITEMS_LIMIT, ITEMS_MAX, RUNS_MAX = 50, 500, 2000
#: What /media serves: media a page shows, never code or data files that happen to sit under a root.
MEDIA_TYPES = ("image/", "video/", "audio/")
#: text/html: a facet catalog's ``page``, which the page shows in a sandboxed iframe.
MEDIA_EXTRA = {"application/pdf", "text/plain", "text/html"}
_CHUNK = 256 * 1024

Response = tuple[int, dict[str, str], Iterable[bytes]]


class _Answer(Exception):
    def __init__(self, status: int, error: str, **extra: Any):
        super().__init__(error)
        self.status, self.error, self.extra = status, error, extra


def _json(status: int, payload: Any) -> Response:
    body = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return status, {"Content-Type": "application/json; charset=utf-8", "Content-Length": str(len(body)),
                    "Cache-Control": "no-store"}, [body]


def _one(query: Mapping[str, list[str]], name: str) -> str:
    return ((query.get(name) or [""])[0] or "").strip()


def _ids(text: str) -> list[str]:
    return [part for part in (p.strip() for p in text.split(",")) if part]


def workspace() -> Path:
    return legacy_workspace()   # $VIBETRACKS_WORKSPACE, else workspace/ (vibetracks/core/config.py)


# ------------------------------------------------------------------------------------------------ track -> sources

_REGISTRY: dict[str, tuple[tuple, dict[str, list[str]]]] = {}
_LOCK = threading.Lock()


def _registry_stamp(folder: Path) -> tuple:
    stamps = []
    for path in sorted(folder.rglob("*.md")) if folder.is_dir() else []:
        try:
            stamps.append((str(path), path.stat().st_mtime_ns))
        except OSError:
            continue
    for path in sorted(folder.parent.glob("*.vtdash")) + sorted(folder.parent.glob("*.vibetrack")):
        try:
            stamps.append((str(path), path.stat().st_mtime_ns))
        except OSError:
            continue
    return tuple(stamps)


def track_sources(track_id: str) -> list[str] | None:
    """The track's ``vibe-kpi`` sources ([] when it has none); None when the registry has no such track."""

    from ..dashboard.registry import _string_list, read_registry  # noqa: PLC0415 - yaml only when a route runs
    from ..descriptor import load_descriptor  # noqa: PLC0415
    from ..notes import parse_frontmatter  # noqa: PLC0415

    space = workspace()
    stamp = _registry_stamp(space / "tracks")
    with _LOCK:
        cached = _REGISTRY.get(str(space))
    if cached is None or cached[0] != stamp:
        registry = read_registry(space)
        table = {track.id: list(track.kpi) for track in registry.tracks}
        # WHY activity notes too: a track with KPIs but no adapter (ruckig) is a home-only note (``vibe-track:
        # activity``, vibetracks/home/compose.py); a work-track row with the same id wins.
        for path in sorted(load_descriptor(registry.descriptor).source.rglob("*.md")):
            try:
                frontmatter, _ = parse_frontmatter(path.read_text(encoding="utf-8"))
            except Exception:  # noqa: BLE001 - one unreadable note never takes the route down
                continue
            note_id = frontmatter.get("vibe-id")
            if str(frontmatter.get("vibe-track", "")) == "activity" and isinstance(note_id, str) and note_id not in table:
                table[note_id] = _string_list(frontmatter.get("vibe-kpi")) or []
        cached = (stamp, table)
        with _LOCK:
            _REGISTRY[str(space)] = cached
    return cached[1].get(track_id)


def _load(query: Mapping[str, list[str]]) -> tuple[str, KpiSet]:
    track = _one(query, "track")
    if not track:
        raise _Answer(400, "track is required")
    specs = track_sources(track)
    if specs is None:
        raise _Answer(404, f"no track {track!r}")
    if not specs:
        raise _Answer(404, f"track {track!r} has no vibe-kpi")
    loaded = kpi_set(specs)
    if not loaded.kpis:
        raise _Answer(503, f"no KPI source of track {track!r} could be read", problems=loaded.problems)
    return track, loaded


# ------------------------------------------------------------------------------------------------ shaping rows


def media_url(track: str, path: str) -> str:
    # WHY relative: the page fetches ../kpi and ../media relative to itself, the same under any prefix.
    return f"../media?track={quote(track, safe='')}&path={quote(path, safe='')}"


def _resolve(base: Path | None, raw: str) -> str:
    path = Path(raw).expanduser()
    if not path.is_absolute() and base is not None:
        path = base / path
    return os.path.normpath(str(path))


def _media(track: str, base: Path | None, entries: Any) -> list[dict[str, Any]]:
    out = []
    for entry in entries or []:
        if not isinstance(entry, dict):
            continue
        raw = entry.get("path") or entry.get("url")
        item = {"kind": entry.get("kind") or "file", "caption": entry.get("caption")}
        if isinstance(entry.get("path"), str):
            item["path"] = _resolve(base, entry["path"])
            item["url"] = media_url(track, item["path"])
        elif isinstance(raw, str):
            item["url"] = raw
        out.append(item)
    return out


def _public_run(track: str, ks: KpiSet, run: Mapping[str, Any]) -> dict[str, Any]:
    out = {key: value for key, value in run.items() if key not in ("media", "items")}
    base = ks.bases.get(run.get("run_id"))
    out["media"] = _media(track, base, run.get("media"))
    items = run.get("items") if isinstance(run.get("items"), dict) else {}
    held = run.get("run_id") in ks.inline_items or bool(items.get("path"))
    out["items"] = {"n": items.get("n"), "available": held}
    link = (ks.catalog.get("links") or {}).get("run")
    if isinstance(link, str) and run.get("run_id"):
        out["link"] = link.replace("{run_id}", quote(str(run["run_id"]), safe=""))
    return out


def _is_whole(point: Mapping[str, Any]) -> bool:
    return not point.get("slice")


# ------------------------------------------------------------------------------------------------ /kpi/doc

_DOCS: dict[tuple, bytes] = {}


def is_reference(point: Mapping[str, Any]) -> bool:
    """The oracle and its kind (``labels.role: "reference"``): a reference line (a ceiling only where the catalog's
    ``reference.is_bound`` says so), never a mark, a champion or a best."""

    return (point.get("labels") or {}).get("role") == "reference"


def primary_reference(kpi: Mapping[str, Any]) -> str | None:
    """The model the catalog names as the KPI's reference line (``reference.primary``), if any."""

    reference = kpi.get("reference") if isinstance(kpi.get("reference"), dict) else {}
    primary = reference.get("primary")
    return primary if isinstance(primary, str) and primary else None


def _summary(ks: KpiSet) -> dict[str, Any]:
    by_kpi: dict[str, list[dict[str, Any]]] = {}
    references: dict[str, dict[str, Any]] = {}
    for point in sorted(ks.series, key=lambda p: when(p.get("t")) or 0):
        if not _is_whole(point):
            continue
        if is_reference(point):
            # WHY the primary model first: grasping emits two oracles at every build (M1.oracle_exact, M1.oracle); the
            # catalog's reference.primary says which one the line is, so "the latest reference" is never the other.
            kpi_id = point.get("kpi")
            primary = primary_reference(ks.kpis.get(kpi_id) or {})
            held = references.get(kpi_id)
            if primary is None or (point.get("labels") or {}).get("model") == primary or held is None or \
                    (held.get("labels") or {}).get("model") != primary:
                references[kpi_id] = point
        else:
            by_kpi.setdefault(point.get("kpi"), []).append(point)
    out = {}
    for kpi_id, points in by_kpi.items():
        points.sort(key=lambda p: when(p.get("t")) or 0)
        kpi = ks.kpis.get(kpi_id) or {}
        measured = [p for p in points if isinstance(p.get("value"), (int, float)) and not isinstance(p.get("value"), bool)]
        latest = points[-1]
        previous = next((p for p in reversed(measured) if p is not latest), None) if measured else None
        best = None
        if measured:
            pick = min if kpi.get("direction") in ("lower", "min") else max
            top = pick(measured, key=lambda p: p["value"])
            best = {"value": top["value"], "t": top.get("t")}
        change = (latest["value"] - previous["value"]) if previous is not None and latest in measured else None
        source = latest.get("source") or {}
        # WHY compact: a producer may declare hundreds of KPIs (ruckig ~200); the full point is in the series.
        latest = {key: latest.get(key) for key in ("t", "value", "ci", "n", "status", "labels")}
        latest.update(n_runs=len(source.get("run_ids") or []), code_sha=source.get("code_sha"),
                      bench_version=source.get("bench_version"))
        out[kpi_id] = {"latest": latest, "previous": {"value": previous["value"], "t": previous.get("t")} if previous else None,
                       "best": best, "change": change, "n_points": len(points),
                       "reference": references.get(kpi_id)}
    return out


#: Changes on every server start, so a client's ETag from before a code change never matches a new body.
_BOOT = f"{os.getpid()}-{time.time_ns()}"


def _activity(ks: KpiSet) -> list[dict[str, Any]]:
    """One compact row per run with a time: what the progress chart's run strip draws (lane K2)."""

    out = []
    for run in ks.runs:
        if when(run.get("t")) is None:
            continue
        facets = run.get("facets") if isinstance(run.get("facets"), dict) else {}
        counted = facets.get("counted")
        out.append({"run_id": run.get("run_id"), "t": run.get("t"), "lane": facets.get("lane"),
                    "counted": counted if isinstance(counted, bool) else None})
    out.sort(key=lambda row: when(row["t"]) or 0)
    return out


def doc_etag(track: str, extra: tuple, ks: KpiSet) -> str:
    """A strong validator: the sources' (path, mtime_ns, size) decide the body, as the loader's own cache does."""

    seed = json.dumps([_BOOT, track, list(extra), [list(s) for s in ks.stamp], ks.sources, ks.problems], default=str)
    return '"' + hashlib.sha1(seed.encode("utf-8")).hexdigest() + '"'


def _matches(header: str | None, etag: str) -> bool:
    if not header:
        return False
    if header.strip() == "*":
        return True
    # If-None-Match compares weakly (RFC 9110 13.1.2): a W/ prefix is ignored.
    return any(tag.strip().removeprefix("W/") == etag for tag in header.split(","))


def doc(query: Mapping[str, list[str]], headers: Mapping[str, str] | None = None) -> Response:
    track, ks = _load(query)
    extra = tuple(sorted(_ids(_one(query, "kpis"))))
    etag = doc_etag(track, extra, ks)
    sent = next((value for key, value in (headers or {}).items() if key.lower() == "if-none-match"), None)
    if _matches(sent, etag):
        return 304, {"ETag": etag, "Cache-Control": "no-cache", "Content-Length": "0"}, [b""]
    key = (track, extra, ks.stamp, id(ks))
    body = _DOCS.get(key)
    if body is None:
        wanted = {k for k, v in ks.kpis.items() if v.get("level") in DOC_LEVELS} | set(extra)
        gates = {g for g, v in ks.gates.items() if v.get("applies_to") in wanted}
        series = [p for p in ks.series if p.get("kpi") in wanted or p.get("kpi") in gates]
        series.sort(key=lambda p: when(p.get("t")) or 0)
        summary = {k: v for k, v in _summary(ks).items() if k in wanted}
        payload = {"schema": "vt-kpi-doc/1", "track": track, "catalog": ks.catalog, "series": series,
                   "summary": summary, "sources": ks.sources, "problems": ks.problems, "activity": _activity(ks),
                   "counts": {"runs": len(ks.runs), "series": len(ks.series)}}
        body = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        if len(_DOCS) > 64:
            _DOCS.clear()
        _DOCS[key] = body
    # WHY no-cache, not no-store: the answer may be kept and must be revalidated (the ETag above), never reused blind.
    return 200, {"Content-Type": "application/json; charset=utf-8", "Content-Length": str(len(body)),
                 "Cache-Control": "no-cache", "ETag": etag}, [body]


# ------------------------------------------------------------------------------------------------ /kpi/runs


def _select_runs(ks: KpiSet, query: Mapping[str, list[str]]) -> list[dict[str, Any]]:
    ids = _ids(_one(query, "ids"))
    if ids:
        runs = [ks.runs_by_id[i] for i in ids if i in ks.runs_by_id]
    else:
        runs = list(ks.runs)
    lo, hi = _one(query, "from"), _one(query, "to")
    lo_t, hi_t = when(lo) if lo else None, when(hi) if hi else None
    if (lo and lo_t is None) or (hi and hi_t is None):
        raise _Answer(400, "from and to must be ISO times")
    if lo_t is not None or hi_t is not None:
        def inside(run: Mapping[str, Any]) -> bool:
            t = when(run.get("t"))
            return t is not None and (lo_t is None or t >= lo_t) and (hi_t is None or t <= hi_t)
        runs = [run for run in runs if inside(run)]
    for name, values in query.items():
        if name.startswith("f.") and values:
            facet = name[2:]
            runs = [run for run in runs if str(aggregate.facet_of(run, facet)) == values[0]]
    return runs


def runs(query: Mapping[str, list[str]]) -> Response:
    track, ks = _load(query)
    selected = _select_runs(ks, query)
    selected.sort(key=lambda r: when(r.get("t")) or 0)
    return _json(200, {"track": track, "total": len(selected),
                       "runs": [_public_run(track, ks, run) for run in selected[:RUNS_MAX]]})


# ------------------------------------------------------------------------------------------------ /kpi/items

_ITEMS: dict[str, tuple[tuple, list[dict[str, Any]]]] = {}


def _raw_items(ks: KpiSet, run: Mapping[str, Any]) -> list[dict[str, Any]]:
    run_id = run.get("run_id")
    if run_id in ks.inline_items:
        return ks.inline_items[run_id]
    spec = run.get("items") if isinstance(run.get("items"), dict) else {}
    if not isinstance(spec.get("path"), str):
        return []
    path = Path(_resolve(ks.bases.get(run_id), spec["path"]))
    try:
        st = path.stat()
    except OSError:
        raise _Answer(404, f"the item file of run {run_id!r} is missing: {path}")
    stamp = (st.st_mtime_ns, st.st_size)
    cached = _ITEMS.get(str(path))
    if cached and cached[0] == stamp:
        return cached[1]
    rows = []
    with path.open(encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if line:
                try:
                    row = json.loads(line)
                except ValueError:
                    continue
                if isinstance(row, dict):
                    rows.append(row)
    if len(_ITEMS) > 256:
        _ITEMS.clear()
    _ITEMS[str(path)] = (stamp, rows)
    return rows


def _number(value: Any) -> float | None:
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else None


def item_facets(raw: Mapping[str, Any]) -> dict[str, Any]:
    facets = dict(raw.get("facets") or {}) if isinstance(raw.get("facets"), dict) else {}
    detail = raw.get("detail") if isinstance(raw.get("detail"), dict) else {}
    target = detail.get("target_object") if isinstance(detail.get("target_object"), dict) else {}
    if target.get("class") is not None:
        facets.setdefault("object_class", target["class"])
    return facets


def normalise_item(track: str, ks: KpiSet, run: Mapping[str, Any], raw: Mapping[str, Any], index: int) -> dict[str, Any]:
    item_id = next((raw[k] for k in ("item_id", "id", "episode_id", "episode") if raw.get(k) is not None), index)
    compute = _number(raw.get("compute_s"))
    if compute is None and _number(raw.get("latency_ms")) is not None:
        compute = _number(raw.get("latency_ms")) / 1000.0
    success = raw.get("success")
    out = {"item_id": str(item_id), "success": success if isinstance(success, bool) else None, "compute_s": compute,
           "facets": item_facets(raw), "failure_mode": raw.get("failure_mode"),
           "media": _media(track, ks.bases.get(run.get("run_id")), raw.get("media")), "raw": raw}
    link = (ks.catalog.get("links") or {}).get("item")
    if isinstance(link, str):
        out["link"] = link.replace("{run_id}", quote(str(run.get("run_id")), safe="")).replace(
            "{item_id}", quote(str(item_id), safe=""))
    return out


def items(query: Mapping[str, list[str]]) -> Response:
    track, ks = _load(query)
    run_id = _one(query, "run")
    run = ks.runs_by_id.get(run_id)
    if run is None:
        raise _Answer(404, f"no run {run_id!r} in track {track!r}")
    try:
        offset = max(0, int(_one(query, "offset") or 0))
        limit = max(1, min(ITEMS_MAX, int(_one(query, "limit") or ITEMS_LIMIT)))
    except ValueError:
        raise _Answer(400, "offset and limit must be integers")
    rows = _raw_items(ks, run)
    page = [normalise_item(track, ks, run, raw, offset + i) for i, raw in enumerate(rows[offset:offset + limit])]
    return _json(200, {"track": track, "run": run_id, "total": len(rows), "offset": offset, "items": page})


# ------------------------------------------------------------------------------------------------ /kpi/slice


def _item_runs(ks: KpiSet, selected: list[dict[str, Any]], by: str) -> list[dict[str, Any]] | None:
    """Pseudo-runs, one per (run, value of item facet ``by``), whose metrics come from ``catalog.item_metrics``.

    ``item_metrics`` maps a run metric to the item field that counts toward it (``"1"`` counts the item, a boolean
    counts 1 when true). None when the catalog has none.
    """

    mapping = ks.catalog.get("item_metrics")
    if not isinstance(mapping, dict) or not mapping:
        return None
    out = []
    for run in selected:
        groups: dict[Any, dict[str, float]] = {}
        for raw in _raw_items(ks, run):
            value = item_facets(raw).get(by)
            bucket = groups.setdefault(value, {name: 0.0 for name in mapping})
            for metric, field_name in mapping.items():
                if field_name == "1":
                    bucket[metric] += 1
                    continue
                got = raw.get(field_name)
                if field_name == "compute_s" and got is None and _number(raw.get("latency_ms")) is not None:
                    got = _number(raw.get("latency_ms")) / 1000.0
                if isinstance(got, bool):
                    bucket[metric] += 1 if got else 0
                elif _number(got) is not None:
                    bucket[metric] += float(got)
        for value, metrics in groups.items():
            out.append({"run_id": run.get("run_id"), "t": run.get("t"),
                        "facets": {**(run.get("facets") or {}), by: value}, "metrics": metrics})
    return out


def slice_(query: Mapping[str, list[str]]) -> Response:
    track, ks = _load(query)
    kpi_id = _one(query, "kpi")
    if kpi_id not in ks.kpis:
        raise _Answer(404, f"no KPI {kpi_id!r} in track {track!r}")
    if not aggregate.has_aggregate(kpi_id, ks.kpis):
        raise _Answer(422, f"KPI {kpi_id!r} has no aggregate: it is shown only on the slices its producer emitted")
    selected = _select_runs(ks, query)
    by = _one(query, "by")
    whole = aggregate.evaluate(kpi_id, ks.kpis, selected)
    rows: list[dict[str, Any]] = []
    basis = "runs"
    if by:
        population = selected
        if selected and all(by not in (run.get("facets") or {}) for run in selected):
            pseudo = _item_runs(ks, selected, by)
            if pseudo is not None:
                population, basis = pseudo, "items"
        rows = aggregate.slice_by(kpi_id, ks.kpis, population, by)
    return _json(200, {"track": track, "kpi": kpi_id, "by": by or None, "basis": basis, "rows": rows,
                       "whole": {"kpi_value": whole.value, "n_runs": whole.n_runs, "parts": whole.parts},
                       "run_ids": [run.get("run_id") for run in selected]})


# ------------------------------------------------------------------------------------------------ /kpi/facets


def facets(query: Mapping[str, list[str]]) -> Response:
    track, ks = _load(query)
    out: dict[str, dict[str, Any]] = {}
    problems = []
    for facet, (path, base) in ks.facet_files.items():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as error:
            problems.append(f"{path.name}: {error}")
            continue
        entries = {}
        for entry in (data.get("entries") or []) if isinstance(data, dict) else []:
            if not isinstance(entry, dict) or entry.get("id") is None:
                continue
            shaped = dict(entry)
            for key in ("image", "page"):
                if isinstance(entry.get(key), str):
                    shaped[key] = media_url(track, _resolve(base, entry[key]))
            entries[str(entry["id"])] = shaped
        out[facet] = entries
    return _json(200, {"track": track, "facets": out, "problems": problems})


# ------------------------------------------------------------------------------------------------ the mounts

ROUTES = {"/doc": doc, "/runs": runs, "/items": items, "/slice": slice_, "/facets": facets}


def handle(method: str, subpath: str, query: Mapping[str, list[str]], headers: Mapping[str, str]) -> Response:
    if method != "GET":
        return _json(501, {"error": "the KPI routes are read-only"})
    route = ROUTES.get(subpath.rstrip("/") or "/doc")
    if route is None:
        return _json(404, {"error": f"no KPI route {subpath!r}"})
    try:
        return route(query, headers) if route is doc else route(query)
    except _Answer as answer:
        return _json(answer.status, {"error": answer.error, **answer.extra})
    except aggregate.NoAggregate as error:
        return _json(422, {"error": str(error)})


def roots_of(ks: KpiSet) -> list[str]:
    out = []
    for root in ks.roots:
        try:
            out.append(os.path.realpath(root))
        except OSError:
            continue
    return out


def parse_range(header: str | None, size: int) -> tuple[int, int] | None | str:
    """(start, end) inclusive, None for no or ignored Range, 'unsatisfiable' for one outside the file.

    The same grammar as vt serve's ``parse_range`` (vibetracks/views/serve.py): one range; a multi-range or malformed
    header is ignored.
    """

    if not header:
        return None
    match = re.fullmatch(r"\s*bytes=(\d*)-(\d*)\s*", header)
    if not match or (not match.group(1) and not match.group(2)):
        return None
    first, last = match.group(1), match.group(2)
    if first:
        start = int(first)
        end = min(int(last), size - 1) if last else size - 1
    else:
        length = int(last)
        if length == 0:
            return "unsatisfiable"
        start, end = max(0, size - length), size - 1
    if start >= size or start > end:
        return "unsatisfiable"
    return start, end


def _stream(path: str, start: int, end: int) -> Iterator[bytes]:
    with open(path, "rb") as handle:
        handle.seek(start)
        left = end - start + 1
        while left > 0:
            chunk = handle.read(min(_CHUNK, left))
            if not chunk:
                break
            left -= len(chunk)
            yield chunk


def allowed_media(ks: KpiSet, raw: str) -> str:
    """The real path of ``raw`` when /media may serve it; raises _Answer(403|404) otherwise."""

    if not raw or not os.path.isabs(raw):
        raise _Answer(403, "path must be absolute")
    if ".." in Path(raw).parts:
        raise _Answer(403, "path may not contain '..'")
    real = os.path.realpath(raw)
    # WHY realpath on both sides: a symlink inside a root that points outside it resolves outside and is refused.
    if not any(real == root or real.startswith(root.rstrip(os.sep) + os.sep) for root in roots_of(ks)):
        raise _Answer(403, "path is outside the roots this track declares")
    if not os.path.isfile(real):
        raise _Answer(404, "no such file")
    return real


def handle_media(method: str, subpath: str, query: Mapping[str, list[str]], headers: Mapping[str, str]) -> Response:
    if method != "GET":
        return _json(501, {"error": "media is read-only"})
    if subpath not in ("", "/"):
        return _json(404, {"error": f"no media route {subpath!r}"})
    try:
        _, ks = _load(query)
        real = allowed_media(ks, (query.get("path") or [""])[0])
    except _Answer as answer:
        return _json(answer.status, {"error": answer.error})
    kind = mimetypes.guess_type(real)[0] or "application/octet-stream"
    if not (kind.startswith(MEDIA_TYPES) or kind in MEDIA_EXTRA):
        return _json(403, {"error": f"{kind} is not a media type /media serves"})
    size = os.path.getsize(real)
    header = next((value for key, value in (headers or {}).items() if key.lower() == "range"), None)
    wanted = parse_range(header, size)
    base = {"Content-Type": kind, "Accept-Ranges": "bytes", "Cache-Control": "no-cache"}
    if wanted == "unsatisfiable":
        return 416, {**base, "Content-Range": f"bytes */{size}", "Content-Length": "0"}, [b""]
    if wanted is None:
        return 200, {**base, "Content-Length": str(size)}, _stream(real, 0, size - 1)
    start, end = wanted
    return 206, {**base, "Content-Range": f"bytes {start}-{end}/{size}", "Content-Length": str(end - start + 1)}, \
        _stream(real, start, end)
