// track.js: the track page (Overview, Activity, Agents, Auditor). Its parts are documented one by one under Patterns
// (KPI cards, Hard gates, Rung ladder, Timeline, Agent hours, Agents table, Audit rounds).
import { expect } from 'storybook/test';
import { page, trackRoute, until, HOME } from '../_shared/page.js';
import { PAGE, PHONE } from '../_shared/layers.js';

const TABS = ['overview', 'activity', 'agents', 'auditor'];
const render = ({ tab, kpiView }, ctx) => page(ctx, (set) => ({ route: trackRoute(set, { tab }), prefs: { trackTab: tab, kpiView } }));
const loaded = (root) => until(() => root.querySelector('[data-testid="vt-track-page"] .pg-body') && !root.querySelector('.pg-body > .faint.pg-p:only-child'), 'the track document');

export default {
  title: 'Pages/Track',
  tags: ['autodocs'],
  parameters: { ...PAGE.parameters, ...HOME, docs: { ...HOME.docs, description: { component: 'One track: its header (state, health, purpose, hosts), then four tabs. Overview: the loop\'s summary, soft KPIs, hard gates, milestones and the rung ladder. '
    + 'Activity: agent hours and the timeline. Agents: who works it. Auditor: audit rounds. The track shown is the richest one in the toolbar\'s fixture set.' } } },
  argTypes: {
    tab: { control: 'inline-radio', options: TABS, description: 'The tab (`?tab=`, remembered as VT.S.trackTab)' },
    kpiView: { control: 'inline-radio', options: ['cards', 'rows'], description: 'Soft KPIs as cards or rows (VT.S.kpiView, the K key)' },
  },
  args: { tab: 'overview', kpiView: 'cards' },
  render,
};

export const Overview = {
  play: async ({ canvasElement }) => {
    await loaded(canvasElement);
    await expect(canvasElement.querySelector('[data-testid="vt-track-page"]').dataset.tab).toBe('overview');
  },
};
export const OverviewKpiRows = { name: 'Overview · KPI rows (K)', args: { kpiView: 'rows' } };
export const Activity = { args: { tab: 'activity' } };
export const Agents = { args: { tab: 'agents' } };
export const Auditor = { args: { tab: 'auditor' } };
/** Interaction: the Cards / Rows toggle re-renders the KPIs as rows (track.js#kpiview). */
export const KpiToggle = {
  name: 'Overview · toggle Cards → Rows',
  play: async ({ canvasElement }) => {
    await loaded(canvasElement);
    const toggle = canvasElement.querySelector('[data-testid="vt-kpi-toggle"] button[data-id="rows"]');
    if (!toggle) return;   // a fixture track with no soft KPIs has no toggle; the Overview story shows its "unknown"
    toggle.click();
    await until(() => canvasElement.querySelector('[data-testid="vt-kpi-row"]'), 'KPI rows');
    await expect(canvasElement.querySelectorAll('[data-testid="vt-kpi-card"]').length).toBe(0);
  },
};
export const Phone = { name: 'Phone · 390', ...PHONE };
