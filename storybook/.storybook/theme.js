// The catalogue's own chrome (manager sidebar, toolbar, docs pages) in the home's colours: Claude Desktop's tokens,
// copied by value from vibetracks/home/static/tokens.css (the manager is a separate page and cannot read the
// preview's CSS variables). WHY by value and in one place: if tokens.css changes from a new extraction, this file is
// the one other place to change, and Foundations/Color shows both side by side so a drift is visible.
import { create } from 'storybook/theming/create';

const brandTitle = '<span style="display:inline-flex;align-items:center;gap:10px;font-weight:600;font-size:15px;letter-spacing:-.01em">'
  + '<img src="./brand/vibetracks.svg" width="24" height="24" alt="" style="display:block">Vibe Tracks</span>';
const shared = {
  brandTitle,
  brandUrl: './',
  brandImage: null,      // null: brandTitle is rendered as HTML (mark + name), so the name stays readable text
  brandTarget: '_self',
  fontBase: '"anthropic-sans", system-ui, "Segoe UI", Roboto, Helvetica, Arial, sans-serif',
  fontCode: '"anthropic-mono", ui-monospace, "SF Mono", Menlo, Consolas, monospace',
  appBorderRadius: 6,    // --radius
  inputBorderRadius: 6,
  colorSecondary: '#2a78d6',   // --accent
};

export const dark = create({
  ...shared,
  base: 'dark',
  colorPrimary: '#6da7ec',     // --accent-ink (dark)
  appBg: '#121212',            // --side
  appContentBg: '#0d0d0d',     // --page
  appPreviewBg: '#0d0d0d',
  appHoverBg: '#343434',       // --side-hover
  appBorderColor: '#252525',   // --line
  textColor: '#f0efec',        // --ink
  textMutedColor: '#c3c2b7',   // --ink-2 (WHY not --ink-3: it is 3.6:1 on the sidebar at 12 px)
  textInverseColor: '#0d0d0d',
  barBg: '#121212',
  barTextColor: '#c3c2b7',
  barHoverColor: '#f0efec',
  barSelectedColor: '#6da7ec',
  buttonBg: '#1a1a1a',         // --surface
  buttonBorder: '#252525',
  booleanBg: '#1a1a1a',
  booleanSelectedBg: '#343434',
  inputBg: '#1a1a1a',
  inputBorder: '#343434',
  inputTextColor: '#f0efec',
});

export const light = create({
  ...shared,
  base: 'light',
  colorPrimary: '#184f95',     // --accent-ink (light)
  appBg: '#ffffff',            // --side
  appContentBg: '#fcfcfb',     // --page
  appPreviewBg: '#fcfcfb',
  appHoverBg: 'rgba(11, 11, 11, .05)',   // --hover
  appBorderColor: 'rgba(11, 11, 11, .10)',  // --line
  textColor: '#0b0b0b',        // --ink
  textMutedColor: '#52514e',   // --ink-2
  textInverseColor: '#ffffff',
  barBg: '#ffffff',
  barTextColor: '#52514e',
  barHoverColor: '#0b0b0b',
  barSelectedColor: '#184f95',
  buttonBg: '#ffffff',
  buttonBorder: 'rgba(11, 11, 11, .10)',
  booleanBg: 'rgba(11, 11, 11, .05)',
  booleanSelectedBg: '#ffffff',
  inputBg: '#ffffff',
  inputBorder: 'rgba(11, 11, 11, .20)',  // --alpha-3
  inputTextColor: '#0b0b0b',
});

/** The theme a Theme toolbar value means: 'system' follows the OS, as the home's own Settings › Theme does. */
export function themeFor(value) {
  const sys = typeof matchMedia === 'function' && matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light';
  return (value === 'light' || value === 'dark' ? value : sys) === 'dark' ? dark : light;
}
