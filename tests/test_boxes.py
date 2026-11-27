"""Boxes are the tracks (PEP 0024): Vibe Tracks' own tree file over the black-box agent repos on this machine.

What must hold:
- the tree is ``<vt home>/tree.json`` (vt-tree/1), outside every box, written whole (a temp file and a rename);
- a box is a folder with README.md, OBJECTIVES.md, AGENTS.md, ledger.jsonl and status.json; ``vt add`` of anything else
  exits non-zero, names every missing file and leaves the tree file as it was;
- every tree verb (add, move, pin, rename, archive, section, remove) writes the tree file only: each box's git status
  stays clean and its HEAD unchanged, and nothing named like vibetracks appears in a box;
- the same box is listed once; a move into its own subtree is refused; Delete removes the track, never the folder;
- vt serve answers GET /tree.json (each box's own title, state and site), GET /box/<id>/ (its site, or its README), and
  POST act/tree with the same four checks as every write; a hand edit of the file is what the next GET reads;
- a vibetracks.toml dropped into a box changes nothing.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from vibetracks.core import boxes, schema

from .test_vt_serve import Server

REPO = Path(__file__).resolve().parents[1]
GIT_ENV = {"PATH": "/usr/bin:/bin", "LANG": "C.UTF-8", "GIT_CONFIG_NOSYSTEM": "1", "GIT_AUTHOR_NAME": "Box Person",
           "GIT_AUTHOR_EMAIL": "owner@example.com", "GIT_COMMITTER_NAME": "Box Person",
           "GIT_COMMITTER_EMAIL": "owner@example.com", "GIT_AUTHOR_DATE": "1763000000 +0000",
           "GIT_COMMITTER_DATE": "1763000000 +0000"}


def git(folder: Path, *args: str) -> str:
    out = subprocess.run(["git", "-C", str(folder), *args], capture_output=True, text=True,
                         env={**GIT_ENV, "HOME": str(folder.parent)})
    if out.returncode != 0:
        raise AssertionError(f"git {' '.join(args)}: {out.stderr}")
    return out.stdout.strip()


def make_box(root: Path, name: str, title: str, status: str = "idle", site: bool = True, commit: bool = True) -> Path:
    """A box in the blackbox_agent format, as the acceptance fixture writes one, committed."""

    folder = root / name
    (folder / "specs").mkdir(parents=True)
    (folder / "README.md").write_text(f"# {title}\n\nA box for the tests.\n\nREADME line of {name}.\n", encoding="utf-8")
    (folder / "OBJECTIVES.md").write_text("# Objectives\n", encoding="utf-8")
    (folder / "AGENTS.md").write_text("# Agents\n", encoding="utf-8")
    (folder / "ledger.jsonl").write_text('{"t": "2026-11-20T10:00:00Z"}\n', encoding="utf-8")
    (folder / "status.json").write_text(json.dumps({"schema": "ai-team-status/1", "member": title, "status": status,
                                                    "updated_t": 1763640000.0}) + "\n", encoding="utf-8")
    (folder / "specs" / "O1.1.md").write_text("# O1.1\n", encoding="utf-8")
    if site:
        (folder / "site" / "data").mkdir(parents=True)
        (folder / "site" / "index.html").write_text(f"<!doctype html><h1>{title}</h1><p>site of {name}</p>\n",
                                                    encoding="utf-8")
        (folder / "site" / "data" / "state.json").write_text("{}\n", encoding="utf-8")
    if commit:
        git(folder, "init", "-q", "-b", "main")
        git(folder, "add", "-A")
        git(folder, "commit", "-q", "-m", "box")
    return folder


class Root(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.vthome = self.root / "vthome"
        self.path = boxes.tree_path(self.vthome)


class TreeFileTest(Root):
    def test_the_file_is_tree_json_in_vt_home_and_absent_reads_as_empty(self) -> None:
        self.assertEqual(self.path, self.vthome / "tree.json")
        tree = boxes.read(self.path)
        self.assertEqual(tree, {"schema": "vt-tree/1", "pinned": [], "sections": [], "tracks": []})
        self.assertFalse(self.path.exists(), "reading writes nothing")

    def test_a_write_is_indented_json_with_a_newline_and_valid(self) -> None:
        a = make_box(self.root, "a_agent", "A Agent")
        tree, said = boxes.apply(boxes.read(self.path), "add", {"path": str(a)})
        boxes.write(self.path, tree)
        text = self.path.read_text(encoding="utf-8")
        self.assertEqual(text, json.dumps(json.loads(text), indent=2, ensure_ascii=False) + "\n")
        self.assertEqual(schema.validator("vt-tree-1").errors(json.loads(text)), [])
        self.assertEqual(said["id"], "a_agent")
        self.assertEqual(json.loads(text)["tracks"], [{"id": "a_agent", "path": str(a)}])
        self.assertEqual(sorted(p.name for p in self.vthome.iterdir() if not p.name.endswith(".lock")), ["tree.json"],
                         "no temporary file is left behind")

    def test_a_path_under_home_is_written_with_a_tilde(self) -> None:
        self.assertEqual(boxes.short_path(Path.home() / "x_agent"), "~/x_agent")
        self.assertEqual(boxes.short_path(Path("/opt/y_agent")), "/opt/y_agent")
        self.assertEqual(boxes.full_path("~/x_agent"), Path.home() / "x_agent")

    def test_a_file_that_does_not_parse_is_refused_with_its_name(self) -> None:
        self.vthome.mkdir()
        self.path.write_text("{not json", encoding="utf-8")
        with self.assertRaises(boxes.TreeError) as said:
            boxes.read(self.path)
        self.assertIn("tree.json", str(said.exception))


class BoxTest(Root):
    def test_a_box_has_the_five_files(self) -> None:
        a = make_box(self.root, "a_agent", "A Agent")
        self.assertEqual(boxes.missing(a), [])
        plain = self.root / "plain"
        plain.mkdir()
        (plain / "notes.txt").write_text("x\n", encoding="utf-8")
        self.assertEqual(boxes.missing(plain), ["README.md", "OBJECTIVES.md", "AGENTS.md", "ledger.jsonl", "status.json"])
        self.assertEqual(boxes.missing(self.root / "nowhere"), ["the folder itself"])

    def test_its_facts_are_its_own_files(self) -> None:
        a = make_box(self.root, "a_agent", "A Agent", status="working")
        b = make_box(self.root, "b_agent", "B Agent", status="blocked", site=False)
        fa, fb = boxes.facts(a), boxes.facts(b)
        self.assertEqual((fa["title"], fa["state"]["word"], fa["site"]), ("A Agent", "working", True))
        self.assertEqual((fb["title"], fb["state"]["word"], fb["site"]), ("B Agent", "needs_you", False))
        self.assertEqual(fa["updated"], "2025-11-20T12:00:00Z")
        (a / "README.md").write_text("---\nx: 1\n---\n\n# Renamed In Its README\n", encoding="utf-8")
        self.assertEqual(boxes.facts(a)["title"], "Renamed In Its README", "front matter is skipped")

    def test_a_vibetracks_toml_in_a_box_is_ignored(self) -> None:
        a = make_box(self.root, "a_agent", "A Agent")
        before = boxes.facts(a)
        (a / "vibetracks.toml").write_text('title = "Toml"\nparent = "x"\npinned = true\n', encoding="utf-8")
        self.assertEqual(boxes.facts(a), before)


class VerbsTest(Root):
    def setUp(self) -> None:
        super().setUp()
        self.ids = ["p_agent", "c1_agent", "c2_agent", "g_agent", "t1_agent", "t2_agent"]
        self.folders = {i: make_box(self.root, i, i.replace("_", " ").title()) for i in self.ids}
        self.heads = {i: git(f, "rev-parse", "HEAD") for i, f in self.folders.items()}
        tree = boxes.read(self.path)
        for i, parent in (("p_agent", None), ("c1_agent", "p_agent"), ("c2_agent", "p_agent"), ("g_agent", "c1_agent"),
                          ("t1_agent", None), ("t2_agent", None)):
            tree, _ = boxes.apply(tree, "add", {"path": str(self.folders[i]), "parent": parent})
        boxes.write(self.path, tree)

    def shape(self, tree=None) -> list[tuple[str, str | None]]:
        tree = tree or boxes.read(self.path)
        return [(t["id"], t.get("parent")) for t in tree["tracks"]]

    def run_op(self, op: str, **args):
        tree, said = boxes.apply(boxes.read(self.path), op, args)
        boxes.write(self.path, tree)
        return tree, said

    def assert_boxes_untouched(self) -> None:
        for i, f in self.folders.items():
            self.assertEqual(git(f, "status", "--porcelain"), "", i)
            self.assertEqual(git(f, "rev-parse", "HEAD"), self.heads[i], i)
            self.assertEqual([p for p in f.rglob("*") if "vibetrack" in p.name.lower() or "vibe-track" in p.name.lower()], [])

    def test_add_appends_under_its_parent_and_lists_a_box_once(self) -> None:
        # the file reads like the tree: each box followed by what sits under it
        self.assertEqual(self.shape(), [("p_agent", None), ("c1_agent", "p_agent"), ("g_agent", "c1_agent"),
                                        ("c2_agent", "p_agent"), ("t1_agent", None), ("t2_agent", None)])
        before = self.path.read_bytes()
        tree, said = boxes.apply(boxes.read(self.path), "add", {"path": str(self.folders["t1_agent"])})
        self.assertTrue(said["already"])
        boxes.write(self.path, tree)
        self.assertEqual(self.path.read_bytes(), before)

    def test_add_refuses_a_plain_folder_an_unknown_parent_and_names_why(self) -> None:
        plain = self.root / "plain"
        plain.mkdir()
        with self.assertRaises(boxes.TreeError) as said:
            boxes.apply(boxes.read(self.path), "add", {"path": str(plain)})
        for name in ("README.md", "OBJECTIVES.md", "AGENTS.md", "ledger.jsonl", "status.json"):
            self.assertIn(name, str(said.exception))
        extra = make_box(self.root, "x_agent", "X Agent")
        with self.assertRaises(boxes.TreeError) as said:
            boxes.apply(boxes.read(self.path), "add", {"path": str(extra), "parent": "nobody"})
        self.assertIn("nobody", str(said.exception))

    def test_a_second_folder_with_the_same_name_gets_its_own_id(self) -> None:
        (self.root / "other").mkdir()
        twin = make_box(self.root / "other", "t1_agent", "Twin")
        _, said = self.run_op("add", path=str(twin))
        self.assertEqual(said["id"], "t1_agent-2")

    def test_move_reparents_reorders_and_refuses_its_own_subtree(self) -> None:
        self.run_op("move", id="t2_agent", parent="p_agent")
        self.assertIn(("t2_agent", "p_agent"), self.shape())
        self.assertEqual(boxes.children(boxes.read(self.path), "p_agent"), ["c1_agent", "c2_agent", "t2_agent"])
        self.run_op("move", id="t2_agent", parent="p_agent", before="c1_agent")
        self.assertEqual(boxes.children(boxes.read(self.path), "p_agent"), ["t2_agent", "c1_agent", "c2_agent"])
        self.run_op("move", id="t2_agent", parent="p_agent", after="c1_agent")
        self.assertEqual(boxes.children(boxes.read(self.path), "p_agent"), ["c1_agent", "t2_agent", "c2_agent"])
        self.run_op("move", id="t2_agent", parent=None, index=0)
        self.assertEqual(boxes.children(boxes.read(self.path), None), ["t2_agent", "p_agent", "t1_agent"])
        for target in ("c1_agent", "g_agent", "p_agent"):
            with self.subTest(target), self.assertRaises(boxes.TreeError) as said:
                boxes.apply(boxes.read(self.path), "move", {"id": "p_agent", "parent": target})
            self.assertIn("own", str(said.exception))
        self.assert_boxes_untouched()

    def test_pin_keeps_the_place_and_unpin_puts_it_back(self) -> None:
        before = self.shape()
        self.run_op("pin", id="c2_agent")
        self.run_op("pin", id="t1_agent")
        tree = boxes.read(self.path)
        self.assertEqual(tree["pinned"], ["c2_agent", "t1_agent"], "in pin order")
        self.assertEqual(self.shape(tree), before, "a pin is where a row is shown, not where it sits")
        self.run_op("unpin", id="c2_agent")
        self.run_op("unpin", id="t1_agent")
        self.assertEqual(boxes.read(self.path)["pinned"], [])
        self.assert_boxes_untouched()

    def test_rename_is_the_label_only(self) -> None:
        self.run_op("rename", id="c1_agent", label="Short")
        entry = next(t for t in boxes.read(self.path)["tracks"] if t["id"] == "c1_agent")
        self.assertEqual(entry["label"], "Short")
        self.assertEqual(boxes.facts(self.folders["c1_agent"])["title"], "C1 Agent", "the box's own title stays its README's")
        self.run_op("rename", id="c1_agent", label="")
        self.assertNotIn("label", next(t for t in boxes.read(self.path)["tracks"] if t["id"] == "c1_agent"))
        with self.assertRaises(boxes.TreeError):
            boxes.apply(boxes.read(self.path), "rename", {"id": "c1_agent", "label": "two\nlines"})
        self.assert_boxes_untouched()

    def test_aliases_keep_the_readme_title_and_replace_a_legacy_label(self) -> None:
        def track():
            return next(t for t in boxes.view(boxes.read(self.path))["tracks"] if t["id"] == "c1_agent")

        self.run_op("rename", id="c1_agent", label="Earlier Name")
        self.assertEqual(track()["title"], "C1 Agent")
        self.assertEqual(track()["aliases"], ["Earlier Name"])

        self.run_op("rename", id="c1_agent", aliases=[" New Search Name ", "", "new search name", "Café"])
        self.assertEqual(track()["title"], "C1 Agent")
        self.assertEqual(track()["aliases"], ["New Search Name", "Café"])
        with self.assertRaises(boxes.TreeError):
            self.run_op("rename", id="c1_agent", aliases=["two\nlines"])
        self.assertEqual(track()["aliases"], ["New Search Name", "Café"])

        self.run_op("rename", id="c1_agent", aliases=[])
        self.assertEqual(track()["aliases"], [])
        self.assert_boxes_untouched()

    def test_archive_sections_and_remove(self) -> None:
        self.run_op("archive", id="t2_agent")
        self.assertTrue(next(t for t in boxes.read(self.path)["tracks"] if t["id"] == "t2_agent")["archived"])
        self.run_op("unarchive", id="t2_agent")
        self.assertNotIn("archived", next(t for t in boxes.read(self.path)["tracks"] if t["id"] == "t2_agent"))
        self.run_op("section-add", name="Robots")
        with self.assertRaises(boxes.TreeError):
            boxes.apply(boxes.read(self.path), "section-add", {"name": "Robots"})
        self.run_op("section", id="t1_agent", name="Robots")
        self.assertEqual(next(t for t in boxes.read(self.path)["tracks"] if t["id"] == "t1_agent")["section"], "Robots")
        with self.assertRaises(boxes.TreeError):
            boxes.apply(boxes.read(self.path), "section", {"id": "t1_agent", "name": "Nowhere"})
        self.run_op("section-remove", name="Robots")
        tree = boxes.read(self.path)
        self.assertEqual(tree["sections"], [])
        self.assertNotIn("section", next(t for t in tree["tracks"] if t["id"] == "t1_agent"))
        # Delete: the track leaves Vibe Tracks, its children take its place, its folder stays
        self.run_op("remove", id="c1_agent")
        self.assertEqual(boxes.children(boxes.read(self.path), "p_agent"), ["g_agent", "c2_agent"])
        self.assertTrue(self.folders["c1_agent"].is_dir())
        self.assert_boxes_untouched()

    def test_sidebar_move_positions_a_track_in_a_section_without_changing_its_parent(self) -> None:
        self.run_op("section-add", name="Robots")
        self.run_op("section-add", name="Personal")
        self.run_op("section", id="c2_agent", name="Robots")
        self.run_op("section", id="t1_agent", name="Personal")
        self.run_op("pin", id="c2_agent")
        boxes.act(self.vthome, {"op": "move", "id": "c2_agent", "pinned": False, "section": "Personal", "before": "t1_agent"})
        tree = boxes.read(self.path)
        self.assertEqual(tree["pinned"], [])
        self.assertEqual([row["id"] for row in tree["tracks"] if row.get("section") == "Personal"], ["c2_agent", "t1_agent"])
        self.assertIn(("c2_agent", "p_agent"), self.shape(tree))
        before = self.path.read_bytes()
        with self.assertRaisesRegex(boxes.TreeError, "no longer in the destination list"):
            boxes.act(self.vthome, {"op": "move", "id": "c2_agent", "section": "Robots", "after": "t1_agent"})
        self.assertEqual(self.path.read_bytes(), before)
        boxes.act(self.vthome, {"op": "move", "id": "c2_agent", "parent": "t1_agent", "section": None})
        self.assertIn(("c2_agent", "t1_agent"), self.shape())
        self.assertFalse(any(row.get("section") for row in boxes.read(self.path)["tracks"] if row["id"] == "c2_agent"))
        self.assert_boxes_untouched()

    def test_sidebar_move_reorders_pins_without_changing_the_tracks(self) -> None:
        self.run_op("section-add", name="Robots")
        self.run_op("section", id="c2_agent", name="Robots")
        self.run_op("pin", id="c1_agent")
        original = boxes.read(self.path)["tracks"]
        boxes.act(self.vthome, {"op": "move", "id": "c2_agent", "pinned": True, "before": "c1_agent"})
        boxes.act(self.vthome, {"op": "move", "id": "c1_agent", "pinned": True, "before": "c2_agent"})
        tree = boxes.read(self.path)
        self.assertEqual(tree["pinned"], ["c1_agent", "c2_agent"])
        self.assertEqual(tree["tracks"], original)

    def test_a_key_this_version_does_not_know_survives_every_verb(self) -> None:
        # WHY: the tree grows keys (a track's append-only status list, vibetracks_agent PEP 0002) with no migration
        tree = boxes.read(self.path)
        later = [{"at": "2026-11-25T08:00:00Z", "status": "paused", "by": {"person": "owner@example.com", "via": "cli"}}]
        next(t for t in tree["tracks"] if t["id"] == "c1_agent")["status"] = later
        boxes.write(self.path, tree)
        for op, args in (("move", {"id": "c1_agent", "parent": None}), ("pin", {"id": "c1_agent"}),
                         ("rename", {"id": "c1_agent", "label": "C1"}), ("archive", {"id": "c1_agent"}),
                         ("remove", {"id": "p_agent"})):
            self.run_op(op, **args)
        entry = next(t for t in boxes.read(self.path)["tracks"] if t["id"] == "c1_agent")
        self.assertEqual(entry["status"], later)
        self.assertEqual(schema.validator("vt-tree-1").errors(boxes.read(self.path)), [])
        self.assertNotIn("status", next(t for t in boxes.view(boxes.read(self.path))["tracks"] if t["id"] == "c1_agent"),
                         "the view says what this version knows; the key waits in the file")

    def test_an_unknown_op_or_track_is_refused(self) -> None:
        with self.assertRaises(boxes.TreeError):
            boxes.apply(boxes.read(self.path), "explode", {})
        with self.assertRaises(boxes.TreeError):
            boxes.apply(boxes.read(self.path), "pin", {"id": "nobody"})

    def test_the_view_reads_each_box_and_names_a_hand_edits_problems(self) -> None:
        tree = boxes.read(self.path)
        tree["tracks"].append({"id": "lost_agent", "path": str(self.root / "lost_agent")})
        tree["tracks"].append({"id": "loop_agent", "path": str(self.folders["t1_agent"]), "parent": "loop_agent"})
        tree["pinned"].append("nobody")
        boxes.write(self.path, tree)
        view = boxes.view(boxes.read(self.path))
        by = {t["id"]: t for t in view["tracks"]}
        self.assertEqual(by["p_agent"]["title"], "P Agent")
        self.assertEqual(by["c1_agent"]["parent"], "p_agent")
        self.assertTrue(by["lost_agent"]["problem"])
        self.assertIsNone(by["loop_agent"]["parent"], "a parent that is itself is drawn as absent")
        self.assertTrue(any("nobody" in p for p in view["problems"]))
        self.assertEqual(view["pinned"], [], "a pin of no entry is drawn as absent")
        v1 = view["version"]
        (self.folders["p_agent"] / "status.json").write_text('{"status": "done", "updated_t": 1763650000}\n', encoding="utf-8")
        os.utime(self.folders["p_agent"] / "status.json", (1763650000, 1763650000))
        self.assertNotEqual(boxes.view(boxes.read(self.path))["version"], v1, "a box's own change changes the version")


def vt(home: Path, *args: str, env: dict[str, str] | None = None) -> subprocess.CompletedProcess:
    """`vt <args>` in a temporary HOME with nothing inherited, as the acceptance stage runs it (plus ``env``)."""

    env = {"PATH": "/usr/bin:/bin", "HOME": str(home), "LANG": "C.UTF-8", "TZ": "UTC", "PYTHONPATH": str(REPO),
           "PYTHONDONTWRITEBYTECODE": "1", "GIT_CONFIG_NOSYSTEM": "1", "XDG_CONFIG_HOME": str(home / ".config"),
           "XDG_DATA_HOME": str(home / ".local/share"), "XDG_STATE_HOME": str(home / ".local/state"), **(env or {})}
    return subprocess.run([sys.executable, "-c", "import sys; sys.argv[0] = 'vt'; from vibetracks.cli import vt_main; "
                           "sys.exit(vt_main())", *args], capture_output=True, text=True, env=env, cwd=str(home), timeout=120)


def files_outside(home: Path, skip: tuple[str, ...]) -> dict[str, bytes]:
    out = {}
    for p in sorted(home.rglob("*")):
        rel = p.relative_to(home).as_posix()
        if p.is_file() and not any(rel == s or rel.startswith(s + "/") for s in skip):
            out[rel] = p.read_bytes()
    return out


class AddCliTest(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name)
        (self.home / ".gitconfig").write_text("[user]\n\tname = Box Person\n\temail = owner@example.com\n", encoding="utf-8")
        self.p = make_box(self.home, "p_agent", "P Agent")
        self.c = make_box(self.home, "c_agent", "C Agent")
        self.plain = self.home / "plain_folder"
        self.plain.mkdir()
        (self.plain / "notes.txt").write_text("plain\n", encoding="utf-8")

    def test_help_exits_zero(self) -> None:
        out = vt(self.home, "add", "--help")
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn("--parent", out.stdout)

    def test_a_plain_folder_is_refused_and_nothing_is_written(self) -> None:
        before = files_outside(self.home, ("p_agent", "c_agent"))
        out = vt(self.home, "add", str(self.plain))
        self.assertNotEqual(out.returncode, 0)
        self.assertIn("OBJECTIVES.md", out.stdout + out.stderr)
        self.assertEqual(files_outside(self.home, ("p_agent", "c_agent")), before, "a refused add writes nothing at all")

    def test_add_then_add_under_a_parent_sets_the_machine_up_once(self) -> None:
        out = vt(self.home, "add", str(self.p))
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        self.assertTrue((self.home / ".folder-sync" / "host.json").is_file(), "vt add set the machine up (vt init)")
        out = vt(self.home, "add", str(self.c), "--parent", "p_agent")
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        tree = json.loads((self.home / ".vibetracks" / "tree.json").read_text(encoding="utf-8"))
        self.assertEqual([(t["id"], t.get("parent"), t["path"]) for t in tree["tracks"]],
                         [("p_agent", None, "~/p_agent"), ("c_agent", "p_agent", "~/c_agent")])
        listed = json.loads(vt(self.home, "tree", "list", "--json").stdout)
        self.assertEqual([(t["id"], t["title"]) for t in listed["tracks"]], [("p_agent", "P Agent"), ("c_agent", "C Agent")])
        for box in (self.p, self.c):
            self.assertEqual(git(box, "status", "--porcelain"), "")

    def test_a_git_url_is_cloned_then_added(self) -> None:
        bare = self.home / "remotes" / "r_agent.git"
        subprocess.run(["git", "clone", "-q", "--bare", str(self.c), str(bare)], check=True, capture_output=True)
        out = vt(self.home, "add", f"file://{bare}", "--dir", str(self.home / "boxes" / "r_agent"))
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        self.assertTrue((self.home / "boxes" / "r_agent" / "AGENTS.md").is_file())
        tree = json.loads((self.home / ".vibetracks" / "tree.json").read_text(encoding="utf-8"))
        self.assertEqual([t["id"] for t in tree["tracks"]], ["r_agent"])

    def test_the_tree_verbs_from_the_shell(self) -> None:
        vt(self.home, "add", str(self.p))
        vt(self.home, "add", str(self.c))
        for args in (("tree", "move", "c_agent", "--parent", "p_agent"), ("tree", "pin", "c_agent"),
                     ("tree", "rename", "p_agent", "Parent"), ("tree", "section-add", "Robots"),
                     ("tree", "section", "p_agent", "Robots"), ("tree", "archive", "c_agent")):
            with self.subTest(args):
                out = vt(self.home, *args)
                self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        tree = json.loads((self.home / ".vibetracks" / "tree.json").read_text(encoding="utf-8"))
        self.assertEqual(tree["pinned"], ["c_agent"])
        self.assertEqual(tree["sections"], ["Robots"])
        self.assertEqual(tree["tracks"], [{"id": "p_agent", "path": "~/p_agent", "label": "Parent", "section": "Robots"},
                                          {"id": "c_agent", "path": "~/c_agent", "parent": "p_agent", "archived": True}])
        out = vt(self.home, "tree", "move", "p_agent", "--parent", "c_agent")
        self.assertNotEqual(out.returncode, 0)
        out = vt(self.home, "tree", "remove", "c_agent")
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertTrue(self.c.is_dir())


class ServeBoxesTest(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.server = Server(self.root, {"edit": True, "rename": True})
        self.addCleanup(self.server.close)
        self.a = make_box(self.root, "a_agent", "A Agent", status="working")
        self.b = make_box(self.root, "b_agent", "B Agent", site=False)
        self.path = boxes.tree_path(self.server.config.vt_home)
        tree = boxes.read(self.path)
        tree, _ = boxes.apply(tree, "add", {"path": str(self.a)})
        tree, _ = boxes.apply(tree, "add", {"path": str(self.b), "parent": "a_agent"})
        boxes.write(self.path, tree)

    def get(self, path: str):
        return self.server.request("GET", path)

    def test_tree_json_lists_each_box_with_its_own_title_and_state(self) -> None:
        status, headers, body = self.get("/tree.json")
        self.assertEqual(status, 200, body)
        view = json.loads(body)
        self.assertEqual([(t["id"], t["title"], t["parent"], t["state"]["word"], t["site"]) for t in view["tracks"]],
                         [("a_agent", "A Agent", None, "working", True), ("b_agent", "B Agent", "a_agent", "idle", False)])
        self.assertIn("etag", headers)
        status, _, _ = self.server.request("GET", "/tree.json", headers={"If-None-Match": headers["etag"]})
        self.assertEqual(status, 304)

    def test_a_hand_edit_is_what_the_next_read_shows(self) -> None:
        tree = json.loads(self.path.read_text(encoding="utf-8"))
        del tree["tracks"][1]["parent"]
        self.path.write_text(json.dumps(tree, indent=2) + "\n", encoding="utf-8")
        view = json.loads(self.get("/tree.json")[2])
        self.assertEqual([t["parent"] for t in view["tracks"]], [None, None])

    def test_a_box_site_is_served_as_the_box_built_it(self) -> None:
        status, headers, body = self.get("/box/a_agent/")
        self.assertEqual(status, 200, body)
        self.assertEqual(body, (self.a / "site" / "index.html").read_bytes())
        self.assertTrue(headers["content-type"].startswith("text/html"))
        status, _, body = self.get("/box/a_agent/data/state.json")
        self.assertEqual((status, body), (200, b"{}\n"))

    def test_a_box_with_no_site_shows_its_readme(self) -> None:
        status, headers, body = self.get("/box/b_agent/")
        self.assertEqual(status, 200, body)
        self.assertTrue(headers["content-type"].startswith("text/html"))
        text = body.decode("utf-8")
        self.assertIn("README line of b_agent.", text)
        self.assertIn("marked", text, "rendered by the vendored marked, sanitised by DOMPurify")
        status, _, body = self.get("/box/b_agent/README.md")
        self.assertEqual((status, body), (200, (self.b / "README.md").read_bytes()))

    def test_nothing_outside_a_box_its_git_or_an_unknown_box(self) -> None:
        (self.a / "site" / "link").symlink_to(self.root)
        for path in ("/box/a_agent/../b_agent/README.md", "/box/a_agent/%2e%2e/%2e%2e/vthome/tree.json",
                     "/box/b_agent/.git/config", "/box/a_agent/link/b_agent/README.md", "/box/nobody/",
                     "/box/b_agent/.hidden"):
            with self.subTest(path):
                self.assertEqual(self.get(path)[0], 404)

    def test_act_tree_writes_the_tree_file_only_with_every_check(self) -> None:
        status, body = self.server.act("tree", {"op": "pin", "id": "b_agent"})
        self.assertEqual(status, 202, body)
        self.assertEqual(json.loads(self.path.read_text(encoding="utf-8"))["pinned"], ["b_agent"])
        self.assertEqual(self.server.spooled(), [], "a tree write is the file, never a record")
        self.assertEqual(git(self.a, "status", "--porcelain") + git(self.b, "status", "--porcelain"), "")
        for kwargs in ({"token": "wrong"}, {"origin": "http://evil.example"}, {"token": None}):
            with self.subTest(kwargs):
                self.assertEqual(self.server.act("tree", {"op": "unpin", "id": "b_agent"}, **kwargs)[0], 403)
        status, body = self.server.act("tree", {"op": "move", "id": "a_agent", "parent": "b_agent"})
        self.assertEqual(status, 400)
        self.assertIn("own", body["error"])
        status, body = self.server.act("tree", {"op": "remove", "id": "b_agent"})
        self.assertEqual(status, 202, body)
        self.assertTrue(self.b.is_dir())


class ShareHasNoBoxesTest(unittest.TestCase):
    def test_a_share_bundle_serves_no_tree_and_no_box(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        server = Server(root, {}, audience="share")
        self.addCleanup(server.close)
        a = make_box(root, "a_agent", "A Agent")
        path = boxes.tree_path(server.config.vt_home)
        boxes.write(path, boxes.apply(boxes.read(path), "add", {"path": str(a)})[0])
        self.assertEqual(server.request("GET", "/tree.json")[0], 404)
        self.assertEqual(server.request("GET", "/box/a_agent/")[0], 404)


if __name__ == "__main__":
    unittest.main()
