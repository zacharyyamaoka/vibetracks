"""PEP 0011's computed rules that more than one command needs: pure functions over already-parsed lines.

``vt check --summary`` uses them today; ``vt state`` (core lane A) imports them rather than keeping a second copy.
Each one is the rule as the PEP words it, with its WHY beside it.
"""

from __future__ import annotations

import json
import re
from datetime import datetime, timedelta, timezone
from typing import Any, Iterable

#: Worked time joins activity separated by at most this gap (PEP 0011 §2.3; derive.GAP_S today).
GAP_S = 15 * 60
#: VT-076: at most this many lines in one KPI chart, the categorical palette's eight slots (a ninth is never a
#: generated hue; the rest are counted, "N more lines", and stay in the KPI's slices).
LINES_CAP = 8
#: VT-076: at most this many points per line in a track file, the newest kept.
LINE_POINTS_CAP = 500
#: The three answers' window for "improving" (PEP 0011 §2.6).
WINDOW_D = 7
#: Past this relative change, "improving" or "worse"; within it, "flat".
FLAT_BAND = 0.01
#: The groups that count as waiting on you (PEP 0011 §2.2).
WAITING_GROUPS = ("blocking", "no_default", "waiting")
NEED_GROUPS = ("blocking", "no_default", "waiting", "defaulted", "answered", "done")


#: Each time string parsed so far -> its datetime (:func:`parse_ts`); started over past ``_TS_MAX`` strings.
_TS: dict[str, datetime] = {}
_TS_MAX = 500_000


def parse_ts(value: str) -> datetime:
    """An RFC 3339 time with an offset, as an aware datetime (``Z`` accepted).

    WHY remembered (2026-11-13): one state pass parsed ~300k distinct times 1.8 million times (sorting, maxima, every
    rule re-reading a line's ``t``), the largest single cost of a pass once its files were no longer re-parsed. A
    datetime never changes, so a string is parsed once; one that fails is never kept and fails again the same way."""

    when = _TS.get(value) if type(value) is str else None
    if when is not None:
        return when
    when = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if when.tzinfo is None:
        raise ValueError(f"{value!r} has no offset")
    if type(value) is str:
        if len(_TS) >= _TS_MAX:
            _TS.clear()
        _TS[value] = when
    return when


def fmt_ts(when: datetime) -> str:
    """UTC, second precision, ``Z``: the one form vt writes for a time it computes."""

    return when.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


#: The state schemas' ``$defs/ts``: RFC 3339 with an offset, a fraction of 1 to 9 digits allowed.
RFC3339 = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}([.][0-9]{1,9})?(Z|[+-][0-9]{2}:[0-9]{2})$")


def as_written(value: str) -> str:
    """A producer's own time (a point's, a run's, a need's ``t``) exactly as it wrote it, when the state schemas' form
    holds it; else (a space for the ``T``, ten fraction digits) the same instant in vt's form.

    WHY verbatim (truthful rendering; polish round K-01): vt state wrote ``kpis[].latest.t`` at whole seconds while a
    producer's points carried microseconds, so the chart found no point at the latest's time and marked none, beside a
    tile that showed the value. A time state names a producer's point by is that point's own string, so a reader can
    find it."""

    return value if RFC3339.match(value) else fmt_ts(parse_ts(value))


def fmt_at(when: datetime) -> str:
    """A data time as a why names it: UTC, to the minute, ``2026-10-21 03:22Z``.

    WHY never an age ("2 h 25 min ago") in a state file (PEP 0011 §2.6, fix round C-04): an age changes with the
    compute time, so every pass rewrote the files (and an export re-uploaded them) with nothing new to say; and it
    floored differently from the age the page shows. The page renders ages from the structured time fields."""

    return when.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%MZ")


def newest(times: Iterable[str | None]) -> str | None:
    """The latest of some RFC 3339 times (each kept as written), or None."""

    present = [t for t in times if t]
    return max(present, key=parse_ts) if present else None


# ---------------------------------------------------------------- vt-kpi/1: which points count


