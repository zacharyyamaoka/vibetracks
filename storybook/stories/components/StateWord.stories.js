// core.js#VT.ui.stateWord(props): a track's derived state as the ledger prints it, its dot first. The page derives the
// props from a home-document track with VT.stateProps(track) (the count, the wait, the dot); the part reads nothing.
import { expect } from 'storybook/test';
import { COMPONENT, PHONE, figure } from '../_shared/layers.js';
import { fixtureSet, useFixture } from '../_shared/page.js';

const VT = () => window.VT;
const WORDS = ['needs_you', 'error', 'stale', 'working', 'idle', 'done', 'archived', 'ended'];
const DOTS = ['awaiting', 'running', 'ready', 'idle', 'error', 'done', 'asof'];
const props = ({ word, why, dot, needCount, waitingSeconds, waitTitle, href, plain }) => ({
  word, why, dot, needCount, waitingSeconds: waitingSeconds == null || waitingSeconds === '' ? null : Number(waitingSeconds), waitTitle: waitTitle || null, href, plain,
});

export default {
  title: 'Components/State word',
  tags: ['autodocs'],
  ...COMPONENT,
  parameters: {
    ...COMPONENT.parameters,
    docs: { description: { component: 'The track\'s derived state in one word, led by its status dot; hover gives the reason. '
      + '"Needs you" is the one link (it opens Review, filtered to the track) and carries how many decisions wait and for how long. '
      + 'The state is derived by the backend from observed activity and is never typed in; see Foundations › Status language. '
      + 'A word the page does not know reads "unknown", with the word in its hover. `VT.ui.stateWord(props)`; `VT.stateProps(track)` builds the props on the page.' } },
  },
  argTypes: {
    word: { control: 'select', options: WORDS.concat('paused'), description: '`props.word` (track.state.word, derived by the backend)', table: { type: { summary: WORDS.join(' | ') } } },
    why: { control: 'text', description: '`props.why` (track.state.why): the rule and the evidence, shown on hover' },
    dot: { control: 'select', options: DOTS, description: '`props.dot`: the status slot (VT.trackDot); "Needs you" always wears awaiting' },
    needCount: { control: { type: 'number', min: 0, max: 99 }, description: '`props.needCount`: decisions waiting (needs_you only)' },
    waitingSeconds: { control: { type: 'number', min: 0 }, description: '`props.waitingSeconds`: the oldest one\'s age; empty (null) for unknown: no badge. needs_you only' },
    waitTitle: { control: 'text', description: '`props.waitTitle`: the age badge\'s hover text (e.g. how many have no recorded ask time)' },
    href: { control: 'text', description: '`props.href`: where "Needs you" links (Review, filtered to the track)' },
    plain: { control: 'boolean', description: '`props.plain`: print "Needs you" without the link (where a link would be wrong)' },
  },
  args: { word: 'needs_you', why: '1 live session waiting (input needed)', dot: 'awaiting', needCount: 2, waitingSeconds: 10800, waitTitle: '', href: '#/review?track=t-claim', plain: false },
  render: (args) => figure('A track\'s state, as the ledger prints it', `<span data-testid="sb-state">${VT().ui.stateWord(props(args))}</span>`),
};

export const Default = {
  play: async ({ canvasElement, args }) => {
    const link = canvasElement.querySelector('a.stw.needs_you');
    await expect(link.getAttribute('href')).toBe(args.href);
    await expect(link.textContent).toBe(`Needs you · ${args.needCount}`);
    await expect(canvasElement.querySelector('.age').textContent).toBe('3h');
  },
};
export const Working = { args: { word: 'working', dot: 'running', why: '2 live sessions, the newest wrote 40 s ago' } };
export const Stale = { args: { word: 'stale', dot: 'idle', why: 'no agent entry or loop write for 32 h (stall rule 24 h)' } };
export const ErrorWord = { name: 'Error', args: { word: 'error', dot: 'error', why: 'last agent entry is an error, 40 min ago · rate limit' } };
/** Needs you, with no recorded ask time: the age badge is left out rather than guessed. */
export const NotMeasured = {
  name: 'Not measured (age unknown)',
  args: { waitingSeconds: null, needCount: 1, waitTitle: '1 question(s) have no recorded ask time' },
  play: async ({ canvasElement }) => {
    await expect(canvasElement.querySelector('.age')).toBeNull();
  },
};
/** A word this page does not know: "unknown", never a blank or "undefined". */
export const UnknownWord = {
  name: 'Unknown word',
  // WHY not "paused" any more: PEP 0011 §2.6 made paused a state word (a person's verdict); this one is not
  args: { word: 'snoozing', why: '' },
  play: async ({ canvasElement }) => {
    const w = canvasElement.querySelector('.stw');
    await expect(w.textContent).toBe('unknown');
    await expect(w.getAttribute('title')).toMatch(/"snoozing" is not one this page knows/);
  },
};
export const LongText = {
  name: 'Long text',
  args: { word: 'needs_you', needCount: 14, waitingSeconds: 400000, why: 'three loops wait on you: the grasp wave needs a pick between two rulers, the CAD exporter asks which datasheet wins, and the sim lane wants a yes on spending a night of GPU' },
  parameters: { stageWidth: '260px' },
};

/** Every track of the toolbar's fixture set, its props derived the way the page derives them (VT.stateProps). */
export const FromFixture = {
  name: 'From the fixture',
  parameters: { home: true },
  render: (args, ctx) => {
    const set = fixtureSet(ctx.globals);
    useFixture(set);
    const tracks = VT().B.viewsOf(set.doc);   // state.json's tracks, as the page reads them (bundle.js)
    return figure(`fixture: ${VT().esc(set.label)}`, `<div style="display:grid;grid-template-columns:220px 1fr 120px;gap:6px 16px;align-items:center;width:100%">${tracks.map((t) =>
      `<span class="ell">${VT().esc(t.title)}</span><span data-testid="sb-state" data-word="${VT().esc(t.state.word)}">${VT().ui.stateWord(Object.assign(VT().stateProps(t, set.doc), { plain: args.plain }))}</span><span>${VT().ui.health({ color: t.health.color })}</span>`).join('')}</div>`);
  },
  play: async ({ canvasElement, args }) => {
    const words = [...canvasElement.querySelectorAll('[data-testid="sb-state"]')];
    await expect(words.length).toBeGreaterThan(0);
    // a track that needs you links to Review; no other state word is a link
    for (const w of words) await expect(!!w.querySelector('a.needs')).toBe(w.dataset.word === 'needs_you' && !args.plain);
  },
};

export const Phone = { name: 'Phone · 390', ...PHONE };
