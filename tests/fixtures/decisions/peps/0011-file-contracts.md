# 0011 — The file contracts: track, event, state; sharing, briefs and memory

- **Status:** proposed 2026-10-20 (final after the verify pass). It fills in PEP 0010's interface table and corrects one row of it (§3).
  **Amended 2026-10-25 (§14): one concept, a track.** There is no project any more: a track can have sub-tracks, and a
  top-level track is a track like any other (its page, its row, its memory). Where the text below still says project, §14 governs.
- **Builds on:**
  - 0010: the scope;
  - 0005 and its addenda: `vt-kpi/1`, kept, with five optional fields added;
  - 0006: tabs, the side peek, the README;
  - 0007 and 0009: the spec runner; the tree is the spec;
  - 0008: projects are top-level rows (superseded by §14: a top-level track is a row like any other);
  - 0003: another machine is "as of", never live.
- **Zach's picks it implements (Oct 20):**
  - **Do now:** P1, P2, P3 with per-project memory, P4, P6 as display only, P7, P8. In his words for P3: "the agent is the engine, Vibe Tracks is the driver (and you the human set the destination)".
  - **Later:** P9.
  - **Not P5:** no separate allowlisted page; the page looks the same everywhere. Instead, tracks are shared between people, and public company dashboards are easy to make.
  - **Not P10.**
  - The research note's Q1–Q9 keep their defaults, except where a pick overrides one (§13). New questions are N1–N12, in the handoff.
- **What this PEP is:** v1, the part that can ship and be tested now. The parts that only make sense with a second person or with folder-sync's per-person keys are listed in §12 and wait for an addendum (0011a). WHY: a contract nobody can exercise yet is the part most likely to be wrong (verify pass, lens "sharing and scope").
- **Evidence:** the 14 schema files in `schemas/` pass 221 checks: 4 real producer folders (6.8k lines, 0 invalid); today's 12 notes (every old note refused, every migrated note accepted) and the project notes made from the 5 descriptors; 27 real needs items from two loops, which all validate and whose computed groups equal today's `needs.py` for every item it lists (20), with the same waiting-on-you and blocking counts; and hand-built cases, most of them mutations that must be refused.

## 1. (body cut for the fixture)
