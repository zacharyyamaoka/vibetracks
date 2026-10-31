# report-meta/1: the header every report carries

Agreed 2026-10-27 between Vibe Tracks and the Proposal-report session (worktree
`/home/bam/bam_ws/.claude/worktrees/proposal-report-improvements-1c5275`, `docs/babble_report_general/report_meta.py`),
which already emits it. `report_templates/build.py` writes it for every page it builds.

## Where it sits

The **first element of `<head>`**, as JSON:

```html
<script type="application/json" id="report-meta">{"schema":"report-meta/1","type":"handoff", …}</script>
```

- `</` inside the JSON is written `<\/` so a string can never close the script.
- Placement: `<meta charset="utf-8">` first in `<head>`, then the header (the browser needs the charset within the first
  1024 bytes). The babble kit's `inject()` places it the same way. Readers may still open files as `utf-8-sig`.
- A reader takes the first `script#report-meta` and parses its text; a page without one is an untyped report (its
  `<title>` and file date are all a reader knows).

## Fields

| field | required | value |
|---|---|---|
| `schema` | yes | `"report-meta/1"` |
| `type` | yes | `handoff` · `memo` · `ledger` (this kit) · `compare` (the variant pick, owned by the Proposal-report session) |
| `title` | yes | the page's name, plain text |
| `verdict` | yes | one line: what is now true, with its material qualification |
| `created` | yes | UTC, `YYYY-MM-DDTHH:MM:SSZ` |
| `repo` | yes | the repo the work lives in (its folder name under `/home/bam`) |
| `where` | yes | where the work lives: `on main`, `not merged`, `queued for merge-ready`, or a short phrase (`read-only analysis; no code changed`) |
| `author` | yes | `{agent, model, session?}`: `agent` is `claude-code` or `codex`, `model` the raw model id |
| `branch` | no | the branch, when there is one |
| `track` | no | the Vibe Tracks track id |
| `run` | no | `[{label, kind, cmd, url?, what?}]`: `kind` is `server` (has a `url`), `file` (opens a file) or `command`; `cmd` is one physical line with absolute paths; `what` says what the reader gets there |
| `asks` | no | `[{q, recommendation, default}]`: each question for Zach, with the default taken if he says nothing |
| `links` | no | `{decisions: ["<repo>:<NNNN>"], reports: [<absolute path>], commits: ["<hash> <subject>"]}` |

All text is plain text, never HTML. Readers ignore fields they do not know; a new field is added here first.

## No review state in the file

A report never records whether it was reviewed, picked or dismissed. The page is immutable once handed over;
**Vibe Tracks keeps the review state** (To review, Reviewed, Picked), keyed by the report's path. So a report can be
copied, re-rendered or moved without losing or faking its review.

## Who owns what

- `handoff`, `memo`, `ledger` templates and this spec: Vibe Tracks, `report_templates/`.
- `compare` (variant pick, babble and prune): the Proposal-report session. Its comparison page is
  `/home/bam/bam_ws/reports/media/babble-report-general-2026-10-25.html`. This kit refuses `type: compare`, so the two
  never drift into two variant-pick templates.
