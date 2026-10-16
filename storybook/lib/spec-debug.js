// debugShot(play): a story's play function that, in a spec run's debug mode, also keeps a screenshot of the story for
// the Spec tab's test peek (docs/peps/0007, "Views and debug runs"; vibetracks/spec/artifacts.py).
//
//   import { debugShot } from '../../lib/spec-debug.js';
//   export const Rows = { play: debugShot(async ({ canvasElement }) => { ... }) };
//
// `python3 -m vibetracks spec run --mode debug` sets VITE_VT_SPEC_DEBUG=1 and VITE_VT_SPEC_ARTIFACTS (the run's folder
// for this suite); the screenshot goes to <that folder>/<storyId>/story.png, which the runner lists in the story's
// result row. Anywhere else (Storybook in a browser, `npm test`, a headless spec run) it is the play function alone.
// WHY a dynamic import behind two guards: `vitest/browser` exists only inside Vitest's browser mode, and a static
// import would throw in Storybook itself. A debug screenshot never fails a story.

export function debugShot(play) {
  return async function debugged(context) {
    try {
      if (play) await play(context);
    } finally {
      await shoot(context);
    }
  };
}

async function shoot(context) {
  const env = import.meta.env || {};
  if (env.VITE_VT_SPEC_DEBUG !== '1' || !env.VITE_VT_SPEC_ARTIFACTS || !globalThis.__vitest_browser__ || !context || !context.id) return;
  try {
    const { page } = await import('vitest/browser');
    await page.screenshot({ path: `${env.VITE_VT_SPEC_ARTIFACTS}/${context.id}/story.png` });
  } catch (error) {
    console.warn(`debugShot: no screenshot of ${context.id}: ${error && error.message ? error.message : error}`);
  }
}