def is_partial(point: dict) -> bool:
    """A running value: ``labels.partial`` true (today's value so far, status ``estimate``, ``labels.as_of`` when the
    producer last updated it)."""

    labels = point.get("labels")
    return isinstance(labels, dict) and labels.get("partial") is True


def settle(lines: Iterable[dict]) -> list[dict]:
    """The series with each running value replaced by its newest line: for a key of (kpi, instant, slice, role), when
    any line is partial only the last line of that key (file order) stays, at its own position; a key with no partial
    line is untouched, duplicates and all.

    WHY (Zach, 2026-10-28: "the data is now stale!!!! These graphs should feel like system monitor ... real time"):
    kpi_series.jsonl only held finished UTC days, so the newest point was always yesterday. A producer now appends
    today's running value every update; without this each update would be another point at the same instant. WHY the
    last line, and only where a partial line is: a finished measurement for the day replaces its partial, and the
    duplicates every existing track already carries keep counting exactly as they did. WHY the instant, not the
    string: the same moment written with Z and +00:00 is one key. A line whose ``t`` does not parse is left to the
    readers' own filters."""

    lines = list(lines)

    def key(line: dict) -> tuple | None:
        try:
            instant = parse_ts(line["t"])
        except (KeyError, TypeError, ValueError, AttributeError):
            return None
        return (line.get("kpi"), instant, json.dumps(line.get("slice") or None, sort_keys=True, default=str),
                (line.get("labels") or {}).get("role") if isinstance(line.get("labels"), dict) else None)

    keys = [key(line) for line in lines]
    running = {k for line, k in zip(lines, keys) if k is not None and is_partial(line)}
    if not running:
        return lines
    last = {k: i for i, k in enumerate(keys) if k in running}
    return [line for i, (line, k) in enumerate(zip(lines, keys)) if k not in running or last[k] == i]


def headline_points(series: Iterable[dict], kpi: str, headline_role: str | None = None) -> list[dict]:
    """The KPI's headline points, oldest first (PEP 0011 §2.2, "Which points count").

    A headline point has no ``slice``, a ``value`` that isn't null, a ``labels.role`` other than ``reference``, and the
    KPI's ``headline_role`` if it declares one. WHY: a bench that logs reference runs, candidates and its champion in
    one series would otherwise flip "improving" every time a weak candidate finishes.
    """

    def counts(point: dict) -> bool:
        role = (point.get("labels") or {}).get("role")
        return (point.get("kpi") == kpi and not point.get("slice") and point.get("value") is not None
                and role != "reference" and (headline_role is None or role == headline_role))

    return sorted((p for p in series if counts(p)), key=lambda p: parse_ts(p["t"]))


def improving(points: list[dict], now: datetime, direction: str | None = "higher",
              window_d: int = WINDOW_D) -> dict[str, Any]:
    """The direction-aware 7-day change of headline points (PEP 0011 §2.6, "Improving").

    Null ("no measurement in the last 7 d") when the newest point is older than the window: WHY, a frozen folder is
    unknown, not flat. Null with fewer than two points. Otherwise the newest point against the latest one at or
    before 7 days ago, or, if there is none, the first one inside the window.
    """

    out: dict[str, Any] = {"word": None, "from": None, "to": None, "window_d": window_d}
    if not points:
        return {**out, "why": "no measurement yet"}
    last = points[-1]
    out["to"] = last["value"]
    cut = now - timedelta(days=window_d)
    if parse_ts(last["t"]) < cut:
        return {**out, "why": f"no measurement in the last {window_d} d"}
    before = [p for p in points if parse_ts(p["t"]) <= cut]
    base = before[-1] if before else next((p for p in points if parse_ts(p["t"]) > cut), None)
    if base is None or base is last:
        return {**out, "why": "one point only"}
    out["from"] = base["value"]
    if not base["value"]:
        # WHY the sign of the absolute change from a base of 0 (needs_zach #10's default, fix round C-11): no relative
        # change exists, and null read "not measured" beside a chart that showed +13.2 pts. Flat only when equal.
        diff = last["value"] - base["value"]
        better = -diff if direction == "lower" else diff
        word = "improving" if better > 0 else "worse" if better < 0 else "flat"
        if direction not in ("higher", "lower"):
            word = None
        return {**out, "word": word, "why": f"{base['value']:g} → {last['value']:g} over {window_d} d (from 0: the "
                                            "sign of the change, no relative change)"}
    change = (last["value"] - base["value"]) / abs(base["value"])
    better = -change if direction == "lower" else change
    word = "improving" if better > FLAT_BAND else "worse" if better < -FLAT_BAND else "flat"
    if direction not in ("higher", "lower"):
        word = None
    return {**out, "word": word, "why": f"{base['value']:g} → {last['value']:g} over {window_d} d"}


