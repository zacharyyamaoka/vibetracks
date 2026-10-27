# Report templates

One command turns a JSON payload into one self-contained HTML report (CSS, script, images and video inlined; nothing
loads from the network):

```bash
python3 /home/bam/vibetracks-decisions/report_templates/build.py <payload.json> <out.html>
```

The payload is `{"meta": {...}, "subtype": "...", "sections": [...]}`. `meta` is the [report-meta/1](SPEC-report-meta.md)
header without `schema`; the kit writes it first in `<head>` so Vibe Tracks can track the report until Zach reviews it.
A missing or malformed field stops the build with a message naming it (`meta.verdict is missing`). Media paths are
absolute or relative to the payload file. Write the page to the main checkout's `reports/media/` (a page with media
is over the text-page budget) and hand it over with the open fence.

Worked examples, each a real report rebuilt with the kit: [`examples/`](examples/) (`handoff.json`, `memo.json`,
`ledger.json`).

## Pick the type

| `meta.type` | for | subtypes | the reader is asked to |
|---|---|---|---|
| `handoff` | something built or fixed and running | `build` (default), `bug` (needs `root_cause`) | run it, then merge or answer the asks |
| `memo` | a question answered: research, a decision, results, an explainer | `decision` (default; needs `criteria`, `options`, `decision`), `results`, `explainer` | accept or override the recommendation, or just know |
| `ledger` | an inventory checked row by row: audits, status, plans | `audit` (default), `status` | vote per row, answer the asks |
| `compare` | N variants side by side | owned by the Proposal-report session, not this kit | pick or splice |

## Shared rules (Zach's)

- **Verdict first:** `meta.verdict` is the bold line under the title, with `meta.where` (and the branch) beside it.
- **Look first:** the first media is on the first screen. A handoff's `hero` is a muted, looping mp4 with controls
  (`gif` is written beside the page as the fallback); a memo's `hero` is its first chart.
- **Run bar:** `meta.run[]` becomes one label line and one one-line fence each, with a Copy button and, for a
  `server`, an is-it-up dot that probes its `url`.
- **Calm:** no busy header, nothing sticky over the content, images never cropped, at most two levels of
  `details` (the kit refuses a third), no sideways scroll at 390 px.
- **Decision surface:** every report ends with Done and proved / Left / Needs you (`meta.asks`) / Deliberately not
  done, then the links (`meta.links`).

## Parts (the skeleton, in page order; the kit orders them, not the payload)

- **handoff:** `hero` {`video`, `gif`, `caption`} or {`image`} · `changed`* · `proof`+ · `root_cause` {`symptom`,
  `cause`, `fix`} · `surface`
- **memo:** `question` {`text`} · `hero` · `recommendation` · `criteria` {`items`: [{`name`, `weight`, `why`, `short`}]}
  · `options` {`items`: [{`name`, `scores` (1–5 per criterion)}], `recommended`} (the kit computes the weighted score)
  · `evidence`* · `decision` · `sources` {`items`: [{`text`, `ref`}]} · `surface`
- **ledger:** `summary` {`note`} (counts come from the rows) · `needs` {`details`: {ask q: html}, `todo`: [{`title`,
  `html`}]} · `findings`* · `rows` {`items`: [{`id`, `when`, `title`, `state`: done|left|blocked|failed, `label`,
  `evidence`, `note`, `needs`}], `vote`: [options], `columns`} · `sources` · `surface`
- **surface** (all types): {`done`: [html], `left`: [html], `not_done`: [html]}; Needs you is `meta.asks`.

Any part takes `title`, `intro` (html) and `collapsed: true` (a `details` section), and most take `blocks`.

## Blocks

`html` {`html`} · `list` {`items`, `ordered`} · `figures` {`items`: [{`src`, `caption`, `tag`, `href`}], `cols`} ·
`video` {`src`, `gif`, `caption`} · `table` {`columns`, `rows`, `numeric`, `caption`, `collapsed`} · `chart`
{`chart`: line|stacked|hbar|donut, `title`, …; inline SVG with a Table disclosure} · `heat` {`columns`, `rows`:
[{`label`, `values`}]} · `kpis` {`items`: [{`label`, `value`, `detail`}]} · `code` / `output` {`text`, `title`,
`status`: pass|fail} · `checks` {`items`: [{`claim`, `result`, `status`}]} · `details` {`summary`, `blocks`}.

Text fields are plain text; `html`, list items, table cells, surface items and ledger cells are HTML you write. A
`src` or `href` beginning with `http` is refused unless it is a `run[].url`.

Tests: `python3 -m pytest -q tests/test_report_templates.py`.
