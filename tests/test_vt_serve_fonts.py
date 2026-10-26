"""``vt serve`` and the page's local font: tokens.css names only the faces this machine has.

Found by the Mac tester's re-run (2026-10-25): the fix for the 404 on ``/font/anthropic-sans.woff2`` went into the
old /home route, but ``vt serve`` serves tokens.css through its own handler, so the page still asked for a font that
isn't there. Each test points ``font_dirs`` at a temporary folder, so none needs a font or a Mac.
"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from tests.test_vt_serve import Server
from vibetracks.home import api

WOFF2 = b"wOF2\x00\x01\x00\x00"


class ServeFontFaceTest(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.fonts = self.root / "fonts"
        self.fonts.mkdir()
        self.server = Server(self.root / "serve")
        self.addCleanup(self.server.close)

    def tokens(self) -> str:
        with mock.patch.object(api, "font_dirs", lambda: [self.fonts]):
            status, headers, body = self.server.request("GET", "/static/tokens.css")
        self.assertEqual(status, 200)
        self.assertTrue(headers["content-type"].startswith("text/css"), headers)
        return body.decode("utf-8")

    def test_no_local_font_means_vt_serve_never_declares_one(self) -> None:
        text = self.tokens()
        self.assertNotIn("@font-face", text)
        self.assertNotIn("woff2", text)
        self.assertIn('--font: "anthropic-sans", system-ui', text, "the fallback stack is the page's, unchanged")

    def test_a_face_this_machine_has_is_declared(self) -> None:
        (self.fonts / "anthropic-sans.woff2").write_bytes(WOFF2)
        text = self.tokens()
        self.assertIn('url("../font/anthropic-sans.woff2")', text)
        self.assertNotIn("anthropic-sans-italic", text)
        self.assertEqual(text.count("@font-face"), 1)

    def test_the_rest_of_the_stylesheet_is_untouched(self) -> None:
        shipped = (api.STATIC / "tokens.css").read_text(encoding="utf-8")
        kept = "".join(line for line in shipped.splitlines(keepends=True) if "@font-face" not in line)
        self.assertEqual(self.tokens(), kept)


if __name__ == "__main__":
    unittest.main()
