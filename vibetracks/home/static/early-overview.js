// WHY use the stock entry: Overview should show the same components, theme and data before and after publication.
// The exact generation only has Overview inputs. The canonical frame takes over when the catalogue sees the full site.
if (location.hash) history.replaceState(history.state, '', location.pathname + location.search);
document.addEventListener('bb-open', (event) => {
  if (event.detail?.kind === 'need') return;
  event.preventDefault();
  event.stopImmediatePropagation();
}, true);

async function showOverview() {
  const { vtEarlyRuntime: runtime, vtEarlyNav: url } = document.body.dataset;
  const [response] = await Promise.all([fetch(url), import(`${runtime}src/components/bb-site-nav.js`)]);
  if (!response.ok) throw new Error(`${url}: HTTP ${response.status}`);
  const doc = await response.json();
  if (doc?.schema !== 'bb-site-nav/1') throw new Error(`${url}: invalid site navigation`);
  // WHY pass the exact document through the supported property. Standalone src accepts only relative nav.json.
  const bar = document.createElement('bb-site-nav');
  bar.setAttribute('current', 'blackbox');
  bar.setAttribute('href', '#{page}');
  bar.inert = true;
  bar.nav = { doc, url };
  document.querySelector('[data-vt-early-nav-placeholder]').replaceWith(bar);
  await import(`${runtime}site/dashboard.js`);
}

showOverview().catch((error) => {
  window.__dash.errors.push(String(error));
});
