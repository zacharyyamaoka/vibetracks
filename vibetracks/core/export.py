"""``vt export``: a share's view-only bundle, built by allowlist and scanned for leaks before the first write
(PEP 0011 §4, §6; core build plan step 1, lane G).

    vt export                         every share of every space this machine writes -> <space>/exports/<id>/
    vt export --share me              one share (``<id>`` or ``<space>/<id>``)
    vt export --share public --to DIR write it somewhere else (a preview, a test); the space is left alone
    vt export --dry-run [--json]      compute, copy by allowlist and scan; write nothing, say what would change

**What an export is.** ``vt state``'s own computation, restricted to the share's tracks (so a roll-up counts only
shared tracks, a track's headline or done-when read ``in <sub-track>`` from a track the share leaves out reads
unknown), then *copied by allowlist* into ``exports/<id>/``: ``bundle.json``, ``state.json``, one
``tracks/<id>.json`` per shared track and ``evidence/…`` copies of the producer files the share's evidence level
names. Nothing is stripped from the owner bundle: every field here is put there on purpose, from the table below
(PEP 0011 §4), and a field the table doesn't name never reaches the export.

=================  =====================================================================================
bundle.json        audience share, ``capabilities: {}``, ``as_of`` without machine names
state.json         the shared tracks' summaries only; no generated_on, inputs, other_sessions or problems
destination        goal, due, conditions; no proposals (they carry who)
KPIs, gates        yes, with their precomputed slices; a catalog's ``links`` never
needs              none: dropped · counts: the summary counts · items: ask, question, group, created,
                   recommendation, options, default (media only at evidence ``media``)
sessions           none: dropped, with the timeline entries made from them · counts: the summary counts and
                   worked time · rows: agent, kind, title, branch, model, word, live, as of, join, worked, the sid
                   hashed to ``<agent>:<12 hex>``; never host, machine name, account, cwd or open links
memory, claims     only if included; ``by`` keeps agent and model, never the person's email
evidence           summary: catalog and series · runs: plus runs without ``source`` and ``labels`` · media: plus
                   media and item files
test history       from evidence runs: the history grid without commit authors, failure messages or lane runs,
                   and the ledger of shared tracks without authors; media: both whole (PEP 0012 §6.2)
README, tabs,     only if included (the README by default); the note itself never (its front matter holds join
reports            rules, cwds and paths)
=================  =====================================================================================

**The leak scan runs before the first write** and refuses the whole export if it finds an absolute path (``/home/``,
``/Users/``, a drive letter, ``~/``), an email outside the share's own audience, a machine id or name, a raw session
id, a field outside the table, or a document the strict schemas refuse. WHY before: folder-sync copies every replaced
file to its locked ``_trash/`` for 30 days, so a leaked byte that reached the space can't be recalled (PEP 0011 §4,
"Honest limits"); and the page not drawing a field doesn't stop someone fetching the JSON.

**Writes.** Only the writer host of the share's space writes ``<space>/exports/<id>/`` (one writer per file, §1).
A file is rewritten only when its bytes change, atomically, with LF endings; a file the export no longer holds is
removed (that is what stops the Worker serving it: it reads the manifest, PEP 0011 §4). ``bundle.json`` carries the
compute time, so it is rewritten when anything else changed, and otherwise at most once a minute when only its
``as_of`` moved. WHY: folder-sync re-uploads every changed file and keeps its old version in ``_trash/`` (§3).

Display only, never recompute (Zach, P6): this module writes files a page reads; the page never folds anything.
"""

from __future__ import annotations

import argparse
import copy
import dataclasses
import hashlib
import json
import os
import re
import sys
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable

import yaml

from . import rules, schema
from . import state as vt_state
from .check import HOST_ID, _plain

UTC = timezone.utc
BUNDLE_EVERY = timedelta(seconds=60)
INCLUDE_DEFAULTS = {"sessions": "counts", "needs": "counts", "memory": False, "claims": False, "evidence": "runs",
                    "readme": True, "tabs": False, "reports": False}
EVIDENCE_ORDER = ("summary", "runs", "media")
#: What an evidence copy may be (the same allowlist ``vt serve`` answers refs with, views/refs.py).
COPY_TYPES = {".json", ".jsonl", ".md", ".txt", ".log", ".csv", ".yaml", ".yml", ".html", ".htm", ".svg", ".png",
              ".jpg", ".jpeg", ".webp", ".gif", ".mp4", ".webm", ".pdf"}
TEXT_TYPES = {".json", ".jsonl", ".md", ".txt", ".log", ".csv", ".yaml", ".yml", ".html", ".htm", ".svg"}
#: One evidence file larger than this is left out and said so (a share is a page, not a mirror of a bench's media).
COPY_MAX = 64 * 1024 * 1024
NEUTRAL_NAME = "a machine"
#: The owner bundle's host-local refs (PEP 0011 contract B): never copied, never written into an export.
HOST_LOCAL = "f/local/"


class ExportError(Exception):
    """A share that can't be exported as asked (not the writer, no such share): the message says what to do."""


# ---------------------------------------------------------------- shares (vt-share/1, from the writer host's folder)


@dataclass
class Share:
    space: str
    id: str
    data: dict
    path: Path

    @property
    def key(self) -> str:
        return f"{self.space}/{self.id}"

    def include(self, name: str) -> Any:
        return (self.data.get("include") or {}).get(name, INCLUDE_DEFAULTS[name])

    def evidence_at_least(self, level: str) -> bool:
        return EVIDENCE_ORDER.index(self.include("evidence")) >= EVIDENCE_ORDER.index(level)

    @property
    def audience(self) -> dict:
        return self.data.get("audience") or {}

    @property
    def public(self) -> bool:
        return self.audience.get("public") is True

    @property
    def expired(self) -> str | None:
        return self.data.get("expires") if isinstance(self.data.get("expires"), str) else None

    def allows_email(self, email: str) -> bool:
        """An email inside the share's own audience: listed, or of a listed domain."""

        email = email.lower()
        if email in {e.lower() for e in self.audience.get("emails") or []}:
            return True
        domain = email.rsplit("@", 1)[-1]
        return any(domain == d.lower() or domain.endswith("." + d.lower()) for d in self.audience.get("domains") or [])


def writer_root(space: vt_state.Space, host: str | None) -> Path:
    """Where the writer host's notes, ``space.yaml`` and shares are read (PEP 0011 §1, "Reading")."""

    writer = space.writer or host
    return space.path if writer == host else space.path / "hosts" / str(writer)


def load_shares(ctx: vt_state.Context) -> tuple[list[Share], list[str]]:
    """Every share of every space, from its writer host's ``shares/`` only; an invalid one is reported and skipped."""

    shares, problems = [], []
    check = schema.validator("vt-share-1", "strict")
    for space in ctx.spaces:
        folder = writer_root(space, ctx.host) / "shares"
        for path in sorted(folder.glob("*.yaml")) if folder.is_dir() else []:
            where = f"{space.name}/shares/{path.name}"
            try:
                data = _plain(yaml.safe_load(path.read_text(encoding="utf-8")))
            except (OSError, yaml.YAMLError) as exc:
                problems.append(f"{where}: not YAML ({str(exc).splitlines()[0]}); skipped")
                continue
            errors = check.errors(data) if isinstance(data, dict) else ["not a mapping"]
            if errors:
                problems.append(f"{where}: not a valid vt-share/1 ({errors[0]}); skipped")
                continue
            if data["id"] != path.stem:
                problems.append(f"{where}: id {data['id']!r} must equal the file name; skipped")
                continue
            shares.append(Share(space.name, data["id"], data, path))
    return shares, problems


def find_share(shares: list[Share], name: str) -> Share:
    space, _, sid = name.rpartition("/")
    hits = [s for s in shares if s.id == sid and (not space or s.space == space)]
    if not hits:
        known = ", ".join(s.key for s in shares) or "none"
        raise ExportError(f"no share {name!r} (shares here: {known})")
    if len(hits) > 1:
        raise ExportError(f"share id {sid!r} is in {len(hits)} spaces: name it as <space>/{sid}")
    return hits[0]


# ---------------------------------------------------------------- the owner's computation, restricted


