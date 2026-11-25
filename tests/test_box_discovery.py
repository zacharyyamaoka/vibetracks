"""Vibe Tracks finds the boxes on this machine by itself (PEP 0032).

Zach, 2026-11-25: "So one thing is making the blackbox agents another is adding them to vibe tracks." Every box was made
with ``blackbox new``, which knows nothing of Vibe Tracks; listing it was a separate ``vt add`` and two were missed.

What must hold:
- a box made with ``blackbox new`` (never ``vt add``) is in the tree after discovery runs: ``vt tree discover --add``,
  act/tree ``discover`` (Home's Add all), and vt serve's own look while it ticks, at the top level;
- a box a person removed stays out, however often discovery runs; ``vt add`` of its folder lists it again;
- never added: a git worktree (``.git`` a file), a track workflow's worktrees (``*-worktrees``, ``.claude/worktrees``), a box
  inside another box, a cache or package tree, a folder that is no box, a dotted folder;
- the roots are ``~/*`` by default and ``[boxes] roots`` in ``<vt home>/config.toml`` otherwise (``[]``: off);
- a look at a 50-folder home costs under ~50 ms, and runs no process;
- tree.json stays vt-tree/1: ``removed`` is absent until a remove, and gone again once empty.

Every test runs in a throwaway HOME; nothing reads or writes the real ``~/.vibetracks``.
"""

from __future__ import annotations

import json
import os
import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from vibetracks.core import boxes, schema
from vibetracks.views import boxwatch

from .test_boxes import GIT_ENV, git, make_box, vt
from .test_tree_watch import until
from .test_vt_serve import Server


def blackbox_new(home: Path, name: str, title: str) -> Path:
    """A box exactly as ``blackbox new`` leaves it: the vendored starter (PEP 0026), run outside Vibe Tracks' tree."""

    run = boxes.starter()
    folder = home / name
    out = subprocess.run([*run["argv"], "new", str(folder), "--name", title], capture_output=True, text=True,
                         timeout=300, cwd=str(home), stdin=subprocess.DEVNULL,
                         env={**GIT_ENV, "HOME": str(home), "PYTHONDONTWRITEBYTECODE": "1"})
    if out.returncode != 0:
        raise AssertionError(f"blackbox new failed: {out.stderr or out.stdout}")
    return folder


class Home(unittest.TestCase):
    """A throwaway HOME (the tests' roots point at it) and a vt home inside it."""

    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name)
        (self.home / ".gitconfig").write_text("[user]\n\tname = Box Person\n\temail = owner@example.com\n", encoding="utf-8")
        self.vthome = self.home / ".vibetracks"
        self.path = boxes.tree_path(self.vthome)
        self.roots = [str(self.home / "*")]

    def found(self) -> list[str]:
        return [Path(f["folder"]).name for f in boxes.discover(boxes.read(self.path), self.roots, self.vthome)]

    def listed(self) -> list[str]:
        return [t["id"] for t in boxes.read(self.path)["tracks"]]


