# Perspective 5.6.0, vendored for `<vt-pivot>`

The engine under `vibetracks/home/static/pivot.js`, served by the `/vendor` mount (`vibetracks/home/vendor.py`). No
CDN: the home works offline. Licence: Apache-2.0 (`LICENSE.md`, identical in all four packages).

Copied unchanged on 2026-10-14 from npm (`npm install --ignore-scripts` in a scratch folder):

| File here | npm package @ version | Path in the package | Bytes |
|---|---|---|---|
| `cdn/perspective.js` | `@perspective-dev/client@5.6.0` | `dist/cdn/perspective.js` | 51,622 |
| `cdn/perspective-viewer.js` | `@perspective-dev/viewer@5.6.0` | `dist/cdn/perspective-viewer.js` | 103,384 |
| `cdn/perspective-viewer-datagrid.js` | `@perspective-dev/viewer-datagrid@5.6.0` | `dist/cdn/perspective-viewer-datagrid.js` | 118,129 |
| `wasm/perspective-server.wasm` | `@perspective-dev/server@5.6.0` | `dist/wasm/perspective-server.wasm` | 2,625,193 |
| `wasm/perspective-viewer.wasm` | `@perspective-dev/viewer@5.6.0` | `dist/wasm/perspective-viewer.wasm` | 1,644,296 |
| `css/pro.css` | `@perspective-dev/viewer@5.6.0` | `dist/css/pro.css` | 92,558 |
| `LICENSE.md` | all four | `LICENSE.md` | 10,541 |

- The CDN builds bundle their own dependencies: `regular-table@0.9.2` and `regular-layout@0.6.1` (both Apache-2.0).
  The `.wasm` files are `pro_self_extracting_wasm@0.0.9` (Apache-2.0) compressed modules.
- `@perspective-dev/*` is the project formerly published as `@finos/perspective` (that name stops at 3.8.0).
- Layout: flat, not the npm `dist/` tree, because `dist/` is gitignored in this repo. `perspective-viewer.js` finds
  `../wasm/perspective-viewer.wasm` itself; `perspective.js` would look in `../../../server/dist/wasm/`, so pivot.js
  passes the server wasm explicitly (`init_server(fetch(...))`).
- The memory64 server build is left out: wasm32 (4 GB) is plenty for a run table, and the repo stays 2.6 MB smaller.
- Upgrading: install the new version the same way, copy the same seven files over these, update this table, and run
  `tests/test_home_vendor.py` and the `Patterns/Pivot` stories.
