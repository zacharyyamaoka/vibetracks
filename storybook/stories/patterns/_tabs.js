// The track-tabs and README stories' shared harness: the home's real files for the README (readme.js, stock marked +
// DOMPurify), the Results tab (results.js over <vt-pivot>), the kept parts (keep.js); synthetic inputs in the track
// document's own shape (trackDoc.files, vibetracks/home/detail.py#page_files); and a fetch shim answering
// ../kpi/doc|runs|facets for the story's track from the committed synthetic fixtures. Nothing here draws.
import '@home/vendor/perspective/css/pro.css';
import '@home/cards.css';
import '@home/pivot.css';
import '@home/vt-peek.css';
import '@home/tabs.css';
// WHY the vendored files themselves: the live page loads exactly these lazily (readme.js lib()); a side-effect import
// sets window.marked and window.DOMPurify first, so the stories run the same builds with no network.
import '@home/vendor/marked/marked.umd.js';
import '@home/vendor/dompurify/purify.min.js';
import '@home/vt-peek.js';
// the KPI document a track's Results tab and Overview read is assembled from the bundle by kpi-chart.js (VT.kpi.load)
import '@home/kpi-chart.css';
import '@home/kpi-chart.js';
import '@home/kpi-live.css';
import '@home/kpi-live.js';
import '@home/cards.js';
import '@home/pivot.js';
import '@home/keep.js';
import '@home/readme.js';
import '@home/results.js';
import serverWasm from '@home/vendor/perspective/wasm/perspective-server.wasm?url';
import runs from '../../fixtures/synthetic/pivot-runs.json';
import facetsFixture from '../../fixtures/synthetic/facets.json';
import kpiDoc from '../../fixtures/synthetic/kpi-doc.syn.json';
import { facetsWithUrls } from './_facets.js';

// The pivot's engine from the same vendored files (Pivot.stories.js does the same; see its WHY).
window.VT.pivot.engine.serverWasm = serverWasm;
window.VT.pivot.engine.load = () => Promise.all([
  import('@home/vendor/perspective/cdn/perspective.js'),
  import('@home/vendor/perspective/cdn/perspective-viewer.js'),
  import('@home/vendor/perspective/cdn/perspective-viewer-datagrid.js'),
]);

export const FACETS = facetsWithUrls(facetsFixture);
export const RUNS = runs;
const media = import.meta.glob('../../fixtures/synthetic/facet-media/*.png', { eager: true, query: '?url', import: 'default' });
// absolute: a README image path starting with "/" is a file on the producer's machine (readme.js serves it via ../media)
export const IMAGE = new URL(media['../../fixtures/synthetic/facet-media/conv-m.png'], location.href).href;

// ------------------------------------------------------------------ ../kpi/* for the story's track
const before = window.fetch.bind(window);
export const tabCalls = [];
window.fetch = (input, init) => {
  const url = typeof input === 'string' ? input : input && input.url;
  const m = /^\.\.\/kpi\/(doc|runs|facets)\?track=([^&]+)/.exec(url || '');
  if (!m) return before(input, init);
  tabCalls.push(url);
  const track = decodeURIComponent(m[2]);
  const body = m[1] === 'doc' ? Object.assign({}, kpiDoc, { track })
    : m[1] === 'runs' ? { track, total: runs.length, runs }
      : { track, facets: FACETS, problems: [] };
  return Promise.resolve(new Response(JSON.stringify(body), { status: 200, headers: { 'Content-Type': 'application/json' } }));
};

