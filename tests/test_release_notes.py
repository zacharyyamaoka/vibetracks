"""The release register (PEP 0034): one note per release, read into the bundle with ``latest`` computed, written only as a new note, and a
sub-assembly and version that already has one refused the same way by ``vt release add`` and act/release (a passed release is never
edited: raising the bar is a new version). Fixtures only: every folder here is a temp one.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from datetime import date, datetime, timezone
from pathlib import Path

from vibetracks.core import parity, release_notes as rn, schema, state, viewfiles
from vibetracks.views import act

from .test_vt_serve import Server

REPO = Path(rn.__file__).resolve().parents[2]
STATIC = REPO / "vibetracks" / "home" / "static"
TODAY = date(2026, 12, 10)

CAN11 = """---
id: rel-pendulum-can11-tracking-v0-1
subassembly: Pendulum CAN 11 (tracking)
version: v0.1
released: 2026-11-30
gate: worst stop < 0.5 mm, RMS < 1 mm
result: worst stop 0.149 mm
evidence: /somewhere/results.md
config: board kp 800 / kd 12
rerun: the CAN 11 ladder v2 runner
next: v1.0 = deployment acceptance test green
tracks: [rig]
filed_by: claude-code
---

Free Markdown.
"""
CAN15 = """---
id: rel-pendulum-can15-twin-v0-1
subassembly: Pendulum CAN 15 (twin)
version: v0.1
released: 2026-12-02
gate: twin replays held-out real runs within 1.5x floor
evidence: sim2real_agent @ 58ca0e5
rerun: sim2real_agent score
tracks: [rig, sim]
filed_by: claude-code
---
"""
CAN11_V2 = CAN11.replace("v0.1", "v0.2").replace("2026-11-30", "2026-12-08").replace("rel-pendulum-can11-tracking-v0-1", "rel-x")


def ref(path: Path) -> str:
    return f"f/local/0123456789abcdef/{path.name}"


class Folder(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.folder = self.root / "releases"
        self.folder.mkdir()
        (self.folder / "Pendulum CAN 11 (tracking) v0.1.md").write_text(CAN11, encoding="utf-8")
        (self.folder / "Pendulum CAN 15 (twin) v0.1.md").write_text(CAN15, encoding="utf-8")

    def rows(self) -> list[dict]:
        return rn.report([self.folder], None, ref)["items"]


class ReadTest(Folder):
    def test_one_row_per_note_newest_first_words_as_written(self) -> None:
        rows = self.rows()
        self.assertEqual([r["id"] for r in rows], ["rel-pendulum-can15-twin-v0-1", "rel-pendulum-can11-tracking-v0-1"])
        can11 = rows[1]
        self.assertEqual(can11["released"], "2026-11-30", "a date YAML read as one goes back to its ISO form")
        self.assertEqual(can11["config"], "board kp 800 / kd 12")
        self.assertEqual(can11["tracks"], ["rig"])
        self.assertEqual(can11["note"], {"ref": ref(self.folder / "x" / "Pendulum CAN 11 (tracking) v0.1.md"),
                                         "file": "Pendulum CAN 11 (tracking) v0.1.md"})
        self.assertIsNone(rows[0]["result"], "a property the note does not say is null, never made up")

    def test_latest_is_computed_per_subassembly(self) -> None:
        self.assertEqual([r["latest"] for r in self.rows()], [True, True])
        (self.folder / "Pendulum CAN 11 (tracking) v0.2.md").write_text(CAN11_V2, encoding="utf-8")
        latest = {r["title"]: r["latest"] for r in self.rows()}
        self.assertEqual(latest, {"Pendulum CAN 11 (tracking) v0.2": True, "Pendulum CAN 15 (twin) v0.1": True,
                                  "Pendulum CAN 11 (tracking) v0.1": False})
        self.assertNotIn("latest", (self.folder / "Pendulum CAN 11 (tracking) v0.1.md").read_text(encoding="utf-8"),
                         "a computed value is never written into a note")

    def test_a_note_missing_what_a_release_says_is_a_row_with_its_problem(self) -> None:
        (self.folder / "Half.md").write_text("---\nsubassembly: Gripper\n---\n", encoding="utf-8")
        (self.folder / ".Half.md.tmp").write_text("x", encoding="utf-8")
        half = next(r for r in self.rows() if r["title"] == "Half")
        self.assertIn("it says no version", half["problems"])
        self.assertEqual(len(self.rows()), 3, "a dot file is no release")

    def test_the_block_is_valid_vt_state(self) -> None:
        block = rn.report([self.folder], {"name": "v", "root": str(self.root)}, ref)
        doc = schema.load("vt-state-1")["properties"]["releases"]
        self.assertEqual(sorted(block), ["items"])
        self.assertEqual(sorted(doc["properties"]["items"]["items"]["required"]),
                         ["id", "latest", "note", "released", "subassembly", "title", "tracks", "version"])
        for row in block["items"]:
            self.assertTrue(set(row) <= set(doc["properties"]["items"]["items"]["properties"]), set(row))
            self.assertTrue(row["note"]["uri"].startswith("obsidian://open?vault=v&file=releases%2F"))


class AddTest(Folder):
    FIELDS = {"subassembly": "Pendulum CAN 11 (tracking)", "version": "v0.2", "gate": "worst stop < 0.3 mm",
              "evidence": "/somewhere/v2.md", "rerun": "python3 ladder.py --v2", "tracks": "rig, sim"}

    def test_a_new_release_is_a_new_note_in_the_register_s_format(self) -> None:
        release = rn.add(self.folder, [self.folder], self.FIELDS, "claude-code", TODAY)
        self.assertEqual(release.path.name, "Pendulum CAN 11 (tracking) v0.2.md")
        text = release.path.read_text(encoding="utf-8")
        self.assertTrue(text.startswith("---\nid: rel-pendulum-can-11-tracking-v0-2\nsubassembly: Pendulum CAN 11 (tracking)\nversion: v0.2\n"
                                        "released: 2026-12-10\n"), text)
        self.assertIn("tracks: [rig, sim]\nfiled_by: claude-code\n---\n", text)
        self.assertNotIn("result:", text, "a property not said is not written")
        row = next(r for r in self.rows() if r["version"] == "v0.2")
        self.assertEqual((row["gate"], row["released"], row["latest"], row["tracks"]), ("worst stop < 0.3 mm", "2026-12-10", True, ["rig", "sim"]))
        self.assertEqual([p.name for p in self.folder.iterdir() if p.name.startswith(".")], [], "no temp file left")

    def test_a_released_version_is_refused_and_never_touched(self) -> None:
        path = self.folder / "Pendulum CAN 11 (tracking) v0.1.md"
        before = path.read_bytes()
        for same in ({"version": "v0.1"}, {"version": "0.1"}, {"subassembly": "pendulum  can 11 (TRACKING)", "version": "V0.1"}):
            with self.subTest(same), self.assertRaises(rn.Refused) as said:
                rn.add(self.folder, [self.folder], {**self.FIELDS, **same}, "claude-code", TODAY)
            self.assertIn("never edited", str(said.exception))
            self.assertIn("raising the bar is a new version", str(said.exception))
        self.assertIn("--version v0.2", str(said.exception), "the refusal names the next version")
        (self.folder / "Pendulum CAN 11 (tracking) v0.2.md").write_text(CAN11_V2, encoding="utf-8")
        with self.assertRaises(rn.Refused) as said:
            rn.add(self.folder, [self.folder], {**self.FIELDS, "version": "v0.1"}, "claude-code", TODAY)
        self.assertIn("--version v0.3", str(said.exception), "after the newest version out, not after the one asked for")
        self.assertEqual(path.read_bytes(), before)
        self.assertEqual(len(list(self.folder.glob("*.md"))), 3, "the two notes and the v0.2 planted above: nothing written")

    def test_a_release_in_another_folder_read_counts_too(self) -> None:
        other = self.root / "space" / "releases"
        with self.assertRaises(rn.Refused):
            rn.add(other, [self.folder, other], {**self.FIELDS, "version": "v0.1"}, "x", TODAY)
        self.assertFalse(other.exists())

    def test_what_a_release_must_say(self) -> None:
        cases = [({"gate": ""}, "gate"), ({"rerun": None}, "rerun"), ({"released": "Dec 10"}, "YYYY-MM-DD"),
                 ({"owner": "me"}, "unknown field"), ({"gate": "a\nb"}, "one line"), ({"tracks": 3}, "list")]
        for change, words in cases:
            with self.subTest(change), self.assertRaises(rn.Refused) as said:
                rn.add(self.folder, [self.folder], {**{k: v for k, v in self.FIELDS.items()}, **change}, "x", TODAY)
            self.assertIn(words, str(said.exception))
        self.assertEqual(len(list(self.folder.glob("*.md"))), 2)

    def test_a_name_windows_can_hold(self) -> None:
        self.assertEqual(rn.file_name("Arm: wrist/elbow?", "v1"), "Arm： wrist／elbow？ v1.md")
        self.assertEqual(rn.next_version("v0.9"), "v0.10")
        self.assertEqual(rn.next_version("beta"), "beta.1")


class BundleTest(unittest.TestCase):
    def test_vt_state_carries_the_register_only_when_there_is_one(self) -> None:
        from .test_state import context  # noqa: PLC0415 - the golden's own context

        with tempfile.TemporaryDirectory() as name:
            root = Path(name)
            shutil.copytree(REPO / "fixtures" / "spaces", root / "spaces")
            ctx = context(root)
            self.assertNotIn("releases", state.compute(ctx)["state"], "a bundle with no release stays what it was")
            folder = root / "vault" / "releases"
            folder.mkdir(parents=True)
            (folder / "Pendulum CAN 11 (tracking) v0.1.md").write_text(CAN11, encoding="utf-8")
            ctx.releases_folder = folder
            computed = state.compute(ctx)["state"]
            self.assertEqual([r["id"] for r in computed["releases"]["items"]], ["rel-pendulum-can11-tracking-v0-1"])
            self.assertTrue(computed["releases"]["items"][0]["note"]["ref"].startswith("f/local/"))
            self.assertEqual(schema.validator("vt-state-1").errors(computed), [])
            roots = state.local_roots(ctx)
            self.assertIn(state.local_key(folder), roots, "vt serve reads the note's text, and the watcher follows the folder")

    def test_patch_bundle_rewrites_only_the_block(self) -> None:
        with tempfile.TemporaryDirectory() as name:
            bundle = Path(name)
            (bundle / "state.json").write_text(json.dumps({"schema": "vt-state/1", "tracks": []}) + "\n", encoding="utf-8")
            self.assertFalse(rn.patch_bundle(bundle, {"items": []}))
            self.assertTrue(rn.patch_bundle(bundle, {"items": [{"id": "rel-a"}]}))
            self.assertFalse(rn.patch_bundle(bundle, {"items": [{"id": "rel-a"}]}), "unchanged: no write")
            self.assertEqual(json.loads((bundle / "state.json").read_text())["releases"], {"items": [{"id": "rel-a"}]})


class ActTest(unittest.TestCase):
    """act/release is vt release add's own write and refusal; the served bundle shows the new row at once."""

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.space = root / "demo"
        (self.space / "releases").mkdir(parents=True)
        (self.space / "releases" / "Pendulum CAN 11 (tracking) v0.1.md").write_text(CAN11, encoding="utf-8")
        self.server = Server(root, {"edit": True}, spaces=[f"demo={self.space}"])
        self.addCleanup(self.server.close)

    def test_add_then_the_same_version_is_refused(self) -> None:
        body = {"subassembly": "Pendulum CAN 11 (tracking)", "version": "v0.2", "gate": "worst stop < 0.3 mm", "evidence": "e",
                "rerun": "r", "tracks": ["rig"]}
        status, said = self.server.act("release", body)
        self.assertEqual(status, 202, said)
        self.assertEqual(said["file"], "Pendulum CAN 11 (tracking) v0.2.md")
        note = (self.space / "releases" / said["file"]).read_text(encoding="utf-8")
        self.assertIn("filed_by: Owner\n", note, "the page's write is the person's (the fixture's owner@)")
        served = json.loads((self.server.bundle / "state.json").read_text(encoding="utf-8"))["releases"]["items"]
        self.assertEqual([(r["version"], r["latest"]) for r in served], [("v0.2", True), ("v0.1", False)])
        status, said = self.server.act("release", body)
        self.assertEqual(status, 409, said)
        self.assertIn("never edited", said["error"])
        status, said = self.server.act("release", {**body, "version": "v0.3", "gate": ""})
        self.assertEqual(status, 400, said)
        self.assertEqual(self.server.spooled(), [], "a release is the note: no record")

    def test_it_needs_edit(self) -> None:
        self.assertEqual(act.capability_for("release", {}), "edit")


