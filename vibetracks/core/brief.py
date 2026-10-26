"""``vt brief [<track>] [--full] [--json] [--feature VT-0xx]``: where a track stands, for the agent about to work on it.

"The agent is the engine, Vibe Tracks is the driver, and the human sets the destination" (Zach, Oct 20; PEP 0011 §5).
The agent reads one command and writes small, attributed lines; Vibe Tracks computes the position; the person owns
the destination. The brief is a **pure render of the track's computed state** (``tracks/<id>.json``, PEP 0011 §2.6),
which already carries the memory of every track above it first, in seven sections, in this order:

1. **Destination**: the goal, each done-when condition (met, unmet or unknown), the due date, open proposals; when
   none is set, "unset — ask <owner>".
2. **Position**: the state word and its why; moving, improving and waiting; each L0 and L1 KPI against its target;
   gates in order; tests; open needs and asks; what was claimed (checked, never trusted).
3. **Next leg**: the failing gate with the lowest order, else the first failing test, else the first unmet condition.
4. **Rules of the road**: the memory of the tracks above it first (top-level first), then its own (conventions,
   gotchas, decisions), newest first.
5. **Dead ends.**
6. **How to verify**: ``vt spec run <track>`` when the note declares ``vibe-spec``, and ``vt check``.
7. **How to report**: ``vt claim``, ``vt remember``; note changes go through ``vt set``, as proposals.

About 80 lines by default, with "N more → --full" past the budget. Deterministic (ages are measured from the state's
compute time, never the wall clock), so it is tested against a stored copy. Agents pull it; Vibe Tracks never pushes
it. It always prints, even in a read-only sandbox: the state is read from the owner bundle when the service keeps it
fresh, else computed in memory, and nothing is written except the best-effort bind below.

**The bind.** Run inside an agent session, ``vt brief <track>`` spools a ``bind`` event (by ``agent``) joining the
session to the track (PEP 0011 §2.4, rule 2). It is best-effort: when the spool can't be written the brief still
prints, and says so on stderr.

**What it folds in.** The Aug 25 per-lane brief (``tracks.track_briefing``), the dispatcher briefing (``AGENT.md``),
the ``/vibetracks`` skill's intake rules and ``spec brief``'s feature pack (``--feature``) are this one command now:
the parts that still hold under PEP 0011 are sections 6 and 7; liveness is observed by adapters, so "claim before you
start" and "touch the note as a heartbeat" are gone.

    vt agents-md <repo> [--track ID] [--file AGENTS.md] [--remove]

writes (opt-in, idempotent) a block of at most 5 lines between markers in the repo's AGENTS.md pointing at
``vt brief``; it never copies state into AGENTS.md or CLAUDE.md.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable

import yaml

from . import config as cfg
from . import records as rec
from . import rules
from . import space as spaces_mod

BUDGET = 80
#: The owner bundle is used when ``vt service run`` rewrote it this recently; older, the state is computed in memory.
FRESH_S = 120
ENGINE = "You are the engine, Vibe Tracks is the driver, and the person sets the destination."
MARK_START = "<!-- vt agents-md: start (written by `vt agents-md`; edit outside these markers) -->"
MARK_END = "<!-- vt agents-md: end -->"
#: What ``vibetracks agent`` prints now: the Aug 25 dispatcher briefing (AGENT.md) folded into one pointer.
AGENT_POINTER = """\
Vibe Tracks: the agent's protocol is one command (PEP 0011 §5).

    vt brief <track>          (from a checkout: python3 -m vibetracks brief <track>)

The agent is the engine, Vibe Tracks is the driver, and the person sets the destination. The brief says where
the track stands (destination, position, next leg), its rules of the road and dead ends, and how to verify and
report. `vt brief` with no track finds the one this branch, cwd or repo joins, and binds this session to it.
A dispatcher gives each lane its own vt/<track>-<topic> branch, so every lane's session joins its track by branch.

Report with vt claim and vt remember; propose note changes with vt set. Never vt answer, accept, reject or ack:
they are the person's, and refuse inside an agent session. (This replaces AGENT.md and `vibetracks track <area>`.)"""
MEMORY_RULES = ("convention", "gotcha", "decision")
WAITING = ("blocking", "no_default", "waiting")


class BriefError(Exception):
    code = 1


# ------------------------------------------------------------------------------------------------ small words


def _num(value: Any) -> str:
    if isinstance(value, bool) or value is None:
        return "not measured" if value is None else str(value).lower()
    if isinstance(value, float):
        return f"{value:.6g}"
    return str(value)


def _signed(value: Any) -> str:
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        return "n/a"
    return ("+" if value > 0 else "") + _num(value)


