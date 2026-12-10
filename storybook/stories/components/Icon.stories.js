// core.js#VT.ui.icon({ name, size, cls }): the home's 24-unit stroke icons (VT.P), drawn in currentColor.
import { expect } from 'storybook/test';
import { COMPONENT, PHONE, figure } from '../_shared/layers.js';

const VT = () => window.VT;
const NAMES = () => Object.keys(window.VT.P);

export default {
  title: 'Components/Icon',
  tags: ['autodocs'],
  ...COMPONENT,
  parameters: {
    ...COMPONENT.parameters,
    docs: { description: { component: 'Line icons on a 24-unit grid, 1.6 stroke, round caps, drawn at 15 px in `currentColor` so they take the ink of the text beside them. '
      + 'They are decoration (`aria-hidden`): the control or word next to an icon carries its meaning. A name that is not in the set draws a dashed placeholder square '
      + '(named in `data-icon-missing`), never an empty box. `VT.ui.icon({ name, size, cls })`.' } },
  },
  argTypes: {
    name: { control: 'select', options: ['home', 'review', 'plus', 'chev', 'caret', 'display', 'rows', 'table', 'board', 'cards', 'green', 'yellow', 'red', 'none',
      'open', 'copy', 'menu', 'grid', 'refresh', 'folder', 'gear', 'sun', 'x', 'back', 'clock', 'flag', 'terminal', 'not-an-icon'], description: '`props.name`: a key of `VT.P`' },
    size: { control: { type: 'range', min: 12, max: 48, step: 1 }, description: '`props.size`, px (the home draws 15)' },
  },
  args: { name: 'display', size: 15 },
  render: ({ name, size }) => figure(`<code>VT.ui.icon({ name: '${VT().esc(name)}', size: ${size} })</code>`, VT().ui.icon({ name, size })),
};

export const Default = {
  play: async ({ canvasElement, args }) => {
    const r = canvasElement.querySelector('svg.i').getBoundingClientRect();
    await expect(Math.round(r.width)).toBe(args.size);
  },
};
export const Large = { args: { size: 32 } };
/** A name not in the set: the dashed placeholder, named. */
export const NotMeasured = {
  name: 'Not measured (unknown name)',
  args: { name: 'not-an-icon', size: 24 },
  play: async ({ canvasElement }) => {
    const svg = canvasElement.querySelector('svg.i');
    await expect(svg.dataset.iconMissing).toBe('not-an-icon');
    await expect(svg.querySelector('rect')).not.toBeNull();
  },
};
/** Every icon with its name; `names` and `size` drive the grid. */
export const EveryIcon = {
  name: 'Every icon',
  args: { names: ['home', 'review', 'issues', 'feedback', 'releases', 'plus', 'chev', 'caret', 'display', 'rows', 'table', 'board', 'cards', 'green', 'yellow', 'red', 'none',
    'open', 'copy', 'menu', 'grid', 'refresh', 'folder', 'gear', 'sun', 'x', 'back', 'clock', 'flag', 'terminal', 'dots', 'pencil', 'user', 'search'] },
  argTypes: { names: { control: 'object', description: 'Story only: the icons to lay out (keys of `VT.P`)' }, name: { table: { disable: true } } },
  render: ({ names, size }) => figure(`${names.length} icons at ${size} px`, `<div class="sb-grid" style="grid-template-columns:repeat(auto-fill,minmax(112px,1fr));width:min(720px,100%)">${names.map((n) =>
    `<span class="sb-row" style="gap:8px" data-testid="sb-icon">${VT().ui.icon({ name: n, size })}<span class="sb-mono">${VT().esc(n)}</span></span>`).join('')}</div>`),
  play: async ({ canvasElement, args }) => {
    await expect(canvasElement.querySelectorAll('[data-testid="sb-icon"] svg.i').length).toBe(args.names.length);
    // the story lists every icon the set has
    await expect([...args.names].sort()).toEqual(NAMES().sort());
  },
};
/** Stale is not a state an icon has; the closest honest input is the muted ink an icon takes beside a stale word. */
export const Stale = { name: 'Stale (muted ink)', args: { name: 'clock' }, render: ({ name, size }) => figure('Beside a stale word', `<span class="stw stale faint">${VT().ui.icon({ name, size })} stale since W4</span>`) };
export const LongText = { name: 'Long text', args: { name: 'folder' }, render: ({ name, size }) => figure('Beside a long label', `<span style="max-width:200px;display:inline-flex;gap:6px">${VT().ui.icon({ name, size })}<span>/home/bam/a/very/long/folder/path/that/wraps/in/a/narrow/card</span></span>`) };
export const Phone = { name: 'Phone · 390', ...PHONE, args: { names: EveryIcon.args.names }, render: EveryIcon.render };
