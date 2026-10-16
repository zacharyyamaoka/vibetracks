// The four layers' canvases (docs/peps/0005 "Component conventions"): Components sit centred on a framed stage,
// Patterns get the room a page would give them, Pages fill the window. A story file spreads one of these into its
// meta's parameters and decorators, so every story of a layer looks the same without each file re-deciding it.

/** Wraps whatever a story returned (an HTML string or a node) in the stage: the card surface, a hairline, padding. */
function wrap(content, cls, style) {
  const el = document.createElement('div');
  el.className = cls;
  if (style) el.style.cssText = style;
  if (typeof content === 'string') el.innerHTML = content;
  else el.append(content);
  return el;
}
/** parameters.stage 'plain' drops the frame for a component that is itself a card (the KPI tile): no card in a card. */
export const stage = (story, ctx) => wrap(story(), `sb-stage${ctx.parameters.stage === 'plain' ? ' plain' : ''}`, ctx.parameters.stageWidth ? `width:${ctx.parameters.stageWidth}` : '');

export const COMPONENT = { parameters: { layout: 'centered' }, decorators: [stage] };
export const PATTERN = { parameters: { layout: 'padded' } };
export const PAGE = { parameters: { layout: 'fullscreen' } };

/** The 390 px state every component carries: the real viewport (npm test resizes the browser to it). */
export const PHONE = { globals: { viewport: { value: 'phone', isRotated: false } } };

/** A labelled specimen: a caption above, the part, and an optional legend below (a primitive is never a bare
 *  fragment on an empty page). */
export function figure(label, body, legend) {
  return `<figure class="sb-figure"><figcaption class="sb-figcap">${label}</figcaption><div class="sb-figbody">${body}</div>`
    + `${legend ? `<div class="sb-legend">${legend}</div>` : ''}</figure>`;
}
/** One legend entry: a small swatch drawn with the part's own classes, then its meaning. */
export const key = (swatch, text) => `<span class="sb-key">${swatch}<span>${text}</span></span>`;