def _ago(then: str | None, now: datetime) -> str:
    if not then:
        return "never"
    try:
        seconds = (now - rules.parse_ts(then)).total_seconds()
    except ValueError:
        return then
    if seconds < 0:
        return "in the future"
    for threshold, size, unit in ((2 * 86400, 86400, "d"), (3600, 3600, "h"), (60, 60, "min")):
        if seconds >= threshold:
            return f"{int(seconds // size)} {unit} ago"
    return "just now"


def _clip(text: Any, width: int = 150) -> str:
    text = " ".join(str(text or "").split())
    return text if len(text) <= width else text[: width - 1] + "…"


def _gate_word(gate: dict) -> str:
    return {True: "pass", False: "fail", None: "not evaluated"}[gate.get("pass")]


def _met(cond: dict) -> str:
    return {True: "[x]", False: "[ ]", None: "[?]"}[cond.get("met")]


# ------------------------------------------------------------------------------------------------ the parts


def next_leg(doc: dict, failing_tests: list[dict]) -> dict[str, Any]:
    """PEP 0011 §5: the failing gate with the lowest order, else the first failing test, else the first unmet
    condition. WHY gates first: a gate is the rung the producer measures, so it is the leg the loop can climb."""

    # WHY by folder, then order (polish round K-04): an order is a place on its own producer's ladder; sorted as one
    # list, two producers' rungs interleaved and the second producer's second rung became the next leg. vt state writes
    # the gates folder by folder in the note's vibe-kpi order; the first folder's lowest failing gate is the leg.
    folders: list = []
    for g in doc.get("gates") or []:
        if g.get("folder") not in folders:
            folders.append(g.get("folder"))
    gates = [g for g in doc.get("gates") or [] if g.get("pass") is False]
    gates.sort(key=lambda g: (folders.index(g.get("folder")), g.get("order") is None, g.get("order") or 0))
    if gates:
        gate = gates[0]
        order = f"order {gate['order']}" if gate.get("order") is not None else "no order set, first in the catalog"
        if len(folders) > 1 and gate.get("folder"):
            order += f" in {gate['folder']}"
        return {"kind": "gate", "id": gate["id"], "title": gate.get("title"),
                "text": f"gate {gate['id']}" + (f" ({gate['title']})" if gate.get("title") else "")
                        + f": failing ({gate.get('t') or 'never evaluated'}); the lowest-order failing gate ({order}). "
                          "Make it pass, then claim it: vt claim … done --target gate:" + gate["id"]}
    if failing_tests:
        test = failing_tests[0]
        return {"kind": "test", "id": test["id"], "title": test.get("title"),
                "text": f"test {test['id']}: failing" + (f" ({_clip(test.get('purpose') or test.get('title'), 90)})"
                                                         if test.get("purpose") or test.get("title") else "")
                        + "; the first failing test. Fix the behaviour, never the test."}
    for cond in (doc.get("destination") or {}).get("conditions") or []:
        if cond.get("met") is not True:
            word = "unmet" if cond.get("met") is False else "unknown"
            return {"kind": "condition", "id": cond["cond"], "title": None,
                    "text": f"{cond['cond']}: {word} ({cond.get('why') or 'no reading'}); the first done-when "
                            "condition not yet met."}
    summary = doc.get("summary") or {}
    destination = summary.get("destination") or {}
    if destination.get("status") == "reached":
        return {"kind": "reached", "id": None, "title": None,
                "text": "every done-when condition is met: the destination is reached. The person raises it or "
                        "retires it; you don't."}
    waiting = ((summary.get("answer") or {}).get("waiting") or {})
    held = (f" Meanwhile {waiting['count']} wait on the person ({waiting.get('blocking', 0)} blocking): they answer "
            f"on the page; a loop reads the answers with vt answers {doc.get('id')} --json." if waiting.get("count")
            else "")
    return {"kind": "none", "id": None, "title": None,
            "text": "no failing gate, failing test or unmet condition: there is no leg to drive. Ask the person "
                    "where this track goes (vt set proposes a goal; it changes nothing until accepted)." + held}


def failing_tests_of(spec: Any) -> list[dict]:
    """Failing tests named in the state's spec block, when it carries them (``vt state`` may add them later)."""

    if not isinstance(spec, dict):
        return []
    return [t for t in spec.get("failing") or [] if isinstance(t, dict) and isinstance(t.get("id"), str)]


# ------------------------------------------------------------------------------------------------ the render


class Section:
    def __init__(self, title: str) -> None:
        self.title = title
        self.lines: list[str] = []
        self.more: list[tuple[str, int]] = []      # (what, how many) cut by the budget

    def add(self, line: str) -> None:
        self.lines.append(line)

    def cap(self, items: list[str], keep: int, what: str, full: bool) -> None:
        shown = items if full else items[:keep]
        self.lines += shown
        if len(items) > len(shown):
            self.lines.append(f"  … {len(items) - len(shown)} more {what} → --full")


