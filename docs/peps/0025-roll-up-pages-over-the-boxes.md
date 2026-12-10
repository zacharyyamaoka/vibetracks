---
type: decision
id: "0025"
title: "The roll-up pages over the boxes: Home, Review, Feedback, and a parent's roll-up"
package: vibetracks
status: accepted
date: 2026-11-25
tags: [decision]
---

# 0025 — The roll-up pages over the boxes: Home, Review, Feedback, and a parent's roll-up

- **Status:** accepted 2026-11-25, on `vt/rollups` (lane E of the Vibe Tracks Agent, scored by `~/vibetracks_agent`'s
  ruler v1: S3.1, S3.2, S3.3, S3.4, and S2.1's Feedback count).
- **Source:** Zach's Daily Note, Nov 24 2026, "# Vibe tracks", frozen in `vibetracks_agent/OBJECTIVES.md` §3:
  "the home view I think to me just looks like a stock data-ui table with perhaps a couple of different views / we have
  some quick pressets we can filter it by and of course its like hericaily so you can expand and fold as you desire";
  "for the review page we should basically be using the exact same like review page we do for each track the only
  difference is now we incluide the things accross all of the tracks.."; "For feedback I think we can use the exact same
  feedback that we use on each track"; "its vibe tracks though that can like roll up certain measurements from the
  children for example like state, number of agents etc."; and his Oct 14 rule (PROJECT - Vibe Tracks): "A dot is always
  the track's own state, and a worse sub-track shows as a pip."
- **Builds on:** 0013 / 0021 (a screen is a dataset and a `.base` that data-ui draws), 0020 (Principle #1, parity), 0024
  (boxes are the tracks; `GET /tree.json`).
- **Changes:** what Home, Review, Feedback and a parent's sidebar row show **when the tree file lists a box** (PEP 0024 §6);
  with no box listed, all four are exactly as before. Amends PEP 0024 §1 C1 by one write (§5 below).

## 1. Criteria

| # | Criterion | Weight |
|---|---|---|
| C1 | One look to learn: each roll-up is the stock part a box's own page uses (data-ui, the viewer's Needs-you and Feedback views), never a look of our own | 30 |
| C2 | Truthful: every number is computed once by vt serve from what a box already publishes (P6), never by the page and never a field a box adds for Vibe Tracks | 25 |
| C3 | A box stays its own: nothing here writes a box, except the one feedback note a person asks for, in the box's own format | 20 |
| C4 | Zach's note tracks keep working (they are rows on Home; their own Review and Feedback stay one click away) | 15 |
| C5 | Small: the seam only, next to boxes.js; the next lanes (view menu, `vt new`) untouched | 10 |

| How Review shows the waits | C1 | C2 | C3 | C4 | C5 | Total |
|---|---|---|---|---|---|---|
| **A. The viewer's `<bb-needs-you>`, vendored, one per track (By track) and one over the union (All)** | 5 | 5 | 5 | 4 | 4 | **94** |
| B. A data-ui table of waits with a Track column | 2 | 5 | 5 | 4 | 5 | 74 |
| C. Today's Review inbox fed the boxes' waits | 1 | 4 | 5 | 5 | 3 | 62 |

B is a second look for the same list (a box's own page draws its waits with `<bb-needs-you>`); C is a look no box has.

## 2. A parent's roll-up (S3.4): `GET /tree.json` `tracks[].rollup`

vt serve adds, per track, what its subtree says (`core/rollups.py` `roll_up`, pure over the view's tracks):

```json
"rollup": {"agents": 3, "below": 4, "worse": "needs_you", "counts": {"blocked": 1, "working": 1, "done": 1, "idle": 1}}
```

- **`agents`**: `agents_working` summed over the track and every descendant (the box format's `agents/<name>.md` with
  `status: working`). A leaf's is its own.
- **`below`**: how many descendants; **`counts`**: their `status.json` words, as the boxes wrote them.
- **`worse`**: the state word of the worst descendant when it is worse than the track's own, else null. **Worse means it
  waits on someone or is broken**: `needs_you` (a `blocked` box), then `error` (a box whose folder is gone or is no box any
  more). WHY not "working under an idle parent": a busy child is not a worse one, and Claude's sidebar has one attention
  colour (amber, "waits on you"); a pip for every busy child would be on most parents all day and mean nothing.
- **Archived descendants are left out** (they are out of the work); pinned and sectioned ones are in (a pin or a section is
  where a row is shown; its parent is kept, PEP 0024 §2).
- Read per request from the files' stats, like the rest of `/tree.json`, so a child's `status.json` changing on disk
  moves its parent's row within the sidebar's one-second poll.

The sidebar draws it on a box row: the row's **own** dot, a pip when `worse` is set (its label names the blocked
sub-tracks), and the agents working across its subtree as the row's count. WHY the own dot, where a note track's parent
leads with its subtree's dot (V-11): S3.4 asks for "its own state, plus a pip", and a box's own state is the box's own word.

## 3. Home (S3.1): one `<data-views>` over one row per track

- **Rows:** each box in the tree's order (`parent` its parent's id), then each note track (their own tree); columns read
  from each box: state, the roll-up below it, agents working across its subtree, its waits, its objective and value
  (`status.json` `kpi`), last activity. A note track's row carries vt state's words; what a box format has and a note does
  not is left empty, never a 0.
- **The `.base`** (`static/rollups-home.base`): three table views, **Active**, **Done**, **All tracks**, in that order, each
  `tree: {parent: parent}` (data-ui CONTRACT §10: TanStack sub-rows, a fold chevron per parent, every parent open), each
  a filter on `phase`. A row whose parent is filtered out starts at the top level (§10), so Done lists the done boxes and
  nothing else. `open: link` to the track's page.
- With no box listed, Home is today's four views, unchanged.

## 4. Review (S3.2) and Feedback (S3.3)

- **`GET /rollup/review.json`**: every box's open asks, each carrying its track: the box's own `site/data/state.json`
  `needs` when it has one (what the box's own Needs-you shows), else its `ideas.md` "Suggestions for …" open lines and
  `status.json` `blocked_on` (what the fold reads; an item's ask is its bold lead, `- [ ] **The ask.** more`, else its
  first sentence, and its text the whole item). `/tree.json`'s `waits` is the length of that same list. Review draws
  them with the viewer's `<bb-needs-you>` (vendor/blackbox-viewer, `tools/vendor_blackbox_viewer.py`), presets
  **By track** (the default: one per track, the track's name as its title; WHY first: across boxes, which box asks is
  the first thing to know) and **All** (one over the union, blocked first, each ask open so its source line names its
  track). Clicking an ask opens its box's page, `#/track/<id>`; a list's title opens the box.
- **`GET /rollup/feedback.json`**: every box's `feedback/*.md`, one row each, read as the viewer's fold reads them (front
  matter, the `# ` title, `## Observed / Desired / Why`, the body), plus `track` and `track_id`. Feedback draws them with
  the box's own Feedback views (the viewer's `pages/site/feedback.base`, vendored, read at run time), plus a Track column
  and a **By track** preset; a row opens the note in data-ui's side panel.
- `/tree.json`'s top-level **`feedback_open`** (the boxes' notes not done, closed or withdrawn) is the sidebar Feedback
  row's count. With no box listed, Review and Feedback are today's pages; with boxes, today's notes pages stay at
  `#/review?notes=1` and `#/feedback?notes=1`.

