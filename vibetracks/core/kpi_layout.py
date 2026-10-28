"""The Overview's KPI layout (docs/peps/0014): a note's ``vibe-kpi-layout`` resolved against the track's KPIs.

Zach, 2026-10-27: "there are way to many of them here for me to see ... I want the option to like re order them. from
like the important KPIs to the ones that are not as important ... Yes I also need to add like grouping and headers and
sub headers to organize the KPIs." And: "I don't feel the need to make a child track". So a track arranges its own
KPIs in its note, with no sub-tracks:

    vibe-kpi-layout:
      hero: 1                                  # how many of the first KPIs are drawn large (default 1)
      groups:
        - title: Blocked agents
          kpis: [blocked_agent_minutes, unknown_minutes,
                 {id: session_rate_limits, title: Session rate limits, note: ideally low}]
        - title: Performance
          groups:                              # sub-groups, one level
            - {title: Live actions, kpis: [open_chat_ms, resume_chat_ms]}

``resolve()`` turns that into what the page draws (vt-state-track/1 ``kpi_layout``), and nothing on the page decides
an order (P6): the groups and their KPIs in the note's order; ``hero``, the first ``hero`` ids in that order; every
KPI of the track no group lists in a folded Other group (by vt state's group, then by producer folder), so nothing
hides silently; an id no producer of this track writes yet as ``missing`` ("not measured yet", never 0); and each
thing it could not follow (an id listed twice: the first place is kept) as a problem, said once.

Pure and stdlib: it reads the track file's ``kpis[]`` rows and the note's value, never a file. A malformed value (a
proposal's, or a note that fails the schema in read mode) is read as far as it goes, never raised.
"""

from __future__ import annotations

import re
from typing import Any, Iterable

#: How many KPIs the hero may draw large (the schema's maximum, also enforced on a malformed value).
HERO_MAX = 2
HERO_DEFAULT = 1
KEY = "vibe-kpi-layout"


def slug(text: Any) -> str:
    """A group's key from its title: lower case, runs of other characters as one '-', at most 40 characters."""

    out = re.sub(r"[^a-z0-9]+", "-", str(text or "").casefold()).strip("-")[:40].strip("-")
    return out or "group"


def _unique(key: str, taken: set[str]) -> str:
    if key not in taken:
        taken.add(key)
        return key
    n = 2
    while f"{key}-{n}" in taken:
        n += 1
    taken.add(f"{key}-{n}")
    return f"{key}-{n}"


def _text(value: Any) -> str | None:
    return value if isinstance(value, str) and value.strip() else None


