"""The environment variables that point Vibe Tracks at agent homes: one prefix, the old spellings still accepted.

Found on a Mac 2026-10-25: the Claude adapter read ``VT_CLAUDE_HOMES``, the home page ``VIBETRACKS_CLAUDE_HOMES`` and the
Codex adapter ``VIBETRACKS_CODEX_HOMES``. The settled spelling is ``VT_`` (as ``VT_HOME``, ``VT_SPOOL``, ``VT_HOST``):

    VT_CLAUDE_HOMES   os.pathsep-separated Claude Code homes   (alias VIBETRACKS_CLAUDE_HOMES, still accepted)
    VT_CODEX_HOMES    os.pathsep-separated Codex homes         (alias VIBETRACKS_CODEX_HOMES, still accepted)

The canonical name wins when both are set; an empty one is unset.
"""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from vibetracks.activity import harness
from vt_adapters.claude_code import reader
from vt_adapters.codex import common

CLAUDE = {"harness": harness.claude_homes, "adapter": lambda: reader.claude_homes()}


class ClaudeHomesEnvTest(unittest.TestCase):
    def setUp(self) -> None:
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.new, self.old = self.root / "new-home", self.root / "old-home"
        for home in (self.new, self.old):
            (home / "sessions").mkdir(parents=True)
        # a HOME with nothing in it, so the search never finds the developer's own ~/.claude-*
        self.env = {"HOME": str(self.root / "nobody"), "USERPROFILE": str(self.root / "nobody")}

    def homes(self, finder, **env) -> list[Path]:
        keep = {"VT_CLAUDE_HOMES": "", "VIBETRACKS_CLAUDE_HOMES": "", "CLAUDE_CONFIG_DIR": ""}
        with mock.patch.dict(os.environ, {**self.env, **keep, **env}):
            return finder()

    def test_the_vt_name_is_read_by_both_readers(self) -> None:
        for who, finder in CLAUDE.items():
            with self.subTest(who):
                self.assertEqual(self.homes(finder, VT_CLAUDE_HOMES=str(self.new)), [self.new])

    def test_the_old_vibetracks_name_still_works_in_both(self) -> None:
        for who, finder in CLAUDE.items():
            with self.subTest(who):
                self.assertEqual(self.homes(finder, VIBETRACKS_CLAUDE_HOMES=str(self.old)), [self.old])

    def test_the_vt_name_wins_when_both_are_set(self) -> None:
        for who, finder in CLAUDE.items():
            with self.subTest(who):
                self.assertEqual(self.homes(finder, VT_CLAUDE_HOMES=str(self.new), VIBETRACKS_CLAUDE_HOMES=str(self.old)),
                                 [self.new])

    def test_several_homes_are_pathsep_separated_in_both_spellings(self) -> None:
        both = os.pathsep.join([str(self.new), str(self.old)])
        for who, finder in CLAUDE.items():
            for name in ("VT_CLAUDE_HOMES", "VIBETRACKS_CLAUDE_HOMES"):
                with self.subTest(who=who, name=name):
                    self.assertEqual(self.homes(finder, **{name: both}), [self.new, self.old])

    def test_an_empty_name_is_unset(self) -> None:
        for who, finder in CLAUDE.items():
            with self.subTest(who):
                self.assertEqual(self.homes(finder, VT_CLAUDE_HOMES="", VIBETRACKS_CLAUDE_HOMES=str(self.old)), [self.old])


class CodexHomesEnvTest(unittest.TestCase):
    def homes(self, **env) -> list[Path]:
        keep = {"VT_CODEX_HOMES": "", "VIBETRACKS_CODEX_HOMES": "", "CODEX_HOME": ""}
        with mock.patch.dict(os.environ, {**keep, **env}):
            return common.codex_homes()

    def test_the_vt_name_is_read(self) -> None:
        self.assertEqual(self.homes(VT_CODEX_HOMES="/srv/a"), [Path("/srv/a")])

    def test_the_old_vibetracks_name_still_works(self) -> None:
        self.assertEqual(self.homes(VIBETRACKS_CODEX_HOMES=os.pathsep.join(["/srv/a", "/srv/b"])),
                         [Path("/srv/a"), Path("/srv/b")])

    def test_the_vt_name_wins_when_both_are_set(self) -> None:
        self.assertEqual(self.homes(VT_CODEX_HOMES="/srv/new", VIBETRACKS_CODEX_HOMES="/srv/old"), [Path("/srv/new")])

    def test_neither_falls_back_to_codex_home_then_the_default(self) -> None:
        self.assertEqual(self.homes(CODEX_HOME="/srv/codex"), [Path("/srv/codex")])
        with mock.patch.dict(os.environ, {"HOME": "/srv/nobody"}):
            self.assertEqual(self.homes(), [Path("/srv/nobody/.codex")])


if __name__ == "__main__":
    unittest.main()
