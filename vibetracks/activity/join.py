"""Which track a session belongs to, and how that was decided (``join.by``) — the crux of derived state.

A track's note declares the neutral fields that mark its sessions (PEP 0011 §2.1):

    vibe-sessions:
      branches: [claude/rig-*, vt/rig-*]           # fnmatch on the session's own git branch
      cwds: [/home/me/pyblocks]                    # a path prefix of the session's cwd (a glob: its dir pattern)
      titles: [traj tracking, sim to real]         # case-insensitive substring of the session's title
      repos: [github.com/example/robot]            # whole repos only: the project catch-all

Order (PEP 0011 §2.4), the first that gives a track wins:

1. a ``bind`` by a human or the environment on this session or its ``prev`` chain, the latest one;
2. a ``bind`` by an agent, the latest one;
3. ``branches``;
4. the parent session's track (subagents; a Codex run launched from Claude);
5. ``cwds``, the longest prefix first;
6. ``titles``;
7. ``repos``;
8. the adapter's ``track_hint``;
9. otherwise none: "Other sessions", always counted, never dropped.

On a tie the deepest track wins, then the longest pattern, then the track id (a cwd tie is the longest prefix first,
then the deepest track). Nothing here names an agent: the caller passes the neutral fields.

WHY branch before parent: a lane agent launched from a dispatcher that is bound to its own track must join the track
its branch names, not the dispatcher's (PEP 0011 §2.4). WHY title near last: a title is typed by a person and drifts
("Traj tracking" vs "Traj Tracking"), so it is the weakest rule; repos is a whole-repo catch-all, weaker still.
"""

from __future__ import annotations

import fnmatch
from dataclasses import dataclass, field
from typing import Any, Iterable

RULE_KINDS = (("branch", "branches"), ("cwd", "cwds"), ("title", "titles"), ("repo", "repos"))
#: Every ``join.by`` this module can answer, in precedence order.
ORDER = ("bind:human", "bind:env", "bind:agent", "branch", "parent", "cwd", "title", "repo", "hint")


@dataclass
class SessionRules:
    track: str
    branches: list[str] = field(default_factory=list)
    cwds: list[str] = field(default_factory=list)
    titles: list[str] = field(default_factory=list)
    repos: list[str] = field(default_factory=list)
    #: how deep the track sits in its tree (0 = top level): on a tie the deepest track wins
    depth: int = 0
    problems: list[str] = field(default_factory=list)

    @property
    def empty(self) -> bool:
        return not (self.branches or self.cwds or self.titles or self.repos)


@dataclass(frozen=True)
class Bind:
    """A ``bind`` event on the session or its ``prev`` chain: ``track`` None unbinds that tier."""

    track: str | None
    by: str          # "human" | "env" | "agent"
    ts: str          # RFC 3339; the latest bind of a tier wins (compared as given: one writer's clock per host)


def parse_rules(track: str, value: Any, depth: int = 0) -> SessionRules:
    """``vibe-sessions`` as written; anything malformed is named in ``problems`` and ignored, never guessed."""

    rules = SessionRules(track, depth=depth)
    if value is None:
        return rules
    if not isinstance(value, dict):
        rules.problems.append("vibe-sessions must be a mapping of branches / cwds / titles / repos")
        return rules
    for _by, key in RULE_KINDS:
        raw = value.get(key)
        if raw is None:
            continue
        items = [raw] if isinstance(raw, str) else raw
        if not isinstance(items, list):
            rules.problems.append(f"vibe-sessions.{key} must be a list of strings")
            continue
        clean = [str(item).strip() for item in items if isinstance(item, (str, int, float)) and str(item).strip()]
        if key == "cwds":
            clean = [item.rstrip("/") or "/" for item in clean]
        if key == "repos":
            # WHY whole repos only (PEP 0011 §2.1, retired keys): a session's cwd is almost always the repo or worktree
            # root, so ``repo:path`` rules never matched; a session that starts in a subfolder is joined by cwds.
            kept = [item for item in clean if ":" not in item]
            if len(kept) != len(clean):
                rules.problems.append("vibe-sessions.repos entries with a ':<path>' part are retired; use cwds")
            clean = kept
        setattr(rules, key, clean)
    unknown = sorted(set(value) - {key for _by, key in RULE_KINDS})
    if unknown:
        rules.problems.append(f"vibe-sessions keys {unknown} are not branches / cwds / titles / repos; ignored")
    return rules


def _under(cwd: str, prefix: str) -> bool:
    """``cwd`` is ``prefix`` or below it. A prefix with a glob character (``/home/me/vibetracks*``) is a pattern
    for the directory, so every sibling checkout of a repo matches with one rule."""

    if any(ch in prefix for ch in "*?["):
        return fnmatch.fnmatchcase(cwd, prefix) or fnmatch.fnmatchcase(cwd, prefix.rstrip("/") + "/*")
    return cwd == prefix or cwd.startswith(prefix.rstrip("/") + "/")


def _latest(binds: Iterable[Bind], tiers: tuple[str, ...]) -> Bind | None:
    found = [b for b in binds if b.by in tiers]
    return max(found, key=lambda b: b.ts) if found else None


def _best(found: list[tuple[SessionRules, str]], *, prefix_first: bool = False) -> tuple[SessionRules, str] | None:
    """The tie-break of PEP 0011 §2.4: deepest track, then the longest pattern, then the track id."""

    if not found:
        return None
    if prefix_first:
        return min(found, key=lambda pair: (-len(pair[1]), -pair[0].depth, pair[0].track))
    return min(found, key=lambda pair: (-pair[0].depth, -len(pair[1]), pair[0].track))


def match(rules: Iterable[SessionRules], *, branch: str | None = None, cwd: str | None = None,
          title: str | None = None, repo: str | None = None, binds: Iterable[Bind] = (),
          parent: tuple[str, str | None] | None = None, hint: str | None = None,
          known: Iterable[str] | None = None) -> tuple[str | None, dict[str, Any]]:
    """``(track id or None, {"by": one of ORDER or None, "value": what decided it})``.

    ``binds`` are the session's and its ``prev`` chain's; ``parent`` is ``(parent sid, the parent's track)``;
    ``known`` limits binds and hints to tracks that exist (a bind to a vanished track falls through, never sticks).
    """

    rules = list(rules)
    exists = set(known) if known is not None else {r.track for r in rules}
    binds = [b for b in binds if b.track is None or b.track in exists]
    for tiers, by in ((("human", "env"), None), (("agent",), "bind:agent")):
        latest = _latest(binds, tiers)
        if latest is not None and latest.track is not None:
            return latest.track, {"by": by or f"bind:{latest.by}", "value": latest.ts}
    if branch:
        best = _best([(r, p) for r in rules for p in r.branches if fnmatch.fnmatchcase(branch, p)])
        if best:
            return best[0].track, {"by": "branch", "value": best[1]}
    if parent is not None and parent[1] is not None:
        return parent[1], {"by": "parent", "value": parent[0]}
    if cwd:
        best = _best([(r, p) for r in rules for p in r.cwds if _under(cwd, p)], prefix_first=True)
        if best:
            return best[0].track, {"by": "cwd", "value": best[1]}
    if title:
        folded = title.casefold()
        best = _best([(r, n) for r in rules for n in r.titles if n.casefold() in folded])
        if best:
            return best[0].track, {"by": "title", "value": best[1]}
    if repo:
        best = _best([(r, p) for r in rules for p in r.repos if p == repo])
        if best:
            return best[0].track, {"by": "repo", "value": best[1]}
    if hint and hint in exists:
        return hint, {"by": "hint", "value": hint}
    return None, {"by": None, "value": None}
