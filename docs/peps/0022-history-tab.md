---
type: decision
id: "0022"
title: "The History tab: a track's decision records, memory lines and reports as rows, newest first and as a tree of what builds on what"
package: vibetracks
status: accepted
date: 2026-10-27
tags: [decision]
---

# 0022 — The History tab: a track's decision records, memory lines and reports as rows, newest first and as a tree of what builds on what

- **Amended 2026-10-27:** renamed Decisions → History (Zach: general-purpose history of decisions, reports, …: "I am not sure if
  we should call it that… maybe even more general purpose, just call it History, and then we can put lots of things into
  that history and relate them to each other: decisions, reports, etc."). The rows are unchanged (records, memory
  decisions / dead ends / gotchas / conventions, reports; the Kind column keeps them apart); the tab, its bundle key,
  the track file's field and the files are renamed, and `?tab=decisions` still opens the tab.
- **Status:** accepted; merged 2026-10-31. Built Oct 27 on lane `claude/vibetracks-decisions` as 0014, renumbered at the merge
  because 0014 had gone to the Overview landing page meanwhile (tag `archive/claude/vibetracks-decisions`).
- **Source:** Zach, 2026-10-27: "add a decision tree/analysis/report page to vibe tracks. The 'row' in this case is like
  a decision that we can see as a table (from most recent to oldest) or even as a tree that shows the dependencies (Use
  data UI of course to generate these views please). I think we should support using mermaid js for doing simple
  layouts, and also reactflow for more interactive layouts." His daily note, the same day: "a decision tree and like a
  thing that should the lineage of development history … look back and see all of the different decisions how they
  relate to each other … a view of all the various reports from most recent to oldest".
- **Builds on:** 0006 (tabs, the side peek), 0011 (views only read bundles), 0013 (the data-ui seam).

## 1. Decision

1. **A track note may declare `vibe-history: {repo, path}`** (or a list of them): a folder of `NNNN-slug.md`
   records (PEPs, ADRs) in a code repo, resolved through config.toml `[repos]` like `vibe-kpi`'s `{repo, path}`, and
   registered as a servable DIR root. A missing repo or folder is a problem line, never a crash. It points at files,
   so it is a writer-only key (`vt set` on the writer host, by a person).
2. **`vt state` reads each record's header into the track file's `history`** (`core/decisions.py`, `read_records`):
   one row per file with `ref`, `title`, `date`, `status`, `status_text`, `builds_on`, `amends`, `supersedes`,
   `depends_on`, `superseded_by`, `relations_text`, `source` (`<repo>/<path>/<file>`, never an absolute path) and
   `url` (`f/local/<key>/<file>`).
3. **An edge exists only where a record states it** (feedback_do_not_invent_undefined_relationships): a header line
   whose bold label starts with Builds on, Amends, Supersedes or "Superseded … by", ids taken from each line's first
   sentence only, naming a record of the same folder, never a date's digits, never itself.
   `tests/test_decisions_oracle.py` pins it against a hand-read oracle of 0001-0013 (23 edges).
4. **`vt remember --builds-on <id>`** (repeatable) writes `builds_on` on a memory line; the track file's memory entry
   carries it (and `supersedes`), as said.
5. **The History tab** (`static/history.js`, a `VT.trackTabs` tab, shown when the track has a row) builds the
   dataset `vt-dataui-history/1` in the page by reshaping only (P6): the records, the memory's decisions, dead ends,
   gotchas and conventions, and the reports, of the track and of each sub-track whose file the page has.
   `static/track-history.base` has three views: **Newest first** (a table, date descending), **Tree** (`graph`,
   `layout: {engine: flow}`, React Flow) and **Map** (`graph`, `layout: {engine: mermaid}`). A click on a node or a
   row opens data-ui's peek, where each relation is a link to the record it names.

## 2. Open

- **Not in an export yet:** `vt export` copies a track file by allowlist, and `history` is not on it.