class DiscoverTest(Home):
    def test_a_box_made_with_blackbox_new_is_found_and_added_at_the_top_level(self) -> None:
        make_box(self.home, "p_agent", "P Agent")
        boxes.write(self.path, boxes.apply(boxes.empty(), "add", {"path": str(self.home / "p_agent")})[0])
        made = blackbox_new(self.home, "sppm_agent", "SPPM Agent")
        self.assertEqual(boxes.missing(made), [], "the starter makes a box")
        self.assertEqual(self.found(), ["sppm_agent"])
        found = boxes.discover(boxes.read(self.path), self.roots, self.vthome)[0]
        self.assertEqual((found["path"], found["title"]), (boxes.short_path(made), "SPPM Agent"))
        said = boxes.adopt(self.vthome, self.roots)
        self.assertEqual(said["added"], ["sppm_agent"])
        tree = boxes.read(self.path)
        self.assertEqual([(t["id"], t.get("parent")) for t in tree["tracks"]], [("p_agent", None), ("sppm_agent", None)])
        self.assertNotIn("removed", tree)
        self.assertEqual(self.found(), [], "listed now")
        self.assertEqual(boxes.adopt(self.vthome, self.roots)["added"], [], "a second look adds nothing")
        self.assertEqual(git(made, "status", "--porcelain"), "", "discovery never writes a box")

    def test_a_removed_box_stays_out_and_vt_add_lists_it_again(self) -> None:
        a = make_box(self.home, "a_agent", "A Agent")
        make_box(self.home, "b_agent", "B Agent")
        boxes.adopt(self.vthome, self.roots)
        self.assertEqual(self.listed(), ["a_agent", "b_agent"])
        boxes.update(self.path, "remove", {"id": "a_agent"})
        tree = boxes.read(self.path)
        self.assertEqual(tree["removed"], [boxes.short_path(a)], "the entry's path, as it was written")
        self.assertEqual(schema.validator("vt-tree-1").errors(tree), [])
        for _ in range(3):
            self.assertEqual(boxes.adopt(self.vthome, self.roots)["added"], [])
        self.assertEqual(self.listed(), ["b_agent"], "removed stays removed")
        self.assertEqual(self.found(), [])
        boxes.update(self.path, "add", {"path": str(a)})
        tree = boxes.read(self.path)
        self.assertEqual([t["id"] for t in tree["tracks"]], ["b_agent", "a_agent"])
        self.assertNotIn("removed", tree, "vt add took it off; an empty list leaves the file")
        boxes.update(self.path, "remove", {"id": "a_agent"})
        boxes.update(self.path, "remove", {"id": "b_agent"})
        self.assertEqual(len(boxes.read(self.path)["removed"]), 2)

    def test_worktrees_nested_boxes_caches_and_non_boxes_are_never_added(self) -> None:
        real = make_box(self.home, "real_agent", "Real Agent")
        # a git worktree of a box: its .git is a file
        git(real, "worktree", "add", "-q", str(self.home / "real_agent-wt"), "-b", "lane")
        self.assertTrue((self.home / "real_agent-wt" / ".git").is_file())
        # a track workflow's worktrees, at both spellings
        make_box(self.home / "bam_ws-worktrees", "lane_agent", "Lane", commit=False)
        (self.home / "vibetracks").mkdir()
        (self.home / "vibetracks" / "README.md").write_text("# A repo that is no box\n", encoding="utf-8")
        make_box(self.home / "vibetracks" / ".claude" / "worktrees", "lane2_agent", "Lane 2", commit=False)
        # a box inside another box (blackbox_agent_agent/outputs/boxes/*)
        outer = make_box(self.home, "outer_agent", "Outer", commit=False)
        make_box(outer / "outputs" / "boxes", "inner_agent", "Inner", commit=False)
        # caches and package trees, and a dotted folder
        make_box(self.home / "node_modules", "pkg_agent", "Pkg", commit=False)
        make_box(self.home / ".cache", "cached_agent", "Cached", commit=False)
        make_box(self.home, ".hidden_agent", "Hidden", commit=False)
        # vt home's own build cache
        make_box(self.vthome / "cache" / "box-sites", "built_agent", "Built", commit=False)
        # no box: a plain repo with a README, a folder missing one file, a file
        (self.home / "plain").mkdir()
        (self.home / "plain" / "README.md").write_text("# Plain\n", encoding="utf-8")
        partial = make_box(self.home, "partial_agent", "Partial", commit=False)
        (partial / "ledger.jsonl").unlink()
        (self.home / "notes.txt").write_text("x\n", encoding="utf-8")
        deep = [str(self.home / "*"), str(self.home / "*" / "*"), str(self.home / "*" / "*" / "*"),
                str(self.home / "*" / "*" / "*" / "*"), str(self.home / ".*" / "*"),
                str(self.home / "*" / ".claude" / "worktrees" / "*"), str(self.vthome / "cache" / "box-sites" / "*")]
        names = [Path(f["folder"]).name for f in boxes.discover(boxes.empty(), deep, self.vthome)]
        self.assertEqual(names, ["outer_agent", "real_agent"], "only the two real boxes, even with every root deep")
        self.assertEqual(self.found(), ["outer_agent", "real_agent"])
        said = boxes.adopt(self.vthome, deep)
        self.assertEqual(sorted(said["added"]), ["outer_agent", "real_agent"])

    def test_a_symlink_to_a_listed_box_and_the_same_box_twice_are_one(self) -> None:
        a = make_box(self.home / "boxes", "a_agent", "A Agent")
        (self.home / "a_link").symlink_to(a)
        self.assertEqual(self.found(), ["a_link"], "a link to a box is a box")
        boxes.update(self.path, "add", {"path": str(a)})
        self.assertEqual(self.found(), [], "the box it points at is listed")
        twice = boxes.discover(boxes.empty(), [str(self.home / "*"), str(self.home / "boxes" / "*")], self.vthome)
        self.assertEqual(len(twice), 1, "one box found through two roots is one")

    def test_the_roots_come_from_config_toml_and_an_empty_list_turns_it_off(self) -> None:
        make_box(self.home, "a_agent", "A Agent")
        make_box(self.home / "work", "w_agent", "W Agent")
        self.assertEqual(boxes.discover_roots(self.vthome), ["~/*"])
        with mock.patch.dict(os.environ, {"HOME": str(self.home)}):
            self.assertEqual([Path(f["folder"]).name for f in boxes.discover(boxes.empty(), vt_home=self.vthome)],
                             ["a_agent"], "the default: every folder directly in HOME")
            self.vthome.mkdir(parents=True)
            (self.vthome / "config.toml").write_text('[boxes]\nroots = ["~/work/*"]\n', encoding="utf-8")
            self.assertEqual(boxes.discover_roots(self.vthome), ["~/work/*"])
            self.assertEqual([Path(f["folder"]).name for f in boxes.discover(boxes.empty(), vt_home=self.vthome)],
                             ["w_agent"])
            (self.vthome / "config.toml").write_text('[boxes]\nroots = ["work/*"]\n', encoding="utf-8")
            elsewhere = self.home / "elsewhere"
            elsewhere.mkdir()
            with mock.patch.object(os, "getcwd", return_value=str(elsewhere)):
                self.assertEqual([Path(f["folder"]).name for f in boxes.discover(boxes.empty(), vt_home=self.vthome)],
                                 ["w_agent"], "a relative root is under HOME, never the working directory (vt serve "
                                              "leaves the folder it was started in)")
            (self.vthome / "config.toml").write_text('[boxes]\nroots = []\n', encoding="utf-8")
            self.assertEqual(boxes.discover(boxes.empty(), vt_home=self.vthome), [], "roots = [] is off")
            (self.vthome / "config.toml").write_text('[boxes]\nroots = "~/*"\n', encoding="utf-8")
            self.assertEqual(boxes.discover_roots(self.vthome), ["~/*"], "not a list: the default")

    def test_a_look_at_a_50_folder_home_is_under_50_ms_and_runs_no_process(self) -> None:
        for i in range(10):
            make_box(self.home, f"box{i:02d}_agent", f"Box {i}", site=False, commit=False)
        for i in range(10):
            (self.home / f"repo{i:02d}").mkdir()
            (self.home / f"repo{i:02d}" / "README.md").write_text("# Repo\n", encoding="utf-8")
        for i in range(30):
            (self.home / f"folder{i:02d}").mkdir()
        tree = boxes.empty()
        for i in range(5):
            tree, _ = boxes.apply(tree, "add", {"path": str(self.home / f"box{i:02d}_agent")})
        self.assertEqual(len([p for p in self.home.iterdir() if p.is_dir() and not p.name.startswith(".")]), 50)
        boxes.discover(tree, self.roots, self.vthome)       # warm the disk cache, as every look after the first is
        with mock.patch.object(subprocess, "Popen", side_effect=AssertionError("discovery runs no process")):
            times = []
            for _ in range(5):
                started = time.perf_counter()
                found = boxes.discover(tree, self.roots, self.vthome)
                times.append(time.perf_counter() - started)
        self.assertEqual(len(found), 5)
        self.assertLess(min(times), 0.050, f"a look took {min(times) * 1000:.1f} ms")