def render(doc: dict, *, computed: dict[str, Any], note: dict | None = None, owner: str | None = None,
           full: bool = False, feature_pack: str | None = None) -> tuple[str, dict[str, Any]]:
    """The brief as text and as JSON (same content). ``doc`` is the track's ``vt-state-track/1``; ``computed`` holds
    ``{"at", "on", "source"}`` (when, where and how the state was computed); ``note`` the note's front matter, for the
    how-to lines; ``owner`` the space's owner, who sets the destination."""

    summary = doc.get("summary") or {}
    now = rules.parse_ts(computed["at"])
    track = doc["id"]
    note = note or {}
    owner = owner or "the person"
    keep = 999 if full else None

    # 1. destination
    dest_doc = doc.get("destination") or {}
    dest_sum = summary.get("destination") or {}
    s1 = Section("1. Destination (the person's; an agent changes it only with `vt set`, which proposes)")
    if dest_sum.get("status") in (None, "unset", "proposed") and not dest_doc.get("goal") and not dest_doc.get("conditions"):
        s1.add(f"unset — ask {owner}" + (" (an agent's proposal is open below)" if dest_sum.get("status") == "proposed"
                                          else ""))
    else:
        s1.add(f"goal: {dest_doc.get('goal') or 'none in words'}")
        conds = [f"  {_met(c)} {c['cond']} — {c.get('why') or 'no reading'}" for c in dest_doc.get("conditions") or []]
        if conds:
            s1.add(f"done when ({dest_sum.get('met', 0)} of {dest_sum.get('of', len(conds))} met):")
            s1.cap(conds, keep or 8, "conditions", full)
        else:
            s1.add("done when: no conditions (vibe-done-when is empty)")
        if dest_sum.get("status") == "reached":
            s1.add("reached: every condition is met; the person raises the destination or retires it")
    s1.add(f"due: {dest_doc.get('due') or dest_sum.get('due') or 'not set'}")
    proposals = [f"  {p['record']}: {p['key']} → {json.dumps(p.get('value'), ensure_ascii=False)} by "
                 f"{(p.get('by') or {}).get('agent') or (p.get('by') or {}).get('person')} ({p['ts']})"
                 for p in dest_doc.get("proposals") or []]
    if proposals:
        s1.add(f"open proposals ({len(proposals)}; a person accepts or rejects them):")
        s1.cap(proposals, keep or 4, "proposals", full)
    else:
        s1.add("open proposals: none")

    # 2. position
    s2 = Section("2. Position (computed from what was observed and measured)")
    state = summary.get("state") or {}
    answer = summary.get("answer") or {}
    s2.add(f"state: {state.get('label') or state.get('word')} — {state.get('why') or 'no why'}")
    moving, improving, waiting = (answer.get(k) or {} for k in ("moving", "improving", "waiting"))
    s2.add(f"moving: {moving.get('word') or 'unknown'} — {moving.get('why') or ''}".rstrip(" —"))
    s2.add(f"improving: {improving.get('word') or 'unknown'} — "
           + (f"{improving['kpi']} " if improving.get("kpi") else "") + f"{improving.get('why') or ''}")
    s2.add(f"waiting on the person: {waiting.get('count', 0)} — {waiting.get('why') or ''}")
    sessions = summary.get("sessions") or {}
    total = sessions.get("total_7d", 0)
    if total is None:
        s2.add("sessions: not ingested on this machine yet (null, never 0)")
    elif "live" in sessions and sessions["live"] is None:
        # K-07: a stale live file says nothing about what runs; the why names the file, never "0 live"
        s2.add(f"sessions: {sessions.get('why') or 'live unknown'} · {total} in 7 d")
    else:
        s2.add(f"sessions: {sessions.get('live', 0)} live · {sessions.get('working', 0)} working · {total} in 7 d")
    headline = summary.get("headline")
    if isinstance(headline, dict) and headline.get("kpi"):
        unit = f" {headline['unit']}" if headline.get("unit") else ""
        s2.add(f"headline: {headline['kpi']} {_num(headline.get('value'))}{unit}"
               + (f" ({headline['t']})" if headline.get("t") else "")
               + (f", read in {headline['track']}" if headline.get("track") else ""))
    else:
        s2.add("headline: none (no vibe-headline and no level-0 KPI: null, never 0)")
    folders = [k.get("folder") for k in (doc.get("refs") or {}).get("kpi") or [] if isinstance(k, dict)]
    kpis = []
    for k in doc.get("kpis") or []:
        if k.get("level") not in (0, 1):
            continue
        latest = k.get("latest") or {}
        unit = f" {k['unit']}" if k.get("unit") else ""
        target = f" · target {_num(k['target'])}" if k.get("target") is not None else ""
        if isinstance(k.get("lines"), list) and not latest:
            # VT-076: a lines KPI on one line of the brief, each line's latest and trend (null: not measured)
            each = [f"{line.get('value')} " + (f"{_num((line.get('latest') or {}).get('value'))}{unit} "
                                               f"{line.get('trend') or 'no trend'}" if line.get("latest") else "not measured")
                    for line in k["lines"]]
            more = f" · {k['lines_omitted']} more lines" if k.get("lines_omitted") else ""
            kpis.append(f"  L{k['level']} {k['id']} by {k.get('lines_by')}: {' · '.join(each) or 'no lines yet'}{more}"
                        f"{target}")
            continue
        value = f"{_num(latest.get('value'))}{unit} ({latest.get('t')})" if latest else "not measured"
        kpis.append(f"  L{k['level']} {k['id']} {value} · best {_num(k.get('best'))} · 7 d {_signed(k.get('change'))}"
                    f" · {k.get('trend') or 'no trend'}{target}")
    if kpis:
        s2.add("KPIs:")
        s2.cap(kpis, keep or 6, "KPIs", full)
    elif folders:
        s2.add(f"KPIs: none at level 0 or 1 in {', '.join(map(str, folders))}")
    else:
        s2.add("KPIs: none (no producer folder in vibe-kpi)")
    gates = [f"  [{_gate_word(g)}] {g['id']}" + (f" — {g['title']}" if g.get("title") else "")
             + (f" ({g['t']})" if g.get("t") else "") + (f" · due {g['due']}" if g.get("due") else "")
             # VT-076: a gate read per line names each line's verdict; the bracket is the worst
             + "".join(f" · {line.get('value')} {_gate_word(line)}" for line in g.get("lines") or [])
             for g in doc.get("gates") or []]
    if gates:
        s2.add("gates, in order:")
        s2.cap(gates, keep or 6, "gates", full)
    spec = doc.get("spec")
    failing = failing_tests_of(spec)
    if isinstance(spec, dict):
        lane = spec.get("lane") if isinstance(spec.get("lane"), dict) else None
        lane_text = (f" · newest lane runs {lane.get('pass')} pass · {lane.get('fail')} fail"
                     + (f" at {lane['sha']}" if lane.get("sha") else "") + " (shown, never counted)") if lane else ""
        if spec.get("pass") is None:
            # WHY null, not 0 (contract C): with no release run the tests are not measured, whatever lanes ran
            s2.add(f"tests: not measured (no release run on {spec.get('branch') or 'the declared branch'} yet; "
                   f"vt spec run {track} on it counts)" + lane_text)
        else:
            s2.add(f"tests: {spec['pass']} pass · {spec.get('fail') or 0} fail"
                   + (f" · {spec['notrun']} not run" if spec.get("notrun") else "")
                   + (f" · at {spec['sha']}" if spec.get("sha") else "")
                   + (f" · {spec['lane_runs']} newer lane runs shown, never counted" if spec.get("lane_runs") else ""))
        s2.cap([f"  fail {t['id']}" + (f" — {_clip(t.get('purpose') or t.get('title'), 100)}"
                                        if t.get("purpose") or t.get("title") else "") for t in failing],
               keep or 5, "failing tests", full)
    elif note.get("vibe-spec"):
        s2.add(f"tests: no per-test results in the state yet (vt spec run {track} runs them; "
               f"vt brief {track} --feature <id> shows one feature's)")
    open_needs = [n for n in doc.get("needs") or [] if n.get("group") in WAITING]
    needs = [f"  [{n['group'].replace('_', ' ')}] {_clip(n['ask'], 110)}" + (f" ({_ago(n['created'], now)})"
                                                                               if n.get("created") else "")
             + (" · session ended" if n.get("session_ended") else "") for n in open_needs]
    if needs:
        s2.add(f"waiting on the person ({len(needs)}; they answer, you never do):")
        s2.cap(needs, keep or 5, "needs and asks", full)
    claims = []
    for c in doc.get("claims") or []:
        head = f"{c['kind']}" + (f" {c['verdict']}" if c.get("verdict") else "")
        claims.append(f"  {head} \"{_clip(c['text'], 80)}\" — {c['check']}" + (f": {c['why']}" if c.get("why")
                                                                                 and c["check"] != "uncheckable" else "")
                      + (f" · {c['file']}" if c.get("file") else ""))
    if claims:
        s2.add("claimed (checked against what was measured, never trusted):")
        s2.cap(claims, keep or 4, "claims", full)

    # 3. next leg
    leg = next_leg(doc, failing)
    s3 = Section("3. Next leg")
    s3.add(leg["text"])

    # 4. rules of the road, 5. dead ends
    memory = doc.get("memory") or []
    live = [m for m in memory if m.get("status") in ("current", "stale")]
    hidden = [m for m in memory if m.get("status") not in ("current", "stale")]

    def mem_line(m: dict) -> str:
        stale = " [stale: a test or gate it cites now says otherwise]" if m.get("status") == "stale" else ""
        why = f" — {_clip(m['why'], 80)}" if m.get("why") else ""
        # WHY "from <track>" (PEP 0011 §14): a rule comes from this track or from one above it, and an agent should
        # know which; an older bundle's deprecated scope names no track, only that it was the top-level one's
        source = "track" if m.get("scope") == "track" else f"from {m['track']}" if m.get("track") else \
            "from the top-level track"
        return f"  [{source} · {m.get('kind')}] {_clip(m.get('text'), 130)}{why}{stale}"

    s4 = Section("4. Rules of the road (the tracks above this one first, top-level first, then its own; newest first)")
    # the order vt state wrote: every ancestor's, top-level first, then the track's own (state.memory)
    road = [mem_line(m) for m in live if m.get("kind") in MEMORY_RULES]
    if road:
        s4.cap(road, keep or 12, "entries", full)
    else:
        s4.add("  none recorded yet")
    if hidden:
        word = ", ".join(f"{sum(1 for m in hidden if m.get('status') == st)} {st}"
                         for st in ("superseded", "retired") if any(m.get("status") == st for m in hidden))
        if full:
            s4.lines += [mem_line(m) + f" [{m.get('status')}]" for m in hidden]
        else:
            s4.add(f"  ({word} not shown → --full)")
    s5 = Section("5. Dead ends (tried, and why not again)")
    dead = [mem_line(m) for m in live if m.get("kind") == "dead_end"]
    if dead:
        s5.cap(dead, keep or 8, "dead ends", full)
    else:
        s5.add(f"  none recorded (when one turns up: vt remember {track} dead_end \"<what, and why not>\")")

    # 6. how to verify, 7. how to report
    s6 = Section("6. How to verify")
    spec_decl = note.get("vibe-spec") if isinstance(note.get("vibe-spec"), dict) else None
    if spec_decl:
        branch = spec_decl.get("branch") or "the repo's default branch"
        s6.add(f"  vt spec run {track}    its declared suites ({', '.join(spec_decl.get('suites') or {}) or 'none'}); "
               f"only a clean run on {branch} counts, a lane run is shown and never counted")
        s6.add("  Prove each behaviour with a test whose purpose is one sentence (@proves(\"<feature>\", purpose=…)); a "
               "reported bug is a failing test, committed before the fix; never weaken a test to get a green — leave "
               "it red and say why.")
        s6.add(f"  vt brief {track} --feature <id> prints one feature's tests, their last results and open bugs.")
    else:
        s6.add(f"  this note declares no vibe-spec, so there is no suite for vt spec run {track}: verify by "
               "running the thing, and claim only what a gate, KPI, test or need can check")
    s6.add("  vt check <space> --strict    the note and its producer folders against the contracts")
    s7 = Section("7. How to report (small, attributed lines; vt stamps who said it)")
    s7.add(f"  vt claim {track} done \"<what>\" --target gate:<id>    checked against the measurement, never trusted")
    s7.add(f"  vt claim {track} note \"<one line>\"  ·  vt claim {track} audit --verdict <v> --file <ref> (an audit you ran)")
    s7.add(f"  vt remember {track} <convention|gotcha|decision|dead_end> \"<one line>\"    --top: on the top-level "
           "track, so every brief under it shows it")
    s7.add(f"  vt set {track} <key> <value>    a proposal: it changes nothing until {owner} accepts it")
    branches = ((note.get("vibe-sessions") or {}).get("branches") if isinstance(note.get("vibe-sessions"), dict)
                else None) or []
    pattern = next((b for b in branches if isinstance(b, str) and b.startswith("vt/")), f"vt/{track}-*")
    s7.add(f"  Work on a branch matching {pattern} so your session joins this track (or run vt bind {track}).")
    if note.get("vibe-reports"):
        s7.add(f"  Reports go where vibe-reports points: {', '.join(map(str, note['vibe-reports']))}.")
    s7.add("  Never: vt answer · accept · reject · ack — they are the person's, and refuse inside an agent session. "
           "vibe-status done is the person's verdict.")

    head = [f"vt brief · {track} · {summary.get('title') or track}" + (f" ({summary['space']})" if summary.get("space")
                                                                       else ""),
            f"state computed on {computed.get('on') or '?'} at {computed['at']} ({computed.get('source') or 'read'})"
            + (f" · track data as of {summary['as_of']}" if summary.get("as_of") else ""),
            ENGINE]
    if summary.get("parent"):
        head.append(f"a sub-track of {summary['parent']}; the memory of the tracks above it comes first below")
    sections = [s1, s2, s3, s4, s5, s6, s7]
    lines = head[:]
    for section in sections:
        lines += ["", f"## {section.title}", *section.lines]
    if not full and len(lines) > BUDGET:
        # WHY a hard budget: a brief an agent skims is a brief it reads; the cuts are always said, never silent
        cut = len(lines) - (BUDGET - 1)
        lines = lines[: BUDGET - 1] + [f"… {cut} more lines → --full"]
    if feature_pack:
        lines += ["", "## Feature (spec brief)", *feature_pack.splitlines()]
    text = "\n".join(lines) + "\n"
    data = {"track": track, "title": summary.get("title"), "space": summary.get("space"),
            "parent": summary.get("parent"), "computed": computed, "owner": owner,
            "destination": {"status": dest_sum.get("status"), "goal": dest_doc.get("goal"),
                            "conditions": dest_doc.get("conditions") or [], "due": dest_doc.get("due"),
                            "proposals": dest_doc.get("proposals") or []},
            "position": {"state": state, "answer": answer, "sessions": sessions, "kpis": doc.get("kpis") or [],
                         "gates": doc.get("gates") or [], "spec": spec, "needs": open_needs,
                         "claims": doc.get("claims") or []},
            "next_leg": leg,
            "rules_of_the_road": [m for m in live if m.get("kind") in MEMORY_RULES],
            "dead_ends": [m for m in live if m.get("kind") == "dead_end"],
            "memory_not_shown": [{"id": m["id"], "status": m.get("status")} for m in hidden],
            "verify": [line.strip() for line in s6.lines], "report": [line.strip() for line in s7.lines]}
    if feature_pack:
        data["feature"] = feature_pack
    return text, data


