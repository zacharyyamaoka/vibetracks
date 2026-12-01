"""A box's own site, as the box builds it (PEP 0028).

What must hold:
- how a box builds its site is read from the box: a workflow that builds with blackbox_agent (the reusable site.yml or
  a ``blackbox build`` step) is a *package* box, even with a stray site/index.html; else its site/index.html (*files*,
  the pre-package layout the acceptance fixture uses: unchanged); else its README (unchanged);
- a package box's HEAD is read from its git files (loose, packed, detached, a worktree), never a process;
- ``blackbox build`` (the vendored copy, offline) builds HEAD into ``<vt home>/cache/box-sites/<box>-<hash>/<sha>/``:
  nothing is written into the box (its git status and its files are as they were), one finished build per box, at most
  ``MAX_BOXES`` boxes, a failed build is recorded with why and leaves nothing half-built;
- vt serve: GET /box/<id>/ of a package box builds it in the background and serves the stock landing, its data and its
  dashboard; GET /tree.json carries the box's ``site_build`` and a ``site_version`` that is the commit served; a new
  commit is built again and the version moves, so the open page reloads in place (S1.4);
- (§12) a file of a built package box is served from tree.json's kept view: no read of the tree, the box's git files,
  its workflows or the cache folder, no realpath, per file; a link inside the build is still followed within it, one
  out of it still refused, and a view older than the build still finds the file;
- (§9) vt serve builds every package box of its tree in the background, at start and when one joins the tree, so no
  click waits for a first build; ``PREBUILD_AT_ONCE`` background builds at a time; a box being opened jumps the queue
  (its build starts at once, whatever the background is doing); the tree bounds the cache (every listed box keeps its
  build, past MAX_BOXES too; a box that left the tree loses its folder); no background build below ``DISK_FLOOR``.
"""

from __future__ import annotations

import errno
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest import mock

from vibetracks.core import box_sites, boxes

from .test_boxes import git, make_box
from .test_vt_serve import Server

REPO = Path(__file__).resolve().parents[1]
VENDOR = REPO / "vibetracks" / "vendor" / "blackbox_agent"

#: A package box's workflow, as `blackbox new` writes it (blackbox-agent 0.1.8 scaffold/github/workflows/pages.yml).
PACKAGE_FLOW = """name: pages
on: {push: {branches: [main]}, workflow_dispatch: {}}
permissions: {contents: read, pages: write, id-token: write}
jobs:
  site:
    uses: zacharyyamaoka/blackbox_agent/.github/workflows/site.yml@v0
"""
#: The pre-package workflow the acceptance fixture's boxes carry (blackbox_agent's template at the ruler's frozen ref):
#: it publishes the committed site/ and names blackbox_agent only in comments and a vendored tool's path.
PRE_PACKAGE_FLOW = """# Publishes site/ (the landing page) to GitHub Pages on every push to main. From the blackbox_agent template
# (template/.github/workflows/pages.yml; applied by blackbox_agent's tools/apply_template.py). Not `blackbox build`.
name: pages
on:
  push:
    branches: [main]
jobs:
  build:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - run: python3 tools/bb/tools/ci_refold.py --box .
      - uses: actions/upload-pages-artifact@v3
        with:
          path: site
"""


def make_package_box(root: Path, name: str, title: str, status: str = "idle", stray_site: bool = False) -> Path:
    """A box in the package format (blackbox-agent 0.1): no built site in the repo, a Pages workflow that runs the
    package's build, the stock site/nav.json; committed."""

    folder = make_box(root, name, title, status=status, site=stray_site, commit=False)
    flows = folder / ".github" / "workflows"
    flows.mkdir(parents=True)
    (flows / "pages.yml").write_text(PACKAGE_FLOW, encoding="utf-8")
    (folder / "site").mkdir(exist_ok=True)
    nav = (VENDOR / "template" / "site" / "nav.json").read_text(encoding="utf-8")
    (folder / "site" / "nav.json").write_text(nav.replace("{{name}}", title).replace("{{owner}}", "box-owner")
                                              .replace("{{repo}}", name), encoding="utf-8")
    (folder / "PROGRESS.md").write_text("# Progress\n", encoding="utf-8")
    (folder / "ideas.md").write_text("# Ideas\n", encoding="utf-8")
    git(folder, "init", "-q", "-b", "main")
    git(folder, "add", "-A")
    git(folder, "commit", "-q", "-m", "box")
    return folder


def files_of(folder: Path) -> dict[str, tuple[int, int]]:
    """Every file in a box but its .git, with size and mtime: what S1.2 compares."""

    out = {}
    for path in folder.rglob("*"):
        if ".git" in path.relative_to(folder).parts or not path.is_file():
            continue
        info = path.stat()
        out[path.relative_to(folder).as_posix()] = (info.st_size, info.st_mtime_ns)
    return out