class ShareState(vt_state.State):
    """``vt state``'s fold with the share's tracks as the only ones a track can read or roll up.

    Everything that decides *which* track a session or a record belongs to stays the owner's: sessions are joined
    against every note, so an unshared track's work never falls through to a shared track's catch-all rule. What is
    restricted is what a shared track *reads from other tracks*: its children and roll-up, and a ``vibe-headline`` or
    ``vibe-done-when`` read `` in <track>`` (a track the share leaves out reads unknown, never its number). WHY:
    PEP 0011 §4, "vt export runs the owner's computation restricted to the share's tracks (so roll-ups count only
    shared tracks)".

    Three texts are neutral here because an export may not carry them: an ask's opt-in text (local, §2.3), machine
    names (§4) and an adapter's own problem line (it can name a path).
    """

    def __init__(self, ctx: vt_state.Context, share: Share) -> None:
        super().__init__(ctx)
        self.share = share
        self.visible: set[str] = set()
        self.share_problems: list[str] = []
        self._restrict = False

    # -- which tracks the share holds (resolved once the tree is known)
    def check_tree(self) -> None:
        super().check_tree()
        self.visible, self.share_problems = self.resolve()
        self._restrict = True

    def resolve(self) -> tuple[set[str], list[str]]:
        share, ctx = self.share, self.ctx
        visible: set[str] = set()
        problems: list[str] = []
        named = [t for t in share.data.get("tracks") or [] if isinstance(t, str)]
        for tid in named:
            track = self.tracks.get(tid)
            if track is None:
                problems.append(f"share {share.key}: no track {tid!r}; left out")
                continue
            # WHY: nobody else syncs the home space, so only its shares may name another space's tracks (§4)
            if share.space != ctx.home and track.space != share.space:
                problems.append(f"share {share.key}: {tid!r} is in space {track.space}; a share outside the home space "
                                "names only its own space's tracks; left out")
                continue
            visible.add(tid)
        if share.data.get("subtree") is True:
            # children as they come and go (emails audiences only, the schema's rule); archived ones unless named
            todo = sorted(visible)
            while todo:
                for child in vt_state.State.children(self, todo.pop()):
                    if child in visible:
                        continue
                    if self.tracks[child].data.get("vibe-status") == "archived" and child not in named:
                        continue
                    visible.add(child)
                    todo.append(child)
        return visible, problems

    def children(self, tid: str) -> list[str]:
        kids = super().children(tid)
        return [k for k in kids if k in self.visible] if self._restrict else kids

    def condition(self, cond: str, track: vt_state.Track, computed: dict[str, dict]) -> dict:
        _body, _, other = cond.partition(" in ")
        if other and other not in self.visible:
            return {"cond": left_out(cond), "met": None, "why": "read from a track this share leaves out"}
        return super().condition(cond, track, computed)

    def due_of(self, track: vt_state.Track, conds: list[str], computed: dict[str, dict]) -> str | None:
        return super().due_of(track, [c for c in conds if c.partition(" in ")[2] in ("", *self.visible)], computed)

    def open_asks(self, session: vt_state.Session) -> list[vt_state.Ask]:
        # WHY: ask text is a host's opt-in (--ask-text) and stays on its machines; an export says the ask's label
        return [dataclasses.replace(ask, text=None) for ask in super().open_asks(session)]

    def host_name(self, host: str) -> str:
        return NEUTRAL_NAME

    def not_reporting(self, track: vt_state.Track) -> str | None:
        found = super().not_reporting(track)
        return "an adapter that sees this track's sessions is not reporting" if found else None


def left_out(cond: str) -> str:
    body, _, _other = cond.partition(" in ")
    return f"{body} in a track this share leaves out"


# ---------------------------------------------------------------- the allowlist (PEP 0011 §4), as data

LEAF = None          # a scalar (string, number, bool, null)
ANY = "any"          # any value, nested or not (producer-defined: options, defaults, slice values, targets)


def _summary_spec(share: Share) -> dict:
    sessions = share.include("sessions")
    moving = {"word": LEAF, "last_activity": LEAF, "why": LEAF}
    if sessions != "none":
        moving.update({"worked_s_24h": LEAF, "worked_s_7d": LEAF})
    spec = {
        "id": LEAF, "space": LEAF, "title": LEAF, "parent": LEAF, "children": [LEAF], "status": LEAF, "priority": LEAF,
        "state": {"word": LEAF, "label": LEAF, "rule": LEAF, "why": LEAF}, "health": LEAF,
        "rollup": {"word": LEAF, "counts": {"*": LEAF}, "last_activity": LEAF},
        "answer": {"moving": moving,
                   "improving": {"word": LEAF, "kpi": LEAF, "from": LEAF, "to": LEAF, "window_d": LEAF, "why": LEAF},
                   "waiting": {"count": LEAF, "blocking": LEAF, "live": LEAF, "oldest": LEAF, "why": LEAF}},
        "headline": {"kpi": LEAF, "track": LEAF, "title": LEAF, "value": LEAF, "unit": LEAF, "status": LEAF, "t": LEAF,
                     "delta_7d": LEAF, "direction": LEAF, "target": LEAF, "format": LEAF, "partial": LEAF,
                     "as_of": LEAF},
        "destination": {"status": LEAF, "goal": LEAF, "due": LEAF, "met": LEAF, "of": LEAF},
        "last_producer_write": LEAF, "as_of": LEAF, "detail": LEAF,
        # PEP 0019: the spec's score travels as the headline does (counts and a percent, nothing about who)
        "spec_score": {"*": LEAF},
    }
    if sessions != "none":
        # K-06, K-07: the folded copies' count, and why live is null (machine names are neutral in an export)
        spec["sessions"] = {"live": LEAF, "working": LEAF, "total_7d": LEAF, "copies": LEAF, "why": LEAF}
        spec["rollup"].update({"worked_s_24h": LEAF, "worked_s_7d": LEAF, "live": LEAF})
    if share.include("needs") != "none":
        spec["rollup"]["waiting"] = {"count": LEAF, "blocking": LEAF}
    return spec


