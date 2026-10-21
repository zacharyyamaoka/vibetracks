"""Tracks: one lane of the Aug 25 graph, addressed by area.

A lane is not a second entity. It is the projection of the dependency graph
onto one area tag — the same "strand" idea the graph view draws, made
addressable from the command line.

`lane_table` answers "what lanes exist and where is the work?".

The per-lane agent brief that lived here (`track_briefing`) is folded into
`vt brief <track>` (PEP 0011 §5, core lane F): under PEP 0011 a track is a note
in a space, and the agent's protocol is one command. This module goes with the
Aug 25 panel at close-out (step 3.3).
"""

from __future__ import annotations

from dataclasses import dataclass

from .project import TrackItem, TrackProject

UNTRACKED = "(untracked)"

# Order lanes by how much they want a human, not alphabetically.
_STATUS_URGENCY = ["review", "frontier", "running", "waiting", "ready", "backlog", "done", "archived"]


@dataclass
class Lane:
    name: str
    description: str
    items: list[TrackItem]

    @property
    def counts(self) -> dict[str, int]:
        counts: dict[str, int] = {}
        for item in self.items:
            counts[item.status] = counts.get(item.status, 0) + 1
        return counts

    @property
    def needs_you(self) -> int:
        return sum(1 for item in self.items if item.status in {"review", "frontier"})


def lanes(project: TrackProject, include_archived: bool = False) -> list[Lane]:
    """Every declared or used area, plus one lane for untagged work."""
    described = {entry["name"]: entry["description"] for entry in project.area_catalog()}
    buckets: dict[str, list[TrackItem]] = {name: [] for name in described}
    untracked: list[TrackItem] = []
    for item in project.items:
        if item.archived and not include_archived:
            continue
        if not item.areas:
            untracked.append(item)
            continue
        for area in item.areas:
            buckets.setdefault(area, []).append(item)
    result = [Lane(name, described.get(name, ""), items) for name, items in buckets.items()]
    result.sort(key=lambda lane: (-lane.needs_you, -len(lane.items), lane.name))
    if untracked:
        result.append(Lane(UNTRACKED, "No area tag — invisible to every per-track agent", untracked))
    return result


def lane_table(project: TrackProject, panel_url: str | None = None) -> str:
    """The lane overview: which tracks exist, and where the pressure is."""
    rows = lanes(project)
    width = max((len(lane.name) for lane in rows), default=8)
    lines = [
        f"{project.title} · {len(project.items)} features · {len(rows)} tracks",
        f"descriptor: {project.descriptor}",
    ]
    lines.append(f"panel: {panel_url}" if panel_url else "panel: not running (start it with `vibetracks serve`)")
    lines.append("")
    for lane in rows:
        counts = lane.counts
        summary = "  ".join(
            f"{counts[status]} {status}" for status in _STATUS_URGENCY if counts.get(status))
        mark = "!" if lane.needs_you else " "
        lines.append(f" {mark} {lane.name.ljust(width)}  {str(len(lane.items)).rjust(3)}  {summary}")
    lines.append("")
    lines.append("Brief an agent on a track with:  vt brief <track>   (PEP 0011 §5)")
    return "\n".join(lines)