# ---------------------------------------------------------------- vt-kpi/1: several lines in one chart (VT-076)


def lines_facet(entry: dict | None) -> str | None:
    """The facet a catalog KPI draws one line per value of (its ``lines_by``), or None: a KPI drawn as before."""

    by = (entry or {}).get("lines_by")
    return by if isinstance(by, str) and by else None


def _line_value(value: Any) -> bool:
    return isinstance(value, (str, int, float)) and not (isinstance(value, float) and value != value)


def line_key(value: Any) -> str:
    """A line value as one comparable key: JSON, with 1.0 read as 1 (JSON equality, never Python's: True is not 1)."""

    if isinstance(value, float) and value.is_integer():
        value = int(value)
    return json.dumps(value, sort_keys=True)


def on_line(point: dict, facet: str) -> tuple[bool, Any]:
    """(True, value) when the point's slice is exactly ``{facet: value}`` with a scalar value; else (False, None).
    WHY exactly one key: a point sliced by platform AND desktop version is a finer slice, not a point of the line."""

    cut = point.get("slice")
    if isinstance(cut, dict) and len(cut) == 1 and facet in cut and _line_value(cut[facet]):
        return True, cut[facet]
    return False, None


def line_values(entry: dict, series: Iterable[dict]) -> list[Any]:
    """A lines KPI's line values in legend order: the catalog's ``line_values`` first, then every other value its own
    non-reference points carry, by first point's time (then by value).

    WHY first seen, never sorted: colour follows the line, never its rank; a platform that is measured for the first
    time takes the next slot and never repaints the lines before it. WHY the declared ones first: a platform that has
    not run yet still has its line in the legend, reading "not measured" (never hidden, never 0)."""

    facet = lines_facet(entry)
    if facet is None:
        return []
    out: list[Any] = []
    keys: set[str] = set()
    for value in entry.get("line_values") or []:
        if _line_value(value) and line_key(value) not in keys:
            keys.add(line_key(value))
            out.append(value)
    first: dict[str, tuple[datetime, Any]] = {}
    for point in series:
        if point.get("kpi") != entry.get("id") or (point.get("labels") or {}).get("role") == "reference":
            continue
        ok, value = on_line(point, facet)
        if not ok:
            continue
        when, key = parse_ts(point["t"]), line_key(value)
        if key not in first or when < first[key][0]:
            first[key] = (when, value)
    for _when, value in sorted(first.values(), key=lambda pair: (pair[0], line_key(pair[1]))):
        if line_key(value) not in keys:
            keys.add(line_key(value))
            out.append(value)
    return out


def line_points(series: Iterable[dict], kpi: str, facet: str, value: Any, headline_role: str | None = None) -> list[dict]:
    """One line's points, oldest first: the headline-point rule with the slice fixed to ``{facet: value}`` (a number,
    never null; a ``labels.role`` other than ``reference``; the KPI's ``headline_role`` if it declares one). WHY the same
    rule: a line's latest and "improving" must mean what a whole KPI's do."""

    key = line_key(value)

    def counts(point: dict) -> bool:
        role = (point.get("labels") or {}).get("role")
        ok, at = on_line(point, facet)
        number = point.get("value")
        return (point.get("kpi") == kpi and ok and line_key(at) == key and isinstance(number, (int, float))
                and not isinstance(number, bool) and role != "reference"
                and (headline_role is None or role == headline_role))

    return sorted((p for p in series if counts(p)), key=lambda p: parse_ts(p["t"]))