class CliTest(unittest.TestCase):
    """``vt release add`` and ``list`` on a throwaway machine whose config names the folder."""

    def setUp(self) -> None:
        self.base = Path(tempfile.mkdtemp(prefix="vt-release-")).resolve()
        self.addCleanup(shutil.rmtree, self.base, True)
        (self.base / "tmp").mkdir()
        drop = ("CLAUDE", "CODEX", "VT_", "VIBETRACKS_", "FAKE_", "AI_AGENT")
        self.env = {**{k: v for k, v in os.environ.items() if not k.startswith(drop)}, "HOME": str(self.base),
                    "VT_HOME": str(self.base / ".vibetracks"), "TMPDIR": str(self.base / "tmp"), "PYTHONPATH": str(REPO),
                    "PYTHONDONTWRITEBYTECODE": "1"}
        self.vt("init", "--person", "zach@example.com", "--home", "home", "--home-path", str(self.base / "spaces" / "home"), "--no-scan")
        self.folder = self.base / "vault" / "releases"
        self.folder.mkdir(parents=True)
        (self.folder / "Pendulum CAN 11 (tracking) v0.1.md").write_text(CAN11, encoding="utf-8")
        config = self.base / ".vibetracks" / "config.toml"
        config.write_text(config.read_text(encoding="utf-8") + f'\n[releases]\nfolder = "{self.folder}"\n', encoding="utf-8")

    def vt(self, *args: str, check: bool = True) -> subprocess.CompletedProcess:
        done = subprocess.run([sys.executable, "-m", "vibetracks", *args], env=self.env, cwd=str(self.base), capture_output=True,
                              text=True, timeout=120)
        if check and done.returncode != 0:
            raise AssertionError(f"vt {' '.join(args)}: {done.returncode}\n{done.stdout}\n{done.stderr}")
        return done

    def test_add_list_and_the_refusal(self) -> None:
        flags = ["--subassembly", "Pendulum CAN 11 (tracking)", "--gate", "worst stop < 0.3 mm", "--evidence", "e", "--rerun", "r",
                 "--tracks", "rig", "--released", "2026-12-09"]
        done = self.vt("release", "add", *flags, "--version", "v0.2")
        self.assertIn("released Pendulum CAN 11 (tracking) v0.2", done.stdout)
        self.assertTrue((self.folder / "Pendulum CAN 11 (tracking) v0.2.md").is_file())
        refused = self.vt("release", "add", *flags, "--version", "v0.1", check=False)
        self.assertEqual(refused.returncode, 2)
        self.assertIn("never edited", refused.stderr)
        self.assertIn("--version v0.3", refused.stderr, "the version after the newest one out")
        rows = json.loads(self.vt("release", "list", "--json").stdout)
        self.assertEqual([(r["version"], r["latest"], r["released"]) for r in rows], [("v0.2", True, "2026-12-09"), ("v0.1", False, "2026-11-30")])
        self.assertIn("* 2026-12-09  Pendulum CAN 11 (tracking) v0.2", self.vt("release", "list").stdout)


