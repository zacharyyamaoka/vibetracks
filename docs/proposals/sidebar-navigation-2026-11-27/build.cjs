#!/usr/bin/env node
/* Builds the sidebar-navigation babble round (2026-11-27): the live prototype page and the gallery spec, whose
   walkthrough snapshots are rendered here from proto.js, the same state machine the live page runs.

   node build.cjs --tree <tree.txt> --out <media dir> --meta <meta.json> --report <gallery.html>
   The tree (Zach's real 71 tracks) and every output stay in the gitignored reports/media; this folder holds code only. */
'use strict';
const fs = require('fs'), path = require('path'), { execFileSync } = require('child_process');
const P = require('./proto.js');

const arg = (k) => { const i = process.argv.indexOf('--' + k); return i > 0 ? process.argv[i + 1] : null; };
const treePath = arg('tree'), outDir = arg('out'), metaPath = arg('meta'), report = arg('report');
const D = P.parse(fs.readFileSync(treePath, 'utf8'));
const meta = metaPath && fs.existsSync(metaPath) ? JSON.parse(fs.readFileSync(metaPath, 'utf8')) : {};

const BI = 'backlash_identification_agent', GR = 'grasp_agent', DX = 'robotdx_agent', PP = 'pick_and_place_pipeline_agent', RA = 'robot_activity_agent';
const L = ['Open Backlash Identification', 'Hop to Grasp Agent', 'Return to Backlash Identification', 'Jump to RobotDx Agent'];
const open = (id, via) => ({ type: 'open', id, via });

/** One journey per mode, the same four moments from Home (the first is each hero's picture, so the grid shows the ideas apart): each step's actions, its caption, and `hook`: the attribute of the
 *  control in this step's picture that leads to the next step (it gets data-story-to, so a click there advances). */
const JOURNEYS = {
  focus: [
    { a: [open(BI, 'palette')], hook: `data-id="${GR}"`, cap: 'From Home: Ctrl+K · “backl” · Enter (1 move). Arriving from search folds every branch it is not on: {rows} rows instead of 71, with its parents and their siblings kept. ◎ in the Tracks header (Obsidian’s auto-reveal button) turns it off.' },
    { a: [open(GR, 'side')], hook: `data-id="${BI}"`, cap: '1 click{scrolled}: Grasp sits beside Trajectory Tracking. A click inside the sidebar never refolds it, so nothing moves under the pointer.' },
    { a: [open(BI, 'side')], hook: `data-fold="${RA}"`, cap: '1 click{scrolled}: the branch is still open.' },
    { a: [{ type: 'fold', id: RA }, open(DX, 'side')], hook: null, cap: '2 clicks{scrolled}: unfold Robot Activity, open RobotDx. Click ◎ to turn it off and keep only the reveal.' },
  ],
  filter: [
    { a: [{ type: 'filter', q: 'backl' }, open(BI, 'filter')], hook: 'data-filter', cap: 'From Home: / · “backl” · Enter (1 move). The tree narrows in place to {matches} of 71; parents stay, dimmed, so the path reads top to bottom.' },
    { a: [{ type: 'filter', q: 'grasp' }, open(GR, 'filter')], hook: 'data-filter', cap: '/ · “grasp” · Enter (1 move).' },
    { a: [{ type: 'filter', q: 'ident' }, open(BI, 'filter')], hook: 'data-filter', cap: '/ · “ident” · Enter (1 move): typing again, every time.' },
    { a: [{ type: 'filter', q: 'dx' }, open(DX, 'filter'), { type: 'clearFilter' }], hook: null, cap: '/ · “dx” · Enter, then Esc (1 move): the filter clears and the whole tree comes back, revealed at RobotDx.' },
  ],
  hoist: [
    { a: [{ type: 'hoist', id: PP }, open(BI, 'side')], hook: `data-id="${GR}"`, cap: 'From Home: ⤢ on Pick and Place (it shows on hover), then Backlash Identification (2 clicks). The sidebar is that branch alone, {rows} rows, with its parent one click up.' },
    { a: [open(GR, 'side')], hook: `data-id="${BI}"`, cap: '1 click{scrolled}.' },
    { a: [open(BI, 'side')], hook: 'data-up', cap: '1 click{scrolled}.' },
    { a: [{ type: 'up' }, open(DX, 'side')], hook: null, cap: '‹ up to BAM Robotics Agent ({rows} rows), then RobotDx (2 clicks{scrolled}). A track searched from outside the zoom moves the zoom to its top-level agent.' },
  ],
  recent: [
    { a: [open(BI, 'palette')], hook: 'data-palette', cap: 'From Home: Ctrl+K · “backl” · Enter (1 move). Above a folded tree sit the last 5 tracks you opened (simulated here) and the ones working now. It leads Recent; the tree opened just its branch, further down.' },
    { a: [open(GR, 'palette')], hook: `data-id="${BI}"`, cap: 'Grasp is not on the shelf and its branch is out of view: Ctrl+K again (1 move). Recent now leads with Grasp.' },
    { a: [open(BI, 'recent')], hook: 'data-palette', cap: '1 click in Recent. Opening from Recent keeps its order, so no row jumps under the click.' },
    { a: [open(DX, 'palette')], hook: null, cap: 'Ctrl+K (1 move): RobotDx is idle, so Working now does not hold it, and the shelf is the view.' },
  ],
  path: [
    { a: [open(BI, 'palette')], hook: 'data-menu="2"', cap: 'From Home: Ctrl+K · “backl” · Enter (1 move). The page header reads the whole path, and each ▾ lists that level’s siblings. The sidebar is today’s, with the reveal.' },
    { a: [{ type: 'menu', i: 2 }], hook: `data-id="m:${GR}"`, cap: '2 clicks: ▾ beside Trajectory Tracking lists its siblings, Grasp among them.' },
    { a: [open(GR, 'page'), { type: 'back' }], hook: 'data-menu="1"', cap: 'After Grasp, ‹ Back (Alt+←) returns: 1 click.' },
    { a: [{ type: 'menu', i: 1 }, open(RA, 'page'), { type: 'menu', i: 2 }, open(DX, 'page')], hook: null, cap: '3 clicks: ▾ beside Pick and Place → Robot Activity, then its “1 sub-track ▾” → RobotDx.' },
  ],
};

