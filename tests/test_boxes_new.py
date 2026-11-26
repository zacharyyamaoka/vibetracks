"""New track (PEP 0026): `vt new "<title>"` makes a new box from blackbox_agent's starter, and the page does the same.

What must hold (vibetracks_agent's ruler v1, S4.1-S4.4):
- `vt new "<title>" [--parent <track>]` runs `blackbox new` (the vendored copy, offline; an installed `blackbox` only
  when it is newer) into ``~/<title as a folder name>`` (or ``--dir``): a git repo with exactly one commit, its README's
  first heading the title, every file the starter box has, then lists it in the tree under the parent;
- `--from <track>` copies the source box's tracked files, never its history, under a new title;
- nothing leaves the machine without `--publish`: `gh` is never called; with `--publish`, `gh auth status` is asked
  before anything is made (signed out: exit non-zero, `gh auth login` named, nothing made), then
  `gh repo create <name> --private --source <folder> --push` once (`--public` only when asked);
- a refusal (an unknown parent, a folder that exists, a title over one line) makes nothing and leaves the tree as it
  was;
- POST act/tree `{op: "new"}` is the same function (parity, PEP 0020), and the note form `vt new <space> <id> --title`
  still runs the note verb;
- the vendored starter is exactly what VENDOR.json says it is.

No test here calls the real `gh` or reaches the network: a fake `gh` is first on PATH, as in the acceptance stage.
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path
from unittest import mock

from vibetracks.core import box_sites, boxes

from .test_boxes import GIT_ENV, git, make_box
from .test_vt_serve import Server

REPO = Path(__file__).resolve().parents[1]
VENDOR = REPO / "vibetracks" / "vendor" / "blackbox_agent"
#: the ruler's starter file set (vibetracks_agent ruler/fixture.py STARTER_FILES): blackbox_agent's README format table
#: plus the template files a box copies
STARTER = (".github/workflows/pages.yml", "AGENTS.md", "OBJECTIVES.md", "PROGRESS.md", "README.md", "REFERENCES.md",
           "ideas.md", "ledger.jsonl", "site/nav.json", "status.json", "tests/test_readme_landing_link.py")

#: The acceptance stage's fake gh (vibetracks_agent ruler/fixture.py), trimmed: logs every call, plays signed in or
#: out from a state file, and for `repo create` makes a local bare repo and pushes to it. Nothing leaves the machine.
FAKE_GH = textwrap.dedent('''\
    #!/usr/bin/env python3
    import json, os, subprocess, sys
    LOG, STATE, REMOTES = __LOG__, __STATE__, __REMOTES__
    args = sys.argv[1:]
    with open(LOG, "a", encoding="utf-8") as fh:
        fh.write(json.dumps({"args": args, "cwd": os.getcwd()}) + "\\n")
    signed_in = open(STATE, encoding="utf-8").read().strip() == "in"
    if args[:2] == ["auth", "status"]:
        if signed_in:
            print("github.com\\n  Logged in to github.com account fixture-owner (keyring)")
            sys.exit(0)
        print("You are not logged into any GitHub hosts. To log in, run: gh auth login", file=sys.stderr)
        sys.exit(1)
    if not signed_in:
        print("To get started with GitHub CLI, please run:  gh auth login", file=sys.stderr)
        sys.exit(4)
    if args[:2] == ["repo", "create"]:
        rest = args[2:]
        name = next((a for a in rest if not a.startswith("-")), "repo")
        source = rest[rest.index("--source") + 1] if "--source" in rest else None
        bare = os.path.join(REMOTES, name.split("/")[-1] + ".git")
        subprocess.run(["git", "init", "-q", "--bare", bare], check=True)
        if source:
            subprocess.run(["git", "-C", source, "remote", "add", "origin", bare], check=False)
            if "--push" in rest:
                subprocess.run(["git", "-C", source, "push", "-q", "-u", "origin", "HEAD"], check=False)
        print("https://github.com/fixture-owner/" + name.split("/")[-1])
        sys.exit(0)
    if args[:2] == ["api", "user"]:
        print(json.dumps({"login": "fixture-owner"}))
        sys.exit(0)
    print("fake gh: not supported here: " + " ".join(args), file=sys.stderr)
    sys.exit(1)
''')


def fake_gh(root: Path) -> dict[str, Path]:
    bin_dir, state = root / "bin", root / "gh"
    (state / "remotes").mkdir(parents=True)
    paths = {"bin": bin_dir, "log": state / "calls.jsonl", "state": state / "state", "remotes": state / "remotes"}
    paths["state"].write_text("out\n", encoding="utf-8")
    paths["log"].write_text("", encoding="utf-8")
    bin_dir.mkdir()
    script = (FAKE_GH.replace("__LOG__", repr(str(paths["log"]))).replace("__STATE__", repr(str(paths["state"])))
              .replace("__REMOTES__", repr(str(paths["remotes"]))))
    (bin_dir / "gh").write_text(script, encoding="utf-8")
    (bin_dir / "gh").chmod(0o755)
    return paths


def calls(gh: dict[str, Path]) -> list[list[str]]:
    return [json.loads(line)["args"] for line in gh["log"].read_text(encoding="utf-8").splitlines() if line.strip()]


def files_of(folder: Path) -> list[str]:
    return sorted(p.relative_to(folder).as_posix() for p in folder.rglob("*")
                  if p.is_file() and ".git" not in p.relative_to(folder).parts)


class Home(unittest.TestCase):
    """A temporary HOME as the acceptance stage makes one: a git identity, two listed boxes, a fake gh first on PATH."""

    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.home = self.root / "home"
        self.home.mkdir()
        (self.home / ".gitconfig").write_text("[user]\n\tname = Box Person\n\temail = owner@example.com\n"
                                              "[init]\n\tdefaultBranch = main\n", encoding="utf-8")
        self.gh = fake_gh(self.root)
        self.p = make_box(self.home, "p_agent", "P Agent")
        self.c = make_box(self.home, "c_agent", "C Agent")
        for args in (("add", str(self.p)), ("add", str(self.c), "--parent", "p_agent")):
            out = self.vt(*args)
            self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        self.tree_file = self.home / ".vibetracks" / "tree.json"

    def vt(self, *args: str, path: str | None = None) -> subprocess.CompletedProcess:
        env = {"PATH": path if path is not None else f"{self.gh['bin']}:/usr/bin:/bin", "HOME": str(self.home),
               "LANG": "C.UTF-8", "TZ": "UTC", "PYTHONPATH": str(REPO), "PYTHONDONTWRITEBYTECODE": "1",
               "GIT_CONFIG_NOSYSTEM": "1", "XDG_CONFIG_HOME": str(self.home / ".config"),
               "XDG_DATA_HOME": str(self.home / ".local/share"), "XDG_STATE_HOME": str(self.home / ".local/state")}
        return subprocess.run([sys.executable, "-c", "import sys; sys.argv[0] = 'vt'; from vibetracks.cli import vt_main; "
                               "sys.exit(vt_main())", *args], capture_output=True, text=True, env=env,
                              cwd=str(self.home), timeout=120)

    def tree(self) -> dict:
        return json.loads(self.tree_file.read_text(encoding="utf-8"))

    def entry(self, track: str) -> dict:
        return next(t for t in self.tree()["tracks"] if t["id"] == track)


class NewCliTest(Home):
    def test_help_names_the_box_form_and_the_note_form(self) -> None:
        out = self.vt("new", "--help")
        self.assertEqual(out.returncode, 0, out.stderr)
        for word in ("--parent", "--dir", "--from", "--publish", "--public", "blackbox new", "--title"):
            self.assertIn(word, out.stdout)

    def test_new_makes_a_box_from_the_starter_with_one_commit_under_its_parent(self) -> None:
        out = self.vt("new", "Grasping Agent", "--parent", "p_agent")
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        box = self.home / "grasping_agent"
        self.assertEqual(git(box, "rev-list", "--count", "HEAD"), "1")
        self.assertEqual(git(box, "status", "--porcelain"), "", "everything it wrote is in the first commit")
        self.assertEqual((box / "README.md").read_text(encoding="utf-8").splitlines()[0], "# Grasping Agent")
        self.assertEqual([f for f in STARTER if f not in files_of(box)], [])
        self.assertEqual(boxes.missing(box), [], "it is a box vt add would take")
        entry = self.entry("grasping_agent")
        stamp = entry.pop("onboarding")
        self.assertEqual(stamp["initial_ref"], git(box, "rev-parse", "HEAD"))
        self.assertEqual(entry, {"id": "grasping_agent", "path": "~/grasping_agent", "parent": "p_agent"})
        self.assertEqual([t["id"] for t in self.tree()["tracks"]], ["p_agent", "c_agent", "grasping_agent"],
                         "the last child of its parent")
        self.assertIn("grasping_agent", out.stdout)
        lint = self.vt("check", "--onboarding", "--now", "2100-01-01T00:00:00Z", "--json", str(box))
        self.assertEqual(lint.returncode, 1, lint.stdout + lint.stderr)
        results = json.loads(lint.stdout)["onboarding"]
        self.assertEqual([(row["track"], row["status"]) for row in results], [("grasping_agent", "missing")])
        self.assertEqual(calls(self.gh), [], "nothing leaves the machine without --publish")
        for listed in (self.p, self.c):
            self.assertEqual(git(listed, "status", "--porcelain"), "", "no other box is written")

    def test_new_writes_no_vibetracks_toml_and_the_box_is_found_without_one(self) -> None:
        # Zach, 2026-11-24 (fb-9e79b154): "None of the agents should have a vibetracks.toml". The tree is Vibe Tracks'
        # own file (PEP 0024); a box's title, state and site come from its own files, so discovery needs nothing in it.
        self.assertEqual([p.relative_to(VENDOR).as_posix() for p in VENDOR.rglob("*") if "vibetracks" in p.name.lower()],
                         [], "the vendored starter carries a Vibe Tracks file")
        out = self.vt("new", "Toml Free Agent")
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        box = self.home / "toml_free_agent"
        self.assertEqual([f for f in files_of(box) if "vibetracks" in Path(f).name.lower()], [],
                         "vt new wrote a Vibe Tracks file into the box")
        found = boxes.discover(boxes.empty(), [str(self.home / "*")], self.home / ".vibetracks")
        self.assertIn(("toml_free_agent", "Toml Free Agent"), [(Path(f["folder"]).name, f["title"]) for f in found],
                      "discovery does not find a box with no vibetracks.toml")
        self.assertEqual(boxes.facts(box)["title"], "Toml Free Agent")

    def test_create_is_new(self) -> None:
        # Zach, 2026-11-25: "the agent should have access to the vt cli where it can go like vt create NEW_TRACK_NAME"
        out = self.vt("create", "Reach Agent", "--parent", "p_agent")
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        self.assertEqual(boxes.missing(self.home / "reach_agent"), [])
        self.assertEqual(self.entry("reach_agent")["parent"], "p_agent")
        self.assertIn("create", self.vt("--help").stdout)

    def test_the_starter_is_blackbox_new_itself(self) -> None:
        self.assertEqual(self.vt("new", "Same Agent").returncode, 0)
        made = self.home / "same_agent"
        oracle = self.root / "oracle" / "same_agent"
        env = {**GIT_ENV, "HOME": str(self.home), "TZ": "UTC"}  # Match vt() for dates in the scaffold.
        done = subprocess.run([sys.executable, "-I", "-B", "-c", f"import sys; sys.path.insert(0, {str(VENDOR.parent)!r}); "
                               "sys.argv[0] = 'blackbox'; from blackbox_agent.cli import main; sys.exit(main())",
                               "new", str(oracle), "--name", "Same Agent"], capture_output=True, text=True, env=env)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(files_of(made), files_of(oracle))
        for rel in files_of(made):
            self.assertEqual((made / rel).read_bytes(), (oracle / rel).read_bytes(), rel)
        self.assertEqual(git(made, "log", "-1", "--format=%s"), git(oracle, "log", "-1", "--format=%s"))

    def test_dir_names_the_box_folder(self) -> None:
        out = self.vt("new", "Elsewhere", "--dir", str(self.home / "boxes" / "far_box"), "--json")
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        said = json.loads(out.stdout)
        self.assertEqual((said["id"], said["path"]), ("far_box", "~/boxes/far_box"))
        folder = self.home / "boxes" / "far_box"
        self.assertTrue((folder / "OBJECTIVES.md").is_file())
        entry = self.entry("far_box")
        stamp = entry.pop("onboarding")
        self.assertEqual(stamp["initial_ref"], git(folder, "rev-parse", "HEAD"))
        self.assertEqual(entry, {"id": "far_box", "path": "~/boxes/far_box"})

    def test_a_refusal_makes_nothing_and_leaves_the_tree(self) -> None:
        before = self.tree_file.read_bytes()
        out = self.vt("new", "Orphan Agent", "--parent", "nobody")
        self.assertNotEqual(out.returncode, 0)
        self.assertIn("nobody", out.stderr)
        self.assertFalse((self.home / "orphan_agent").exists())
        (self.home / "taken_agent").mkdir()
        (self.home / "taken_agent" / "notes.txt").write_text("mine\n", encoding="utf-8")
        out = self.vt("new", "Taken Agent")
        self.assertNotEqual(out.returncode, 0)
        self.assertIn("--dir", out.stderr)
        self.assertEqual(files_of(self.home / "taken_agent"), ["notes.txt"])
        out = self.vt("new", "Two\nLines")
        self.assertNotEqual(out.returncode, 0)
        out = self.vt("new", "Public Alone", "--public")
        self.assertNotEqual(out.returncode, 0)
        self.assertIn("--publish", out.stderr)
        self.assertFalse((self.home / "public_alone").exists())
        self.assertEqual(self.tree_file.read_bytes(), before)

    def test_from_copies_the_source_files_without_its_history(self) -> None:
        (self.c / "notes.md").write_text("second commit\n", encoding="utf-8")
        git(self.c, "add", "notes.md")
        git(self.c, "commit", "-q", "-m", "two")
        (self.c / "scratch.tmp").write_text("untracked\n", encoding="utf-8")
        head = git(self.c, "rev-parse", "HEAD")
        out = self.vt("new", "C Fork", "--from", "c_agent")
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        fork = self.home / "c_fork"
        tracked = git(self.c, "ls-files").splitlines()
        self.assertEqual([f for f in tracked if f not in files_of(fork)], [])
        self.assertNotIn("scratch.tmp", files_of(fork), "an untracked file is not the box's")
        self.assertEqual(git(fork, "rev-list", "--count", "HEAD"), "1")
        done = subprocess.run(["git", "-C", str(fork), "cat-file", "-e", f"{head}^{{commit}}"], capture_output=True)
        self.assertNotEqual(done.returncode, 0, "the source's history is not in the copy")
        self.assertEqual((fork / "README.md").read_text(encoding="utf-8").splitlines()[0], "# C Fork")
        self.assertEqual((fork / "specs" / "O1.1.md").read_bytes(), (self.c / "specs" / "O1.1.md").read_bytes())
        self.assertEqual([(t["id"], t.get("parent")) for t in self.tree()["tracks"]],
                         [("p_agent", None), ("c_agent", "p_agent"), ("c_fork", "p_agent")],
                         "a fork sits right after its source, under the same parent")
        self.assertEqual(git(self.c, "status", "--porcelain"), "?? scratch.tmp", "the source is untouched")

    def test_without_publish_gh_is_never_called(self) -> None:
        self.gh["state"].write_text("in\n", encoding="utf-8")
        self.assertEqual(self.vt("new", "Local Agent").returncode, 0)
        self.assertEqual(calls(self.gh), [])

    def test_signed_out_publish_stops_names_gh_auth_login_and_makes_nothing(self) -> None:
        before = self.tree_file.read_bytes()
        out = self.vt("new", "Out Agent", "--publish")
        self.assertNotEqual(out.returncode, 0)
        self.assertIn("gh auth login", out.stdout + out.stderr)
        self.assertFalse((self.home / "out_agent").exists())
        self.assertEqual(calls(self.gh), [["auth", "status"]])
        self.assertEqual(self.tree_file.read_bytes(), before)

    def test_signed_in_publish_creates_a_private_repo_from_the_folder_and_pushes_once(self) -> None:
        self.gh["state"].write_text("in\n", encoding="utf-8")
        out = self.vt("new", "In Agent", "--publish")
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        box = self.home / "in_agent"
        creates = [c for c in calls(self.gh) if c[:2] == ["repo", "create"]]
        self.assertEqual(creates, [["repo", "create", "in_agent", "--private", "--source", str(box), "--push"]])
        self.assertEqual(calls(self.gh)[0], ["auth", "status"], "signed in is asked before anything is made")
        remote = self.gh["remotes"] / "in_agent.git"
        self.assertEqual(git(remote, "rev-parse", "main"), git(box, "rev-parse", "HEAD"), "the first commit is pushed")
        self.assertIn("https://fixture-owner.github.io/in_agent/", (box / "README.md").read_text(encoding="utf-8"),
                      "the README's live-page line names the signed-in owner")
        self.assertIn("github.com/fixture-owner/in_agent", out.stdout)
        self.assertEqual(self.entry("in_agent")["path"], "~/in_agent")

    def test_public_only_when_asked(self) -> None:
        self.gh["state"].write_text("in\n", encoding="utf-8")
        out = self.vt("new", "Open Agent", "--publish", "--public")
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        (create,) = [c for c in calls(self.gh) if c[:2] == ["repo", "create"]]
        self.assertIn("--public", create)
        self.assertNotIn("--private", create)

    def test_no_gh_at_all_names_what_to_install_and_makes_nothing(self) -> None:
        # WHY a PATH of git alone: /usr/bin may hold the machine's real gh, which no test may run
        only_git = self.root / "only-git"
        only_git.mkdir()
        (only_git / "git").symlink_to("/usr/bin/git")
        out = self.vt("new", "No Gh Agent", "--publish", path=str(only_git))
        self.assertNotEqual(out.returncode, 0)
        self.assertIn("gh auth login", out.stdout + out.stderr)
        self.assertIn("install", (out.stdout + out.stderr).lower())
        self.assertFalse((self.home / "no_gh_agent").exists())


class StarterTest(unittest.TestCase):
    def test_the_vendored_copy_is_exactly_what_vendor_json_says(self) -> None:
        record = json.loads((VENDOR / "VENDOR.json").read_text(encoding="utf-8"))
        on_disk = {p.relative_to(VENDOR).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
                   for p in VENDOR.rglob("*") if p.is_file() and p != VENDOR / "VENDOR.json" and "__pycache__" not in p.parts}
        # WHY only the top VENDOR.json is left out: the release's dashboard keeps its own parts' VENDOR.json files (PEP 0028)
        self.assertEqual(on_disk, record["files"])
        self.assertEqual(record["package"], "blackbox-agent")
        self.assertRegex(record["commit"], r"^[0-9a-f]{40}$")
        self.assertIn(f'__version__ = "{record["version"]}"', (VENDOR / "__init__.py").read_text(encoding="utf-8"))

    def test_a_newer_installed_blackbox_is_used_and_an_older_one_is_not(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            bin_dir = Path(raw)
            for version, used in (("99.0.0", True), ("0.0.1", False)):
                with self.subTest(version):
                    exe = bin_dir / "blackbox"
                    exe.write_text(f"#!/bin/sh\necho 'blackbox-agent {version}'\n", encoding="utf-8")
                    exe.chmod(0o755)
                    with mock.patch.dict(os.environ, {"PATH": f"{bin_dir}:/usr/bin:/bin"}):
                        pick = boxes.starter()
                    self.assertEqual(pick["argv"][0] == str(exe), used, pick)
                    self.assertEqual(pick["version"], version if used else boxes.starter_version())
        with mock.patch.dict(os.environ, {"PATH": "/usr/bin:/bin"}):
            self.assertIn("vendored", boxes.starter()["where"])

    def test_slugs_are_folder_names(self) -> None:
        self.assertEqual(boxes.slug("Whimbrel Camera Agent"), "whimbrel_camera_agent")
        self.assertEqual(boxes.slug("  Grasp / Sort v2!  "), "grasp_sort_v2")
        self.assertEqual(boxes.slug("日本"), "box")


class CommandRoutingTest(unittest.TestCase):
    def test_the_note_form_still_runs_the_note_verb(self) -> None:
        from vibetracks import cli  # noqa: PLC0415

        with mock.patch("vibetracks.core.records.new_main", return_value=0) as note, \
                mock.patch("vibetracks.core.boxes.new_main", return_value=0) as box:
            for argv, want in ((["new", "home", "arm", "--title", "Arm"], note),
                               (["new", "home", "arm", "--title=Arm", "--parent", "base"], note),
                               (["new", "Grasping"], box), (["new", "Grasping", "--parent", "bam"], box)):
                with self.subTest(argv):
                    note.reset_mock(), box.reset_mock()
                    with self.assertRaises(SystemExit):
                        cli.main(argv, prog="vt")
                    want.assert_called_once()


class ActTreeNewTest(unittest.TestCase):
    """The page's Create: POST act/tree {op: "new"}, the same make() as the CLI, in a HOME of its own."""

    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.home = self.root / "home"
        self.home.mkdir()
        self.gh = fake_gh(self.root)
        env = {**GIT_ENV, "HOME": str(self.home), "PATH": f"{self.gh['bin']}:/usr/bin:/bin"}
        patch = mock.patch.dict(os.environ, env)
        patch.start()
        self.addCleanup(patch.stop)
        self.server = Server(self.root, {"edit": True, "rename": True})
        self.addCleanup(self.close_server)
        self.a = make_box(self.home, "a_agent", "A Agent")
        self.path = boxes.tree_path(self.server.config.vt_home)
        boxes.write(self.path, boxes.apply(boxes.read(self.path), "add", {"path": str(self.a)})[0])

    def close_server(self) -> None:
        self.server.close()
        tree = self.server.served.tree_view
        if tree is not None:
            tree.thread.join(timeout=10)
            self.assertFalse(tree.thread.is_alive(), "the fixture tree watcher is still queuing work")
        # WHY the fixture owns this drain: a native build outlives its HTTP read and may still write our temp cache.
        cache = box_sites.root(self.server.config.vt_home)
        self.assertTrue(box_sites.wait(120, cache=cache), "the fixture's dashboard build is still writing")

    def test_create_makes_the_box_the_command_makes(self) -> None:
        status, body = self.server.act("tree", {"op": "new", "title": "Made Here", "parent": "a_agent"})
        self.assertEqual(status, 202, body)
        box = self.home / "made_here"
        self.assertEqual((body["id"], body["path"]), ("made_here", "~/made_here"))
        self.assertEqual(git(box, "rev-list", "--count", "HEAD"), "1")
        self.assertEqual((box / "README.md").read_text(encoding="utf-8").splitlines()[0], "# Made Here")
        view = json.loads(self.server.request("GET", "/tree.json")[2])
        self.assertEqual([(t["id"], t["parent"], t["title"]) for t in view["tracks"]],
                         [("a_agent", None, "A Agent"), ("made_here", "a_agent", "Made Here")])
        self.assertEqual(self.server.spooled(), [], "a tree write is the file, never a record")
        self.assertEqual(calls(self.gh), [])
        self.assertEqual(git(self.a, "status", "--porcelain"), "")

    def test_a_refusal_answers_with_why_and_makes_nothing(self) -> None:
        status, body = self.server.act("tree", {"op": "new", "title": "Lost", "parent": "nobody"})
        self.assertEqual(status, 404, body)
        status, body = self.server.act("tree", {"op": "new", "title": "Out", "publish": True})
        self.assertGreaterEqual(status, 400, body)
        self.assertIn("gh auth login", body["error"])
        status, body = self.server.act("tree", {"op": "new", "title": ""})
        self.assertEqual(status, 400, body)
        self.assertEqual(sorted(p.name for p in self.home.iterdir()), ["a_agent"])
        for kwargs in ({"token": "wrong"}, {"origin": "http://evil.example"}):
            with self.subTest(kwargs):
                self.assertEqual(self.server.act("tree", {"op": "new", "title": "Nope"}, **kwargs)[0], 403)
        self.assertFalse((self.home / "nope").exists())


if __name__ == "__main__":
    unittest.main()