class TreeFileTest(Home):
    def test_removed_is_absent_until_a_remove_and_a_tree_without_it_reads_and_writes_as_before(self) -> None:
        make_box(self.home, "a_agent", "A Agent")
        boxes.adopt(self.vthome, self.roots)
        text = self.path.read_text(encoding="utf-8")
        self.assertNotIn("removed", text)
        self.assertEqual(set(json.loads(text)), {"schema", "pinned", "sections", "tracks"})
        boxes.update(self.path, "remove", {"id": "a_agent"})
        self.assertIn("removed", json.loads(self.path.read_text(encoding="utf-8")))
        # every other verb keeps it as written
        make_box(self.home, "b_agent", "B Agent")
        boxes.update(self.path, "add", {"path": str(self.home / "b_agent")})
        for op, args in (("pin", {"id": "b_agent"}), ("rename", {"id": "b_agent", "label": "Bee"}),
                         ("section-add", {"name": "S"}), ("archive", {"id": "b_agent"})):
            boxes.update(self.path, op, args)
        self.assertEqual(len(boxes.read(self.path)["removed"]), 1)

    def test_a_hand_edited_removed_that_is_not_a_list_is_never_written_over(self) -> None:
        make_box(self.home, "a_agent", "A Agent")
        boxes.adopt(self.vthome, self.roots)
        tree = json.loads(self.path.read_text(encoding="utf-8"))
        tree["removed"] = "~/a_agent"
        self.path.write_text(json.dumps(tree), encoding="utf-8")
        with self.assertRaises(boxes.TreeError) as said:
            boxes.update(self.path, "remove", {"id": "a_agent"})
        self.assertEqual(said.exception.status, 409)
        self.assertEqual(json.loads(self.path.read_text(encoding="utf-8"))["removed"], "~/a_agent")

    def test_discover_takes_only_the_folders_discovery_found(self) -> None:
        with self.assertRaises(boxes.TreeError):
            boxes.apply(boxes.empty(), "discover", {})
        plain = self.home / "plain"
        plain.mkdir()
        tree, said = boxes.apply(boxes.empty(), "discover", {"paths": [str(plain)]})
        self.assertEqual((tree["tracks"], said["added"]), ([], []), "a folder that is no box is never listed")


