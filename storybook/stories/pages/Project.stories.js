// A project's page (PEP 0008: a project is a top-level track; docs/VIEWS.md, "Project page: merge into the track
// page"): #/project/<id> is that track's page, its sub-tracks listed under its Overview. The lagging / leading chart
// alone is Patterns › Lagging and leading chart (the views lane wires it into the Overview).
import { expect } from 'storybook/test';
import { page, projectRoute, until, HOME } from '../_shared/page.js';
import { PAGE, PHONE } from '../_shared/layers.js';

export default {
  title: 'Pages/Project',
  tags: ['autodocs'],
  parameters: { ...PAGE.parameters, ...HOME, docs: { ...HOME.docs, description: { component: 'One project: the page of its top-level track, its own state and roll-up, its destination and KPIs, then its sub-tracks. '
    + 'The project shown is the top-level track with the most tracks under it in the toolbar\'s fixture set.' } } },
  argTypes: {
    sidebar: { control: 'boolean', description: 'Render the sidebar beside the page (the home always does; off shows the page alone)' },
  },
  args: { sidebar: true },
  render: ({ sidebar }, ctx) => page(ctx, (set) => ({ route: projectRoute(set), sidebar })),
};

export const Project = {
  play: async ({ canvasElement }) => {
    const p = await until(() => canvasElement.querySelector('[data-testid="vt-track-page"]'), 'the project\'s track page');
    const id = window.VT.route.id;
    await expect(p.dataset.trackId).toBe(id);
    // its sub-tracks, each its own row with vt state's word
    const rows = await until(() => { const r = canvasElement.querySelectorAll('[data-testid="vt-subtrack"]'); return r.length ? r : null; }, 'the sub-tracks');
    await expect(rows.length).toBe((window.VT.findTrack(id).children || []).length);
  },
};
export const Phone = { name: 'Phone · 390', ...PHONE };
