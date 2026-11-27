// WHY use the stock entry: Overview should show the same components, theme and data before and after publication.
// The exact generation only has Overview inputs. The canonical frame takes over when the catalogue sees the full site.
const completed = document.body.dataset.vtEarlyPending === 'canonical_site';

// The completed state has other slices, but those views also need the canonical site and its files.
function escapeOtherRoute(event) {
  if (!completed || !location.hash || location.hash === '#overview') return false;
  event?.stopImmediatePropagation();
  const canonical = new URL(location.href);
  canonical.searchParams.delete('__vt_early');
  location.replace(canonical.href);
  return true;
}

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

if (!escapeOtherRoute()) {
  if (completed) window.addEventListener('hashchange', escapeOtherRoute, true);
  if (location.hash) history.replaceState(history.state, '', location.pathname + location.search);
  document.addEventListener('bb-open', (event) => {
    if (event.detail?.kind === 'need') return;
    event.preventDefault();
    event.stopImmediatePropagation();
  }, true);
  showOverview().catch((error) => {
    window.__dash.errors.push(String(error));
  });
}
