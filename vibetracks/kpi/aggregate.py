"""A KPI recomputed on any set of runs, through its catalog ``aggregate`` (docs/peps/0005, "kpi_catalog.json").

    evaluate("sppm", kpis_by_id, runs)   # -> Result(value=23.2, n_runs=3, parts={...})

Two ops, exactly as the PEP binds them:

- ``{"op": "ratio", "num": m, "den": m, "times": k, "stratify_by": facet|null}``: Σnum / Σden × k over the runs. With
  ``stratify_by`` it is the equal-weighted mean of the per-stratum ratios (a stratum whose Σden is 0 has no ratio and
  is left out of the mean).
- ``{"op": "quotient", "num": kpi, "den": kpi, "times": k}``: two KPIs evaluated on the same runs, num / den × k.

A run that lacks either metric of a ratio is left out of it (summing its den without its num would bias the ratio);
``n_runs`` counts the runs that were used. No usable run, a zero denominator or an unknown KPI is ``None``: not
measured, never 0.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Iterable, Mapping


class NoAggregate(Exception):
    """The KPI has no ``aggregate`` (a p95, a bootstrap): it exists only on the slices its producer emitted."""


@dataclass
class Result:
    value: float | None
    n_runs: int
    parts: dict[str, Any] = field(default_factory=dict)


def _number(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value)


def _metric(run: Mapping[str, Any], name: str) -> float | None:
    return _number((run.get("metrics") or {}).get(name))


def facet_of(run: Mapping[str, Any], facet: str) -> Any:
    return (run.get("facets") or {}).get(facet)


def _ratio(spec: Mapping[str, Any], runs: list[Mapping[str, Any]]) -> Result:
    num, den, times = spec.get("num"), spec.get("den"), _number(spec.get("times"))
    times = 1.0 if times is None else times
    used = [run for run in runs if _metric(run, num) is not None and _metric(run, den) is not None]
    by = spec.get("stratify_by")
    if not by:
        total_num = sum(_metric(run, num) for run in used)
        total_den = sum(_metric(run, den) for run in used)
        value = total_num / total_den * times if used and total_den else None
        return Result(value, len(used), {"op": "ratio", "num": total_num, "den": total_den, "times": times,
                                         "num_metric": num, "den_metric": den})
    strata: dict[str, list[float]] = {}
    for run in used:
        key = facet_of(run, by)
        bucket = strata.setdefault("" if key is None else str(key), [0.0, 0.0])
        bucket[0] += _metric(run, num)
        bucket[1] += _metric(run, den)
    ratios = {key: (n / d * times if d else None) for key, (n, d) in sorted(strata.items())}
    measured = [value for value in ratios.values() if value is not None]
    value = sum(measured) / len(measured) if measured else None
    return Result(value, len(used), {"op": "ratio", "stratify_by": by, "strata": ratios, "times": times,
                                     "num_metric": num, "den_metric": den})


def evaluate(kpi_id: str, kpis: Mapping[str, Mapping[str, Any]], runs: Iterable[Mapping[str, Any]],
             _depth: int = 0) -> Result:
    """``kpi_id`` on ``runs``; raises NoAggregate when it (or a KPI a quotient names) has no aggregate."""

    kpi = kpis.get(kpi_id)
    if kpi is None:
        raise NoAggregate(f"no KPI {kpi_id!r} in the catalog")
    spec = kpi.get("aggregate")
    if not isinstance(spec, Mapping):
        raise NoAggregate(f"KPI {kpi_id!r} has no aggregate")
    runs = list(runs)
    op = spec.get("op")
    if op == "ratio":
        return _ratio(spec, runs)
    if op == "quotient":
        if _depth > 8:
            raise NoAggregate(f"KPI {kpi_id!r}: quotients nest too deep (a cycle?)")
        times = _number(spec.get("times"))
        times = 1.0 if times is None else times
        num = evaluate(spec.get("num"), kpis, runs, _depth + 1)
        den = evaluate(spec.get("den"), kpis, runs, _depth + 1)
        value = num.value / den.value * times if num.value is not None and den.value else None
        return Result(value, max(num.n_runs, den.n_runs), {"op": "quotient", "num": num.value, "den": den.value,
                                                           "times": times, "num_kpi": spec.get("num"),
                                                           "den_kpi": spec.get("den")})
    raise NoAggregate(f"KPI {kpi_id!r}: unknown aggregate op {op!r}")


def has_aggregate(kpi_id: str, kpis: Mapping[str, Mapping[str, Any]], _depth: int = 0) -> bool:
    kpi = kpis.get(kpi_id) or {}
    spec = kpi.get("aggregate")
    if not isinstance(spec, Mapping) or _depth > 8:
        return False
    if spec.get("op") == "ratio":
        return True
    if spec.get("op") == "quotient":
        return has_aggregate(spec.get("num"), kpis, _depth + 1) and has_aggregate(spec.get("den"), kpis, _depth + 1)
    return False


def slice_by(kpi_id: str, kpis: Mapping[str, Mapping[str, Any]], runs: Iterable[Mapping[str, Any]],
             by: str) -> list[dict[str, Any]]:
    """``[{value, kpi_value, n_runs}]``, one row per value of facet ``by`` (a run without it: value None)."""

    groups: dict[Any, list[Mapping[str, Any]]] = {}
    for run in runs:
        groups.setdefault(facet_of(run, by), []).append(run)
    rows = []
    for value in sorted(groups, key=lambda v: (v is None, str(v))):
        result = evaluate(kpi_id, kpis, groups[value])
        rows.append({"value": value, "kpi_value": result.value, "n_runs": len({r.get("run_id") for r in groups[value]}),
                     "parts": result.parts})
    return rows