def _track_spec(share: Share) -> dict:
    by = {"agent": LEAF, "model": LEAF}
    spec: dict[str, Any] = {
        "schema": LEAF, "id": LEAF, "summary": _summary_spec(share),
        "destination": {"goal": LEAF, "due": LEAF, "conditions": [{"cond": LEAF, "met": LEAF, "why": LEAF}]},
        "kpis": [{"id": LEAF, "title": LEAF, "level": LEAF, "unit": LEAF, "direction": LEAF, "folder": LEAF,
                  "latest": {"t": LEAF, "value": LEAF, "status": LEAF, "n": LEAF, "runs": LEAF, "partial": LEAF,
                             "as_of": LEAF}, "best": LEAF,
                  "change": LEAF, "trend": LEAF, "target": LEAF, "headline_role": LEAF,
                  # how current its producer is (a time and a verdict, no machine or path)
                  "fresh": {"last_write": LEAF, "cadence_s": LEAF, "state": LEAF},
                  "slices": {"*": [{"value": ANY, "kpi_value": LEAF, "n_runs": LEAF}]}, "omitted": LEAF,
                  # VT-076: a lines KPI's lines travel at every evidence level, as its slices do (the chart is them)
                  "lines_by": LEAF, "lines_omitted": LEAF, "group": LEAF,
                  # K-08: the moving slices travel as slices do
                  "moving": {"window_d": LEAF, "omitted": LEAF,
                             "slices": [{"slice": ANY, "facet": LEAF, "value": ANY, "from": LEAF, "to": LEAF,
                                         "change": LEAF, "from_t": LEAF, "to_t": LEAF, "points": LEAF, "model": LEAF}]},
                  "lines": [{"value": LEAF, "latest": {"t": LEAF, "value": LEAF, "status": LEAF, "n": LEAF, "runs": LEAF,
                                                       "partial": LEAF, "as_of": LEAF},
                             "best": LEAF, "change": LEAF, "trend": LEAF, "why": LEAF, "points_omitted": LEAF,
                             "points": [{"t": LEAF, "value": LEAF, "status": LEAF}]}]}],
        "gates": [{"id": LEAF, "title": LEAF, "pass": LEAF, "t": LEAF, "order": LEAF, "due": LEAF, "milestone": LEAF,
                   "lines": [{"value": LEAF, "pass": LEAF, "t": LEAF}], "folder": LEAF,
                   "slices": {"of": LEAF, "fail": [ANY], "fail_omitted": LEAF}}],
        "producers": [{"folder": LEAF, "title": LEAF, "last_write": LEAF, "cadence_s": LEAF, "expect": LEAF,
                       "freshness": LEAF}],
        "timeline": [{"ts": LEAF, "kind": LEAF, "text": LEAF, "ref": LEAF}],
        "spec": {"pass": LEAF, "fail": LEAF, "notrun": LEAF, "notests": LEAF, "sha": LEAF, "branch": LEAF,
                 "t": LEAF, "lane_runs": LEAF,
                 "lane": {"pass": LEAF, "fail": LEAF, "notrun": LEAF, "sha": LEAF, "t": LEAF}},
        "refs": {"kpi": [{"folder": LEAF, "catalog": LEAF, "series": LEAF}]},
        "ledger": [{"repo": LEAF, "branch": LEAF, "commits": [{"sha": LEAF, "title": LEAF, "t": LEAF}],
                    "columns": [{"track": LEAF, "suite": LEAF, "title": LEAF}], "cells": {"*": {"*": LEAF}},
                    "first_bad": {"*": LEAF}, "first_bad_bounded": {"*": LEAF}, "broke_at": {"*": LEAF},
                    "broke_at_bounded": {"*": LEAF}, "fixed_at": {"*": LEAF}}],
        # PEP 0019: the spec, its score and the iterations travel; who added or edited an item, who declared a
        # candidate, and a source that names this host's path do not
        "spec_items": [{"id": LEAF, "statement": LEAF, "description": LEAF, "verb": LEAF, "verify": LEAF, "status": LEAF,
                        "feature": LEAF, "sources": [{"kind": LEAF, "ref": LEAF, "text": LEAF, "auto": LEAF,
                                                      "polarity": LEAF, "title": LEAF}],
                        "tests": [{"id": LEAF, "result": LEAF, "from": LEAF, "sha": LEAF, "t": LEAF}],
                        "kpi": {"id": LEAF, "op": LEAF, "value": LEAF, "low": LEAF, "high": LEAF, "latest": LEAF},
                        "result": LEAF, "why": LEAF, "value": LEAF, "direction": LEAF, "added": LEAF, "lint": [LEAF]}],
        "spec_score": {"*": LEAF},
        "iterations": {"items": [{"id": LEAF, "gen": LEAF, "variant": LEAF, "key": LEAF, "parent": LEAF, "t": LEAF,
                                  "commits": [LEAF], "source": LEAF, "branch": LEAF, "title": LEAF,
                                  "score": {"shall_pct": LEAF, "shall_passing": LEAF, "shall_total": LEAF,
                                            "objective": LEAF, "kpis": {"*": LEAF}, "failing": [LEAF]},
                                  "verdict": LEAF, "why": LEAF, "best_so_far": LEAF}],
                       "best_so_far": [{"id": LEAF, "t": LEAF, "value": LEAF, "holder": LEAF, "shall_pct": LEAF}],
                       "ruler": {"objective": {"kind": LEAF, "title": LEAF, "unit": LEAF, "direction": LEAF, "spec": LEAF,
                                               "terms": [{"id": LEAF, "weight": LEAF, "direction": LEAF}]},
                                 "shall": [LEAF], "should": [LEAF], "hash": LEAF, "frozen_at": LEAF}},
    }
    if share.include("needs") == "items":
        need = {"target": LEAF, "source": LEAF, "ask": LEAF, "question_md": LEAF, "group": LEAF, "created": LEAF,
                "recommendation_md": LEAF, "options": ANY, "default": ANY}
        if share.evidence_at_least("media"):
            need["media"] = [LEAF]
        spec["needs"] = [need]
    if share.include("sessions") == "rows":
        spec["sessions"] = [{"sid": LEAF, "agent": LEAF, "kind": LEAF, "title": LEAF, "branch": LEAF, "model": LEAF,
                             "word": LEAF, "live": LEAF, "as_of": LEAF, "join": {"by": LEAF, "rule": LEAF},
                             "worked_s_24h": LEAF, "worked_s_7d": LEAF, "parent": LEAF}]
    if share.include("sessions") != "none":
        spec["worked_daily"] = [{"date": LEAF, "s": LEAF}]
    if share.include("memory"):
        # track: the shared track an entry is filed on (this one, or a shared one above it: Projector.track's filter)
        spec["memory"] = [{"id": LEAF, "scope": LEAF, "track": LEAF, "kind": LEAF, "text": LEAF, "why": LEAF, "by": by,
                           "ts": LEAF, "evidence": [LEAF], "status": LEAF}]
    if share.include("claims"):
        spec["claims"] = [{"id": LEAF, "kind": LEAF, "text": LEAF, "target": ANY, "verdict": LEAF, "file": LEAF,
                           "by": by, "ts": LEAF, "check": LEAF, "why": LEAF}]
    kpi_ref = spec["refs"]["kpi"][0]
    if share.evidence_at_least("runs"):
        kpi_ref["runs"] = LEAF
        spec["spec"]["history"] = LEAF
    if share.evidence_at_least("media"):
        kpi_ref.update({"media": LEAF, "items": LEAF})
        spec["ledger"][0]["commits"][0]["author"] = LEAF
    if share.include("readme"):
        spec["refs"]["readme"] = LEAF
    if share.include("tabs"):
        spec["refs"]["tabs"] = [{"title": LEAF, "ref": LEAF}]
    if share.include("reports"):
        spec["refs"]["reports"] = [LEAF]
    return spec


def _bundle_spec() -> dict:
    return {"schema": LEAF, "generated_at": LEAF,
            "audience": {"kind": LEAF, "space": LEAF, "share": LEAF, "title": LEAF, "public": LEAF},
            "capabilities": {}, "state": LEAF, "as_of": [{"as_of": LEAF}], "newest_input": {"t": LEAF}}


def outside(value: Any, spec: Any, path: str = "") -> list[str]:
    """Every JSON path in ``value`` the allowlist ``spec`` doesn't name (a nested value where it has a scalar, too)."""

    if spec == ANY:
        return []
    if spec is LEAF:
        return [path or "."] if isinstance(value, (dict, list)) else []
    if isinstance(spec, list):
        if not isinstance(value, list):
            return [] if value is None else [path or "."]
        out = []
        for i, item in enumerate(value):
            out += outside(item, spec[0], f"{path}[{i}]")
        return out
    if isinstance(spec, dict):
        if value is None:
            return []
        if not isinstance(value, dict):
            return [path or "."]
        out = []
        for key, item in value.items():
            sub = spec.get(key, spec.get("*", "missing")) if isinstance(spec, dict) else "missing"
            where = f"{path}.{key}" if path else str(key)
            if sub == "missing":
                out.append(where)
            else:
                out += outside(item, sub, where)
        return out
    return []


# ---------------------------------------------------------------- the projection: owner documents -> export documents


def hash_sid(sid: str, salt: str) -> str:
    """``<agent>:<12 hex>``: stable for one share (an export's bytes change only with its content), unlinkable across
    shares, never the native id."""

    agent = sid.split(":", 1)[0]
    agent = agent if re.fullmatch(r"[a-z0-9][a-z0-9-]*", agent) else "agent"
    digest = hashlib.sha256((salt + "\0" + sid).encode("utf-8")).hexdigest()
    return f"{agent}:{digest[:12]}"


@dataclass
class Copy:
    """One evidence file: where it comes from and how it is transformed on the way."""

    source: Path
    kind: str           # "raw", "catalog", "runs", "history"


@dataclass
class Built:
    """One share's export, in memory: every file it holds, and what was left out (said, never silent)."""

    share: Share
    files: dict[str, bytes] = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)
    findings: list[dict[str, str]] = field(default_factory=list)
    #: what the scan looked for (machine ids and names, raw sids): ``vt publish`` scans its pack's own fields with it
    #: (PEP 0011a), so the owner's computation runs once
    secrets: Secrets | None = None