const STEPCSS = (n) => Array.from({ length: n }, (_, i) => `.prototype[data-story-state="s${i + 1}"] .st-${i + 1}`).join(',') + '{display:block}';
const metrics = {};

function snapshots(mode) {
  let s = P.initial(mode, D);
  const out = [], m = [];
  JOURNEYS[mode].forEach((st, i) => {
    let scrolled = false;
    for (const a of st.a) {
      // a click needs its row on screen: when it is not, the person scrolls first, and the caption says so
      if (a.type === 'open' && (a.via === 'side' || a.via === 'recent')) {
        const before = s.scroll;
        s = P.act(s, { type: 'scrollTo', id: a.id, flat: a.via === 'recent' }, D);
        if (s.scroll !== before) scrolled = true;
      }
      s = P.act(s, a, D);
    }
    const its = P.items(s, D);
    const rows = its.list.filter((x) => x.kind === 'row' && !x.flat).length;
    const sel = its.list.find((x) => x.kind === 'row' && x.r.id === s.route && !x.flat);
    const visible = s.route === 'home' || mode === 'path' && s.menu != null ? null : !!sel && sel.y >= s.scroll && sel.y + P.ROW <= s.scroll + P.LISTH;
    const matches = s.filter ? D.rows.filter((r) => r.title.toLowerCase().includes(s.filter.toLowerCase())).length : 0;
    m.push({ step: L[i], route: s.route, treeRows: rows, total: its.total, scroll: s.scroll, openRowVisible: visible });
    let html = P.render(s, D, { live: false });
    if (st.hook && JOURNEYS[mode][i + 1]) {
      if (!html.includes(st.hook)) throw new Error(`${mode} step ${i + 1}: hook ${st.hook} is not in the picture`);
      html = html.replace(st.hook, `${st.hook} data-story-to="s${i + 2}"`);
    }
    const cap = st.cap.replace('{rows}', String(rows)).replace('{matches}', String(matches)).replace('{scrolled}', scrolled ? ' after a short scroll' : '');
    m[m.length - 1].scrolled = scrolled;
    out.push({ html: `<div class="st st-${i + 1}">${html}</div>`, cap, hook: st.hook });
  });
  metrics[mode] = m;
  return out;
}
const hookSel = (h) => `[${h}]`;

function preview(mode, snaps) {
  return `<style>${P.CSS}.st{display:none}${STEPCSS(snaps.length)}.prototype:not([data-story-state]) .st-1{display:block}</style>${snaps.map((x) => x.html).join('')}`;
}
function story(mode, snaps) {
  return { title: 'The same four moves on your 71 tracks', steps: snaps.map((x, i) => ({
    label: L[i], caption: x.cap, state: `s${i + 1}`,
    target: x.hook && i < snaps.length - 1 ? `.st-${i + 1} ${hookSel(x.hook)}` : `.st-${i + 1} .row.sel`,
  })) };
}

