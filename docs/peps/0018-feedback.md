---
type: decision
id: "0018"
title: "Feedback: a person files Positive/Negative, Observed, Desired, and it is an issue like any other"
package: vibetracks
status: proposed
date: 2026-10-29
tags: [decision]
---

# 0018 — Feedback: a person files Positive/Negative, Observed, Desired, and it is an issue like any other

- **Status:** proposed 2026-10-29; built on lane `lane/vt-feedback` from `main` @ 2237171, not merged.
- **Source:** Zach, 2026-10-29, in chat; his words are binding and quoted in §1.
- **Builds on:** 0011 (records are said, never measured; §6 `act/*`), 0016 (the issue tracker: vt-issue/1, the proof and
  work states), 0017 (the push that redraws the page within a second).
- **Amended by 0020 (2026-10-30):** two plain boxes of words and pictures; the "desired?" hint is gone; polarity is optional.
- **Changes:** PEP 0016's "no one types an issue" (§6 there). A person now files and edits feedback; issues stay, and
  feedback is the general frame around them.

## 1. Zach's words (2026-10-29)

- "each track should have a tab called Issues Tracker or just Issues ... It should be a simple table. and I as a human
  should be able to edit it as well."
- "Sometimes it can be positive as well, in that case we want to like add something that says I really like how that
  was."
- "Ok I like the word feedback ... Feedback is basically how we kinda iteratively stay on course."
- "lets please add a tab for Feedback. In there is like a table: Positive/Negative, Observed, Desired."
- "I think it was important to state what the desired was. just saying something is bad is not enough. you need to say
  how it should be different..."

## 2. Criteria

| # | Criterion | Weight |
|---|---|---|
| C1 | A person writes and edits it, on every track, in a simple table | 30 |
| C2 | The desired state is asked for, never silently optional | 20 |
| C3 | Additive: every producer, record, bundle and story without feedback unchanged | 20 |
| C4 | One machine: a person's row is an issue, so PEP 0016's proof and work apply unchanged | 20 |
| C5 | Calm: one table, one muted count, nothing new waits on Zach | 10 |

| Option | C1 | C2 | C3 | C4 | C5 | Total |
|---|---|---|---|---|---|---|
| **A. A `feedback` record, folded into `issues.items`; a plain table per track** | 5 | 5 | 5 | 5 | 4 | **97** |
| B. Persons write `issues.jsonl` lines through vt serve | 4 | 5 | 2 | 5 | 4 | 79 |
| C. A separate feedback list beside the issues | 5 | 5 | 5 | 1 | 2 | 72 |

B makes vt serve write a producer's file (vt-issue/1 is the producer's alone, and a person's words would not sync as
records do). C is the "two machines that drift apart" PEP 0016 §4 rejected. A's C5 is 4: the tab adds one count.

## 3. The contract (additive)

### 3.1 vt-issue/1 gains three optional fields

`polarity` (`positive` | `negative`; **absent is negative**, for every kind), `observed` and `desired` (text, at most
2000 characters). A producer may now write a `kind: feedback` line with them. `vt check` validates them through the
schema; every line written before stays valid.

### 3.2 A person's feedback: vt-record/1 `type: feedback`

```
{type: feedback, track, by, kind: filed | override, target: {kind: issue, id}, polarity?, observed?, desired?,
 title?, withdrawn?}
```

- **`kind: filed`** is a row of the person's own. Its id is minted when the first record is written, `fb-<8 hex>`.
  An edit is a later record with the same target that carries only the fields it sets; **the latest wins, field by
  field** (by `ts`, then the order read, as every record). `withdrawn: true` takes the row off the list and the records
  stay (never a hard delete); `withdrawn: false` puts it back.
- **`kind: override`** edits a producer's row (its id): `polarity`, `observed`, `desired` only (the schema refuses
  `title` and `withdrawn` there). It is folded over the producer's latest line; the producer's file and its other
  fields stay the producer's.
- Records go where a person's acts already go, synced like the rest; `by` says who (a person, or an agent by the CLI).

### 3.3 What `vt state` computes

The fold (`issues.fold_feedback`) makes each person's row an issue line of kind `feedback` (`filed_as: person`,
`reported` = its first record, `title` = its own, else its observed, else its desired) and folds each override over its
producer's line. Both join `issues.items`, so PEP 0016's proof (unguarded until a test guards it) and work (leases)
apply unchanged. An item gains `polarity`, `observed`, `desired`, `filed_by` and `edited` **only when there is one**:
a bundle with no feedback is byte for byte what it was (`tests/test_feedback.py` holds the issues fixture's bundle to its
committed copy). A producer's id wins over a person's, and an override of an id no producer filed adds nothing.