class Projector:
    def __init__(self, ctx: vt_state.Context, share: Share, st: ShareState, result: dict[str, Any]) -> None:
        self.ctx, self.share, self.st, self.result = ctx, share, st, result
        self.salt = f"vt-share/1 {share.key}"
        self.visible = st.visible
        self.spaces = {s.name: s for s in ctx.spaces}
        self.copies: dict[str, Copy] = {}
        self.holders: dict[tuple[str, str], int] = {}
        self.notes: list[str] = list(st.share_problems)
        self.sids: dict[str, str] = {}
        self.host_local = 0

    # -- refs
    def copied(self, ref: Any) -> str | None:
        """The export path of an owner ref only if the share's levels already copy that file (a timeline entry may
        point at a runs table a ``summary`` share leaves out: then it points at nothing)."""

        if not isinstance(ref, str) or not ref.startswith("f/") or ref.split("/")[1:2] == ["local"]:
            return None
        before = dict(self.copies)
        notes = len(self.notes)
        path = self.evidence(ref)
        if path is not None and path not in before:
            self.copies = before                # it was not part of the export: undo, never add
            del self.notes[notes:]
            return None
        return path

    def evidence(self, ref: Any) -> str | None:
        """An owner ref ``f/<space>/<self|host>/<path>`` as ``evidence/<space>/<path>`` (a peer's copy of the same
        path: ``evidence/<space>.<n>/<path>``, never its machine id). ``f/local/…`` refs stay on their host: None."""

        if not isinstance(ref, str) or not ref.startswith("f/"):
            return None
        parts = ref.split("/")
        if len(parts) < 4 or parts[1] == "local" or parts[1] not in self.spaces:
            return None
        space, owner, rest = parts[1], parts[2], parts[3:]
        if any(p in ("", ".", "..") for p in rest):
            return None
        writer = self.spaces[space].writer or self.ctx.host
        holder = "self" if owner in ("self", self.ctx.host) else owner
        writer_holder = "self" if writer == self.ctx.host else writer
        if (space, holder) not in self.holders:
            # the writer's copy is evidence/<space>/…; each other machine's copy of a path gets the next number
            self.holders[(space, holder)] = 0 if holder == writer_holder else \
                1 + sum(1 for (s, h) in self.holders if s == space and h != writer_holder)
        n = self.holders[(space, holder)]
        root = self.spaces[space].path if holder == "self" else self.spaces[space].path / "hosts" / holder
        source = _inside(root, rest)
        if source is None:
            self.notes.append(f"{'/'.join(rest)}: not a regular file inside space {space}; left out")
            return None
        path = "/".join(["evidence", space if n == 0 else f"{space}.{n}", *rest])
        if Path(path).suffix.lower() not in COPY_TYPES:
            self.notes.append(f"{'/'.join(rest)}: a {Path(path).suffix or 'suffix-less'} file is not a type the page "
                              "shows; left out")
            return None
        # WHY by name, not by caller: a catalog or runs table reached through any ref (a timeline entry, a facet) is
        # still projected (links, source and labels dropped)
        kind = {"kpi_catalog.json": "catalog", "runs_table.jsonl": "runs", "history_grid.json": "history"}.get(rest[-1], "raw")
        self.copies.setdefault(path, Copy(source, kind))
        return path

    def sid(self, sid: str) -> str:
        if sid not in self.sids:
            self.sids[sid] = hash_sid(sid, self.salt)
        return self.sids[sid]

    def scrub_sids(self, text: str) -> str:
        for raw, hashed in sorted(self.sids.items(), key=lambda pair: -len(pair[0])):
            text = text.replace(raw, hashed)
        return text

    # -- documents
    def bundle(self) -> dict:
        owner = self.result["bundle"]
        audience = {"kind": "share", "space": self.share.space, "share": self.share.id}
        if isinstance(self.share.data.get("title"), str):
            audience["title"] = self.share.data["title"]
        audience["public"] = self.share.public
        # WHY no names: a viewer sees "as of 22:45", never which machine computed it (§4)
        out = {"schema": "vt-bundle/1", "generated_at": owner["generated_at"], "audience": audience,
               "capabilities": {}, "state": "state.json",
               "as_of": [{"as_of": entry.get("as_of")} for entry in owner.get("as_of") or []]}
        if isinstance(owner.get("newest_input"), dict):
            # K-12: the newest input's time travels; what it was can name a machine or a host-local folder, so not
            out["newest_input"] = {"t": owner["newest_input"]["t"]}
        return out

    def summary(self, s: dict) -> dict:
        share = self.share
        out = {k: copy.deepcopy(s[k]) for k in ("id", "space", "title", "parent", "children", "status", "priority",
                                                  "state", "health", "rollup", "answer", "headline", "destination",
                                                  "sessions", "last_producer_write", "as_of", "spec_score", "detail")
               if k in s}
        out["parent"] = s.get("parent") if s.get("parent") in self.visible else None
        out["children"] = [c for c in s.get("children") or [] if c in self.visible]
        if share.include("sessions") == "none":
            out.pop("sessions", None)
            moving = s["answer"]["moving"]
            why = moving["why"]
            if moving["word"] == "moving":
                why = "activity in the last 24 h"
            elif moving["word"] == "still":
                why = "no activity in 24 h"
            out["answer"]["moving"] = {"word": moving["word"], "last_activity": moving.get("last_activity"), "why": why}
        if share.include("needs") == "none":
            out["answer"]["waiting"] = {"count": None, "blocking": None, "live": None, "oldest": None,
                                        "why": "needs are not in this share"}
        if isinstance(out.get("rollup"), dict):
            # contract F's subtree fields follow the same include levels as the track's own (sessions, needs)
            if share.include("sessions") == "none":
                for key in ("worked_s_24h", "worked_s_7d", "live"):
                    out["rollup"].pop(key, None)
            if share.include("needs") == "none":
                out["rollup"].pop("waiting", None)
        return out

    def track(self, doc: dict, summary: dict) -> dict:
        share = self.share
        local = {k["folder"] for k in (doc.get("refs") or {}).get("kpi") or [] if k.get("local_only")}
        out: dict[str, Any] = {"schema": "vt-state-track/1", "id": doc["id"], "summary": summary}
        dest = doc.get("destination") or {}
        out["destination"] = {"goal": dest.get("goal"), "due": dest.get("due"),
                              "conditions": [{k: c[k] for k in ("cond", "met", "why") if k in c}
                                             for c in dest.get("conditions") or []]}
        kpis = []
        for kpi in doc.get("kpis") or []:
            row = {k: copy.deepcopy(kpi[k]) for k in ("id", "title", "level", "unit", "direction", "folder", "latest",
                                                       "best", "change", "trend", "target", "headline_role", "slices",
                                                       "omitted", "moving", "lines_by", "lines", "lines_omitted", "group", "fresh")
                   if k in kpi}
            if row.get("folder") in local:
                row.pop("folder")       # a {local} or {repo} folder's label is this host's path
            if isinstance(row.get("latest"), dict):
                row["latest"] = {k: row["latest"][k] for k in ("t", "value", "status", "n", "runs", "partial", "as_of")
                                 if k in row["latest"]}
            if isinstance(row.get("lines"), list):
                row["lines"] = [self.line(line) for line in row["lines"] if isinstance(line, dict)]
            kpis.append(row)
        out["kpis"] = kpis
        # WHY not a {local} or {repo} folder: its label is this host's path, as on the KPI rows above
        producers = [{k: p[k] for k in ("folder", "title", "last_write", "cadence_s", "expect", "freshness") if k in p}
                     for p in doc.get("producers") or [] if p.get("folder") not in local]
        if producers:
            out["producers"] = producers
        out["gates"] = [{k: copy.deepcopy(g[k]) for k in ("id", "title", "pass", "t", "order", "due", "milestone", "lines",
                                                           "folder", "slices")
                         if k in g and not (k == "folder" and g[k] in local)} for g in doc.get("gates") or []]
        sessions = share.include("sessions")
        if sessions == "rows":
            for row in doc.get("sessions") or []:
                self.sid(row["sid"])
            out["sessions"] = [self.session(row) for row in doc.get("sessions") or []]
        if share.include("needs") == "items":
            out["needs"] = [self.need(n) for n in doc.get("needs") or []
                            if n.get("source") != "session" or sessions == "rows"]
        if sessions != "none" and "worked_daily" in doc:
            out["worked_daily"] = [{"date": d["date"], "s": d["s"]} for d in doc["worked_daily"]]
        refs = self.refs(doc.get("refs") or {})          # first: the timeline points only at what these copy
        out["timeline"] = self.timeline(doc.get("timeline") or [])
        top = self.st.top(doc["id"])
        if share.include("memory"):
            # an entry filed on a track above this one travels only when that track is shared too (an old bundle's
            # deprecated scope names no track: its top-level track's, as it was then); its own always does
            out["memory"] = [self.memory(m) for m in doc.get("memory") or []
                             if m.get("scope") == "track" or m.get("track", top) in self.visible]
        if share.include("claims"):
            out["claims"] = [self.claim(c) for c in doc.get("claims") or []]
        spec = doc.get("spec")
        # contract C: the counts and the lane summary travel; the failing tests' names and the tree ref don't (v1)
        out["spec"] = ({k: copy.deepcopy(spec[k]) for k in ("pass", "fail", "notrun", "notests", "sha", "branch", "t",
                                                           "lane_runs", "lane") if k in spec}
                       if isinstance(spec, dict) else None)
        # PEP 0012 §6.2: the test history travels from evidence "runs" (the grid, copied with its author, message and
        # lane runs dropped below "media", the level that carries run details); the ledger shows only shared tracks
        history = self.evidence(spec.get("history")) if isinstance(spec, dict) and share.evidence_at_least("runs") \
            else None
        if history:
            out["spec"]["history"] = history
        ledger = [self.ledger(block) for block in doc.get("ledger") or []]
        if any(block["columns"] for block in ledger):
            out["ledger"] = [block for block in ledger if block["columns"]]
        if doc.get("spec_items"):
            out["spec_items"] = [self.spec_item(item) for item in doc["spec_items"]]
            out["spec_score"] = copy.deepcopy(doc.get("spec_score"))
        if isinstance(doc.get("iterations"), dict):
            block = copy.deepcopy(doc["iterations"])
            for item in block.get("items") or []:
                item.pop("by", None)
            out["iterations"] = block
        out["refs"] = refs
        return out

    @staticmethod
    def spec_item(item: dict) -> dict:
        """One spec item, by allowlist (PEP 0019): its words, verification and result; never who added or edited it,
        and a source's ref only when it is not a path on this host (a vault note on disk, a report under /home)."""

        out = {k: copy.deepcopy(item[k]) for k in ("id", "statement", "description", "verb", "verify", "status",
                                                    "feature", "sources", "tests", "kpi", "result", "why", "value",
                                                    "direction", "added", "lint") if k in item}
        sources = []
        for source in out.get("sources") or []:
            kept = {k: v for k, v in source.items() if k in ("kind", "ref", "text", "auto", "polarity", "title")}
            ref = str(kept.get("ref") or "")
            if _host_local(ref) or ref.startswith(("/", "~")) or re.match(r"^[A-Za-z]:[\\/]", ref) \
                    or "/home/" in ref or "/Users/" in ref:
                kept.pop("ref", None)
            if kept.get("kind") != "quote" and "ref" not in kept:
                kept["ref"] = "(a file on the owner's machine)"
            sources.append(kept)
        out["sources"] = sources
        return out

    def ledger(self, block: dict) -> dict:
        """One repo's commit ledger (PEP 0012 §3), by allowlist: the columns of shared tracks only, a commit's author only
        when the share includes run details (evidence ``media``, §6.2)."""

        keep = {f"{c['track']}/{c['suite']}" for c in block.get("columns") or [] if c.get("track") in self.visible}
        fields = ("sha", "title", "t", "author") if self.share.evidence_at_least("media") else ("sha", "title", "t")
        cells = {sha: {k: v for k, v in row.items() if k in keep} for sha, row in (block.get("cells") or {}).items()}
        return {"repo": block.get("repo"), "branch": block.get("branch"),
                "commits": [{k: c.get(k) for k in fields} for c in block.get("commits") or []],
                "columns": [dict(c) for c in block.get("columns") or [] if f"{c['track']}/{c['suite']}" in keep],
                "cells": {sha: row for sha, row in cells.items() if row},
                **{name: {k: v for k, v in (block.get(name) or {}).items() if k in keep}
                   for name in ("first_bad", "first_bad_bounded", "broke_at", "broke_at_bounded", "fixed_at")}}

    @staticmethod
    def line(line: dict) -> dict:
        """One line of a lines KPI (VT-076), by allowlist: its value, what was computed from its points, the points."""

        out = {k: copy.deepcopy(line[k]) for k in ("value", "latest", "best", "change", "trend", "why", "points",
                                                   "points_omitted") if k in line}
        if isinstance(out.get("latest"), dict):
            out["latest"] = {k: out["latest"][k] for k in ("t", "value", "status", "n", "runs", "partial", "as_of")
                             if k in out["latest"]}
        if isinstance(out.get("points"), list):
            out["points"] = [{k: p[k] for k in ("t", "value", "status") if k in p} for p in out["points"]
                             if isinstance(p, dict)]
        return out

    def session(self, row: dict) -> dict:
        join = dict(row.get("join") or {})
        rule = join.get("rule")
        if join.get("by") == "cwd":
            rule = None                     # a cwd rule is this machine's path
        elif join.get("by") == "parent" and isinstance(rule, str):
            rule = self.sid(rule)
        out = {"sid": self.sid(row["sid"]), "agent": row.get("agent")}
        for key in ("kind", "title", "branch", "model", "word", "live", "as_of"):
            if key in row:
                out[key] = row[key]
        out["join"] = {"by": join.get("by"), "rule": rule}
        for key in ("worked_s_24h", "worked_s_7d"):
            if key in row:
                out[key] = row[key]
        if "parent" in row:
            # contract F: the parent sid, hashed like every sid an export carries (never the native id)
            out["parent"] = self.sid(row["parent"]) if isinstance(row["parent"], str) else None
        return out

    def need(self, n: dict) -> dict:
        target = n["target"]
        if n.get("source") == "session" and target.startswith("ask:"):
            # the agent's own ids (the session's, the ask's tool-use id) are hashed: an export names neither
            sid, _, ask = target[4:].partition("#")
            target = f"ask:{self.sid(sid)}#{hashlib.sha256((self.salt + chr(0) + ask).encode('utf-8')).hexdigest()[:12]}"
        out = {"target": target, "source": n.get("source"), "ask": n.get("ask"), "question_md": n.get("question_md"),
               "group": n.get("group"), "created": n.get("created"), "recommendation_md": n.get("recommendation_md"),
               "options": copy.deepcopy(n.get("options") or []), "default": copy.deepcopy(n.get("default"))}
        if self.share.evidence_at_least("media"):
            out["media"] = [m for m in (self.evidence(r) for r in n.get("media") or []) if m]
        return out

    def by(self, by: dict) -> dict:
        # WHY: "by keeps agent and model, never the person's email" (§4); nor the sid, account or via
        return {k: by[k] for k in ("agent", "model") if isinstance((by or {}).get(k), str)}

    def memory(self, m: dict) -> dict:
        evidence = []
        for cite in m.get("evidence") or []:
            kind, _, rest = cite.partition(":")
            if kind in ("file", "url"):
                continue                    # a path or a link of the owner's
            evidence.append(f"session:{self.sid(rest)}" if kind == "session" else cite)
        out = {"id": m["id"], "scope": m["scope"], "kind": m["kind"], "text": m["text"], "why": m.get("why"),
               "by": self.by(m.get("by")), "ts": m["ts"], "evidence": evidence, "status": m["status"]}
        if isinstance(m.get("track"), str):
            out = {**{k: out[k] for k in ("id", "scope")}, "track": m["track"],
                   **{k: v for k, v in out.items() if k not in ("id", "scope")}}
        return out

    def claim(self, c: dict) -> dict:
        # the audit file is the owner's (a tracks/ file, not producer evidence): left out, its verdict kept
        return {"id": c["id"], "kind": c["kind"], "text": c["text"], "target": copy.deepcopy(c.get("target")),
                "verdict": c.get("verdict"), "file": None, "by": self.by(c.get("by")), "ts": c["ts"],
                "check": c["check"], "why": c.get("why")}

    def timeline(self, entries: list[dict]) -> list[dict]:
        share = self.share
        keep = {"kpi", "gate"}
        if share.include("sessions") == "rows":
            keep.add("session")
        if share.include("needs") == "items":
            keep.add("need")
        if share.include("claims"):
            keep.add("claim")
        if share.include("memory"):
            keep.add("memory")
        out = []
        for entry in entries:
            if entry.get("kind") not in keep:
                continue                    # proposals, edits, answers, acks: what was said, and by whom
            row = {"ts": entry["ts"], "kind": entry["kind"], "text": self.scrub_sids(entry["text"])}
            ref = self.copied(entry.get("ref"))
            if ref:
                row["ref"] = ref
            out.append(row)
        return out

    def refs(self, refs: dict) -> dict:
        share = self.share
        out: dict[str, Any] = {"kpi": []}
        # WHY counted and said (contract B): a host-local folder, readme, tab or report exists on its machine only and
        # never reaches an export, but the person preparing the share should know what the viewer won't see
        self.host_local += sum(1 for f in refs.get("kpi") or [] if f.get("local_only"))
        self.host_local += sum(1 for r in [refs.get("readme"), *[t.get("ref") for t in refs.get("tabs") or []],
                                            *(refs.get("reports") or [])] if _host_local(r))
        for folder in refs.get("kpi") or []:
            if folder.get("local_only"):
                continue
            row = {"folder": folder["folder"]}
            catalog = self.evidence(folder.get("catalog"))
            if catalog:
                row["catalog"] = catalog
                self.facets(folder.get("catalog"))
            series = self.evidence(folder.get("series"))
            if series:
                row["series"] = series
            if share.evidence_at_least("runs"):
                runs = self.evidence(folder.get("runs"))
                if runs:
                    row["runs"] = runs
                    if share.evidence_at_least("media"):
                        self.run_files(folder.get("runs"))
            out["kpi"].append(row)
        if share.include("readme") and refs.get("readme"):
            readme = self.evidence(refs["readme"])
            if readme:
                out["readme"] = readme
        if share.include("tabs"):
            tabs = [{"title": t["title"], "ref": self.evidence(t["ref"])} for t in refs.get("tabs") or []]
            out["tabs"] = [t for t in tabs if t["ref"]]
        if share.include("reports"):
            out["reports"] = [r for r in (self.evidence(r) for r in refs.get("reports") or []) if r]
        return out

    def _sibling(self, ref: str, rel: str) -> str | None:
        """A path written relative to a producer file (a facet catalog, a run's media) as an owner ref."""

        if not isinstance(rel, str) or not rel or rel.startswith(("/", "~")) or "\\" in rel or re.match(r"^[A-Za-z]:", rel):
            return None
        base = ref.rsplit("/", 1)[0]
        parts = []
        for part in f"{base}/{rel}".split("/"):
            if part in ("", "."):
                continue
            if part == "..":
                if len(parts) <= 3:
                    return None
                parts.pop()
                continue
            parts.append(part)
        return "/".join(parts)

    def facets(self, catalog_ref: str | None) -> None:
        """The facet catalogs a KPI catalog names (``facet_catalogs``): catalog data, copied with it; their images
        and pages only at evidence ``media``."""

        source = self._source(catalog_ref)
        catalog = _read_json(source) if source else None
        for rel in ((catalog or {}).get("facet_catalogs") or {}).values():
            ref = self._sibling(catalog_ref, rel)
            target = self.evidence(ref) if ref else None
            if target and self.share.evidence_at_least("media"):
                facet = _read_json(self.copies[target].source) or {}
                for entry in facet.get("entries") or []:
                    for key in ("image", "page"):
                        sub = self._sibling(ref, entry.get(key)) if isinstance(entry, dict) else None
                        if sub:
                            self.evidence(sub)

    def run_files(self, runs_ref: str | None) -> None:
        source = self._source(runs_ref)
        for line in _jsonl(source) if source else []:
            paths = [m.get("path") for m in line.get("media") or [] if isinstance(m, dict)]
            if isinstance(line.get("items"), dict):
                paths.append(line["items"].get("path"))
            for rel in paths:
                ref = self._sibling(runs_ref, rel) if isinstance(rel, str) else None
                if ref:
                    self.evidence(ref)

    def _source(self, ref: str | None) -> Path | None:
        target = self.evidence(ref) if ref else None
        return self.copies[target].source if target else None

    # -- the files
    def build(self) -> Built:
        built = Built(self.share)
        summaries = {s["id"]: s for s in self.result["state"]["tracks"]}
        order = [s["id"] for s in self.result["state"]["tracks"] if s["id"] in self.visible]
        projected = {tid: self.summary(summaries[tid]) for tid in order}
        tracks = {tid: self.track(self.result["tracks"][tid], projected[tid]) for tid in order}
        built.files["bundle.json"] = vt_state.dumps_doc(self.bundle()).encode("utf-8")
        built.files["state.json"] = vt_state.dumps_doc({"schema": "vt-state/1",
                                                        "tracks": list(projected.values())}).encode("utf-8")
        for tid, doc in tracks.items():
            built.files[f"tracks/{tid}.json"] = vt_state.dumps_doc(doc).encode("utf-8")
        for path, item in sorted(self.copies.items()):
            data = self.copy_bytes(path, item)
            if data is not None:
                built.files[path] = data
        if self.host_local:
            machine = self.ctx.host_name or (self.ctx.host or "this machine")[:8]
            self.notes.append(f"{self.host_local} host-local ref{'s' if self.host_local != 1 else ''} left out "
                              f"(on {machine} only)")
        built.notes = self.notes
        return built

    def copy_bytes(self, path: str, item: Copy) -> bytes | None:
        try:
            size = item.source.stat().st_size
        except OSError:
            self.notes.append(f"{path}: unreadable; left out")
            return None
        if size > COPY_MAX:
            self.notes.append(f"{path}: {size // (1024 * 1024)} MB, over the {COPY_MAX // (1024 * 1024)} MB an evidence "
                              "file may be; left out")
            return None
        data = item.source.read_bytes()
        if item.kind == "catalog":
            catalog = _loads(data)
            if not isinstance(catalog, dict):
                return data                 # the scan refuses what isn't JSON
            catalog.pop("links", None)      # deep links into the producer's own viewer: owner only (§4)
            catalog.pop("media_roots", None)  # where the producer host keeps its media: that host's paths
            for entry in [*(catalog.get("kpis") or []), *(catalog.get("gates") or [])]:
                if isinstance(entry, dict):
                    entry.pop("links", None)
            return (json.dumps(catalog, indent=1, ensure_ascii=False) + "\n").encode("utf-8")
        if item.kind == "runs":
            lines = []
            media = self.share.evidence_at_least("media")
            for body in data.decode("utf-8", errors="replace").split("\n"):
                line = _loads(body.encode("utf-8")) if body.strip() else None
                if not isinstance(line, dict):
                    continue                # a torn or bad line: every reader skips it, so does the copy
                line.pop("source", None)
                line.pop("labels", None)
                if not media:
                    # the files they name are copied only at evidence "media"; a path to nothing is left out
                    line.pop("media", None)
                    line.pop("items", None)
                lines.append(json.dumps(line, ensure_ascii=False))
            return ("\n".join(lines) + ("\n" if lines else "")).encode("utf-8")
        if item.kind == "history":
            grid = _loads(data)
            if not isinstance(grid, dict) or self.share.evidence_at_least("media"):
                return data                 # the scan refuses what isn't JSON; "media" carries the run details
            # PEP 0012 §6.2: who made a commit, a test's failure message and the lane runs are run details
            for commit in grid.get("commits") or []:
                if isinstance(commit, dict):
                    commit.pop("author", None)
            for test in grid.get("tests") or []:
                if isinstance(test, dict):
                    test.pop("message", None)
            grid["lane_runs"] = []
            return (json.dumps(grid, indent=1, ensure_ascii=False) + "\n").encode("utf-8")
        return data


