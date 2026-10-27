"""Writes the COMMITTED synthetic fixture for the Decisions tab (docs/peps/0014), Patterns/Decisions:

    fixtures/synthetic/decisions.vibetracks.json   a track file's decisions, memory and refs, as vt state writes them

    python3 /home/bam/vibetracks/storybook/scripts/make_decisions_fixture.py   (also run by `npm run fixtures`)

The records are core.decisions.read_records over the frozen oracle's folder (tests/fixtures/decisions/peps: the headers
of Vibe Tracks' own PEPs 0001-0013), never a second parse; the memory entries (a decision that builds on two records,
a dead end that builds on the decision, a gotcha that builds on nothing) and one report are written here, in vt
state's shapes. WHY a fixed local key: a real one hashes this machine's path; the story never fetches the file.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
OUT = HERE.parent / "fixtures" / "synthetic" / "decisions.vibetracks.json"
sys.path[:0] = [str(REPO)]

from vibetracks.core.decisions import read_records  # noqa: E402

KEY = "0123456789abcdef"
BY = {"person": "owner@example.com", "via": "cli"}
AGENT = {"person": "owner@example.com", "agent": "claude-code", "model": "claude-opus-5-5", "sid": "claude-code:fixture"}
MEMORY = [
    {"id": "rec-fixture-dec-0003", "scope": "track", "track": "vibetracks", "kind": "gotcha",
     "text": "A PEP's Status line may wrap: status_text is that line as written, never its continuation", "why": None,
     "by": BY, "ts": "2026-10-27T09:00:00Z", "evidence": [], "status": "current"},
    {"id": "rec-fixture-dec-0002", "scope": "track", "track": "vibetracks", "kind": "dead_end",
     "text": "Taking every four-digit number on a relation line as an edge: dates and other repos' PEPs became edges",
     "why": "the oracle counts 23 declared edges", "by": AGENT, "ts": "2026-10-27T08:00:00Z", "evidence": [],
     "status": "current", "builds_on": ["rec-fixture-dec-0001"]},
    {"id": "rec-fixture-dec-0001", "scope": "track", "track": "vibetracks", "kind": "decision",
     "text": "An edge exists only where a record's header states it", "why": "Zach: never invent a relationship",
     "by": AGENT, "ts": "2026-10-27T07:00:00Z", "evidence": [], "status": "current",
     "builds_on": ["vibetracks:0013", "vibetracks:0011"]},
]


def main() -> None:
    rows = read_records(REPO / "tests" / "fixtures" / "decisions" / "peps", "vibetracks",
                        source_prefix="local/vibetracks/docs/peps")
    for row in rows:
        row["url"] = f"f/local/{KEY}/{Path(row['source']).name}"
    report = "f/local/fedcba9876543210"
    doc = {"schema": "vt-state-track/1", "id": "vibetracks", "decisions": rows, "memory": MEMORY,
           "refs": {"reports": [report], "names": {report: "vibetracks-on-data-ui-2026-10-26.html"}}}
    OUT.write_text(json.dumps(doc, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"{len(rows)} records, {len(MEMORY)} memory entries, 1 report -> {OUT}")


if __name__ == "__main__":
    main()
