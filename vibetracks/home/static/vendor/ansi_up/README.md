ansi_up 6.0.6, vendored unchanged for the bottom panel's Output (panel.js; docs/peps/0007, "Processes").

- File: `ansi_up.js` from the npm tarball `ansi_up-6.0.6.tgz`, `ansi_up.js`
  (sha256 554a7d9ca4f3721db1f14941f92dc75b254f57d4b7bffeb84eea1174aa160780). An ES module exporting `AnsiUp`
  (SGR colours, 16 / 256 / true colour, bold, faint, italic, underline; HTML-escaped output; OSC 8 links for http(s)
  only). 23 KB, no dependencies.
- Licence: MIT (`LICENSE`).
- Loaded lazily by panel.js (`import()` the first time the Output tab shows a log), with `use_classes` on so the
  sixteen colours come from the page's tokens (panel.css) in light and dark. Until it has loaded, or if it cannot load,
  the log is shown with its escape codes stripped. No CDN: the home works offline.
- WHY not xterm.js (@xterm/xterm 6.0.0, MIT): a test log is lines, not an interactive terminal; xterm is 489 KB plus a
  search addon for the find we need, against 23 KB here and the browser's own Custom Highlight API for find.
