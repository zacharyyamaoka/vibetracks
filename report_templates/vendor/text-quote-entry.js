// esbuild entry for vendor/dom-anchor-text-quote-4.0.2.min.js (the command is in vendor/README.md). The bundle is
// `var TextQuoteAnchor = ...`; review_layer.py inlines it inside a function, so it never becomes a page global.
var quote = require('dom-anchor-text-quote')
var position = require('dom-anchor-text-position')
module.exports = { fromRange: quote.fromRange, toRange: quote.toRange, positionFromRange: position.fromRange }