def slice_points(series: Iterable[dict], kpi: str, headline_role: str | None = None) -> list[dict]:
    """A KPI's counted SLICE points, oldest first: the headline-point rule with a non-empty ``slice`` instead of none
    (a number, never null; a ``labels.role`` other than ``reference``; the KPI's ``headline_role`` if it declares one)."""

    def counts(point: dict) -> bool:
        role = (point.get("labels") or {}).get("role")
        number = point.get("value")
        return (point.get("kpi") == kpi and isinstance(point.get("slice"), dict) and bool(point["slice"])
                and isinstance(number, (int, float)) and not isinstance(number, bool) and role != "reference"
                and (headline_role is None or role == headline_role))

    return sorted((p for p in series if counts(p)), key=lambda p: parse_ts(p["t"]))


def moving_slices(points: list[dict], now: datetime, direction: str | None = "higher", window_d: int = WINDOW_D,
                  cap: int = 12) -> dict[str, Any]:
    """"Moving slices" for one KPI: every slice series of its counted slice points (:func:`slice_points`) whose value
    changed over the window, by the same 7-day change as "improving" (:func:`improving`: the newest point inside the
    window against the latest at or before its start, else the first inside), largest RELATIVE change first, then by
    name. ``{window_d, slices: [{slice, facet, value, from, to, change, from_t, to_t, points, model?}], omitted?}``.

    WHY in vt state (P6; polish round K-08): the drill ranked these in the browser, from rows that mixed a
    browser-measured slice with a later stand-in, the mix headline_role keeps out of the headline. WHY relative (the
    page's own rule, kept): slices of one KPI live on scales orders of magnitude apart, so an absolute ranking buried
    the move that matters behind near-trivial ones. ``points`` counts the slice's points inside the window."""

    groups: dict[str, list[dict]] = {}
    for point in points:
        groups.setdefault(json.dumps(point["slice"], sort_keys=True), []).append(point)
    cut = now - timedelta(days=window_d)
    moved = []
    for key, mine in groups.items():
        change = improving(mine, now, direction, window_d)
        if change["from"] is None or change["to"] is None or change["from"] == change["to"]:
            continue
        last = mine[-1]
        before = [p for p in mine if parse_ts(p["t"]) <= cut]
        base = before[-1] if before else next(p for p in mine if parse_ts(p["t"]) > cut)     # improving's base
        facet = sorted(last["slice"])[0]
        row = {"slice": last["slice"], "facet": facet, "value": last["slice"][facet], "from": change["from"],
               "to": change["to"], "change": change["to"] - change["from"], "from_t": as_written(base["t"]),
               "to_t": as_written(last["t"]), "points": sum(1 for p in mine if parse_ts(p["t"]) > cut)}
        model = (last.get("labels") or {}).get("model")
        if isinstance(model, str):
            row["model"] = model
        moved.append((abs(row["change"]) / max(abs(change["from"]), 1e-9), key, row))
    moved.sort(key=lambda item: (-item[0], item[1]))
    out: dict[str, Any] = {"window_d": window_d, "slices": [row for _rel, _key, row in moved[:cap]]}
    if len(moved) > cap:
        out["omitted"] = len(moved) - cap
    return out


def worst_verdict(verdicts: Iterable[bool | None]) -> bool | None:
    """A gate evaluated per line reads as its worst line (VT-076, the feature note's default): false when any line
    fails, else null when any line is not evaluated yet, else true. WHY null below pass: "every platform must pass",
    so a platform that has not been evaluated has not passed."""

    seen = list(verdicts)
    if any(v is False for v in seen):
        return False
    if not seen or any(v is not True for v in seen):
        return None
    return True


