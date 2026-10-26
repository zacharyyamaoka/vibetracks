"""The home's local font (``vibetracks.home.api``): the page asks for Anthropic Sans only when this machine has it.

Found on a Mac 2026-10-25: ``vt doctor`` said no local fonts, yet the page requested ``/font/anthropic-sans.woff2``
three times and got three 404s. The fallback to system-ui was right; the requests were noise (and a failing check in a
browser test). Each test replaces ``font_dirs`` with a temporary folder, so none needs a font or a Mac.
"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from vibetracks.home import api

WOFF2 = b"wOF2\x00\x01\x00\x00"


def css(font_dir: Path) -> str:
    with mock.patch.object(api, "font_dirs", lambda: [font_dir]):
        status, headers, chunks = api.handle("GET", "/static/tokens.css", {}, {})
    assert status == 200 and headers["Content-Type"].startswith("text/css"), (status, headers)
    return b"".join(chunks).decode("utf-8")


class FontFaceTest(unittest.TestCase):
    def setUp(self) -> None:
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.fonts = Path(temporary.name) / "fonts"
        self.fonts.mkdir()

    def test_no_local_font_means_the_page_never_asks_for_one(self) -> None:
        text = css(self.fonts)
        self.assertNotIn("woff2", text)
        self.assertNotIn("@font-face", text)
        self.assertIn('--font: "anthropic-sans", system-ui', text, "the fallback stack is the page's, unchanged")

    def test_a_folder_that_does_not_exist_is_no_font_either(self) -> None:
        self.assertNotIn("woff2", css(self.fonts / "missing"))

    def test_only_the_faces_this_machine_has_are_declared(self) -> None:
        (self.fonts / "anthropic-sans.woff2").write_bytes(WOFF2)
        text = css(self.fonts)
        self.assertIn('url("../font/anthropic-sans.woff2")', text)
        self.assertNotIn("anthropic-sans-italic", text)
        (self.fonts / "c9d3a3a49-CJtkx3-S.woff2").write_bytes(WOFF2)         # the italic under its extracted name
        text = css(self.fonts)
        self.assertIn('url("../font/anthropic-sans.woff2")', text)
        self.assertIn('url("../font/anthropic-sans-italic.woff2")', text)
        self.assertEqual(text.count("@font-face"), 2)

    def test_what_is_declared_is_served(self) -> None:
        (self.fonts / "anthropic-sans.woff2").write_bytes(WOFF2)
        with mock.patch.object(api, "font_dirs", lambda: [self.fonts]):
            status, headers, chunks = api.handle("GET", "/font/anthropic-sans.woff2", {}, {})
        self.assertEqual((status, headers["Content-Type"], b"".join(chunks)), (200, "font/woff2", WOFF2))

    def test_the_rest_of_the_stylesheet_is_untouched(self) -> None:
        shipped = (api.STATIC / "tokens.css").read_text(encoding="utf-8")
        kept = "".join(line for line in shipped.splitlines(keepends=True) if "@font-face" not in line)
        self.assertEqual(css(self.fonts), kept)


if __name__ == "__main__":
    unittest.main()