def _host_local(ref: Any) -> bool:
    return isinstance(ref, str) and ref.startswith(HOST_LOCAL)


def _inside(root: Path, parts: list[str]) -> Path | None:
    base = os.path.realpath(root)
    try:
        target = os.path.realpath(os.path.join(base, *parts), strict=True)
    except OSError:
        return None
    if os.path.commonpath([base, target]) != base or not os.path.isfile(target):
        return None
    return Path(target)


def _loads(data: bytes) -> Any:
    try:
        return json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        return None


def _read_json(path: Path) -> Any:
    try:
        return _loads(path.read_bytes())
    except OSError:
        return None


def _jsonl(path: Path) -> list[dict]:
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []
    out = []
    for body in text.split("\n"):
        line = _loads(body.encode("utf-8")) if body.strip() else None
        if isinstance(line, dict):
            out.append(line)
    return out


# ---------------------------------------------------------------- the leak scan (before the first write)

PATH_START = r"(?:(?<=[\s\"'(\[{=,<>`|:;])|^)"
ABSOLUTE = re.compile(PATH_START + r"(?:/(?:home|Users|root)/|~/|[A-Za-z]:(?:\\\\|\\|/)|file://)", re.M)
EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}")
#: ``logo@2x.png`` is a file name, not an email
FILE_TLDS = {"png", "jpg", "jpeg", "gif", "svg", "webp", "js", "mjs", "css", "html", "htm", "json", "jsonl", "md",
             "txt", "pdf", "mp4", "webm", "wasm", "py", "ts"}


