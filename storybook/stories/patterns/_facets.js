// The committed facet catalog (fixtures/synthetic/facets.json) as GET ../kpi/facets answers it: image and page paths
// become URLs. Images are served by Vite; a page becomes a blob: URL of its own HTML, so the sandboxed iframe gets
// the page exactly as written (Vite's dev server would inject its client script into a served .html).
const MEDIA = import.meta.glob('../../fixtures/synthetic/facet-media/*.png', { eager: true, query: '?url', import: 'default' });
const PAGES = import.meta.glob('../../fixtures/synthetic/pages/*.html', { eager: true, query: '?raw', import: 'default' });
const blobs = new Map();

function pageUrl(rel) {
  const html = PAGES[`../../fixtures/synthetic/${rel}`];
  if (html == null) return null;
  if (!blobs.has(rel)) blobs.set(rel, URL.createObjectURL(new Blob([html], { type: 'text/html' })));
  return blobs.get(rel);
}

export function facetsWithUrls(doc) {
  const out = {};
  for (const [facet, entries] of Object.entries(doc)) {
    out[facet] = {};
    for (const [id, entry] of Object.entries(entries)) {
      out[facet][id] = { ...entry,
        image: entry.image ? MEDIA[`../../fixtures/synthetic/${entry.image}`] || null : null,
        page: entry.page ? pageUrl(entry.page) : null };
    }
  }
  return out;
}