// a still of one state (second exhibits), same renderer
function still(mode, actions, extra) {
  let s = P.initial(mode, D);
  for (const a of actions) s = P.act(s, a, D);
  Object.assign(s, extra || {});
  return `<style>${P.CSS}</style>${P.render(s, D, { live: false })}`;
}
const liveFrame = (mode) => `<iframe src="media/sidebar-navigation-2026-11-27/nav-proto.html?v=${mode}" title="Live prototype: ${mode}" loading="lazy" style="display:block;width:1202px;height:742px;border:0;border-radius:10px;background:#0d0d0d"></iframe>`;

// ------------------------------------------------------------------ the live page
fs.mkdirSync(outDir, { recursive: true });
const tree = fs.readFileSync(treePath, 'utf8');
fs.writeFileSync(path.join(outDir, 'nav-proto.html'), `<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Sidebar navigation prototype</title>
<style>html,body{margin:0;background:#0d0d0d}${P.CSS}</style></head><body><div id="app"></div>
<script>${fs.readFileSync(path.join(__dirname, 'proto.js'), 'utf8')}</script>
<script>const TREE=${JSON.stringify(tree)};const v=(new URLSearchParams(location.search).get('v'))||'focus';window.proto=NavProto.mount(document.getElementById('app'),NavProto.parse(TREE),NavProto.MODES.includes(v)?v:'focus');</script></body></html>`);

// ------------------------------------------------------------------ the spec
const VAR = [
  { id: 'v1', mode: 'focus', name: 'Auto-focus', accent: '#d9822b',
    thesis: 'Arriving at a track from search or a link folds every branch it is not on, so the sidebar shows your branch and its neighbours; ◎ turns it off.' },
  { id: 'v2', mode: 'filter', name: 'Filter the tree', accent: '#3d8bd9',
    thesis: 'Search inside the sidebar: typing narrows the tree in place to the matches and their parents, so every result shows where it lives.' },
  { id: 'v3', mode: 'hoist', name: 'Zoom into a branch', accent: '#8a6bd1',
    thesis: 'Focus the sidebar on one agent’s branch (⤢), so it lists nine rows instead of seventy-one, with the parent one click up.' },
  { id: 'v4', mode: 'recent', name: 'Recent and working', accent: '#3aa676',
    thesis: 'A short shelf of the tracks you opened last and the ones working now sits above a folded tree, so a return trip is one click.' },
  { id: 'v5', mode: 'path', name: 'Path bar', accent: '#c4545d',
    thesis: 'Move from the page, not the sidebar: the track header is its whole path, and every level’s ▾ lists its siblings (Finder’s path bar, VS Code’s breadcrumbs).' },
];
const variants = VAR.map((v) => {
  const snaps = snapshots(v.mode);
  const m = meta.variants && meta.variants[v.id] || {};
  const media = [{ label: 'Try it live', caption: m.liveCaption || 'Every control works, over the same 71 tracks.', html: liveFrame(v.mode) }];
  if (v.mode === 'focus') media.push({ label: '◎ off: the reveal alone', caption: 'The moment of step 2 with Auto-focus off: the reveal being built now (parents unfolded, row scrolled into view) and nothing else folds. Compare with the hero’s step 2.', html: still('focus', [{ type: 'focusToggle' }, open(BI, 'palette')]) });
  if (v.mode === 'hoist') media.push({ label: 'Search leaves the zoom', caption: 'Zoomed into Pick and Place, Ctrl+K opens Like Keras Agent: the zoom moves to its top-level agent, Robot SDK Agent, rather than hiding the track you asked for.', html: still('hoist', [{ type: 'hoist', id: PP }, open(BI, 'side'), open('like_keras_agent', 'palette')]) });
  return Object.assign({ id: v.id, name: v.name, thesis: v.thesis, accent: v.accent, previewLabel: 'Four moves, your tracks',
    story: story(v.mode, snaps), preview: preview(v.mode, snaps), media }, m.fields || {});
});
const spec = Object.assign({ schemaVersion: 3, count: 5, variants }, meta.round || {});
fs.writeFileSync(path.join(outDir, 'spec.json'), JSON.stringify(spec, null, 1));
fs.writeFileSync(path.join(outDir, 'metrics.json'), JSON.stringify(metrics, null, 1));
console.log(JSON.stringify(metrics));
if (report && meta.round) {
  // gallery.py never overwrites, so it writes beside the report and the new page replaces the old one in one rename
  const tmp = report.replace(/\.html$/, '') + `.building-${process.pid}.html`;
  execFileSync('python3', [path.join(process.env.HOME, '.claude-bam/skills/babble/scripts/gallery.py'), 'build', '--spec', path.join(outDir, 'spec.json'), '--output', tmp], { stdio: 'inherit' });
  fs.renameSync(tmp, report);
}