@dataclass
class Secrets:
    """What this host knows an export must never carry: machine ids and names, raw sids and native ids."""

    hosts: set[str] = field(default_factory=set)
    names: set[str] = field(default_factory=set)
    sids: set[str] = field(default_factory=set)


def secrets_of(ctx: vt_state.Context, st: vt_state.State) -> Secrets:
    found = Secrets()
    found.hosts |= {h for h in [ctx.host, *ctx.hosts, *(s.writer for s in ctx.spaces)] if h}
    found.hosts |= {h for _s, h in st.reader.inputs} | set(st.reader.lives)
    found.names |= {n for n in [ctx.host_name, *ctx.hosts.values()] if n}
    found.names |= {live.get("host_name") for live in st.reader.lives.values() if live.get("host_name")}
    for space in ctx.spaces:
        try:
            data = yaml.safe_load((writer_root(space, ctx.host) / "space.yaml").read_text(encoding="utf-8"))
        except (OSError, yaml.YAMLError):
            data = None
        if isinstance(data, dict):
            found.hosts |= {h for h in data.get("owner_hosts") or [] if isinstance(h, str)}
    for event in st.reader.events:
        sid = event.get("sid")
        if isinstance(sid, str):
            found.sids.add(sid)
            native = sid.split(":", 1)[-1]
            for part in native.split("/"):
                if len(part) >= 8:
                    found.sids.add(part)
    found.names.discard(NEUTRAL_NAME)
    return found