def line_verdicts(gate_id: str, entry: dict, series: list[dict], points: list[dict]) -> list[dict] | None:
    """Per-line verdicts of a gate that applies to a lines KPI: per line value (the KPI's lines, then any other value
    the gate's own sliced evaluations carry), its latest evaluation ``{value, pass, t}``. None when the gate has no
    evaluation sliced by the KPI's facet: then it is read as every other gate. ``points`` are the evaluations (lines
    with ``pass``), oldest first."""

    facet = lines_facet(entry)
    if facet is None:
        return None
    latest: dict[str, tuple[Any, dict]] = {}
    for point in points:
        if point.get("kpi") != gate_id:
            continue
        ok, value = on_line(point, facet)
        if ok:
            latest[line_key(value)] = (value, point)
    if not latest:
        return None
    values = line_values(entry, series)
    keys = {line_key(v) for v in values}
    values += [value for value, _p in latest.values() if line_key(value) not in keys]
    out = []
    for value in values:
        point = (latest.get(line_key(value)) or (None, None))[1]
        out.append({"value": value, "pass": point.get("pass") if point else None, "t": point["t"] if point else None})
    return out


def last_producer_write(series: Iterable[dict], runs: Iterable[dict], needs: Iterable[dict]) -> str | None:
    """A folder's last write: the newest ``t`` of its series points, runs and needs lines (PEP 0011 §2.2).

    The catalog's ``generated_at`` never counts. WHY: a loop that rewrites its catalog every hour would read "moving"
    forever, and a one-shot converter would make a dead loop look alive the day it was converted.
    """

    return newest([p.get("t") for p in series] + [r.get("t") for r in runs] + [n.get("t") for n in needs])


# ---------------------------------------------------------------- freshness: is a producer keeping its pace?

#: A producer with a declared cadence is "late" past this many cadences since its last write, "stale" past the next.
LATE_CADENCES = 2
STALE_CADENCES = 6
#: ... but never later than this many seconds past one cadence (a daily cadence: late past 26 h, stale past 36 h)
LATE_GRACE_S = 2 * 3600
STALE_GRACE_S = 12 * 3600
#: A producer that declares no cadence but buckets by ``unit_of_iteration: day`` is stale past this many seconds.
DAILY_STALE_S = 36 * 3600


def cadence_of(entry: Any) -> float | None:
    """A catalog's (or a KPI entry's) ``cadence_s`` when it is a number above zero, else None."""

    value = entry.get("cadence_s") if isinstance(entry, dict) else None
    return value if isinstance(value, (int, float)) and not isinstance(value, bool) and value > 0 else None


def write_times(series: Iterable[dict], day: bool, now: datetime) -> list[tuple[datetime, str]]:
    """When each series point was written, as (instant, the time as a producer or vt writes it): its ``t`` and its
    ``labels.as_of``.

    WHY the day bucket (``day``: the folder's catalog says ``unit_of_iteration: day``): a finished day is stamped at its
    start (midnight in its own offset) and written after it ends, so such a point counts as written a day later, capped
    at ``now``; without it a healthy daily producer reads 24 to 48 h old. A running (partial) point is never shifted:
    it was written at its ``as_of``. File modification times are never read."""

    out: list[tuple[datetime, str]] = []
    for point in series:
        try:
            when = parse_ts(point["t"])
        except (KeyError, TypeError, ValueError, AttributeError):
            continue
        if day and not is_partial(point) and when.hour == when.minute == when.second == when.microsecond == 0:
            shifted = min(when + timedelta(days=1), now)
            out.append((shifted, fmt_ts(shifted)))
        else:
            out.append((when, as_written(point["t"])))
        labels = point.get("labels")
        as_of = labels.get("as_of") if isinstance(labels, dict) else None
        if isinstance(as_of, str):
            try:
                out.append((parse_ts(as_of), as_written(as_of)))
            except ValueError:
                pass
    return out


def folder_last_write(series: Iterable[dict], runs: Iterable[dict], needs: Iterable[dict], day: bool,
                      now: datetime) -> str | None:
    """A producer folder's last write for freshness: the newest of its series points' times (:func:`write_times`), its
    runs' ``t`` and its needs' ``t``. Not :func:`last_producer_write`, which is "moving"'s plain newest ``t``."""

    found = write_times(series, day, now)
    for line in [*runs, *needs]:
        try:
            found.append((parse_ts(line["t"]), as_written(line["t"])))
        except (KeyError, TypeError, ValueError, AttributeError):
            continue
    return max(found, key=lambda pair: pair[0])[1] if found else None


