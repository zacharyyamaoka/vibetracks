# Vendored parts of the review layer

Inlined into every page by `../review_layer.py`; nothing loads from the network. Fetched with `npm pack <name>@<version>`
(no install scripts run) into a scratch directory on 2026-10-27; tarball SHA-256 below.

| file | package @ version | licence | tarball sha256 |
|---|---|---|---|
| `viewerjs-1.15.2.min.js`, `viewerjs-1.15.2.min.css` | `viewerjs@1.15.2` (`dist/viewer.min.*`, unmodified) | MIT, `licenses/viewerjs-1.15.2.LICENSE` | `d35e0e4f5548a398325e751ebe21ed05e5cb65a79aea2430a8243ae52156d529` |
| `dom-anchor-text-quote-4.0.2.min.js` (bundle) | `dom-anchor-text-quote@4.0.2` | MIT, `licenses/dom-anchor-text-quote-4.0.2.LICENSE` | `714d8f81e936ff0411c40c30b910cb36abc25393deed2f411a1d8670bbed1c49` |
| ↳ its dependencies, in the same bundle | `dom-anchor-text-position@4.0.0` | MIT | `d257b527bde79165dc76228dc743541b4c4c14400e4532a807be3eb5fa0cf854` |
| | `diff-match-patch@1.0.5` | Apache-2.0 | `ea56d44af647249ce8c1120464f48f66bbb206820e06903d915b3bfb29bc65ab` |
| | `dom-seek@4.0.3` | MIT | `9c491b4696df0f3f478830ed91da1fe43534131368d9051f58df752e6661febc` |
| | `dom-node-iterator@3.5.3` | MIT | `c5d287dcea9993529d7394d241886b32719f30fb73ac459df48935b94a28fe03` |
| | `ancestors@0.0.3` | MIT (its `package.json`; the package ships no LICENSE file) | `62afbae0ef6acb0b76de2dc81d4abac56d836712d142f1256b23fbd46e8dabf6` |
| | `index-of@0.2.0` | MIT | `454fface9610b2d461329b59f00248a8f2eb4481bb55aabce2c99fa6254e7db0` |

Each dependency's licence text is in `licenses/<name>-<version>.LICENSE`.

## Rebuilding the text-quote bundle

Unpack the seven tarballs above as `node_modules/<name>` in a scratch directory, then (esbuild 0.25.12):

```bash
NODE_PATH=<scratch>/node_modules esbuild report_templates/vendor/text-quote-entry.js --bundle --minify --format=iife --global-name=TextQuoteAnchor --target=es2017 --legal-comments=inline --outfile=report_templates/vendor/dom-anchor-text-quote-4.0.2.min.js
```

The bundle is `var TextQuoteAnchor = …` exposing `fromRange`, `toRange` and `positionFromRange`; `review_layer.py`
inlines it inside one function, so it is never a page global.