// ------------------------------------------------------------------ the track document's files block
const blobs = new Map();
/** A blob: URL of a body (the README or a tab's HTML), the way the route would serve it, made once per body. */
export function served(body, type) {
  const key = `${type}\u0000${body}`;
  if (!blobs.has(key)) blobs.set(key, URL.createObjectURL(new Blob([body], { type })));
  return blobs.get(key);
}
const DAY = 86400;
/** trackDoc.files (detail.page_files), built from a story's args. now: the fixture clock (seconds). */
export function files({ readme, readmeState, readmeAgeDays, tabs, kpi, problems }, now) {
  const out = { readme: null, tabs: [], problems: problems || [], kpi: !!kpi, runs_stamp: kpi ? 'synthetic-3000' : null };
  if (readme != null || readmeState === 'missing') {
    const mtime = now - (readmeAgeDays == null ? 0.02 : readmeAgeDays) * DAY;
    const text = String(readme || '');
    out.readme = { path: '/home/fixture/out/kpi/README.md', bytes: readmeState === 'too_big' ? 300 * 1024 : new Blob([text]).size, mtime,
      missing: readmeState === 'missing', too_big: readmeState === 'too_big', href: served(text, 'text/markdown') };
  }
  (tabs || []).forEach((t, i) => {
    const html = t.html || '';
    out.tabs.push({ i, title: t.title, path: t.path || `/home/fixture/out/tabs/tab-${i}.html`, bytes: t.state === 'too_big' ? 9 * 1048576 : new Blob([html]).size,
      mtime: now - (t.ageDays == null ? 0.1 : t.ageDays) * DAY, missing: t.state === 'missing', too_big: t.state === 'too_big', href: served(html, 'text/html') });
  });
  return out;
}
/** A derive builder (Pages › Track tabs): the fixture track's document with the story's files block. */
export const withFiles = (args) => ({ track: (doc) => Object.assign(doc, { files: files(args, Date.parse(doc.generated_at) / 1000) }) });

// ------------------------------------------------------------------ synthetic content
export const README = `# Grasp lab: where the track stands

*Written by the synthetic loop. It rewrites this file when the champion, a milestone or a gate changes.*

## The bench

One fixed battery that every model is scored on, in three tiers that each count once:

- **T0:** single objects on a table.
- **T1:** bins of 5 to 20 objects.
- **T2:** deformables: cloth, bags, cable.

## The one number

**Successful picks per minute = 60 × success ÷ mean computation time**, across the bench.

## Where the frontier is

| | SPPM | Success | Time |
|---|---|---|---|
| **Champion conv-m** | 14.7 | 51.0% | 2.1 s |
| Fastest reliable: ptx-s | 33.9 | 52.4% | 0.93 s |

## What is being tried now

1. A diffusion sampler on the T2 tier.
2. A larger point transformer.
`;
export const CODE_README = `# Reading the bench

\`\`\`python
sppm = 60 * successes / compute_s_sum   # a ratio of sums, never a mean of ratios
\`\`\`

| Tier | Environments | Runs |
|---|---|---|
| T0 | 5 | 1,250 |
| T1 | 5 | 1,000 |

![Conv M at work](${IMAGE})

Inline \`code\`, a [link out](https://example.org) and a [relative link](notes.md), which is not followed.
`;
export const LONG_README = `${README}\n${Array.from({ length: 14 }, (_, i) => `## Note ${i + 1}\n\nA paragraph long enough to wrap twice in the README card, which keeps going so that the collapsed view has far more below the fold than above it, ${'and more words '.repeat(6)}.\n`).join('\n')}`;
export const HOSTILE_README = `# Sanitised

<script>window.__readmeInjected = true</script>
<img src="x" onerror="window.__readmeInjected = true">
<a href="javascript:window.__readmeInjected = true">a javascript: link</a>

Only this text and the heading survive.
`;
export const TAB_HTML = `<!doctype html><meta charset="utf-8"><title>Hello tab</title>
<style>body{font:14px system-ui;margin:16px;color:#222}</style>
<h1 id="hello">Hello from a custom tab</h1>
<p id="probe">probing…</p>
<script>
  let reached = 'no';
  try { reached = parent.document ? 'yes' : 'no'; } catch (e) { reached = 'blocked'; }
  document.getElementById('probe').textContent = 'scripts run · parent ' + reached + ' · origin ' + self.origin;
</script>`;

/** Leave no kept part (a pivot, a tab's frame) showing over the next story. */
export const cleanup = () => () => { if (window.VT.keep) window.VT.keep.hideAll(); if (window.VT.cards) window.VT.cards.hide(); };