def freshness(last_write: str | None, cadence_s: float | None, day: bool, now: datetime) -> tuple[str, str | None]:
    """(``fresh`` | ``late`` | ``stale`` | ``unknown``, what pace was judged: ``cadence``, ``daily`` or None).

    With a cadence c: stale past min(6c, c + 12 h) since the last write, late past min(2c, c + 2 h), else fresh. Without one but under
    ``unit_of_iteration: day``: stale past 36 h, else fresh (never late). Otherwise, or with no write at all, unknown.
    WHY unknown for the rest: a run-driven producer (a bench someone runs when they choose) has no pace to break, and
    saying "stale" of it would be a guess."""

    if cadence_s is not None:
        expect = "cadence"
    elif day:
        expect = "daily"
    else:
        return "unknown", None
    if last_write is None:
        return "unknown", expect
    age = (now - parse_ts(last_write)).total_seconds()
    if age > stale_after_s(cadence_s, day):
        return "stale", expect
    if expect == "daily":
        return "fresh", expect
    return ("late" if age > min(LATE_CADENCES * cadence_s, cadence_s + LATE_GRACE_S) else "fresh"), expect


def stale_after_s(cadence_s: float | None, day: bool) -> float | None:
    """How long after a write a producer is stale (:func:`freshness`'s bound), in seconds; None when it is never judged.

    WHY capped (2026-10-28): a slow cadence would otherwise wait six whole cadences, so a producer that declares it runs
    daily would read fresh for six days where one that declares nothing (the daily rule) is stale at 36 h. A long
    cadence is stale half a day past due; a short one keeps 6c. The issue tracker reads the same bound over a folder's
    history (PEP 0016 §4), so a stale producer and its stale issue are one rule."""

    if cadence_s is not None:
        return min(STALE_CADENCES * cadence_s, cadence_s + STALE_GRACE_S)
    return DAILY_STALE_S if day else None


#: At most this many failing slices named on one gate (the rest counted, "N more").
GATE_SLICES_CAP = 12


def gate_kpi(gate: dict, kpis: dict[str, dict]) -> dict | None:
    """The catalog KPI a gate ``applies_to``, or None."""

    name = gate.get("applies_to")
    return kpis.get(name) if isinstance(name, str) else None


def gate_points(series: Iterable[dict], gate: dict, kpis: dict[str, dict]) -> list[dict]:
    """A gate's counted evaluations, oldest first: series points whose ``kpi`` is the gate's id and which carry
    ``pass``, with a ``labels.role`` other than ``reference`` and, when the KPI the gate ``applies_to`` declares a
    ``headline_role``, that role.

    WHY the headline-point rule (polish round K-02): one quick lane run on a loaded machine turned a release-only KPI's
    gate red on the track page and named it the next leg, while the headline, reading release points only, stayed
    green. A gate judges what its KPI counts."""

    role = (gate_kpi(gate, kpis) or {}).get("headline_role")
    role = role if isinstance(role, str) else None

    def counts(point: dict) -> bool:
        said = (point.get("labels") or {}).get("role")
        return (point.get("kpi") == gate.get("id") and "pass" in point and said != "reference"
                and (role is None or said == role))

    return sorted((p for p in series if counts(p)), key=lambda p: parse_ts(p["t"]))


def kpi_index(series: Iterable[dict]) -> dict[Any, list[dict]]:
    """Series points by their ``kpi``, in series order: what :func:`gate_points` reads of a gate (only points whose
    ``kpi`` is its id), so a caller judging many gates hands each its own list.

    WHY (2026-11-11): every gate scanned the whole union series, 4.1M calls and a quarter of a 15 s state pass on the
    real machine; indexed once it is linear."""

    index: dict[Any, list[dict]] = {}
    for point in series:
        kpi = point.get("kpi")
        if isinstance(kpi, str):
            index.setdefault(kpi, []).append(point)
    return index


def slice_name(cut: dict) -> str:
    """A slice as words: ``motor can11``, ``env a, tier full``."""

    return ", ".join(f"{key} {cut[key]}" for key in sorted(cut))


