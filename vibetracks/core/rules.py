"""PEP 0011's computed rules that more than one command needs: pure functions over already-parsed lines.

``vt check --summary`` uses them today; ``vt state`` (core lane A) imports them rather than keeping a second copy.
Each one is the rule as the PEP words it, with its WHY beside it.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Iterable

#: Worked time joins activity separated by at most this gap (PEP 0011 §2.3; derive.GAP_S today).
GAP_S = 15 * 60
#: The three answers' window for "improving" (PEP 0011 §2.6).
WINDOW_D = 7
#: Past this relative change, "improving" or "worse"; within it, "flat".
FLAT_BAND = 0.01
#: The groups that count as waiting on you (PEP 0011 §2.2).
WAITING_GROUPS = ("blocking", "no_default", "waiting")
NEED_GROUPS = ("blocking", "no_default", "waiting", "defaulted", "answered", "done")


def parse_ts(value: str) -> datetime:
    """An RFC 3339 time with an offset, as an aware datetime (``Z`` accepted)."""

    when = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if when.tzinfo is None:
        raise ValueError(f"{value!r} has no offset")
    return when


def fmt_ts(when: datetime) -> str:
    """UTC, second precision, ``Z``: the one form vt writes."""

    return when.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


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


def last_producer_write(series: Iterable[dict], runs: Iterable[dict], needs: Iterable[dict]) -> str | None:
    """A folder's last write: the newest ``t`` of its series points, runs and needs lines (PEP 0011 §2.2).

    The catalog's ``generated_at`` never counts. WHY: a loop that rewrites its catalog every hour would read "moving"
    forever, and a one-shot converter would make a dead loop look alive the day it was converted.
    """

    return newest([p.get("t") for p in series] + [r.get("t") for r in runs] + [n.get("t") for n in needs])


def gate_verdicts(catalog: dict, series: Iterable[dict]) -> list[dict]:
    """Each gate's latest evaluation, ordered by ``order`` (gates without one last, in catalog order).

    A gate is evaluated by series points whose ``kpi`` is the gate's id and which carry ``pass``; the latest wins.
    """

    points = sorted((p for p in series if "pass" in p), key=lambda p: parse_ts(p["t"]))
    latest: dict[str, dict] = {}
    for point in points:
        latest[point["kpi"]] = point
    gates = list(catalog.get("gates") or [])
    ranked = sorted(enumerate(gates), key=lambda pair: (pair[1].get("order") is None, pair[1].get("order") or 0, pair[0]))
    out = []
    for _, gate in ranked:
        point = latest.get(gate["id"])
        out.append({"id": gate["id"], "title": gate.get("title"), "pass": point.get("pass") if point else None,
                    "t": point["t"] if point else None, "order": gate.get("order"), "due": gate.get("due"),
                    "milestone": gate.get("milestone")})
    return out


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