class Root(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.cache = self.root / "vthome" / "cache" / "box-sites"


class KindTest(Root):
    def test_the_box_says_how_its_site_is_built(self) -> None:
        package = make_package_box(self.root, "pkg_agent", "Pkg Agent")
        files = make_box(self.root, "files_agent", "Files Agent")
        flows = files / ".github" / "workflows"
        flows.mkdir(parents=True)
        (flows / "pages.yml").write_text(PRE_PACKAGE_FLOW, encoding="utf-8")
        readme = make_box(self.root, "readme_agent", "Readme Agent", site=False)
        (readme / ".github" / "workflows").mkdir(parents=True)
        (readme / ".github" / "workflows" / "pages.yml").write_text(PRE_PACKAGE_FLOW, encoding="utf-8")
        self.assertEqual([box_sites.kind(f) for f in (package, files, readme)], ["package", "files", "readme"])

    def test_the_package_wins_over_a_stray_site_index_html(self) -> None:
        box = make_package_box(self.root, "stray_agent", "Stray Agent", stray_site=True)
        self.assertTrue((box / "site" / "index.html").is_file())
        self.assertEqual(box_sites.kind(box), "package", "blackbox build never uses site/index.html (it is stray)")

    def test_a_build_step_counts_and_a_comment_does_not(self) -> None:
        box = make_box(self.root, "step_agent", "Step Agent", site=False)
        flows = box / ".github" / "workflows"
        flows.mkdir(parents=True)
        (flows / "site.yaml").write_text("# a note: one day `blackbox build` here\njobs: {}\n", encoding="utf-8")
        self.assertEqual(box_sites.kind(box), "readme")
        (flows / "site.yaml").write_text(
            "jobs:\n  b:\n    steps:\n      - run: uvx --from git+https://github.com/zacharyyamaoka/blackbox_agent@v0 "
            "blackbox build --box . --out _site\n", encoding="utf-8")
        self.assertEqual(box_sites.kind(box), "package", "a hand edit is read on the next ask")


class HeadTest(Root):
    def test_head_is_read_from_the_git_files_in_every_layout(self) -> None:
        box = make_package_box(self.root, "head_agent", "Head Agent")
        self.assertEqual(box_sites.head(box), git(box, "rev-parse", "HEAD"))
        (box / "ideas.md").write_text("# Ideas\n\n- one\n", encoding="utf-8")
        git(box, "commit", "-qam", "two")
        self.assertEqual(box_sites.head(box), git(box, "rev-parse", "HEAD"), "a new commit")
        git(box, "pack-refs", "--all")
        self.assertFalse((box / ".git" / "refs" / "heads" / "main").exists())
        self.assertEqual(box_sites.head(box), git(box, "rev-parse", "HEAD"), "a packed ref")
        first = git(box, "rev-parse", "HEAD~1")
        git(box, "checkout", "-q", first)
        self.assertEqual(box_sites.head(box), first, "a detached HEAD")
        git(box, "checkout", "-q", "main")
        lane = self.root / "lane"
        git(box, "worktree", "add", "-q", "-b", "lane", str(lane), "main")
        self.assertTrue((lane / ".git").is_file())
        self.assertEqual(box_sites.head(lane), git(lane, "rev-parse", "HEAD"), "a worktree's .git file")

    def test_no_repo_or_no_commit_has_no_head(self) -> None:
        plain = make_box(self.root, "plain_agent", "Plain Agent", commit=False)
        self.assertIsNone(box_sites.head(plain))
        git(plain, "init", "-q", "-b", "main")
        self.assertIsNone(box_sites.head(plain))


class BuildTest(Root):
    def test_private_handoff_rejection_still_builds_and_passes_the_package_gate(self) -> None:
        box = make_package_box(self.root, "private_agent", "Private Agent")
        selected = boxes.starter()
        run = subprocess.run

        def enforce_gate(argv, **kwargs):
            if "--handoff-local" in argv:
                return subprocess.CompletedProcess(argv, 1, "", "blackbox build: refusing to write a public build: "
                                                   "1 private item (data/agent-handoff.md: private text)")
            return run(argv, **kwargs)

        with mock.patch.object(box_sites.subprocess, "run", side_effect=enforce_gate) as calls:
            result = box_sites.build(box, self.cache, builder=selected)
        self.assertTrue(result["ok"], result)
        # WHY the fallback retries the publisher once. Early Overview may query Git before the first build.
        build_command = [*selected["argv"], "build"]
        attempts = [call.args[0] for call in calls.call_args_list if call.args[0][:len(build_command)] == build_command]
        self.assertEqual(len(attempts), 2)
        self.assertIn("--handoff-local", attempts[0])
        self.assertNotIn("--handoff-local", attempts[1])
        self.assertNotIn("--early-overview", attempts[1])
        self.assertEqual(result["handoff_context"], "repo-only")
        site = box_sites.served_dir(box, self.cache)
        handoff = (site / "data" / "agent-handoff.md").read_text(encoding="utf-8")
        self.assertIn('Ensure the chat is named: "Private Agent"', handoff)
        self.assertNotIn("at the dashboard snapshot", handoff)

    def test_a_package_upgrade_rebuilds_the_same_commit_and_keeps_the_last_good_site(self) -> None:
        box = make_package_box(self.root, "upgrade_agent", "Upgrade Agent")
        sha = git(box, "rev-parse", "HEAD")
        where = box_sites.box_dir(self.cache, box)
        legacy = where / sha
        legacy.mkdir(parents=True)
        (legacy / "index.html").write_text("old site", encoding="utf-8")
        (legacy / "blackbox-build.json").write_text(json.dumps({"ref": sha, "package": "blackbox-agent 0.1.12"}))

        original = boxes.facts(box, self.cache)
        self.assertEqual(original["site_build"]["phase"], "pending")
        self.assertEqual(box_sites.served_dir(box, self.cache), legacy)
        bad = {**boxes.starter(), "argv": ["/bin/sh", "-c", "exit 1", "blackbox"]}
        self.assertFalse(box_sites.build(box, self.cache, builder=bad)["ok"])
        self.assertEqual(box_sites.state(box, self.cache)["phase"], "failed")
        self.assertEqual(box_sites.served_dir(box, self.cache), legacy)

        self.assertTrue(box_sites.build(box, self.cache)["ok"])
        updated = boxes.facts(box, self.cache)
        self.assertEqual(updated["site_build"]["built"], sha)
        self.assertEqual(updated["site_build"]["built_version"], boxes.starter()["version"])
        self.assertNotEqual(updated["site_version"], original["site_version"], "the open frame reloads")
        self.assertFalse(legacy.exists())
        self.assertTrue(box_sites.build(box, self.cache, builder={**bad, "version": "0.1.12"})["ok"])
        self.assertEqual(boxes.facts(box, self.cache)["site_version"], updated["site_version"])
        self.assertEqual(git(box, "status", "--porcelain"), "")

    def test_a_build_writes_the_cache_only_and_is_the_stock_landing_of_head(self) -> None:
        box = make_package_box(self.root, "build_agent", "Build Agent")
        before, status = files_of(box), git(box, "status", "--porcelain")
        record = box_sites.build(box, self.cache)
        self.assertTrue(record["ok"], record)
        sha = git(box, "rev-parse", "HEAD")
        built = box_sites.box_dir(self.cache, box) / sha
        self.assertTrue((built / "index.html").is_file())
        self.assertTrue((built / "dashboard" / "index.html").is_file())
        self.assertEqual(json.loads((built / "blackbox-build.json").read_text(encoding="utf-8"))["ref"], sha)
        self.assertEqual(json.loads((built / "data" / "state.json").read_text(encoding="utf-8"))["schema"], "bb-state/1")
        self.assertIn("Build Agent", (built / "index.html").read_text(encoding="utf-8"))
        self.assertEqual(files_of(box), before, "nothing written into the box (S1.2)")
        self.assertEqual(git(box, "status", "--porcelain"), status)
        self.assertEqual(box_sites.served_dir(box, self.cache), built)
        self.assertEqual(box_sites.state(box, self.cache)["phase"], "built")

    def test_a_new_commit_builds_again_and_keeps_one_build(self) -> None:
        box = make_package_box(self.root, "again_agent", "Again Agent")
        self.assertTrue(box_sites.build(box, self.cache)["ok"])
        first = git(box, "rev-parse", "HEAD")
        (box / "README.md").write_text("# Again Agent Two\n\nA box for the tests.\n", encoding="utf-8")
        git(box, "commit", "-qam", "retitle")
        second = git(box, "rev-parse", "HEAD")
        now = box_sites.state(box, self.cache)
        self.assertEqual((now["phase"], now["head"], now["built"]), ("pending", second, first),
                         "the old build is served until the new one is in")
        self.assertTrue(box_sites.build(box, self.cache)["ok"])
        where = box_sites.box_dir(self.cache, box)
        self.assertEqual(sorted(p.name for p in where.iterdir() if p.is_dir()), [second])
        self.assertIn("Again Agent Two", (where / second / "index.html").read_text(encoding="utf-8"))

    def test_the_cache_keeps_at_most_max_boxes(self) -> None:
        made = [make_package_box(self.root, f"cap{n}_agent", f"Cap {n} Agent") for n in range(3)]
        for box in made:
            self.assertTrue(box_sites.build(box, self.cache)["ok"])
            time.sleep(0.02)
        removed = box_sites.prune(self.cache, keep=2)
        self.assertEqual(removed, [box_sites.box_dir(self.cache, made[0]).name], "the least recently built goes")
        self.assertEqual(sorted(p.name for p in self.cache.iterdir()),
                         sorted(box_sites.box_dir(self.cache, b).name for b in made[1:]))
        self.assertGreaterEqual(box_sites.MAX_BOXES, 8)

    def test_the_cache_keeps_its_bytes_under_the_budget_and_always_the_newest(self) -> None:
        made = [make_package_box(self.root, f"big{n}_agent", f"Big {n} Agent") for n in range(3)]
        for box in made:
            self.assertTrue(box_sites.build(box, self.cache)["ok"])
            time.sleep(0.02)
        one = json.loads((box_sites.box_dir(self.cache, made[2]) / "build.json").read_text(encoding="utf-8"))["bytes"]
        self.assertGreater(one, 1_000_000, "a build records its size (the stock dashboard alone is megabytes)")
        removed = box_sites.prune(self.cache, budget=int(one * 1.5))
        self.assertEqual(sorted(removed), sorted(box_sites.box_dir(self.cache, b).name for b in made[:2]))
        self.assertEqual(box_sites.prune(self.cache, budget=1), [], "the most recently built is kept, whatever its size")
        self.assertTrue(box_sites.box_dir(self.cache, made[2]).is_dir())

    def test_a_failed_build_says_why_and_leaves_nothing_half_built(self) -> None:
        box = make_package_box(self.root, "fail_agent", "Fail Agent")
        bad = {"argv": ["/bin/sh", "-c", "echo 'site.py: the fold refused this box' >&2; exit 1", "blackbox"],
               "version": "0.0.0", "where": "a test"}
        record = box_sites.build(box, self.cache, builder=bad)
        self.assertFalse(record["ok"])
        self.assertIn("the fold refused this box", record["error"])
        where = box_sites.box_dir(self.cache, box)
        self.assertEqual([p.name for p in where.iterdir() if p.is_dir()], [], "no build, no .tmp-* left")
        now = box_sites.state(box, self.cache, target_version=bad["version"])
        self.assertEqual(now["phase"], "failed")
        self.assertIn("the fold refused this box", now["error"])

    def test_the_vendored_package_has_what_the_build_reads(self) -> None:
        record = json.loads((VENDOR / "VENDOR.json").read_text(encoding="utf-8"))
        for need in ("site.py", "fold/fold_state.py", "dashboard/index.html", "template/site/index.html",
                     "template/site/nav.json", "scaffold/status.json"):
            with self.subTest(need):
                self.assertIn(need, record["files"])


class FakeBuilds:
    """``box_sites.build`` replaced by one that takes ``delay`` seconds, puts an index.html where a build goes, and
    counts how many run at once and the order they finish in."""

    def __init__(self, delay: float) -> None:
        self.delay, self.lock, self.live, self.most, self.done = delay, threading.Lock(), 0, 0, []

    def __call__(self, folder, cache, sha=None, builder=None):
        with self.lock:
            self.live += 1
            self.most = max(self.most, self.live)
        time.sleep(self.delay)
        where = box_sites.box_dir(cache, folder) / sha
        where.mkdir(parents=True, exist_ok=True)
        (where / "index.html").write_text("<!doctype html>built\n", encoding="utf-8")
        (where / "blackbox-build.json").write_text(json.dumps({"ref": sha, "package": f"blackbox-agent {builder['version']}"}),
                                                   encoding="utf-8")
        with self.lock:
            self.live -= 1
            self.done.append(Path(folder).name)
        return {"sha": sha, "ok": True}


class PrebuildTest(Root):
    """PEP 0028 §9: built before anyone clicks, a click jumps the queue, the tree bounds the cache."""

    def setUp(self) -> None:
        super().setUp()
        self.assertTrue(box_sites.wait(120), "an earlier test's builds are still running")
        self.addCleanup(box_sites.wait, 120)

    def boxes(self, n: int, prefix: str) -> list[Path]:
        return [make_package_box(self.root, f"{prefix}{k}_agent", f"{prefix.title()} {k} Agent") for k in range(n)]

    def test_background_builds_run_prebuild_at_once_at_a_time(self) -> None:
        made = self.boxes(5, "par")
        fake = FakeBuilds(0.3)
        with mock.patch.object(box_sites, "build", fake), mock.patch.object(box_sites, "PREBUILD_AT_ONCE", 2):
            self.assertEqual(box_sites.prebuild(made, self.cache), 5, "every unbuilt package box is queued")
            self.assertTrue(box_sites.wait(30))
        self.assertEqual(sorted(fake.done), sorted(b.name for b in made), "every box built, none opened")
        self.assertEqual(fake.most, 2, "two at once, never more")
        self.assertEqual([box_sites.state(b, self.cache)["phase"] for b in made], ["built"] * 5)

    def test_an_opened_box_jumps_the_queue(self) -> None:
        queued = self.boxes(3, "bg")
        opened = make_package_box(self.root, "click_agent", "Click Agent")
        fake = FakeBuilds(0.5)
        with mock.patch.object(box_sites, "build", fake), mock.patch.object(box_sites, "PREBUILD_AT_ONCE", 1):
            box_sites.prebuild(queued + [opened], self.cache)
            time.sleep(0.1)                     # the first background build is under way; click_agent waits fourth
            self.assertEqual(box_sites.ensure(opened, self.cache, opened=True)["phase"], "building")
            self.assertTrue(box_sites.wait(30))
        self.assertLess(fake.done.index("click_agent"), fake.done.index("bg1_agent"),
                        f"the opened box is built before the ones queued ahead of it: {fake.done}")
        self.assertEqual(fake.done.count("click_agent"), 1, "taken out of the queue, never built twice")

    def test_vt_serve_builds_every_package_box_of_its_tree_without_a_click(self) -> None:
        made = self.boxes(2, "start")
        home = self.root / "vthome"
        home.mkdir(exist_ok=True)
        tree = boxes.empty()
        for folder in made:
            tree, _ = boxes.apply(tree, "add", {"path": str(folder)})
        boxes.write(boxes.tree_path(home), tree)
        server = Server(self.root, {"edit": True})     # its vt home is <root>/vthome: the tree above
        self.addCleanup(server.close)
        end = time.monotonic() + 120
        while time.monotonic() < end and any(box_sites.state(b, self.cache)["phase"] != "built" for b in made):
            time.sleep(0.1)
        self.assertEqual([box_sites.state(b, self.cache)["phase"] for b in made], ["built", "built"],
                         "built at start, with no GET /box/ and no GET /tree.json")
        later = make_package_box(self.root, "joined_agent", "Joined Agent")
        tree, _ = boxes.apply(boxes.read(boxes.tree_path(home)), "add", {"path": str(later)})
        boxes.write(boxes.tree_path(home), tree)
        server.request("GET", "/tree.json")             # the page's read sees the box that joined
        self.assertTrue(box_sites.wait(120))
        self.assertEqual(box_sites.state(later, self.cache)["phase"], "built", "a box that joins the tree is built")

    def test_the_tree_bounds_the_cache(self) -> None:
        made = self.boxes(3, "tree")
        fake = FakeBuilds(0)
        with mock.patch.object(box_sites, "build", fake):
            box_sites.prebuild(made, self.cache)
            self.assertTrue(box_sites.wait(30))
        names = [box_sites.box_dir(self.cache, b).name for b in made]
        listed = frozenset(names[:2])
        self.assertEqual(box_sites.prune(self.cache, keep=1, budget=1, listed=listed), [],
                         "a box built in the last day stays even when this tree does not list it (another vt serve's)")
        old = time.time() - box_sites.UNLISTED_KEEP_S - 60
        for path in (self.cache / names[2], self.cache / names[2] / "build.json"):
            if path.exists():
                os.utime(path, (old, old))
        self.assertEqual(box_sites.prune(self.cache, keep=1, budget=1, listed=listed), [names[2]],
                         "a box that left the tree goes; every box in it stays, whatever MAX_BOXES/MAX_BYTES say")
        self.assertEqual(sorted(p.name for p in self.cache.iterdir()), sorted(names[:2]))

    def test_two_vt_serves_name_a_symlinked_box_alike_and_never_prune_each_others_builds(self) -> None:
        # The 2026-11-30 thrash: ~/x_agent became a symlink into bam_ws/src/dev while Stable ran. Stable kept the old
        # name, a restarted Preview resolved the link to a new one, and each pruned the other's builds every few seconds,
        # so a click on any box found nothing built.
        real = make_package_box(self.root, "moved_agent", "Moved Agent")
        link = self.root / "linked_agent"
        named_before = box_sites.box_dir(self.cache, link)
        link.symlink_to(real)
        box_sites._BOX_DIRS.clear()                     # a second process: no memo
        self.assertEqual(box_sites.box_dir(self.cache, link), named_before,
                         "the cache folder follows the path the tree names, not where a symlink points")
        other = self.cache / "linked_agent-000000000000"   # what another vt serve may call it
        other.mkdir(parents=True)
        (other / "build.json").write_text("{}", encoding="utf-8")
        listed = frozenset({box_sites.box_dir(self.cache, link).name})
        self.assertEqual(box_sites.prune(self.cache, listed=listed), [],
                         "a fresh build another vt serve made is never pruned by this one's tree")

    def test_no_background_build_below_the_disk_floor_but_an_opened_box_builds(self) -> None:
        made = self.boxes(2, "floor")
        fake = FakeBuilds(0)
        with mock.patch.object(box_sites, "build", fake), mock.patch.object(box_sites, "DISK_FLOOR", 1 << 62):
            before = box_sites.epochs()
            box_sites.prebuild(made, self.cache)
            self.assertTrue(box_sites.wait(30))
            self.assertEqual(fake.done, [], "no disk has an exabyte free: nothing built in the background")
            self.assertEqual([box_sites.epochs().get(str(b)) for b in made], [before.get(str(b)) for b in made],
                             "not even queued: a queued-then-dropped build would move the box's state, the tree view "
                             "would read it again and queue it again, for as long as the disk stays full")
            self.assertEqual(box_sites.state(made[0], self.cache)["phase"], "pending", "not failed: asked again later")
            box_sites.ensure(made[0], self.cache, opened=True)
            self.assertTrue(box_sites.wait(30))
        self.assertEqual(fake.done, [made[0].name], "a box being opened builds whatever the disk")

    def test_an_open_retries_the_same_ref_after_a_copy_runs_out_of_disk_space(self) -> None:
        box = self.boxes(1, "disk_retry")[0]
        where = box_sites.box_dir(self.cache, box)
        allow_copy = self.root / "allow-copy"
        builder = {"version": "0.1.19", "where": "fixture", "argv": [sys.executable, "-c", """
import errno, json, os, shutil, sys
from pathlib import Path

marker, _, _, _, _, ref, _, output = sys.argv[1:]
output = Path(output)
output.mkdir()
(output / 'index.html').write_text(ref)
if not Path(marker).is_file():
    source, target = '/tmp/blackbox-build-fixture/site/report.csv', str(output / 'report.csv')
    error = OSError(errno.ENOSPC, os.strerror(errno.ENOSPC), source, None, target)
    raise shutil.Error([(source, target, str(error))])
(output / 'blackbox-build.json').write_text(json.dumps({'ref': ref, 'package': 'blackbox-agent 0.1.19'}))
""", str(allow_copy)]}
        allow_copy.touch()
        previous = box_sites.head(box)
        self.assertTrue(box_sites.build(box, self.cache, builder=builder)["ok"])
        git(box, "commit", "-q", "--allow-empty", "-m", "new ref")
        desired = box_sites.head(box)
        allow_copy.unlink()
        usage = box_sites.shutil.disk_usage(self.root)

        with mock.patch.object(box_sites, "site_builder", return_value=builder), \
                mock.patch.object(box_sites.shutil, "disk_usage") as disk_usage:
            disk_usage.return_value = usage._replace(free=box_sites.DISK_FLOOR - 1)
            self.assertEqual(box_sites.ensure(box, self.cache, opened=True)["phase"], "building")
            self.assertTrue(box_sites.wait(5, cache=self.cache))
            failed = box_sites.state(box, self.cache)
            self.assertEqual((failed["phase"], failed["head"], failed["built"]), ("failed", desired, previous))
            self.assertIn(f"[Errno {errno.ENOSPC}]", failed["error"])
            self.assertTrue(failed["error"].startswith("shutil.Error: [("))
            self.assertEqual((where / previous / "index.html").read_text(), previous)
            self.assertFalse((where / desired).exists())
            self.assertEqual(box_sites.ensure(box, self.cache, opened=True)["phase"], "failed")
            self.assertTrue(box_sites.wait(5, cache=self.cache))

            allow_copy.touch()
            disk_usage.return_value = usage._replace(free=box_sites.DISK_FLOOR)
            self.assertEqual(box_sites.ensure(box, self.cache)["phase"], "failed")
            finish_retry = threading.Event()
            run_build = box_sites._run_build

            def blocked_retry(argv, output):
                self.assertTrue(finish_retry.wait(5))
                return run_build(argv, output)

            with mock.patch.object(box_sites, "_run_build", side_effect=blocked_retry) as retry:
                try:
                    with ThreadPoolExecutor(max_workers=4) as openers:
                        requests = [openers.submit(box_sites.ensure, box, self.cache, opened=True) for _ in range(4)]
                        self.assertEqual([request.result()["phase"] for request in requests], ["building"] * 4)
                    self.assertEqual((where / previous / "index.html").read_text(), previous)
                finally:
                    finish_retry.set()
                self.assertTrue(box_sites.wait(5, cache=self.cache))
                retry.assert_called_once()
            built = box_sites.state(box, self.cache)
            self.assertEqual((built["phase"], built["head"], built["built"]), ("built", desired, desired))
            self.assertEqual((where / desired / "index.html").read_text(), desired)
            self.assertFalse((where / previous).exists())

    def test_an_open_keeps_legacy_records_and_other_failures_on_the_existing_path(self) -> None:
        box = self.boxes(1, "legacy_failure")[0]
        version = "0.1.19"
        where = box_sites.box_dir(self.cache, box)
        where.mkdir(parents=True)
        legacy_record = {"sha": box_sites.head(box), "version": version, "ok": False,
                         "error": str(OSError(errno.ENOSPC, os.strerror(errno.ENOSPC)))}
        (where / "build.json").write_text(json.dumps(legacy_record), encoding="utf-8")
        builder = {"version": version, "where": "fixture", "argv": ["unused"]}

        with mock.patch.object(box_sites, "site_builder", return_value=builder), \
                mock.patch.object(box_sites, "_room", side_effect=AssertionError("ordinary opens skip this probe")), \
                mock.patch.object(box_sites, "_run_build", return_value=(False, "fixture errors are permanent")) as run:
            self.assertEqual(box_sites.state(box, self.cache)["phase"], "failed")
            self.assertEqual(box_sites.ensure(box, self.cache, opened=True)["phase"], "building")
            self.assertTrue(box_sites.wait(5, cache=self.cache))
            failed = box_sites.ensure(box, self.cache, opened=True)
            self.assertEqual((failed["phase"], failed["error"]), ("failed", "fixture errors are permanent"))
            run.assert_called_once()

    def test_an_open_retries_a_local_disk_error_after_confirming_room(self) -> None:
        box = self.boxes(1, "cache_disk_retry")[0]
        builder = {"version": "0.1.19", "where": "fixture"}
        fallback = FakeBuilds(0)
        attempts = iter(("disk error", "recover"))

        def publish(folder, cache, sha, builder):
            if next(attempts) == "disk error":
                raise OSError(errno.ENOSPC, "writing build.json")
            return fallback(folder, cache, sha, builder)

        usage = box_sites.shutil.disk_usage(self.root)
        unknown = OSError("could not determine free space")
        with mock.patch.object(box_sites, "site_builder", return_value=builder), \
                mock.patch.object(box_sites, "build", side_effect=publish) as run, \
                mock.patch.object(box_sites.shutil, "disk_usage", side_effect=unknown) as disk_usage:
            self.assertEqual(box_sites.ensure(box, self.cache, opened=True)["phase"], "building")
            self.assertTrue(box_sites.wait(5, cache=self.cache))
            self.assertEqual(box_sites.ensure(box, self.cache, opened=True)["phase"], "failed")
            run.assert_called_once()
            disk_usage.side_effect = None
            disk_usage.return_value = usage._replace(free=box_sites.DISK_FLOOR)
            self.assertEqual(box_sites.ensure(box, self.cache, opened=True)["phase"], "building")
            self.assertTrue(box_sites.wait(5, cache=self.cache))
            self.assertEqual(box_sites.state(box, self.cache)["phase"], "built")
            self.assertEqual(run.call_count, 2)

    def test_persistent_disk_error_rearms_only_after_observed_disk_pressure(self) -> None:
        box = self.boxes(1, "persistent_disk_retry")[0]
        builder = {"version": "0.1.19", "where": "fixture", "argv": ["unused"]}
        ref = box_sites.head(box)
        error = f"OSError: {OSError(errno.ENOSPC, os.strerror(errno.ENOSPC))}"
        usage = box_sites.shutil.disk_usage(self.root)

        def publish(_argv, output):
            output.mkdir()
            (output / "index.html").write_text(ref, encoding="utf-8")
            receipt = {"ref": ref, "package": f"blackbox-agent {builder['version']}"}
            (output / "blackbox-build.json").write_text(json.dumps(receipt), encoding="utf-8")
            return True, ""

        def fill_disk(_argv, _output):
            disk_usage.return_value = usage._replace(free=box_sites.DISK_FLOOR - 1)
            return False, error

        with mock.patch.object(box_sites, "site_builder", return_value=builder), \
                mock.patch.object(box_sites, "_run_build", return_value=(False, error)) as run, \
                mock.patch.object(box_sites.shutil, "disk_usage") as disk_usage:
            disk_usage.return_value = usage._replace(free=box_sites.DISK_FLOOR)
            for _ in range(2):
                self.assertEqual(box_sites.ensure(box, self.cache, opened=True)["phase"], "building")
                self.assertTrue(box_sites.wait(5, cache=self.cache))
            self.assertEqual(run.call_count, 2, "the initial attempt and one recovery retry")

            for _ in range(3):
                self.assertEqual(box_sites.ensure(box, self.cache, opened=True)["phase"], "failed")
            disk_usage.side_effect = OSError("could not determine free space")
            self.assertEqual(box_sites.ensure(box, self.cache, opened=True)["phase"], "failed")
            disk_usage.side_effect = None
            self.assertEqual(box_sites.ensure(box, self.cache, opened=True)["phase"], "failed")
            self.assertEqual(run.call_count, 2, "a missing measurement does not rearm recovery")

            disk_usage.return_value = usage._replace(free=box_sites.DISK_FLOOR - 1)
            self.assertEqual(box_sites.ensure(box, self.cache, opened=True)["phase"], "failed")
            run.side_effect = fill_disk
            disk_usage.return_value = usage._replace(free=box_sites.DISK_FLOOR)
            self.assertEqual(box_sites.ensure(box, self.cache, opened=True)["phase"], "building")
            self.assertTrue(box_sites.wait(5, cache=self.cache))
            self.assertEqual(run.call_count, 3, "a real pressure-to-room transition adds one attempt")

            disk_usage.return_value = usage._replace(free=box_sites.DISK_FLOOR)
            run.side_effect = publish
            self.assertEqual(box_sites.ensure(box, self.cache, opened=True)["phase"], "building")
            self.assertTrue(box_sites.wait(5, cache=self.cache))
            self.assertEqual(box_sites.state(box, self.cache)["built"], ref)
            self.assertEqual(run.call_count, 4, "pressure observed at failure rearms before the next open")


class BoxFileTest(unittest.TestCase):
    """PEP 0028 §12: the per-file work of a box page's ~95 files."""

    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.server = Server(self.root, {"edit": True})
        self.addCleanup(self.server.close)
        self.addCleanup(box_sites.wait, 120)
        self.box = make_package_box(self.root, "fast_agent", "Fast Agent")
        path = boxes.tree_path(self.server.config.vt_home)
        tree, _ = boxes.apply(boxes.read(path), "add", {"path": str(self.box)})
        boxes.write(path, tree)
        self.sha = git(self.box, "rev-parse", "HEAD")
        end = time.monotonic() + 120
        while time.monotonic() < end:
            status, _, body = self.server.request("GET", "/tree.json")
            row = json.loads(body)["tracks"][0]
            if row["site_build"].get("phase") == "built":
                break
            time.sleep(0.1)
        self.assertEqual(row["site_build"]["built"], self.sha, row)
        self.built = box_sites.box_dir(self.server.config.vt_home / "cache" / "box-sites", self.box) / self.sha

    def get(self, path: str):
        return self.server.request("GET", path)

    def test_a_built_box_file_reads_no_tree_no_git_file_no_cache_listing_no_realpath(self) -> None:
        self.get("/box/fast_agent/dashboard/")            # the kept view and the kept real path are in place
        calls: list[str] = []

        def on_request_path(name, real):
            # WHY only the request threads: the claim is about serving a file; vt serve's own background thread (the
            # tree view woken by the box watch, PEP 0028 §10) may read a box at any moment, and counting it made this
            # test fail about 1 run in 4 (seen 2026-11-25 on main @ 2f0db64)
            def counted(*args, **kwargs):
                if "process_request_thread" in threading.current_thread().name:
                    calls.append(name)
                return real(*args, **kwargs)
            return counted

        with mock.patch.object(boxes, "read", on_request_path("read", boxes.read)), \
                mock.patch.object(box_sites, "head", on_request_path("head", box_sites.head)), \
                mock.patch.object(box_sites, "kind", on_request_path("kind", box_sites.kind)), \
                mock.patch.object(box_sites, "_builds", on_request_path("_builds", box_sites._builds)), \
                mock.patch("os.path.realpath", on_request_path("realpath", os.path.realpath)):
            for rel in ("", "dashboard/", "data/state.json", "nav.json", "dashboard/index.html"):
                status, _, body = self.get(f"/box/fast_agent/{rel}")
                self.assertEqual(status, 200, rel)
                self.assertEqual(body, (self.built / (rel + "index.html" if rel.endswith("/") or not rel else rel))
                                 .read_bytes(), rel)
        self.assertEqual(calls, [], "serving a built box's file reads no tree, git file, cache listing or realpath")

    def test_a_link_inside_the_build_is_followed_and_one_out_of_it_refused(self) -> None:
        (self.built / "alias.json").symlink_to(self.built / "data" / "state.json")
        (self.built / "out.md").symlink_to(self.box / "README.md")
        status, _, body = self.get("/box/fast_agent/alias.json")
        self.assertEqual((status, body), (200, (self.built / "data" / "state.json").read_bytes()), "as before")
        self.assertEqual(self.get("/box/fast_agent/out.md")[0], 404, "never out of the build")
        self.assertEqual(self.get("/box/fast_agent/missing.js")[0], 404)

    def test_a_view_older_than_the_build_still_finds_the_file(self) -> None:
        tree = self.server.served.tree()
        real = tree.track

        def stale(track_id):
            entry = real(track_id)
            return {**entry, "site_build": {**entry["site_build"], "cache_key": "0" * 40}} if entry else entry

        with mock.patch.object(tree, "track", stale):
            status, _, body = self.get("/box/fast_agent/data/state.json")
        self.assertEqual((status, body), (200, (self.built / "data" / "state.json").read_bytes()))


class FleetUpgradeTest(Root):
    def test_a_new_builder_rebuilds_every_package_site_while_the_server_is_running(self) -> None:
        folders = [make_package_box(self.root, f"fleet{n}_agent", f"Fleet {n} Agent") for n in range(2)]
        path = boxes.tree_path(self.root / "vthome")
        tree = boxes.read(path)
        refs = {}
        for folder in folders:
            tree, _ = boxes.apply(tree, "add", {"path": str(folder)})
            sha = refs[folder.name] = git(folder, "rev-parse", "HEAD")
            legacy = box_sites.box_dir(self.cache, folder) / sha
            legacy.mkdir(parents=True)
            (legacy / "index.html").write_text("old site", encoding="utf-8")
            (legacy / "blackbox-build.json").write_text(json.dumps({"ref": sha, "package": "blackbox-agent 0.1.12"}))
        boxes.write(path, tree)
        latest = boxes.starter()
        old = {**latest, "version": "0.1.12"}
        with mock.patch.object(box_sites, "_BUILDER", old), mock.patch.object(box_sites, "BUILDER_CHECK_S", 0.2), \
                mock.patch.object(boxes, "starter", return_value=old) as starter:
            server = Server(self.root, {"edit": True})
            try:
                view = server.served.tree()
                before = view.current()[0]["tracks"]
                self.assertEqual([t["site_version"] for t in before], list(refs.values()))
                starter.return_value = latest
                # Read the background thread's snapshot directly: nothing visits either site or requests tree.json.
                deadline = time.monotonic() + 30
                while time.monotonic() < deadline:
                    rows = view.view["tracks"]
                    if all(t["site_build"]["built_version"] == latest["version"] for t in rows):
                        break
                    time.sleep(0.1)
                for row in rows:
                    with self.subTest(track=row["id"]):
                        self.assertEqual(row["site_build"]["built"], refs[row["id"]])
                        self.assertEqual(row["site_build"]["phase"], "built", row["site_build"])
                        self.assertEqual(row["site_build"]["built_version"], latest["version"])
                        self.assertNotEqual(row["site_version"], refs[row["id"]])
                        status, _, body = server.request("GET", f"/box/{row['id']}/nav.json")
                        self.assertEqual(status, 200)
                        self.assertEqual(json.loads(body)["site"]["handoff"], "data/agent-handoff.md")
            finally:
                box_sites.wait(30)
                server.close()


class ServeTest(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.server = Server(self.root, {"edit": True, "rename": True})
        self.addCleanup(self.server.close)
        self.addCleanup(box_sites.wait, 120)
        self.box = make_package_box(self.root, "served_agent", "Served Agent", status="running")
        self.files = make_box(self.root, "files_agent", "Files Agent")
        path = boxes.tree_path(self.server.config.vt_home)
        tree = boxes.read(path)
        for folder in (self.box, self.files):
            tree, _ = boxes.apply(tree, "add", {"path": str(folder)})
        boxes.write(path, tree)
        self.before = files_of(self.box)

    def get(self, path: str):
        return self.server.request("GET", path)

    def track(self, track: str) -> dict:
        status, _, body = self.get("/tree.json")
        self.assertEqual(status, 200, body)
        return next(t for t in json.loads(body)["tracks"] if t["id"] == track)

    def until_built(self, sha: str) -> dict:
        end = time.monotonic() + 120
        while time.monotonic() < end:
            row = self.track("served_agent")
            if row["site_version"] == sha:
                return row
            time.sleep(0.1)
        self.fail(f"the box was not built at {sha[:7]}: {self.track('served_agent')}")

    def test_opening_a_package_box_builds_and_serves_its_landing_and_dashboard(self) -> None:
        sha = git(self.box, "rev-parse", "HEAD")
        status, headers, body = self.get("/box/served_agent/")
        self.assertEqual(status, 200, body)
        self.assertTrue(headers["content-type"].startswith("text/html"))
        row = self.until_built(sha)
        self.assertEqual(row["site_build"]["kind"], "package")
        self.assertEqual(row["site_build"]["phase"], "built")
        self.assertTrue(row["site"])
        status, _, body = self.get("/box/served_agent/")
        self.assertEqual(status, 200)
        landing = body.decode("utf-8")
        self.assertIn("Served Agent", landing)
        self.assertIn("dashboard/", landing, "the stock landing links its dashboard")
        built = box_sites.box_dir(self.server.config.vt_home / "cache" / "box-sites", self.box) / sha
        self.assertEqual(body, (built / "index.html").read_bytes())
        status, _, body = self.get("/box/served_agent/data/state.json")
        self.assertEqual((status, json.loads(body)["schema"]), (200, "bb-state/1"))
        self.assertEqual(self.get("/box/served_agent/dashboard/")[0], 200)
        self.assertEqual(files_of(self.box), self.before, "nothing written into the box (S1.2)")
        self.assertEqual(git(self.box, "status", "--porcelain"), "")

    def test_a_new_commit_is_built_and_the_version_moves(self) -> None:
        self.get("/box/served_agent/")
        self.until_built(git(self.box, "rev-parse", "HEAD"))
        (self.box / "README.md").write_text("# Served Agent Renamed\n\nA box for the tests.\n", encoding="utf-8")
        git(self.box, "commit", "-qam", "retitle")
        sha = git(self.box, "rev-parse", "HEAD")
        self.until_built(sha)     # the page's 1 s read of tree.json is what notices HEAD moved
        self.assertIn("Served Agent Renamed", self.get("/box/served_agent/")[2].decode("utf-8"))
        self.assertEqual(git(self.box, "status", "--porcelain"), "")

    def test_a_box_whose_site_cannot_build_shows_its_readme_and_says_why(self) -> None:
        empty = make_package_box(self.root, "empty_agent", "Empty Agent")
        (empty / ".git").rename(self.root / "empty-git")
        git(empty, "init", "-q", "-b", "main")              # a repo with no commit: nothing to build
        path = boxes.tree_path(self.server.config.vt_home)
        tree, _ = boxes.apply(boxes.read(path), "add", {"path": str(empty)})
        boxes.write(path, tree)
        row = self.track("empty_agent")
        self.assertEqual((row["site_build"]["phase"], row["site"]), ("failed", False))
        self.assertTrue(row["site_version"], "a version of its own, so an open frame moves to the README")
        status, _, body = self.get("/box/empty_agent/")
        self.assertEqual(status, 200)
        text = body.decode("utf-8")
        self.assertIn("README line of empty_agent.", text)
        self.assertIn("did not build", text)
        self.assertIn("no commit", text)

    def test_a_box_with_its_own_built_site_is_served_as_before(self) -> None:
        row = self.track("files_agent")
        self.assertEqual(row["site_build"], {"kind": "files"})
        self.assertEqual(row["site_version"], (self.files / "site" / "index.html").stat().st_mtime_ns)
        self.assertEqual(self.get("/box/files_agent/")[2], (self.files / "site" / "index.html").read_bytes())
        self.assertFalse((self.server.config.vt_home / "cache" / "box-sites").exists() and any(
            "files_agent" in p.name for p in (self.server.config.vt_home / "cache" / "box-sites").iterdir()))


if __name__ == "__main__":
    unittest.main()