def _excerpt(text: str, start: int, end: int) -> str:
    left, right = max(0, start - 24), min(len(text), end + 24)
    return text[left:right].replace("\n", " ")


def scan(built: Built, secrets: Secrets) -> list[dict[str, str]]:
    """Every reason this export may not be written: absolute paths, emails outside the audience, machine ids and
    names, raw sids, fields outside the allowlist, documents the strict schemas refuse, and a dropped field the
    projection should never have copied (catalog links, a run's source or labels)."""

    share = built.share
    findings: list[dict[str, str]] = []

    def add(path: str, kind: str, what: str) -> None:
        findings.append({"file": path, "kind": kind, "what": what})

    specs = {"bundle.json": ("vt-bundle-1", _bundle_spec()),
             "state.json": ("vt-state-1", {"schema": LEAF, "tracks": [_summary_spec(share)]})}
    names = [re.compile(rf"(?<![\w-]){re.escape(n)}(?![\w-])") for n in sorted(secrets.names) if len(n) >= 2]
    for path, data in built.files.items():
        suffix = Path(path).suffix.lower()
        if path in specs or (path.startswith("tracks/") and path.count("/") == 1):
            name, spec = specs.get(path, ("vt-state-track-1", _track_spec(share)))
            doc = _loads(data)
            for where in outside(doc, spec):
                add(path, "field outside the allowlist", where)
            for error in schema.validator(name, "strict").errors(doc)[:8]:
                add(path, "refused by the strict schema", str(error))
        elif path.endswith("/kpi_catalog.json"):
            doc = _loads(data)
            if not isinstance(doc, dict):
                add(path, "not JSON", "a catalog copy must be JSON")
            else:
                if "links" in doc or any(isinstance(e, dict) and "links" in e for e in doc.get("kpis") or []):
                    add(path, "field outside the allowlist", "links (a producer viewer's deep links)")
                for error in schema.validator("vt-kpi-catalog-1", "read").errors(doc)[:4]:
                    add(path, "refused by the schema", str(error))
        elif path.endswith("/history_grid.json"):
            doc = _loads(data)
            if not isinstance(doc, dict):
                add(path, "not JSON", "a history grid copy must be JSON")
            else:
                if not share.evidence_at_least("media"):
                    has = lambda rows, key: any(isinstance(r, dict) and key in r for r in rows or [])  # noqa: E731
                    dropped = [k for k, rows in (("author", doc.get("commits")), ("message", doc.get("tests")))
                               if has(rows, k)] + (["lane_runs"] if doc.get("lane_runs") else [])
                    for key in dropped:
                        add(path, "field outside the allowlist", f"{key} (run details, PEP 0012 §6.2)")
                for error in schema.validator("vt-spec-history-grid-1", "read").errors(doc)[:4]:
                    add(path, "refused by the schema", str(error))
        elif path.endswith("/runs_table.jsonl"):
            for i, body in enumerate(data.decode("utf-8", errors="replace").splitlines()):
                line = _loads(body.encode("utf-8"))
                if isinstance(line, dict):
                    dropped = [k for k in ("source", "labels") if k in line]
                    if not share.evidence_at_least("media"):
                        dropped += [k for k in ("media", "items") if k in line]
                    for key in dropped:
                        add(path, "field outside the allowlist", f"line {i + 1}: {key}")
        if suffix not in TEXT_TYPES:
            continue
        text = data.decode("utf-8", errors="replace")
        for match in ABSOLUTE.finditer(text):
            add(path, "absolute path", _excerpt(text, match.start(), match.end()))
        found = text.find(HOST_LOCAL)
        if found >= 0:
            # a host-local ref names a folder on one machine; an export never carries one (contract B)
            add(path, "host-local ref", _excerpt(text, found, found + len(HOST_LOCAL) + 16))
        for match in EMAIL.finditer(text):
            if match.group(0).rsplit(".", 1)[-1].lower() in FILE_TLDS:
                continue
            if not share.allows_email(match.group(0)):
                add(path, "email outside the audience", match.group(0))
        for host in secrets.hosts:
            if host in text:
                add(path, "machine id", host)
        for pattern in names:
            match = pattern.search(text)
            if match:
                add(path, "machine name", _excerpt(text, match.start(), match.end()))
        for sid in secrets.sids:
            if sid in text:
                add(path, "raw session id", sid)
    # one line per (file, kind, what): a sid on every line of a file is one finding
    unique = {(f["file"], f["kind"], f["what"]): f for f in findings}
    return list(unique.values())


# ---------------------------------------------------------------- one pass


def build(ctx: vt_state.Context, share: Share) -> Built:
    """The share's export in memory, scanned: ``built.findings`` empty means it may be written."""

    st = ShareState(ctx, share)
    result = st.compute()
    built = Projector(ctx, share, st, result).build()
    built.secrets = secrets_of(ctx, st)
    built.findings = scan(built, built.secrets)
    return built


def export_dir(ctx: vt_state.Context, share: Share) -> Path:
    space = next(s for s in ctx.spaces if s.name == share.space)
    return space.path / "exports" / share.id


def is_writer(ctx: vt_state.Context, share: Share) -> bool:
    space = next(s for s in ctx.spaces if s.name == share.space)
    return (space.writer or ctx.host) == ctx.host


