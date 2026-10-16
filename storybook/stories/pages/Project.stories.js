// project.js: the project page: the lagging north star over the tracks' leading KPIs on one date axis, then the
// tracks, sessions and folders. The chart alone is Patterns › Lagging and leading chart.
import { expect } from 'storybook/test';
import { page, projectRoute, until, HOME } from '../_shared/page.js';
import { PAGE, PHONE } from '../_shared/layers.js';

export default {
  title: 'Pages/Project',
  tags: ['autodocs'],
  parameters: { ...PAGE.parameters, ...HOME, docs: { ...HOME.docs, description: { component: 'One project: its lagging north star over every track\'s leading KPI on a shared date axis, then its tracks, live sessions and folders. '
    + 'The project shown is the one with the most tracks in the toolbar\'s fixture set.' } } },
  argTypes: {
    sidebar: { control: 'boolean', description: 'Render the sidebar beside the page (the home always does; off shows the page alone)' },
  },
  args: { sidebar: true },
  render: ({ sidebar }, ctx) => page(ctx, (set) => ({ route: projectRoute(set), sidebar })),
};

export const Project = {
  tags: ['proves:VT-036'],
  parameters: { proves: { 'VT-036': 'The project page draws its north star and every track\'s leading KPI on one shared x axis' } },
  play: async ({ canvasElement }) => {
    await until(() => canvasElement.querySelector('[data-testid="vt-project-lagging"]'), 'the project chart');
    // one axis: every leading row's plot starts at the same x as the north star's
    const xs = [...canvasElement.querySelectorAll('.pg-chart .pg-pc')].map((c) => Math.round(c.getBoundingClientRect().left));
    await expect(new Set(xs).size).toBe(1);
  },
};
export const Phone = { name: 'Phone · 390', ...PHONE };
