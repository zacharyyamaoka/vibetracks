// A project's page (PEP 0008: a project is a top-level track; docs/VIEWS.md, "Project page: merge into the track
// page"): #/project/<id> is that track's page, and its Overview reads its KPIs as the Lead/Lag Ledger (Oct 9 V1 with
// V2's one-sentence verdict): the project's headline, often read in a child, as row 0 over its tracks' headlines, one
// 7-day axis; then its destination and its project memory.
import { expect } from 'storybook/test';
import { page, projectRoute, until, HOME } from '../_shared/page.js';
import { PAGE, PHONE } from '../_shared/layers.js';
// the page's other files, as index.html loads them (the README, the kept frames)
import { cleanup } from '../patterns/_tabs.js';

export default {
  title: 'Pages/Project',
  tags: ['autodocs'],
  parameters: { ...PAGE.parameters, ...HOME, docs: { ...HOME.docs, description: { component: 'One project: the page of its top-level track. Its Overview: the README, the destination, the Lead/Lag Ledger (the project\'s own headline as row 0, lagging, over each sub-track\'s headline, leading, on one 7-day axis, with a one-sentence verdict that only restates vt state\'s words) and the project memory every brief starts from. '
    + 'The project shown is the top-level track with the most tracks under it in the toolbar\'s fixture set.' } } },
  argTypes: {
    sidebar: { control: 'boolean', description: 'Render the sidebar beside the page (the home always does; off shows the page alone)' },
  },
  args: { sidebar: true },
  beforeEach: cleanup,
  render: ({ sidebar }, ctx) => page(ctx, (set) => ({ route: projectRoute(set), sidebar })),
};

export const Project = {
  play: async ({ canvasElement }) => {
    const p = await until(() => canvasElement.querySelector('[data-testid="vt-track-page"]'), 'the project\'s track page');
    const VT = window.VT;
    const id = VT.route.id, t = VT.findTrack(id);
    await expect(p.dataset.trackId).toBe(id);
    // row 0 is the project itself, lagging, on top; then one row per sub-track, in state.json's order
    const rows = await until(() => { const r = [...canvasElement.querySelectorAll('[data-testid="vt-ledger-row"]')]; return r.length ? r : null; }, 'the ledger');
    await expect(rows.map((r) => r.dataset.trackId)).toEqual([id].concat(t.children));
    await expect(rows[0].dataset.lag).toBe('true');
    for (let i = 1; i < rows.length; i++) await expect(rows[i].getBoundingClientRect().top).toBeGreaterThanOrEqual(rows[i - 1].getBoundingClientRect().bottom - 0.5);
    // the project's headline is read in a child: row 0 and that child's row show the same value, and the verdict says where
    const readIn = VT.findTrack(t.headline.track);
    // V-12: printed as the tiles print it (the headline's format), never the raw float
    await expect(rows[0].textContent).toContain(VT.fmtKpi(t.headline.value, { format: t.headline.format || null }));
    await expect(canvasElement.querySelector('[data-testid="vt-ledger-verdict"]').textContent).toContain(`read in ${readIn.title}`);
    // the verdict restates vt state's words: its improving why and its roll-up word
    await expect(canvasElement.querySelector('[data-testid="vt-ledger-verdict"]').textContent).toContain(t.answer.improving.why);
    // the ledger replaces the sub-tracks table; the project memory follows it
    await expect(canvasElement.querySelector('[data-testid="vt-subtracks"]')).toBeNull();
    const ledger = canvasElement.querySelector('[data-testid="vt-ledger"]').getBoundingClientRect();
    await expect(canvasElement.querySelector('[data-testid="vt-memory-rules"]').getBoundingClientRect().top).toBeGreaterThan(ledger.bottom - 1);
    await expect(canvasElement.querySelector('[data-testid="vt-destination"]').getBoundingClientRect().bottom).toBeLessThanOrEqual(ledger.top + 1);
  },
};
export const Phone = { name: 'Phone · 390', ...PHONE,
  play: async () => { await expect(document.documentElement.scrollWidth).toBeLessThanOrEqual(document.documentElement.clientWidth); } };
