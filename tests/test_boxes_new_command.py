"""New track's dialog shows the exact `vt new` its fields make, and Create runs that same command (PEP 0026).

Zach, Nov 24 (fb-818d0e68): "love this cool how it makes the CLI command that you copy and run".

The page's own code runs here, not a copy of it: the command builder (`X.command`) and Create's request body are cut out
of vibetracks/home/static/boxes.js and run in node. For each set of dialog fields:
- the command the dialog shows (and Copy copies) is parsed by `vt new`'s own parser, and `make()` gets from it the
  same arguments it gets from the body Create posts to act/tree (so what you copy equals what Create runs);
- the title shown and the title made are the same words, whatever quotes, `$`, `!` or spaces the name holds;
- the gate can fail: a command builder that drops a flag or changes its quoting is caught.

Needs node (skipped without it, and says so).  python -m unittest tests.test_boxes_new_command
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from vibetracks.core import boxes

BOXES_JS = Path(__file__).resolve().parents[1] / "vibetracks" / "home" / "static" / "boxes.js"
PARENTS = ["bam", "grasping"]
CASES = [
    {"name": "Grasping"},
    {"name": "Grasping v2", "parent": "bam"},
    {"name": 'He said "hi" $HOME `x` \\ done', "parent": "grasping"},
    {"name": "Loud! name", "dir": "~/work/loud"},
    {"name": "Spaces", "dir": "~/my folder/x y"},
    {"name": "Fork", "from": "grasping", "parent": "bam"},
    {"name": "Out", "publish": True},
    {"name": "Out public", "publish": True, "public": True, "parent": "bam"},
    {"name": "No leak", "publish": False, "public": True},
]


def cut(source: str, start: str, end: str) -> str:
    a = source.index(start)
    return source[a:source.index(end, a) + len(end)]


def page_says(source: str) -> list[dict]:
    """Run the page's builders in node for every case: {command, body} as the dialog and Create make them."""
    builder = cut(source, "const shq =", "X.command = (nt) => commandParts(nt).join(' ');")
    body = cut(source, "const body = Object.assign", "{ public: true } : {});")
    script = f"""
      const X = {{}}; const byId = new Map({json.dumps([[p, {"id": p}] for p in PARENTS])});
      const esc = (s) => s;
      {builder}
      const out = {json.dumps(CASES)}.map((nt) => {{
        const title = (nt.name || '').trim();
        const p = parentOf(nt), dir = (nt.dir || '').trim(), from = nt.from && byId.has(nt.from) ? nt.from : null;
        {body}
        return {{ command: X.command(nt), body }};
      }});
      console.log(JSON.stringify(out));
    """
    done = subprocess.run(["node", "-e", script], capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def run_command(command: str) -> dict:
    """What `vt new <that command>` gives make(): its parsed arguments."""
    # run it in a real shell, as pasted: `vt` just prints its words, so `$`, a backtick or `!` in a name must survive
    done = subprocess.run(["bash", "-c", "vt() { printf '%s\\0' \"$@\"; }\n" + command], capture_output=True, text=True,
                          timeout=30)
    assert done.returncode == 0, done.stderr
    words = ["vt"] + done.stdout.split("\0")[:-1]
    assert words[:2] == ["vt", "new"], command
    with mock.patch("vibetracks.core.boxes.make", return_value={"id": "x", "path": "~/x"}) as make:
        assert boxes.new_main(words[2:]) == 0
    return make.call_args.kwargs | {"title": make.call_args.args[0]}


def create_runs(body: dict) -> dict:
    """What POST act/tree {op: new} gives make(): the same function, from the page's request body."""
    with mock.patch("vibetracks.core.boxes.make", return_value={"id": "x", "path": "~/x"}) as make:
        boxes.act(Path(tempfile.gettempdir()), body)
    return make.call_args.kwargs | {"title": make.call_args.args[0]}


@unittest.skipUnless(shutil.which("node"), "node is not installed: the page's command builder cannot run (NOT VERIFIED)")
class DialogCommandIsWhatCreateRunsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.source = BOXES_JS.read_text(encoding="utf-8")
        cls.said = page_says(cls.source)

    def test_every_command_the_dialog_shows_is_what_create_runs(self) -> None:
        for case, said in zip(CASES, self.said):
            with self.subTest(case):
                shown, created = run_command(said["command"]), create_runs(said["body"])
                self.assertEqual(shown["title"], case["name"].strip())
                # the shell expands an unquoted ~ before vt sees it; make() expands it itself: the same folder
                for got in (shown, created):
                    got["dest"] = str(Path(got["dest"]).expanduser()) if got.get("dest") else None
                for key in ("title", "parent", "dest", "source"):
                    self.assertEqual(shown.get(key) or None, created.get(key) or None, key)
                for key in ("publish", "public"):
                    self.assertEqual(bool(shown.get(key)), bool(created.get(key)), key)

    def test_the_command_is_a_vt_new_line_with_the_fields_as_flags(self) -> None:
        said = {c["name"]: s["command"] for c, s in zip(CASES, self.said)}
        self.assertEqual(said["Grasping"], 'vt new "Grasping"')
        self.assertEqual(said["Grasping v2"], 'vt new "Grasping v2" --parent bam')
        self.assertEqual(said["Fork"], 'vt new "Fork" --parent bam --from grasping')
        self.assertEqual(said["Out public"], 'vt new "Out public" --parent bam --publish --public')
        self.assertNotIn("--public", said["No leak"], "--public alone is never shown (the dialog only offers it with Publish)")

    def test_the_gate_can_fail(self) -> None:
        """A builder that drops --parent, or whose quoting changes the title, differs from what Create runs."""
        for broken in (self.source.replace("p ? `--parent ${p.id}` : ''", "''", 1),
                       self.source.replace("`vt new ${shq(name || 'New track')}`", "`vt new ${name}`", 1)):
            self.assertNotEqual(broken, self.source, "the mutation did not apply: the builder moved, update this test")
            said = page_says(broken)
            different = False
            for case, one in zip(CASES, said):
                try:
                    shown, created = run_command(one["command"]), create_runs(one["body"])
                except (AssertionError, SystemExit, ValueError):
                    different = True
                    continue
                different |= any((shown.get(k) or None) != (created.get(k) or None) for k in ("title", "parent", "dest", "source"))
            self.assertTrue(different, "a broken command builder was not caught")


if __name__ == "__main__":
    unittest.main()
