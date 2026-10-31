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

## Review layer: zoom, comments, Copy feedback for AI

Every kit page carries it (just before `</body>`), and any other report gets it with:

```bash
python3 report_templates/inject.py <report.html> [-o out.html]
```

`inject.py` rewrites in place without `-o`, adds nothing but the layer (one marked block before the last `</body>`),
keeps a BOM, and replaces an existing layer instead of adding a second, so re-running it is safe and upgrades old pages.

- **Zoom:** click any image (a video: hover it, then Zoom, which opens its current frame). The lightbox fits it to the
  window (small screenshots are scaled up), then the wheel, a pinch, `+` / `-`, a double-click or the toolbar zoom it;
  drag pans; `0` refits; `←` / `→` step through the page's images; Esc or a click on the dimmed backdrop closes. The
  caption is the figure's caption, else the alt text. Ctrl/Cmd/Shift-click on an image inside a link still follows the
  link; a page's own older click-to-zoom is pre-empted so every report behaves the same.
- **Comments:** select text, then the Comment chip; or hover an image, then Comment (also in the lightbox's toolbar).
  Ctrl+Enter saves, Esc cancels. A passage stays highlighted (the CSS Custom Highlight API: the page's markup is never
  changed) with a numbered marker in the right margin; an image gets a ring. Comments are anchored by their quoted
  text plus 32 characters before and after (a W3C TextQuoteSelector), never a DOM path, so they survive a re-render;
  one whose passage is gone says "not found on the page".
- **Panel:** lists the comments in document order, each with its section, Edit and Delete; an Overall note box on top.
  Its left edge drags to resize, the width is remembered across reports, Fold hides it behind a tab (also
  remembered). On a wide window the page makes room for it rather than sitting under it.
- **Copy feedback for AI** copies one Markdown packet: title, the report's path, its report-meta type / repo / branch /
  where / verdict (or "none" for an untyped report), then each comment as `> quoted passage` (or `> [image] alt
  (src)`) and the comment, in document order, then the overall note.
- **Storage:** `localStorage`, comments keyed by the page's path (`report-review:<path>`), panel size in
  `report-review:panel`. Every read and write is guarded; where storage throws (some `file://` setups, private
  windows) the panel says comments last only for the tab, and everything else works.
- **Isolation:** the UI lives in a shadow root (the report's CSS cannot restyle it, its text is not part of the
  report's text), and the vendored libraries are inlined inside one function, so the page gains no globals except
  `window.__reportReviewLayer`. Light and dark follow the report's `data-theme`, else the OS.

| Element | Off-the-shelf part (exact name + version) | Behaviour that must survive |
|---|---|---|
| Lightbox: fit, wheel / pinch / double-click zoom, drag pan, ←/→, Esc, backdrop close, caption, toolbar | `viewerjs` 1.15.2 (Chen Fengyuan, MIT), `vendor/viewerjs-1.15.2.min.{js,css}` unmodified | opens from any report image; small images fit up to the window; `+` / `-` / `0` keys (ours, ~10 lines over `viewer.zoom`); zoom tooltip is click-through (CSS), or the drag after a zoom is lost |
| Text anchoring: Range → {exact, prefix, suffix} and back, fuzzy re-find | `dom-anchor-text-quote` 4.0.2 (Randall Leeds, the Hypothesis anchoring lineage, MIT) + `dom-anchor-text-position` 4.0.0 + `diff-match-patch` 1.0.5, bundled with esbuild | a comment finds its passage after the page re-renders and every offset shifts |
| Highlights | the browser's CSS Custom Highlight API (`CSS.highlights`, `::highlight()`) | the report's DOM is never wrapped or edited; translucent boxes drawn in the overlay where the API is missing |
| UI isolation | the browser's Shadow DOM (`attachShadow`) | report CSS never reaches the panel; panel text never enters the anchoring text |
| Comment panel, composer, markers, packet | ours (`review-layer.js` / `.css`); the copy and `localStorage` conventions follow the babble gallery (`Copy direction`, keyed by `location.pathname`, textarea fallback) | panel resizes, remembers, folds; packet order is document order |
| Considered, not taken | PhotoSwipe 5.4.4 (needs image sizes up front, wheel-zoom opt-in, no caption without a plugin); medium-zoom (no pan / zoom levels); @panzoom/panzoom (no lightbox); @recogito/text-annotator 4.3.7 (far larger, its own UI model, anchors by position); @apache-annotator/dom 0.2.0 (pulls core-js runtime) | |

Vendored versions, checksums and the bundle command: [`vendor/README.md`](vendor/README.md).

Tests: `python3 -m pytest -q tests/test_report_templates.py`, and in a browser
`node tests/browser/review_layer.mjs` (Playwright; `VT_PLAYWRIGHT=<path to playwright/index.mjs>` when this checkout's
`storybook/node_modules` has none). Captures of the layer on real pages: `docs/report/capture_review_layer.mjs`.