## 5. The one write into a box: `vt box-feedback` and `POST act/boxfeedback`

S3.3: "Adding feedback here asks which track and writes one note into that box's `feedback/`, in the box's format, which
is the one write into a box Vibe Tracks makes (S1.2)."

| CLI | act body | Page control |
|---|---|---|
| `vt box-feedback <track> <words…> [--title] [--positive] [--desired] [--why] [--from] [--json]` | `{track, observed, title?, polarity?, desired?, why?, from?}` | Feedback's Add feedback form (`rufbadd`) |

- Writes exactly one new file, `feedback/<YYYY-MM-DD>-<slug>.md` (`-2`, `-3` … when taken), created exclusively:
  front matter `id: fb-<8 hex>`, `polarity`, `added`, `from` (given, else git's `user.name`, else left out), then
  `# <title>` (given, else the first line of the words, at most 80 characters, cut at a word), `## Observed` (the words as
  typed), `## Desired`, `## Why`. Nothing else in the box, no commit, no stage: the box's own agent files it.
- The same four checks as every write and the bundle's `edit` capability; the owner's page only. `core/parity.py`
  `BOX_WRITES` holds the three halves (the third is the note itself: a person writes one in the folder by hand).

## 6. Out of scope here

The view menu, `vt new`, Pause/Resume, answering a box's ask from Review (a box's asks are answered in the box), editing a
box's note from the side panel (the note is the box's; open it in its folder).