# ------------------------------------------------------------------------------------------------ reading the state


def _bundle_doc(folder: Path, track: str) -> tuple[dict, dict] | None:
    try:
        bundle = json.loads((folder / "bundle.json").read_text(encoding="utf-8"))
        doc = json.loads((folder / "tracks" / f"{track}.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(bundle, dict) or not isinstance(doc, dict) or doc.get("schema") != "vt-state-track/1":
        return None
    return bundle, doc


def _bundle_ids(folder: Path) -> list[str]:
    try:
        state = json.loads((folder / "state.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return [t.get("id") for t in state.get("tracks") or [] if isinstance(t, dict)]


def load_state(track: str, *, bundle: Path | None = None, now: datetime | None = None,
               config_path: Path | None = None) -> tuple[dict, dict[str, Any]]:
    """``(tracks/<id>.json, {"at", "on", "source"})``: from ``--bundle``, else the owner bundle when it is fresh, else
    computed in memory by ``vt state``'s fold (read-only: nothing is written)."""

    if bundle is not None:
        found = _bundle_doc(bundle, track)
        if found is None:
            ids = _bundle_ids(bundle)
            raise BriefError(f"no track {track!r} in the bundle at {bundle}" + (f" (it holds {', '.join(ids)})" if ids
                                                                                 else ""))
        meta, doc = found
        return doc, {"at": meta.get("generated_at"), "on": _bundle_host(bundle), "source": "read from --bundle"}
    owner_bundle = cfg.local_dir() / "bundle"
    found = _bundle_doc(owner_bundle, track)
    wall = now or datetime.now(timezone.utc)
    if found is not None:
        meta, doc = found
        try:
            age = (wall - rules.parse_ts(meta["generated_at"])).total_seconds()
        except (KeyError, ValueError, TypeError):
            age = None
        if age is not None and 0 <= age <= FRESH_S:
            return doc, {"at": meta["generated_at"], "on": _bundle_host(owner_bundle),
                         "source": "the owner bundle vt service keeps"}
    from . import state as state_mod  # noqa: PLC0415 - the fold is only loaded when the bundle is not fresh

    try:
        ctx = state_mod.load_context(config_path, wall)
    except SystemExit as exc:
        raise BriefError(f"no state to brief from: {exc} (run `vt init`)") from exc
    if ctx.host is None:
        raise BriefError("this machine has no id yet: run `vt init`")
    result = state_mod.compute(ctx)
    doc = result["tracks"].get(track)
    if doc is None:
        ids = list(result["tracks"])
        raise BriefError(f"no track {track!r} in this host's spaces" + (f" (tracks: {', '.join(ids[:15])}"
                                                                         f"{' …' if len(ids) > 15 else ''})" if ids
                                                                         else ""))
    return doc, {"at": result["bundle"]["generated_at"], "on": ctx.host_name or (ctx.host or "")[:8],
                 "source": "computed in memory just now"}


def _bundle_host(folder: Path) -> str | None:
    try:
        state = json.loads((folder / "state.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    on = state.get("generated_on") or {}
    return on.get("host_name") or (on.get("host") or "")[:8] or None


def _owner_and_note(track: str, config: cfg.Config | None) -> tuple[str | None, dict | None]:
    if config is None:
        return None, None
    try:
        note = rec.find_note(track, config)
    except (OSError, cfg.ConfigError):
        return config.person, None
    if note is None:
        return config.person, None
    try:
        meta = yaml.safe_load((note.space.writer_root(cfg.this_host_or_none()) / "space.yaml").read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError):
        meta = None
    owner = meta.get("owner") if isinstance(meta, dict) and isinstance(meta.get("owner"), str) else config.person
    return owner, note.data


def feature_pack(track: str, feature: str, config: cfg.Config | None) -> str:
    """``spec brief``'s feature pack for one feature of this track (its tests, last results, open bugs, PEPs)."""

    note = rec.find_note(track, config) if config is not None else None
    if note is None:
        raise BriefError(f"--feature needs the track's note on this host; no {track!r} here")
    from ..spec.brief import brief as spec_brief  # noqa: PLC0415
    from ..spec.config import SpecError, read_spec  # noqa: PLC0415

    try:
        spec = read_spec(note.path, track)
    except SpecError as exc:
        raise BriefError(str(exc)) from exc
    if spec is None:
        raise BriefError(f"{track} declares no vibe-spec, so it has no features to brief")
    try:
        return spec_brief(spec, feature.strip().upper())
    except LookupError as exc:
        raise BriefError(str(exc)) from exc


# ------------------------------------------------------------------------------------------------ which track


def _git_branch(cwd: Path) -> str | None:
    """This checkout's branch (an unborn one too: ``symbolic-ref`` reads it before the first commit); None when
    detached or not a checkout."""

    try:
        done = subprocess.run(["git", "-C", str(cwd), "symbolic-ref", "--short", "-q", "HEAD"], capture_output=True,
                              text=True, timeout=10, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired):
        return None
    branch = done.stdout.strip()
    return branch if done.returncode == 0 and branch else None


def infer_track(config: cfg.Config, cwd: Path) -> tuple[str | None, str, list[str]]:
    """``(track or None, how, candidates)`` for ``vt brief`` with no track: the join's own rules (PEP 0011 §2.4) on
    this shell's branch, cwd and repo."""

    from ..activity.join import match, parse_rules  # noqa: PLC0415

    notes = rec.all_notes(config)
    depth = {}
    for tid in notes:
        chain, cursor = 0, notes[tid].data.get("vibe-parent")
        while isinstance(cursor, str) and cursor in notes and chain < 64:
            chain, cursor = chain + 1, notes[cursor].data.get("vibe-parent")
        depth[tid] = chain
    parsed = [parse_rules(tid, note.data.get("vibe-sessions"), depth[tid]) for tid, note in notes.items()]
    identity = cfg.repo_identity(cwd)
    track, why = match(parsed, branch=_git_branch(cwd), cwd=str(cwd), repo=identity[0] if identity else None,
                       known=notes)
    return track, (f"{why['by']} {why['value']}" if track else "no join rule matched"), sorted(notes)


# ------------------------------------------------------------------------------------------------ the commands


def _undrained(track: str, config: cfg.Config) -> int:
    try:
        return sum(1 for s in rec.read_records(config).records if s.pending and s.line.get("track") == track)
    except (OSError, cfg.ConfigError):
        return 0


def _bind(track: str, session: rec.AgentSession | None) -> str | None:
    """Spool the agent's bind (best-effort). Returns a stderr note, or None."""

    if session is None:
        return None
    if session.child:
        # WHY (fix round C-13): a subagent's env names its parent's session, so this bind would rebind the
        # orchestrator (bind:agent outranks branch, PEP 0011 §2.4); parallel lanes then moved it to whichever ran last
        return (f"vt brief: this is a subagent session (its env names the parent session {session.sid}); no bind "
                "spooled, so the parent stays on its own track. The brief is unchanged.")
    try:
        rec.say_event({"sid": session.sid, "type": "bind", "track": track, "by": "agent"})
    except (rec.VerbError, cfg.ConfigError, OSError) as exc:
        return f"vt brief: could not spool this session's bind to {track} ({exc}); the brief is unchanged"
    return None


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="vt brief", description=__doc__.split("\n\n")[0])
    parser.add_argument("track", nargs="?", help="the track (default: the one this shell's branch, cwd or repo joins)")
    parser.add_argument("--full", action="store_true", help="every line, past the 80-line budget")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--feature", help="also print one feature's spec brief (its tests, results, open bugs)")
    parser.add_argument("--bundle", type=Path, help="read the state from this bundle folder instead")
    parser.add_argument("--no-bind", action="store_true", help="don't spool this session's bind")
    parser.add_argument("--now", help=argparse.SUPPRESS)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    now = rules.parse_ts(args.now) if args.now else None
    try:
        config = cfg.read_config()
    except cfg.ConfigError:
        config = None
    track = args.track
    if track is None:
        if config is None:
            print("vt brief: name a track (no config.toml here to find one from)", file=sys.stderr)
            return 2
        track, how, known = infer_track(config, Path.cwd())
        if track is None:
            print(f"vt brief: name a track; this shell's branch, cwd and repo join none ({how}). Tracks: "
                  f"{', '.join(known) or 'none'}", file=sys.stderr)
            return 2
        print(f"vt brief: {track} (joined by {how})", file=sys.stderr)
    try:
        doc, computed = load_state(track, bundle=args.bundle, now=now)
        owner, note = _owner_and_note(track, config)
        pack = feature_pack(track, args.feature, config) if args.feature else None
    except BriefError as exc:
        print(f"vt brief: {exc}", file=sys.stderr)
        return exc.code
    text, data = render(doc, computed=computed, note=note, owner=owner, full=args.full, feature_pack=pack)
    pending = _undrained(track, config) if config is not None and args.bundle is None else 0
    if pending:
        # WHY said, not folded in: the brief renders the computed state only; a record still in this host's spool
        # reaches the state when vt ingest drains it (every 10 s under vt service run)
        note_line = (f"({pending} record{'s' if pending != 1 else ''} said on this host for {track} not drained into the "
                     "space yet: they show once vt ingest runs)\n")
        text += note_line
        data["undrained_records"] = pending
    sys.stdout.write(json.dumps(data, ensure_ascii=False, indent=1) + "\n" if args.json else text)
    sys.stdout.flush()
    if not args.no_bind and args.bundle is None:
        try:
            session = rec.agent_session()
        except Exception:  # noqa: BLE001 - the brief always prints; the bind is best-effort
            session = None
        problem = _bind(track, session)
        if problem:
            print(problem, file=sys.stderr)
    return 0


# ------------------------------------------------------------------------------------------------ vt agents-md


def agents_block(track: str | None) -> str:
    """At most 5 lines: a pointer at ``vt brief``, never a copy of state (PEP 0011 §5)."""

    target = f"vt brief {track}" if track else "vt brief"
    return "\n".join([
        MARK_START,
        f"Before you start, run `{target}`: where the track stands, its next leg, and its rules of the road.",
        "Report with `vt claim` and `vt remember`; propose note changes with `vt set`. Never `vt answer`/`accept`/"
        "`reject`/`ack`: they are the person's.",
        MARK_END,
    ]) + "\n"


def write_agents_md(repo: Path, track: str | None = None, name: str = "AGENTS.md", remove: bool = False) -> str:
    """Idempotent: ``"written"``, ``"unchanged"``, ``"removed"`` or ``"absent"``. Only the marked block changes."""

    path = repo / name
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        text = None
    pattern = re.compile(re.escape(MARK_START.split(" (")[0]) + r".*?" + re.escape(MARK_END) + r"\n?", re.S)
    if remove:
        if text is None or not pattern.search(text):
            return "absent"
        updated = pattern.sub("", text)
        path.write_text(updated, encoding="utf-8")
        return "removed"
    block = agents_block(track)
    if text is None:
        updated = block
    elif pattern.search(text):
        updated = pattern.sub(lambda _m: block, text, count=1)
    else:
        updated = text.rstrip("\n") + ("\n\n" if text.strip() else "") + block
    if updated == text:
        return "unchanged"
    path.write_text(updated, encoding="utf-8")
    return "written"


def agents_md_main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="vt agents-md", description="Point a repo's agents at vt brief (opt-in, "
                                     "idempotent, at most 5 lines between markers; never a copy of state).")
    parser.add_argument("repo", type=Path)
    parser.add_argument("--track", help="name the track in the pointer (default: plain `vt brief`, which finds it)")
    parser.add_argument("--file", default="AGENTS.md", help="AGENTS.md (default) or CLAUDE.md")
    parser.add_argument("--remove", action="store_true", help="take the block out again")
    args = parser.parse_args(argv)
    if args.file not in ("AGENTS.md", "CLAUDE.md"):
        print("vt agents-md: --file is AGENTS.md or CLAUDE.md", file=sys.stderr)
        return 2
    repo = args.repo.expanduser().resolve()
    if not (repo / ".git").exists():
        print(f"vt agents-md: {repo} is not a git checkout", file=sys.stderr)
        return 1
    if args.track and not rec.TRACK_ID.match(args.track):
        print(f"vt agents-md: {args.track!r} is not a track id", file=sys.stderr)
        return 2
    outcome = write_agents_md(repo, args.track, args.file, args.remove)
    print(f"vt agents-md: {repo / args.file}: {outcome}")
    return 0


__all__ = ["AGENT_POINTER", "BUDGET", "BriefError", "agents_block", "agents_md_main", "failing_tests_of", "infer_track",
           "load_state", "main", "next_leg", "render", "write_agents_md"]