class CliTest(Home):
    def test_vt_tree_discover_lists_and_add_lists_them_in_the_tree(self) -> None:
        made = blackbox_new(self.home, "gpu_activity_agent", "GPU Activity Agent")
        out = vt(self.home, "tree", "discover")
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn("~/gpu_activity_agent", out.stdout)
        self.assertIn("GPU Activity Agent", out.stdout)
        self.assertFalse(self.path.exists(), "without --add nothing is written")
        listed = json.loads(vt(self.home, "tree", "discover", "--json").stdout)
        self.assertEqual([f["path"] for f in listed["found"]], ["~/gpu_activity_agent"])
        self.assertEqual(listed["roots"], ["~/*"])
        out = vt(self.home, "tree", "discover", "--add", "--json")
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual(json.loads(out.stdout)["added"], ["gpu_activity_agent"])
        tree = json.loads(self.path.read_text(encoding="utf-8"))
        self.assertEqual(tree["tracks"], [{"id": "gpu_activity_agent", "path": "~/gpu_activity_agent"}])
        self.assertIn("nothing to add", vt(self.home, "tree", "discover").stdout)
        out = vt(self.home, "tree", "remove", "gpu_activity_agent")
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual(json.loads(vt(self.home, "tree", "discover", "--add", "--json").stdout)["added"], [],
                         "removed stays removed from the shell too")
        out = vt(self.home, "add", str(made))
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertNotIn("removed", json.loads(self.path.read_text(encoding="utf-8")))


