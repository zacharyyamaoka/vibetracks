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

async function loadStockDashboard(runtime, stateUrl, stateResponse) {
  const nativeFetch = globalThis.fetch;
  let consumed = false;
  function restoreFetch() {
    if (globalThis.fetch === takeState) globalThis.fetch = nativeFetch;
  }
  // The pinned stock entry reads STATE once. Keep its HTTP and JSON handling on that same Response.
  function takeState(url, ...options) {
    if (url !== stateUrl || options.length) return Reflect.apply(nativeFetch, this, [url, ...options]);
    consumed = true;
    restoreFetch();
    return stateResponse;
  }
  globalThis.fetch = takeState;
  try {
    await import(`${runtime}site/dashboard.js`);
    if (!consumed) throw new Error(`${stateUrl}: stock Overview did not read its early state`);
  } finally {
    restoreFetch();
  }
}

async function showOverview() {
  const { vtEarlyRuntime: runtime, vtEarlyNav: url, state } = document.body.dataset;
  const stateUrl = new URL(state, location.href).href;
  const request = new AbortController();
  const options = { signal: request.signal };
  // WHY start both before preloading the graph: canonical publication can retire this token during module startup.
  const navResponse = fetch(url, options);
  const stateResponse = fetch(stateUrl, options);
  // A request can reject before the module that owns its result is ready. Keep the original promise for that consumer.
  navResponse.catch(() => {});
  stateResponse.catch(() => {});
  try {
    const preload = document.createElement('link');
    preload.rel = 'modulepreload';
    preload.href = `${runtime}site/dashboard.js`;
    document.head.append(preload);
    const [response] = await Promise.all([navResponse, import(`${runtime}src/components/bb-site-nav.js`)]);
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
    await loadStockDashboard(runtime, stateUrl, stateResponse);
  } catch (error) {
    request.abort();
    throw error;
  }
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