def gate_instants(points: list[dict]) -> list[dict]:
    """A gate's counted evaluations rolled up per instant, oldest first: ``{t, pass, of, sliced, fail}``.

    ``pass`` is the worst of the evaluations at that instant (:func:`worst_verdict`), ``of`` how many there were,
    ``sliced`` whether any carries a ``slice``, ``fail`` the slices that failed (by name). ``t`` is the first one's own
    string (they name one instant). WHY (polish round K-03): a twin bench evaluates each gate once per motor at one
    time; read point by point, the Activity tab said "<gate> pass" and "<gate> fail" at the same instant with no motor
    named, and the gate's verdict was whichever motor the file listed last."""

    groups: dict[datetime, list[dict]] = {}
    for point in points:
        groups.setdefault(parse_ts(point["t"]), []).append(point)
    out = []
    for when in sorted(groups):
        evaluations = groups[when]
        cuts = [p["slice"] for p in evaluations if isinstance(p.get("slice"), dict) and p["slice"]]
        failing = {slice_name(p["slice"]): p["slice"] for p in evaluations
                   if p.get("pass") is False and isinstance(p.get("slice"), dict) and p["slice"]}
        out.append({"t": evaluations[0]["t"], "pass": worst_verdict(p.get("pass") for p in evaluations),
                    "of": len(evaluations), "sliced": bool(cuts), "fail": [failing[k] for k in sorted(failing)]})
    return out


def gate_verdicts(catalog: dict, series: Iterable[dict]) -> list[dict]:
    """Each gate's latest evaluation, ordered by ``order`` (gates without one last, in catalog order). One catalog's
    gates: a track with several producer folders asks once per folder, in the note's order (vt state, K-04).

    A gate is evaluated by its counted points (:func:`gate_points`); the newest instant wins, read as the worst of
    the evaluations at it (:func:`gate_instants`). When those are sliced the row carries ``slices``: ``{of, fail}``
    (the failing slices, at most GATE_SLICES_CAP, the rest counted in ``fail_omitted``). A gate that ``applies_to`` a
    KPI with ``lines_by`` and is evaluated per line (VT-076: its evaluations sliced by that facet) carries ``lines``,
    each line's latest verdict, and reads as the worst of them (:func:`worst_verdict`), its ``t`` the newest
    evaluation. The catalog's ``kpis`` are read for those two only. Times are the producer's own strings.
    """

    series = list(series)
    by_kpi = kpi_index(series)
    kpis = {k["id"]: k for k in catalog.get("kpis") or [] if isinstance(k, dict) and isinstance(k.get("id"), str)}
    gates = list(catalog.get("gates") or [])
    ranked = sorted(enumerate(gates), key=lambda pair: (pair[1].get("order") is None, pair[1].get("order") or 0, pair[0]))
    out = []
    for _, gate in ranked:
        gid = gate.get("id")
        points = gate_points(by_kpi.get(gid, []) if isinstance(gid, str) else series, gate, kpis)
        instants = gate_instants(points)
        last = instants[-1] if instants else None
        row = {"id": gate["id"], "title": gate.get("title"), "pass": last["pass"] if last else None,
               "t": last["t"] if last else None, "order": gate.get("order"), "due": gate.get("due"),
               "milestone": gate.get("milestone")}
        entry = gate_kpi(gate, kpis)
        lines = line_verdicts(gate["id"], entry, series, points) if lines_facet(entry) else None
        if lines is not None:
            row["pass"] = worst_verdict(line["pass"] for line in lines)
            # WHY the failing lines' newest time when it fails: "last evaluated fail at <t>" must name a time a line
            # actually failed, never a later pass on another platform
            deciding = [line for line in lines if line["pass"] is False] if row["pass"] is False else lines
            row["t"] = newest(line["t"] for line in deciding)
            row["lines"] = lines
        elif last is not None and last["sliced"]:
            row["slices"] = {"of": last["of"], "fail": last["fail"][:GATE_SLICES_CAP]}
            if len(last["fail"]) > GATE_SLICES_CAP:
                row["slices"]["fail_omitted"] = len(last["fail"]) - GATE_SLICES_CAP
        out.append(row)
    return out