class ParityTest(unittest.TestCase):
    """Principle #1: the one write has its CLI half, its act route, its page control and the same fields both ways."""

    def test_the_release_write_has_its_halves(self) -> None:
        import re  # noqa: PLC0415

        page = (STATIC / "releases.js").read_text(encoding="utf-8")
        drawn = set(re.findall(r'data-act="([a-z]+)"', page))
        cli_actions = set(rn.parser()._subparsers._group_actions[0].choices)  # noqa: SLF001
        for action, route, control in parity.RELEASE_WRITES:
            self.assertIn(action, cli_actions)
            self.assertIn(route, act.VERBS)
            self.assertIn(control, drawn)
            self.assertIn(f"    {control}() {{", page, "the control has its handler")
            self.assertIn(f"VT.B.act('{route}'", page)
        self.assertEqual(cli_actions - {a for a, _r, _c in parity.RELEASE_WRITES}, set(parity.RELEASE_READS))
        self.assertEqual(drawn - {c for _a, _r, c in parity.RELEASE_WRITES}, set(parity.RELEASE_PAGE_ONLY))
        self.assertEqual(set(parity.RELEASE_FIELDS), set(rn.FIELDS), "every body key act/release takes")
        add_flags = {opt for a in rn.parser()._subparsers._group_actions[0].choices["add"]._actions  # noqa: SLF001
                     for opt in a.option_strings if opt.startswith("--") and opt != "--help"}
        self.assertEqual(add_flags, set(parity.RELEASE_FIELDS.values()) | set(parity.RELEASE_CLI_ONLY))
        self.assertIn("releases", parity.VIEW_FILES)