def _changed_rest(old: bytes, new: bytes) -> tuple[bool, datetime | None]:
    """(bundle.json differs in more than generated_at, the old generated_at)."""

    before, after = _loads(old), _loads(new)
    if not isinstance(before, dict) or not isinstance(after, dict):
        return True, None
    then = before.pop("generated_at", None)
    after.pop("generated_at", None)
    try:
        when = rules.parse_ts(then).astimezone(UTC) if isinstance(then, str) else None
    except ValueError:
        when = None
    return before != after, when


def write(built: Built, out: Path, now: datetime, dry_run: bool = False) -> dict[str, list[str]]:
    """Writes ``built`` into ``out``: changed files only, atomically; files it no longer holds removed. Never called
    with findings (the caller refuses first). Returns what was (or, dry, would be) written and removed."""

    assert not built.findings, "an export with findings is never written"
    written, kept = [], []
    stale = sorted(p.relative_to(out).as_posix() for p in out.rglob("*")
                   if p.is_file() and not p.name.startswith(".")) if out.is_dir() else []
    removed = [rel for rel in stale if rel not in built.files]
    others_changed = bool(removed)
    for rel, data in sorted(built.files.items(), key=lambda pair: pair[0] == "bundle.json"):   # bundle.json last
        path = out / rel
        old = path.read_bytes() if path.is_file() else None
        if old == data:
            kept.append(rel)
            continue
        if rel == "bundle.json" and old is not None and not others_changed:
            differs, then = _changed_rest(old, data)
            if not differs or (then is not None and now - then < BUNDLE_EVERY):
                # WHY: nothing but the compute time changed, or only as_of moved within the minute (§3: an export's
                # bundle.json at most once a minute)
                kept.append(rel)
                continue
        if rel != "bundle.json":
            others_changed = True
        written.append(rel)
        if not dry_run:
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_name(f".{path.name}.tmp")
            tmp.write_bytes(data)
            os.replace(tmp, path)
    if out.is_dir() and not dry_run:
        for rel in removed:
            (out / rel).unlink()
        if not dry_run:
            for folder in sorted((p for p in out.rglob("*") if p.is_dir()), key=lambda p: -len(p.parts)):
                try:
                    folder.rmdir()
                except OSError:
                    pass
    return {"written": written, "removed": removed, "kept": kept}


def run(ctx: vt_state.Context, names: list[str] | None = None, to: Path | None = None,
        dry_run: bool = False) -> list[dict[str, Any]]:
    """Every share asked for (all of this machine's when ``names`` is empty), each built, scanned and written."""

    shares, problems = load_shares(ctx)
    chosen = [find_share(shares, n) for n in names] if names else [s for s in shares if is_writer(ctx, s)]
    rows: list[dict[str, Any]] = [{"share": None, "status": "problem", "text": p} for p in problems]
    today = ctx.now.astimezone(UTC).date().isoformat()
    for share in chosen:
        row: dict[str, Any] = {"share": share.key}
        if share.expired and share.expired < today:
            row.update(status="expired", text=f"expired on {share.expired}: not exported; revoke it by removing its "
                       "Access app (vt share apply says how)")
            rows.append(row)
            continue
        if to is None and not is_writer(ctx, share):
            row.update(status="refused", text=f"this machine is not the writer of space {share.space}: exports are "
                       "the writer host's (vt space set-writer), or pass --to DIR")
            rows.append(row)
            continue
        built = build(ctx, share)
        out = (to / share.space / share.id if len(chosen) > 1 else to) if to is not None else export_dir(ctx, share)
        row.update(to=str(out), files=len(built.files), bytes=sum(len(d) for d in built.files.values()),
                   notes=built.notes)
        if built.findings:
            row.update(status="refused", findings=built.findings,
                       text=f"the leak scan found {len(built.findings)} problem(s); nothing was written")
        else:
            row.update(status="dry run" if dry_run else "done", **write(built, out, ctx.now.astimezone(UTC), dry_run))
        rows.append(row)
    return rows


def tick(*, config: Any = None, now: datetime | None = None) -> dict[str, Any]:
    """``vt tick``'s seam (core/service.py): every share this machine writes, at the minute cadence the service
    keeps. Raises nothing for a refused share: its row says why."""

    ctx = vt_state.load_context(getattr(config, "path", None), now)
    rows = run(ctx)
    return {"shares": [{k: r.get(k) for k in ("share", "status", "text") if r.get(k) is not None}
                       | {"written": len(r.get("written") or []), "removed": len(r.get("removed") or [])} for r in rows]}


def preview(ctx: vt_state.Context, name: str, out: Path) -> tuple[Share, dict[str, Any]]:
    """``vt serve --as <share>``: exactly that export, built into ``out`` (local, never synced), scanned the same."""

    shares, _problems = load_shares(ctx)
    share = find_share(shares, name)
    built = build(ctx, share)
    if built.findings:
        return share, {"status": "refused", "findings": built.findings, "notes": built.notes}
    return share, {"status": "done", "notes": built.notes, **write(built, out, ctx.now.astimezone(UTC))}


# ---------------------------------------------------------------- the command


def say(row: dict[str, Any]) -> str:
    head = f"vt export {row['share'] or ''}".rstrip()
    if row["status"] in ("done", "dry run"):
        verb = "would write" if row["status"] == "dry run" else "wrote"
        text = (f"{head}: {row['files']} files ({row['bytes'] / 1024:.0f} KB) -> {row['to']} · {verb} "
                f"{len(row['written'])}, removed {len(row['removed'])}, unchanged {len(row['kept'])}")
    else:
        text = f"{head}: {row['status']} · {row.get('text', '')}"
    lines = [text]
    for finding in row.get("findings") or []:
        lines.append(f"  {finding['file']}: {finding['kind']}: {finding['what'][:120]}")
    for note in row.get("notes") or []:
        lines.append(f"  note: {note}")
    return "\n".join(lines)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="vt export", description="Write each share's view-only bundle (PEP 0011 §4).")
    parser.add_argument("--share", action="append", default=[], metavar="ID", help="a share id or <space>/<id> "
                        "(default: every share of every space this machine writes)")
    parser.add_argument("--to", type=Path, help="write here instead of <space>/exports/<id>/ (one share: DIR itself; "
                        "several: DIR/<space>/<id>)")
    parser.add_argument("--dry-run", action="store_true", help="compute, copy by allowlist and scan; write nothing")
    parser.add_argument("--json", action="store_true", help="one JSON document on stdout")
    parser.add_argument("--config", type=Path, help="config.toml (default: $VT_HOME or ~/.vibetracks)")
    parser.add_argument("--now", help="compute as of this RFC 3339 time (tests, replays)")
    parser.add_argument("--host-id", help="this machine's id (default: ~/.folder-sync/host.json)")
    return parser


def context(config: Path | None, now: str | None, host_id: str | None) -> vt_state.Context:
    """``vt state``'s context, with ``--now`` and ``--host-id`` (as ``vt serve`` takes it) applied."""

    ctx = vt_state.load_context(config, rules.parse_ts(now).astimezone(UTC) if now else None)
    if host_id:
        if not HOST_ID.match(host_id):
            raise SystemExit(f"--host-id must be a host id (a lowercase UUID v4), not {host_id!r}")
        if host_id != ctx.host:
            ctx.host, ctx.host_name = host_id, ctx.hosts.get(host_id)
    return ctx


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    ctx = context(args.config, args.now, args.host_id)
    if ctx.host is None:
        print("vt export: no machine id (~/.folder-sync/host.json); run vt init", file=sys.stderr)
        return 2
    try:
        rows = run(ctx, args.share, args.to.expanduser().resolve() if args.to else None, args.dry_run)
    except ExportError as exc:
        print(f"vt export: {exc}", file=sys.stderr)
        return 1
    if args.json:
        sys.stdout.write(json.dumps({"exports": rows}, indent=1, ensure_ascii=False) + "\n")
    else:
        for row in rows:
            print(say(row), file=sys.stderr if row["status"] not in ("done", "dry run") else sys.stdout)
        if not rows:
            print("vt export: no shares on this machine (a share is <space>/shares/<id>.yaml on its writer host)")
    return 1 if any(r["status"] in ("refused", "problem") for r in rows) else 0


if __name__ == "__main__":
    raise SystemExit(main())
