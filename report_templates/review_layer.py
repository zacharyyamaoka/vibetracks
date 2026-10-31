"""The review layer: image zoom and inline comments for any report, as one inlineable block.

``snippet()`` is the block every kit page carries near ``</body>`` and inject.py adds to any other report: a page
``<style>`` (text highlights live in the page, not the shadow root) and one ``<script>`` holding the vendored
viewerjs and dom-anchor-text-quote plus review-layer.js, all inside a single function so none of it becomes a page
global. The block sits between BEGIN and END markers, so adding it again replaces it instead of doubling it.
Stdlib only.
"""
from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path

HERE = Path(__file__).resolve().parent
VENDOR = HERE / "vendor"
VERSION = 1
BEGIN = f"<!-- report-review-layer:begin v{VERSION} -->"
END = "<!-- report-review-layer:end -->"
BLOCK = re.compile(r"<!-- report-review-layer:begin v\d+ -->.*?<!-- report-review-layer:end -->\n?", re.S)
VIEWER_JS = VENDOR / "viewerjs-1.15.2.min.js"
VIEWER_CSS = VENDOR / "viewerjs-1.15.2.min.css"
QUOTE_JS = VENDOR / "dom-anchor-text-quote-4.0.2.min.js"

# The only CSS that must reach the report's own text: ::highlight() styles a Range in the page, and viewerjs marks
# <body> while it is open. Everything else is in the shadow root (review-layer.css).
PAGE_CSS = """::highlight(report-review) { background-color: rgba(240, 180, 0, .32); }
::highlight(report-review-active) { background-color: rgba(240, 160, 0, .62); }
@media (prefers-color-scheme: dark) { :root:not([data-theme="light"]) ::highlight(report-review) { background-color: rgba(240, 192, 96, .30); }
  :root:not([data-theme="light"]) ::highlight(report-review-active) { background-color: rgba(240, 192, 96, .55); } }
:root[data-theme="dark"] ::highlight(report-review) { background-color: rgba(240, 192, 96, .30); }
:root[data-theme="dark"] ::highlight(report-review-active) { background-color: rgba(240, 192, 96, .55); }
body.viewer-open { overflow: hidden; }
"""


def _script_safe(code: str, name: str) -> str:
    """Code inlined in <script> must not close the element or open an HTML comment (both change how it parses)."""
    if re.search(r"</script|<!--", code, re.I):
        raise ValueError(f"{name} contains </script or <!-- and cannot be inlined as-is")
    return code


@lru_cache(maxsize=1)
def snippet() -> str:
    css = VIEWER_CSS.read_text(encoding="utf-8") + "\n" + (HERE / "review-layer.css").read_text(encoding="utf-8")
    css_literal = json.dumps(css).replace("</", "<\\/").replace("<!--", "<\\!--")
    parts = [
        "(function () {",
        f"var REVIEW_CSS = {css_literal};",
        # WHY a local module/exports: viewerjs is UMD; seeing CommonJS it hands itself to module.exports instead of
        # writing window.Viewer, so a report with its own `Viewer` global keeps it.
        "var module = { exports: {} }, exports = module.exports, define;",
        _script_safe(VIEWER_JS.read_text(encoding="utf-8"), VIEWER_JS.name),
        "var Viewer = module.exports;",
        _script_safe(QUOTE_JS.read_text(encoding="utf-8"), QUOTE_JS.name),
        _script_safe((HERE / "review-layer.js").read_text(encoding="utf-8"), "review-layer.js"),
        "})();",
    ]
    return (f"{BEGIN}\n<style id=\"report-review-layer-css\">\n{PAGE_CSS}</style>\n"
            f"<script id=\"report-review-layer\">\n" + "\n".join(parts) + f"\n</script>\n{END}\n")


def inject(page: str) -> str:
    """The page with exactly one current review layer: an existing block is replaced in place, else the block goes
    before the last </body> (else the last </html>, else the end). Nothing outside the block changes."""
    block = snippet()
    found = BLOCK.search(page)
    if found:  # replace the first, drop any strays, so a page always ends with one
        return page[:found.start()] + block + BLOCK.sub("", page[found.end():])
    for tag in ("</body>", "</html>"):
        at = page.lower().rfind(tag)
        if at != -1:
            return page[:at] + block + page[at:]
    return page + block


def strip(page: str) -> str:
    """The page without its review layer (what inject() added), for checking that nothing else changed."""
    return BLOCK.sub("", page)