class PageTest(unittest.TestCase):
    def test_the_dataset_under_node(self) -> None:
        node = shutil.which("node")
        if node is None:
            self.skipTest("no node")
        doc = {"releases": {"items": [{"id": "rel-a", "title": "A v1", "subassembly": "A", "version": "v1", "released": "2026-12-01",
                                       "tracks": ["rig"], "latest": True, "note": {"ref": "f/x", "file": "A v1.md"}},
                                      {"id": "rel-b", "title": "B v1", "subassembly": "B", "version": "v1", "released": "2026-11-01",
                                       "tracks": [], "latest": False, "note": {"ref": "f/y", "file": "B v1.md"}}]}}
        script = (f"const R = require({json.dumps(str(STATIC / 'releases.js'))});"
                  f"const doc = {json.dumps(doc)};"
                  "process.stdout.write(JSON.stringify([R.dataset(doc, null), R.dataset(doc, 'rig')]));")
        whole, rig = json.loads(subprocess.run([node, "-e", script], capture_output=True, text=True, check=True).stdout)
        self.assertEqual([r["id"] for r in whole["rows"]], ["rel-a", "rel-b"])
        self.assertEqual([r["id"] for r in rig["rows"]], ["rel-a"], "a track's tab is the sheet filtered by the note's tracks")
        self.assertEqual(whole["titleProperty"], "title")
        self.assertEqual([r["latest"] for r in whole["rows"]], ["latest", None], "a word on the newest, nothing on the rest")
        self.assertEqual(whole["defaultSort"], [{"property": "released", "direction": "DESC"}])

    def test_the_default_views_and_the_home_tab(self) -> None:
        import yaml  # noqa: PLC0415

        doc = yaml.safe_load(viewfiles.default_text("releases"))
        self.assertEqual([v["name"] for v in doc["views"]], ["Register", "Latest only", "By sub-assembly"])
        self.assertEqual(doc["views"][0]["sort"], [{"property": "released", "direction": "DESC"}])
        self.assertIn("latest", doc["views"][0]["order"], "latest per sub-assembly is visible")
        viewfiles.check(viewfiles.default_text("releases"))
        views = (STATIC / "views.js").read_text(encoding="utf-8")
        self.assertIn("tab('releases', 'Releases', '#/releases'", views)
        self.assertIn("if (parts[0] === 'releases')", (STATIC / "core.js").read_text(encoding="utf-8"))
        side = (STATIC / "sidebar.js").read_text(encoding="utf-8")
        self.assertLess(side.index("'vt-side-home'"), side.index("'vt-side-releases'"), "Releases sits directly under Home")
        self.assertLess(side.index("'vt-side-releases'"), side.index("'vt-side-review'"))
        self.assertIn("href: '#/releases', sel: r.name === 'releases'", side)
        self.assertIn("releases: '<path", (STATIC / "core.js").read_text(encoding="utf-8"), "its own icon")
        self.assertIn('<script src="static/releases.js"></script>', (STATIC / "index.html").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