def gate_change_text(gate: str, instant: dict) -> str:
    """A timeline entry for a gate whose verdict changed: ``T5 fail on motor can11, motor can13 (2 of 8 slices)``,
    ``T5 pass (8 of 8 slices)``, or ``gate.floor fail`` for an unsliced one."""

    word = {True: "pass", False: "fail"}.get(instant["pass"], "not evaluated")
    if not instant["sliced"]:
        return f"{gate} {word}"
    names = [slice_name(cut) for cut in instant["fail"]]
    shown = ", ".join(names[:3]) + (f" and {len(names) - 3} more" if len(names) > 3 else "")
    of = f"({len(names) if names else instant['of']} of {instant['of']} slices)"
    return f"{gate} {word} on {shown} {of}" if names else f"{gate} {word} {of}"


# ---------------------------------------------------------------- vt-need/1


def latest_needs(lines: Iterable[dict]) -> list[dict]:
    """The latest line per ``id`` (PEP 0011 §2.2): by ``t``, and on a tie the later line."""

    best: dict[str, tuple[datetime, int, dict]] = {}
    for index, line in enumerate(lines):
        key = (parse_ts(line["t"]), index)
        if line["id"] not in best or key >= best[line["id"]][:2]:
            best[line["id"]] = (*key, line)
    return [entry[2] for entry in sorted(best.values(), key=lambda e: (e[0], e[1]))]


def need_group(need: dict, now: datetime, answered_by_person: bool = False) -> str:
    """The core's group for one need, first match wins (PEP 0011 §2.2).

    1 done (closed) · 2 answered (answered, or a person's answer record) · 3 defaulted (applied_default, or applies_at
    has passed; an answer is still welcome) · 4 blocking · 5 no_default (default is null) · 6 waiting.
    """

    default = need.get("default")
    if need.get("closed"):
        return "done"
    if need.get("answered") or answered_by_person:
        return "answered"
    applies_at = (default or {}).get("applies_at")
    if need.get("applied_default") or (applies_at and parse_ts(applies_at) <= now):
        return "defaulted"
    if need.get("blocking"):
        return "blocking"
    if default is None:
        return "no_default"
    return "waiting"


def need_counts(needs: Iterable[dict], now: datetime, answered: set[str] | None = None) -> dict[str, int]:
    """Counts per group plus ``waiting_on_you`` (blocking + no_default + waiting)."""

    counts = dict.fromkeys(NEED_GROUPS, 0)
    for need in needs:
        counts[need_group(need, now, need["id"] in (answered or set()))] += 1
    counts["waiting_on_you"] = sum(counts[g] for g in WAITING_GROUPS)
    return counts


# ---------------------------------------------------------------- vt-event/1 and vt-live/1


def worked_seconds(times: Iterable[datetime], since: datetime, until: datetime | None = None) -> int:
    """The gaps of at most 15 minutes between consecutive activity times at or after ``since`` (duplicates merged).

    With beats, the times are every beat's ``t0`` and ``t1`` across the track's sessions, so overlapping agents count
    once (PEP 0011 §2.3). One beat per minute reproduces today's number, because a beat is shorter than the gap.
    """

    ordered = sorted({t for t in times if t >= since and (until is None or t <= until)})
    return int(sum((b - a).total_seconds() for a, b in zip(ordered, ordered[1:]) if (b - a).total_seconds() <= GAP_S))


def liveness(sid: str, live: dict | None, now: datetime) -> bool | None:
    """Is a session running now? True, False, or None for unknown (PEP 0011 §2.3, ``vt-live/1``).

    True when the sid is in a fresh live file's ``open`` list; None when it is in ``unsure``, when the file is stale
    or missing, or when its adapter doesn't see all sessions; False otherwise. WHY a list rather than start/end
    history: a resumed session, a reloaded app or a missed end can never strand a session as dead or alive.
    """

    if live is None or parse_ts(live["ts"]) + timedelta(seconds=live["ttl_s"]) < now:
        return None
    agent = sid.split(":", 1)[0]
    adapter = next((a for a in live.get("adapters", []) if a.get("name") == agent), None)
    if adapter is None:
        return None
    if sid in adapter.get("open", []):
        return True
    if sid in adapter.get("unsure", []) or not adapter.get("sees_all"):
        return None
    return False