### 3.4 Writes

- `POST act/feedback {track, id?, polarity?, observed?, desired?, withdrawn?}` (`views/act.py`): act/set's guards (this
  launch's token, this page's Origin, a loopback Host) and the capability `edit`. No `id`: a new row, `polarity` required.
  An `id`: that row, which the bundle must show on that track (`filed` for a person's, `override` for a producer's; a
  producer's row is never withdrawn, 409). Refused: observed AND desired both empty (as the row would be after the edit);
  an empty desired alone is allowed, and the page asks for it. Text is stored as typed. The answer names the row
  (`issue`), so the page shows it before the next bundle carries it.
- CLI, the same verb for an agent:

```
vt feedback <track> add --positive|--negative --observed "…" --desired "…" [--title "…"]
vt feedback <track> edit <id> [--positive|--negative] [--observed "…"] [--desired "…"]
vt feedback <track> withdraw <id>
```

## 4. The page

- **A Feedback tab on every track** (`static/feedback.js`, track.js's `VT.trackTabs` slot), its muted count the open
  negatives (negative, not closed on main). One plain table, newest first (an edit never moves a row): **±** (a small
  green + or red −), **Observed**, **Desired**, **Status** (vt state's proof · work words, "unguarded · ready"),
  **Source** (the person or agent, the producer's folder, or "vt state"), **Filed** (ago).
- **Add feedback** is the first row: the ± toggle, two text areas, Enter in Desired (or the button) saves; Enter in
  Observed moves to Desired; Shift+Enter is a new line. **Edit in place:** a click on any Observed or Desired cell (or a
  person's own ±) opens it; Enter or leaving it saves, Escape cancels and sends nothing. A person's row has Withdraw.
- A negative row with no desired state shows a quiet amber **desired?**: "a complaint without the desired state is half
  the signal".
- Filter chips **All · Negative · Positive · Open** (Open: not closed), each with its count; the filter is in the URL.
- **No page jump.** A sent row or edit shows at once, in the place it keeps, marked "saving" until the next bundle
  carries it (PEP 0017's push makes that under a second); a refusal takes it back and says why.
- Text wraps, never clipped, rendered as typed. Below 720 px each row is a block with its cells labelled.
- **WHY a plain `<table>`, not data-ui's Table:** the vendored kit's table view has no inline edit (its edits go
  through the record peek), and the kit stays vendored whole and unpatched (PEP 0013).
- **The global page** is labelled **Feedback** in the sidebar (`#/feedback`; `#/issues` still opens it), and its
  Table leads with ±, Observed and Desired (`static/issues.base`).

## 5. Checks

- `tests/test_feedback.py`: the fold's case table (create, an edit wins field by field, a tie, withdraw and back, the
  title rule, absent polarity, an override and its later edit) with **8 one-line mutants**, each caught; vt state over
  `fixtures/feedback` (every row by hand, the withdrawn row gone and its record on the timeline, the override keeping
  the producer's proof, both validators, `vt check --strict`); the issues bundle byte for byte; the schemas; act/feedback
  (a new row, an edit, an override, a withdraw; 11 refusals; token, Origin, capability); `vt feedback` add / edit /
  withdraw end to end on two machines, drained, checked and computed; the page's rows and the global dataset under node.
- `storybook/stories/pages/Feedback.stories.js` over `storybook/fixtures/bundle-feedback`: the tab and its count, the
  rows' order, adding a negative with its desired (the body sent, the row on top, the Add row not moved), editing in
  place (Escape sends nothing, Enter sends only the change), a positive row's green + and a negative's red −, the
  desired? hint on exactly the right rows, the four filters.

## 6. Gaps

| id | gap | here |
|---|---|---|
| F-1 | A person's row cannot name a test yet, so it stays unguarded until one does; the guard is vt-issue/1's `test` | an agent who writes the test can file a producer line with the same words |
| F-2 | A share's export does not carry `issues` (PEP 0016 I-1), so a share's Feedback tab is empty and read-only | owner bundle only |
| F-3 | /rate notes are not read as feedback rows; a producer that turns them into vt-issue/1 `kind: feedback` lines would be | the contract is ready for it |
| F-4 | Two people editing one cell at once: the later record wins, with no conflict shown | records are latest-wins everywhere |