def resolve(declared: Any, kpis: Iterable[dict], folders: Iterable[tuple[str, str | None]] = (),
            source: str = "note") -> dict[str, Any]:
    """``declared`` (the note's or a proposal's value) over ``kpis`` (the track file's ``kpis[]`` rows: ``id``,
    ``folder``, ``group``), with ``folders`` the track's producer folders in the note's order as ``(ref, catalog
    title)``. Returns vt-state-track/1's ``kpi_layout``."""

    rows = [k for k in kpis if isinstance(k, dict) and isinstance(k.get("id"), str)]
    known = {k["id"] for k in rows}
    problems: list[str] = []
    placed: dict[str, str] = {}              # id -> the title of the group that holds it (for the duplicate's words)
    order: list[str] = []                    # every placed id in the groups' order (the hero reads its head)
    taken: set[str] = {"other"}

    def entry(raw: Any, where: str) -> dict | None:
        if isinstance(raw, str):
            raw = {"id": raw}
        if not isinstance(raw, dict) or not isinstance(raw.get("id"), str) or not raw["id"]:
            problems.append(f"{where}: an entry that is not a KPI id was skipped")
            return None
        kid = raw["id"]
        if kid in placed:
            problems.append(f"{kid} is listed twice ({placed[kid]}, {where}): the first place is kept")
            return None
        placed[kid] = where
        order.append(kid)
        out = {"id": kid, "title": _text(raw.get("title")), "note": _text(raw.get("note"))}
        if kid not in known:
            out["missing"] = True
            out["why"] = f"not measured yet: no producer of this track writes {kid}"
        return out

    def entries(raw: Any, where: str) -> list[dict]:
        if raw is None:
            return []
        if not isinstance(raw, list):
            problems.append(f"{where}: kpis is not a list, so none of it is placed")
            return []
        return [e for e in (entry(item, where) for item in raw) if e is not None]

    body = declared if isinstance(declared, dict) else {}
    if declared is not None and not isinstance(declared, dict):
        problems.append(f"{KEY} is not a mapping (hero, groups), so the KPIs are in Other")
    raw_groups = body.get("groups")
    if raw_groups is not None and not isinstance(raw_groups, list):
        problems.append(f"{KEY}: groups is not a list, so the KPIs are in Other")
        raw_groups = None
    groups = []
    for index, raw in enumerate(raw_groups or []):
        if not isinstance(raw, dict) or not _text(raw.get("title")):
            problems.append(f"{KEY}: group {index + 1} has no title and was skipped (its KPIs are in Other)")
            continue
        title = raw["title"]
        key = _unique(slug(title), taken)
        subs = []
        raw_subs = raw.get("groups")
        if raw_subs is not None and not isinstance(raw_subs, list):
            problems.append(f"{title}: groups is not a list, so its sub-groups are skipped")
            raw_subs = None
        own = entries(raw.get("kpis"), title)
        for j, sub in enumerate(raw_subs or []):
            if not isinstance(sub, dict) or not _text(sub.get("title")):
                problems.append(f"{title}: sub-group {j + 1} has no title and was skipped")
                continue
            if sub.get("groups"):
                problems.append(f"{title} › {sub['title']}: sub-groups go one level deep, so its own groups are skipped")
            subs.append({"key": _unique(f"{key}/{slug(sub['title'])}", taken), "title": sub["title"],
                         "note": _text(sub.get("note")), "kpis": entries(sub.get("kpis"), f"{title} › {sub['title']}")})
        groups.append({"key": key, "title": title, "note": _text(raw.get("note")), "kpis": own, "groups": subs})

    hero_n = body.get("hero", HERO_DEFAULT)
    if not isinstance(hero_n, int) or isinstance(hero_n, bool) or not 0 <= hero_n <= HERO_MAX:
        if "hero" in body:
            problems.append(f"{KEY}: hero is {hero_n!r}, not 0, 1 or 2, so 1 is used")
        hero_n = HERO_DEFAULT

    # Other: every KPI no group lists, by vt state's group (Tests) first, then by producer folder in the note's order
    # WHY never hidden (the brief: "KPIs not listed go into a collapsed Other group, so nothing hides silently")
    rest = [k for k in rows if k["id"] not in placed]
    titles: dict[str, str | None] = {}
    for ref, title in folders:
        titles.setdefault(ref, title)
    buckets: dict[tuple[str, str], list[dict]] = {}
    labels: dict[tuple[str, str], tuple[str, str | None]] = {}
    for k in rest:
        if isinstance(k.get("group"), str) and k["group"]:
            bucket = ("group", k["group"])
            labels.setdefault(bucket, (k["group"], k.get("folder")))
        else:
            folder = k.get("folder") if isinstance(k.get("folder"), str) else ""
            bucket = ("folder", folder)
            labels.setdefault(bucket, (titles.get(folder) or (folder.rstrip("/").split("/")[-1] if folder else "KPIs"),
                                       folder or None))
        buckets.setdefault(bucket, []).append({"id": k["id"], "title": None, "note": None})
    folder_rank = {ref: i for i, ref in enumerate(titles)}
    ordered = sorted(buckets, key=lambda b: (0 if b[0] == "group" else 1, folder_rank.get(b[1], len(folder_rank)), b[1]))
    other_taken: set[str] = set()
    other_groups = [{"key": _unique(f"other/{slug(labels[b][0])}", other_taken), "title": labels[b][0],
                     "folder": labels[b][1], "kpis": buckets[b]} for b in ordered]
    return {"source": source, "hero": order[:hero_n], "groups": groups,
            "other": {"key": "other", "title": "Other", "count": len(rest), "groups": other_groups},
            "problems": problems}