class FirstLookTest(Home):
    """PEP 0032 §4: vt serve's own look lists what appeared since its first look on this machine, and only offers what
    was already there, unlisted. The vibetracks_agent ruler's stage is this case: boxes on disk, unlisted, handed over
    with `vt add --parent` while vt serve runs (S1.5), so a look that listed them at the top level would take the parent
    away."""

    def test_boxes_already_there_are_offered_and_the_parent_given_later_holds(self) -> None:
        p = make_box(self.home, "p_agent", "P Agent")
        extra = make_box(self.home, "extra_agent", "Extra Agent")
        boxes.write(self.path, boxes.apply(boxes.empty(), "add", {"path": str(p)})[0])
        for _ in range(2):                                  # a first look, and a vt serve started again
            said = boxes.adopt(self.vthome, self.roots, new_only=True)
            self.assertEqual((said["added"], [f["path"] for f in said["found"]]), ([], [boxes.short_path(extra)]))
        boxes.update(self.path, "add", {"path": str(extra), "parent": "p_agent"})      # the ruler's S1.5
        self.assertEqual(boxes.adopt(self.vthome, self.roots, new_only=True)["added"], [])
        self.assertEqual([(t["id"], t.get("parent")) for t in boxes.read(self.path)["tracks"]],
                         [("p_agent", None), ("extra_agent", "p_agent")])
        record = json.loads((self.vthome / boxes.DISCOVERY_FILE).read_text(encoding="utf-8"))
        self.assertEqual(record["offered"], [], "a listed box leaves the record")
        made = blackbox_new(self.home, "new_agent", "New Agent")
        self.assertEqual(boxes.adopt(self.vthome, self.roots, new_only=True)["added"], ["new_agent"])
        self.assertTrue(made.is_dir())

    def test_a_lost_record_is_a_new_first_look_and_add_all_takes_the_offered_ones_too(self) -> None:
        make_box(self.home, "a_agent", "A Agent")
        boxes.adopt(self.vthome, self.roots, new_only=True)
        (self.vthome / boxes.DISCOVERY_FILE).write_text("not json", encoding="utf-8")
        make_box(self.home, "b_agent", "B Agent")
        self.assertEqual(boxes.adopt(self.vthome, self.roots, new_only=True)["added"], [],
                         "an unreadable record: a new first look, whose boxes are offered, never lost")
        self.assertEqual(sorted(boxes.adopt(self.vthome, self.roots)["added"]), ["a_agent", "b_agent"],
                         "a person's Add all lists every box found")
        mtime = (self.vthome / boxes.DISCOVERY_FILE).stat().st_mtime_ns
        for _ in range(3):
            boxes.adopt(self.vthome, self.roots, new_only=True)
        record = json.loads((self.vthome / boxes.DISCOVERY_FILE).read_text(encoding="utf-8"))
        self.assertEqual(record["offered"], [])
        mtime2 = (self.vthome / boxes.DISCOVERY_FILE).stat().st_mtime_ns
        for _ in range(3):
            boxes.adopt(self.vthome, self.roots, new_only=True)
        self.assertEqual((self.vthome / boxes.DISCOVERY_FILE).stat().st_mtime_ns, mtime2,
                         "a look that changes nothing writes nothing")
        self.assertGreaterEqual(mtime2, mtime)


