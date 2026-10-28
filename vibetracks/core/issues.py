"""The issue tracker (PEP 0016): issues are feedback from reality, filed by producers, and every state is computed.

WHY (Zach, 2026-10-28): "Issue Tracker is maybe the more general term: a bug, a failure, a customer etc. Issues are like
feedback from reality." and "Bugs are actually like little presents! I want to make them first class." The framing is
kaizen: issues accumulate and are improved slowly, so the count that matters is how many are solved.

What is read, never written here:

- ``<producer>/issues.jsonl`` (``vt-issue/1``) and the older ``<producer>/bugs.jsonl`` (``vt-bug/1``, read as kind
  ``bug``): append-only, the latest line per id wins (:func:`latest`).
- The spec producer's release runs (PEP 0007, 0012): what main measured for each issue's ``test``.
- A producer folder's own write history (PEP 0015's freshness): a stale producer files an issue of kind ``stale`` by
  itself, the built-in diagnostic (Zach: "if you are expecting an update every X its like detecting stale things...
  they can automatically add bugs.. its like built in diagnostics").
- ``vt-record/1`` claims of kind ``lease``, ``release`` and ``done`` that target ``issue:<id>``, and the sessions'
  observed activity (``vt-event/1`` beats), which alone renews a lease.

Two states per issue, both computed (the design note's "another dimension"):

- **proof**: ``unguarded`` (no test names it) > ``red`` (its test is not passing on main's latest counted run) >
  ``green`` (passing on main, watching for ``clean_days``) > ``closed`` (passing and quiet for ``clean_days``); and
  ``regressed`` (it was green, then its test went red or it came back after the fix went live). Only counted main runs
  (``facets.channel == release``, clean) move it, and only runs at or after the issue was reported.
- **work**: ``ready`` > ``claimed`` (a live lease, no activity of its holder since) > ``in_progress`` (the lease renewed
  by observed activity) > ``in_review`` (its holder's done claim) > ``done`` (the proof on main is green or closed).
  Exactly one holder per issue: a lease is taken only when no other holder's lease is live (and, when the taker names
  the epoch it read, only at that epoch: fencing), and only while its account holds fewer than
  ``IN_PROGRESS_PER_ACCOUNT`` issues in progress.

WHY no intent card, no plan, no ask (Zach, 2026-10-28): "in terms of forward looking that is captured in the roadmap
plan, we don't need this low level intent card I don't have time to review these things. it should just do what it
wants as long as its meeting the test."
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Iterable

from . import rules

UTC = timezone.utc
DAY = timedelta(days=1)

ISSUES_FILE = "issues.jsonl"
BUGS_FILE = "bugs.jsonl"
#: The kinds vt state knows the words for; the field is extensible, so any other string is kept as written.
KINDS = ("bug", "failure", "regression", "stale", "customer", "feedback")
PROOF_STATES = ("unguarded", "red", "green", "closed", "regressed")
WORK_STATES = ("ready", "claimed", "in_progress", "in_review", "done")
#: The order the list leads with: what is broken first, what is solved last.
PROOF_RANK = {"regressed": 0, "red": 1, "unguarded": 2, "green": 3, "closed": 4}

#: The design's defaults (the 2026-10-28 note, §7 Q2, Q3, Q5), Zach's "use the design's defaults". WHY no review limit
#: (Zach, 2026-10-28: "don't limit items for me to review though, they can stack and queue up as long as is needed"):
#: in_review has no cap; only claimed and in progress count against an account.
CLEAN_DAYS = 3
LEASE_TTL_S = 30 * 60
IN_PROGRESS_PER_ACCOUNT = 2
#: How far back a producer's write history is read for its stale issue (gaps older than this are not counted).
STALE_LOOKBACK = timedelta(days=30)

ID = re.compile(r"^[a-z0-9][a-z0-9._:-]{0,119}$")
MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


def _when(value: Any) -> datetime | None:
    try:
        return rules.parse_ts(value) if isinstance(value, str) else None
    except ValueError:
        return None


def day_words(when: datetime, zone: Any = UTC) -> str:
    local = when.astimezone(zone)
    return f"{MONTHS[local.month - 1]} {local.day}"


# ---------------------------------------------------------------- the lines


def lines_of(issue_lines: Iterable[dict], bug_lines: Iterable[dict]) -> list[dict]:
    """The readable lines of a folder's ``issues.jsonl`` and ``bugs.jsonl``, oldest file first, in read mode: a line
    without an id, a time or a title is skipped. A ``vt-bug/1`` line is an issue of kind ``bug`` (WHY: ClaudeParty's
    producer wrote bugs.jsonl the morning vt-bug/1 landed, and nothing already written may break)."""

    out = []
    for schema, kind, lines in (("vt-bug/1", "bug", bug_lines), ("vt-issue/1", None, issue_lines)):
        for line in lines:
            if not isinstance(line, dict) or not isinstance(line.get("id"), str) or not ID.match(line["id"]):
                continue
            if _when(line.get("t")) is None or not isinstance(line.get("title"), str) or not line["title"].strip():
                continue
            own = line.get("kind")
            out.append({**line, "kind": kind or (own if isinstance(own, str) and own else "bug"), "_schema": schema})
    return out


def latest(lines: list[dict]) -> list[dict]:
    """The latest line per id (by ``t``; on a tie the later line, so an issues.jsonl line wins over a bugs.jsonl one)."""

    return rules.latest_needs(lines)


# ---------------------------------------------------------------- the proof state


@dataclass
class Proof:
    state: str
    since: datetime | None = None          # when the current state began (green: the first green run; red: the first red)
    green_since: datetime | None = None
    closes: datetime | None = None
    watching_day: int | None = None
    seen_red: bool = False


def proof_of(timeline: list[tuple[datetime, str]], *, guarded: bool, reported: datetime, last_seen: datetime | None,
             clean_days: int, now: datetime) -> Proof:
    """The proof state from what main measured, run by run (``timeline``: (time, ``pass`` | ``fail`` | ``not_run``),
    oldest first). Runs before ``reported`` never count: a test that passed before the issue existed proves nothing.

    WHY a regression counts only after the fix is live (Sentry's rule, the design note §1.1): an occurrence after the
    first green run on main, or a guard red again after a green, reopens the same id as ``regressed``."""

    if not guarded:
        return Proof("unguarded")
    marks = [(t, r) for t, r in timeline if t >= reported]
    seen_red = any(r == "fail" for _t, r in marks)
    if not marks or marks[-1][1] != "pass":
        i = len(marks)
        while i > 0 and marks[i - 1][1] != "pass":
            i -= 1
        since = marks[i][0] if i < len(marks) else None
        return Proof("regressed" if i > 0 else "red", since=since, seen_red=seen_red)
    j = len(marks) - 1
    while j > 0 and marks[j - 1][1] == "pass":
        j -= 1
    green = marks[j][0]
    if last_seen is not None and last_seen > green:
        return Proof("regressed", since=last_seen, green_since=green, seen_red=seen_red)
    closes = green + clean_days * DAY
    if now >= closes:
        return Proof("closed", since=closes, green_since=green, closes=closes, seen_red=seen_red)
    return Proof("green", since=green, green_since=green, closes=closes,
                 watching_day=int((now - green) / DAY), seen_red=seen_red)


def stale_intervals(writes: Iterable[datetime], stale_after_s: float, now: datetime,
                    lookback: timedelta = STALE_LOOKBACK) -> list[tuple[datetime, datetime | None]]:
    """When a producer was stale: (went stale, wrote again or None while it still is), from its write times.

    A gap longer than the stale bound (rules.stale_after_s, the same as freshness's) is one interval, from one bound
    past the write before it to the write that ended it. Gaps that ended before ``now - lookback`` are not counted."""

    times = sorted(set(writes))
    if not times:
        return []
    bound = timedelta(seconds=stale_after_s)
    out: list[tuple[datetime, datetime | None]] = []
    for before, after in zip(times, times[1:]):
        if after - before > bound:
            out.append((before + bound, after))
    if now - times[-1] > bound:
        out.append((times[-1] + bound, None))
    return [(start, end) for start, end in out if end is None or end >= now - lookback]


def merge_intervals(spans: Iterable[tuple[datetime, datetime | None]]) -> list[tuple[datetime, datetime | None]]:
    """The union of stale intervals (several judged parts of one folder), oldest first."""

    out: list[list] = []
    far = datetime.max.replace(tzinfo=UTC)
    for start, end in sorted(spans, key=lambda s: s[0]):
        if out and start <= (out[-1][1] or far):
            if out[-1][1] is not None and (end is None or end > out[-1][1]):
                out[-1][1] = end
            continue
        out.append([start, end])
    return [(a, b) for a, b in out]


def stale_timeline(spans: list[tuple[datetime, datetime | None]]) -> list[tuple[datetime, str]]:
    """The built-in check's verdicts: red when a producer went stale, green when it wrote again."""

    marks: list[tuple[datetime, str]] = []
    for start, end in spans:
        marks.append((start, "fail"))
        if end is not None:
            marks.append((end, "pass"))
    return marks


# ---------------------------------------------------------------- the work state: leases


def holder_of(by: dict) -> tuple[str, dict]:
    """(identity, the holder as the page names it) of a record's ``by``: the agent's session when there is one, else
    the person. WHY the session: one agent per item means one session, and only its activity renews the lease."""

    agent, sid, model = by.get("agent"), by.get("sid"), by.get("model")
    if isinstance(agent, str) and isinstance(sid, str):
        name = " · ".join(p for p in (agent, model) if isinstance(p, str) and p)
        return f"sid:{sid}", {"name": name, "agent": agent, "model": model, "account": by.get("account"), "sid": sid}
    person = by.get("person") if isinstance(by.get("person"), str) else "someone"
    return f"person:{person}", {"name": person.split("@")[0], "agent": None, "model": None,
                                "account": by.get("account"), "sid": None}


@dataclass
class Lease:
    """One holder's lease on one issue: ``acquired`` when the record was ingested in order, renewed only by its
    holder's observed activity (``acts``, its session's beats)."""

    hid: str
    holder: dict
    account: str
    acquired: datetime
    epoch: int
    acts: list[datetime] = field(default_factory=list)
    released: datetime | None = None

    def renewed(self, at: datetime, ttl: float) -> datetime:
        """The last renewal at or before ``at``: activity after the lease was taken, each within ``ttl`` of the one
        before. A gap longer than ``ttl`` ends the chain: the lease lapsed there, and later activity does not revive it."""

        last = self.acquired
        bound = timedelta(seconds=ttl)
        for when in self.acts:
            if when <= self.acquired:
                continue
            if when > at or when - last > bound:
                break
            last = when
        return last

    def live(self, at: datetime, ttl: float) -> bool:
        if self.released is not None and self.released <= at:
            return False
        return at - self.renewed(at, ttl) <= timedelta(seconds=ttl)

    def row(self, at: datetime, ttl: float) -> dict[str, Any]:
        renewed = self.renewed(at, ttl)
        return {"holder": self.holder["name"], "acquired": rules.fmt_ts(self.acquired), "renewed": rules.fmt_ts(renewed),
                "ttl": int(ttl), "epoch": self.epoch,
                "expires": rules.fmt_ts(self.released if self.released and self.released <= renewed + timedelta(seconds=ttl)
                                        else renewed + timedelta(seconds=ttl))}


@dataclass
class Slot:
    """One issue's leases, in the order their records were read."""

    lease: Lease | None = None
    epoch: int = 0
    lapses: int = 0
    events: list[dict] = field(default_factory=list)


def taken_by_other(current: Lease | None, hid: str, at: datetime, ttl: float) -> bool:
    """The one-holder rule: another holder's lease is live at ``at``. A mutation of this line (always False) is what
    tests/test_issues.py proves the two-agents check catches."""

    return current is not None and current.hid != hid and current.live(at, ttl)


def fold_leases(records: Iterable[dict], activity_of: Callable[[str | None], list[datetime]], *,
                ttl: float = LEASE_TTL_S, per_account: int = IN_PROGRESS_PER_ACCOUNT,
                reviewing: Callable[[tuple, Lease, datetime], bool] = lambda key, lease, at: False) -> dict[tuple, Slot]:
    """Every issue's lease, from the lease and release claims in the order they were said (``ts``; the writer host's
    ingest order across machines, PEP 0011 §2.5). Returns ``{(track, issue id): Slot}``.

    - **One holder.** A lease while another holder's is live loses ("lost the race").
    - **Fencing.** A lease that names the epoch it read (``epoch``) loses when the issue has moved on since.
    - **Renewed only by observed activity.** A second lease by the holder renews nothing; its session's beats do.
    - **Per account.** A lease is refused while the account already holds ``per_account`` issues claimed or in
      progress (one in review, ``reviewing``, frees its slot)."""

    slots: dict[tuple, Slot] = {}
    for record in sorted(records, key=lambda r: rules.parse_ts(r["ts"])):
        target = record.get("target") or {}
        key = (record.get("track"), target.get("id"))
        at = rules.parse_ts(record["ts"])
        slot = slots.setdefault(key, Slot())
        hid, holder = holder_of(record.get("by") or {})
        current = slot.lease
        if current is not None and current.live(at, ttl) is False and current.released is None \
                and not any(e["what"] == "lapsed" and e["epoch"] == current.epoch for e in slot.events):
            slot.lapses += 1
            slot.events.append({"what": "lapsed", "epoch": current.epoch, "holder": current.holder["name"],
                                "at": rules.fmt_ts(current.renewed(at, ttl) + timedelta(seconds=ttl))})
        if record.get("kind") == "release":
            if current is not None and current.hid == hid and current.live(at, ttl):
                current.released = at
                slot.events.append({"what": "released", "epoch": current.epoch, "holder": holder["name"],
                                    "at": rules.fmt_ts(at)})
            continue
        if taken_by_other(current, hid, at, ttl):
            slot.events.append({"what": "lost", "epoch": slot.epoch, "holder": holder["name"], "at": rules.fmt_ts(at),
                                "why": f"{current.holder['name']} held it"})
            continue
        if current is not None and current.hid == hid and current.live(at, ttl):
            continue                       # already held: a lease is renewed by activity, never by saying so again
        named = record.get("epoch")
        if isinstance(named, int) and not isinstance(named, bool) and named != slot.epoch:
            slot.events.append({"what": "lost", "epoch": slot.epoch, "holder": holder["name"], "at": rules.fmt_ts(at),
                                "why": f"it read epoch {named}; the issue is at epoch {slot.epoch}"})
            continue
        account = holder.get("account") or holder.get("agent") or hid
        busy = sum(1 for other, s in slots.items() if other != key and s.lease is not None and s.lease.account == account
                   and s.lease.live(at, ttl) and not reviewing(other, s.lease, at))
        if busy >= per_account:
            slot.events.append({"what": "refused", "epoch": slot.epoch, "holder": holder["name"], "at": rules.fmt_ts(at),
                                "why": f"its account already has {busy} issues in progress (at most {per_account})"})
            continue
        slot.epoch += 1
        slot.lease = Lease(hid, holder, account, at, slot.epoch, sorted(activity_of(holder.get("sid"))))
        slot.events.append({"what": "leased", "epoch": slot.epoch, "holder": holder["name"], "at": rules.fmt_ts(at)})
    return slots


def work_of(slot: Slot | None, proof: Proof, done_at: datetime | None, now: datetime, ttl: float) -> dict[str, Any]:
    """The work state of one issue now: ``{state, why, holder, lease}``. In review has no limit: done claims queue.

    ``done_at`` is the current holder's (or the last holder's) done claim on it, when one counts: said after the lease
    was taken and after the proof last went red."""

    lease = slot.lease if slot else None
    holder = lease.holder if lease else None
    row = lease.row(now, ttl) if lease else None
    if proof.state in ("green", "closed"):
        return {"state": "done", "why": "its proof on main is " + ("closed" if proof.state == "closed" else "green"),
                "holder": holder, "lease": None}
    if done_at is not None:
        return {"state": "in_review", "why": f"{holder['name'] if holder else 'its holder'} said it is done "
                f"({rules.fmt_ts(done_at)}); main does not pass it yet", "holder": holder, "lease": row}
    if lease is not None and lease.live(now, ttl):
        renewed = lease.renewed(now, ttl)
        if renewed > lease.acquired:
            return {"state": "in_progress", "why": f"{holder['name']} holds the lease, renewed by its activity at "
                    f"{rules.fmt_ts(renewed)}", "holder": holder, "lease": row}
        return {"state": "claimed", "why": f"{holder['name']} holds the lease; no activity of its session since "
                f"{rules.fmt_ts(lease.acquired)}", "holder": holder, "lease": row}
    if lease is not None:
        ended = "released" if lease.released else f"lapsed at {row['expires']} (no activity for {int(ttl // 60)} min)"
        return {"state": "ready", "why": f"{holder['name']}'s lease {ended}", "holder": None, "lease": None}
    return {"state": "ready", "why": "no one holds it", "holder": None, "lease": None}


def counts(rows: list[dict]) -> dict[str, Any]:
    """How many, and how many are solved (closed): the kaizen count."""

    proof = dict.fromkeys(PROOF_STATES, 0)
    work = dict.fromkeys(WORK_STATES, 0)
    kinds: dict[str, int] = {}
    for row in rows:
        proof[row["proof"]["state"]] = proof.get(row["proof"]["state"], 0) + 1
        work[row["work"]["state"]] = work.get(row["work"]["state"], 0) + 1
        kinds[row["kind"]] = kinds.get(row["kind"], 0) + 1
    return {"total": len(rows), "solved": proof["closed"], "open": len(rows) - proof["closed"], "proof": proof,
            "work": work, "kinds": dict(sorted(kinds.items()))}