class ServeTest(Home):
    """vt serve: act/tree discover (Home's Add all), ``found`` on tree.json, and its own look while it ticks."""

    def test_act_tree_discover_is_add_all(self) -> None:
        server = Server(self.home, {"edit": True})
        self.addCleanup(server.close)
        make_box(self.home, "a_agent", "A Agent")
        vthome = server.config.vt_home
        vthome.mkdir(parents=True, exist_ok=True)
        (vthome / "config.toml").write_text(f'[boxes]\nroots = ["{self.home}/*"]\n', encoding="utf-8")
        status, body = server.act("tree", {"op": "discover"})
        self.assertEqual(status, 202, body)
        self.assertEqual(body["added"], ["a_agent"])
        self.assertEqual([t["id"] for t in boxes.read(boxes.tree_path(vthome))["tracks"]], ["a_agent"])
        status, body = server.act("tree", {"op": "discover", "paths": ["/etc"]})
        self.assertEqual(status, 400, "a page never names the folders that are read")
        status, body = server.act("tree", {"op": "discover", "id": "x"})
        self.assertEqual(status, 400)

    def test_the_launch_that_ticks_adds_a_new_box_by_itself_and_the_others_only_draw_it(self) -> None:
        self.vthome.mkdir(parents=True)
        (self.vthome / "config.toml").write_text(f'[boxes]\nroots = ["{self.home}/*"]\n', encoding="utf-8")
        a = make_box(self.home, "a_agent", "A Agent")
        boxes.write(self.path, boxes.apply(boxes.empty(), "add", {"path": str(a)})[0])
        old = make_box(self.home, "old_agent", "Old Agent", commit=False)     # on disk, unlisted, before the first look
        built: list[list[str]] = []
        view = boxwatch.TreeView(self.vthome, after=lambda v: built.append([t["id"] for t in v["tracks"]]),
                                 discover="add", discover_every=0.2).start()
        self.addCleanup(view.close)
        until(lambda: built, what="the first view")
        until(lambda: (self.vthome / boxes.DISCOVERY_FILE).is_file(), what="the first look's record")
        record = json.loads((self.vthome / boxes.DISCOVERY_FILE).read_text(encoding="utf-8"))
        self.assertEqual((record["schema"], record["offered"]), ("vt-discovery/1", [boxes.short_path(old)]))
        until(lambda: [f["path"] for f in view.current()[0]["found"]] == [boxes.short_path(old)],
              what="the box already there offered on Home's line")
        self.assertEqual(self.listed(), ["a_agent"], "a box already there at the first look is offered, never listed unasked")
        blackbox_new(self.home, "sppm_agent", "SPPM Agent")
        until(lambda: "sppm_agent" in self.listed(), timeout=10, what="the new box in the tree, without vt add")
        tree = boxes.read(self.path)
        self.assertEqual([(t["id"], t.get("parent")) for t in tree["tracks"]], [("a_agent", None), ("sppm_agent", None)])
        until(lambda: any("sppm_agent" in ids for ids in built), timeout=10,
              what="a view with it, so its build joins the prebuild queue")
        self.assertNotIn("old_agent", self.listed())
        boxes.update(self.path, "remove", {"id": "sppm_agent"})
        time.sleep(1.0)                                     # five looks
        self.assertEqual(self.listed(), ["a_agent"], "removed stays removed")
        self.assertEqual([f["path"] for f in view.current()[0]["found"]], [boxes.short_path(old)],
                         "a removed box is not offered either")
        view.close()
        view.thread.join(10)
        (self.home / "old_agent").rename(self.home / ".old_agent")           # out of the roots (a dotted name)

        lane = boxwatch.TreeView(self.vthome, discover="list", discover_every=0.2, watch=False)
        self.addCleanup(lane.close)
        make_box(self.home, "c_agent", "C Agent", commit=False)
        lane.look()
        self.assertEqual([f["path"] for f in lane.current()[0]["found"]], [boxes.short_path(self.home / "c_agent")])
        self.assertNotIn("c_agent", self.listed(), "a launch that does not tick writes nothing")
        boxes.update(self.path, "add", {"path": str(self.home / "c_agent")})
        self.assertEqual(lane.current()[0]["found"], [], "listed since the look: off the line at once")
        off = boxwatch.TreeView(self.vthome, watch=False)
        self.addCleanup(off.close)
        self.assertEqual(off.look(), [])
        self.assertNotIn("found", off.current()[0], "a launch over another bundle never looks")

    def test_served_picks_add_for_the_ticking_owner_launch_list_for_a_lane_and_none_otherwise(self) -> None:
        server = Server(self.home, {"edit": True})
        self.addCleanup(server.close)
        served = server.served
        until(lambda: served.tree_view is not None, what="vt serve's own first tree view (prebuild_at_start)")
        seen = []
        real = boxwatch.TreeView.__init__

        def spy(self_, *args, **kwargs):
            seen.append(kwargs.get("discover"))
            real(self_, *args, **{**kwargs, "watch": False})

        for owner, ticker, want in ((False, None, None), (True, None, "list"), (True, object(), "add")):
            with self.subTest(owner=owner, ticking=ticker is not None):
                if served.tree_view is not None:
                    served.tree_view.close()
                served.tree_view, served.owner_bundle, served.ticker = None, owner, ticker
                with mock.patch.object(boxwatch.TreeView, "__init__", spy), \
                        mock.patch.object(boxwatch.TreeView, "start", lambda self_: self_):
                    served.tree()
                self.assertEqual(seen[-1], want)
        served.tree_view.close()
        served.tree_view, served.ticker = None, None


if __name__ == "__main__":
    unittest.main()


class TypedPathTest(unittest.TestCase):
    """A folder typed into the page (Add box, New track's Folder) is read as vt serve's caller would: relative to the
    folder vt serve was started in (config.launch_cwd), never the package folder vt serve moves to (27ce5bc)."""

    def test_a_relative_folder_is_taken_from_where_vt_serve_was_started(self) -> None:
        with tempfile.TemporaryDirectory() as started, tempfile.TemporaryDirectory() as elsewhere:
            started_in = Path(started).resolve()
            box = make_box(started_in, "typed_agent", "Typed Agent")
            before = os.getcwd()
            os.chdir(elsewhere)
            try:
                with mock.patch.dict(os.environ, {"VT_LAUNCH_CWD": str(started_in)}):
                    after, said = boxes.apply(boxes.empty(), "add", {"path": "typed_agent"})
            finally:
                os.chdir(before)
            self.assertEqual([boxes.full_path(t["path"]).resolve() for t in after["tracks"]], [box.resolve()])
