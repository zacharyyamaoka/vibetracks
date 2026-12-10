"""``vt release check``: the register checker (docs/how-to/release-a-package.md). A register is good when every note can be read, says
what a release must say (its re-run line among them), names a tag and a commit that its repo still has, and no repo passed in carries a
release-looking tag that has no note. Each test here is one way the register goes wrong, on fixture folders: every folder and every git
repo is a temp one, and nothing here reads the real register.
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

from vibetracks.core import parity, release_check as rc, release_notes as rn

REPO = Path(rn.__file__).resolve().parents[2]

NOTE = """---
id: rel-{slug}-{vslug}
subassembly: {subassembly}
version: {version}
released: 2026-12-10
gate: tests/test_api.py, one pytest per README API promise, plus the full suite, green twice
result: 12 passed x2
evidence: {evidence}
rerun: uv run --directory /somewhere/{repo} pytest -q
next: a harder gate
tracks: [demo]
filed_by: claude-code
---

Free Markdown.
"""

GIT_ENV = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.com", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.com",
           "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_SYSTEM": os.devnull}


class Fixture(unittest.TestCase):
    """A register folder and two repos: ``widget`` with tags v0.1 and v0.2 (a note each) and ``gadget-kit`` with v0.1 (its note is named
    after the sub-assembly 'Gadget Kit', as 'Datasheet Extractor' is for datasheet-extractor)."""

    def setUp(self) -> None:
        self.base = Path(tempfile.mkdtemp(prefix="vt-relcheck-")).resolve()
        self.addCleanup(shutil.rmtree, self.base, True)
        self.folder = self.base / "vault" / "releases"
        self.folder.mkdir(parents=True)
        self.root = self.base / "code"
        self.widget = self.repo("widget")
        self.gadget = self.repo("gadget-kit")
        self.shas: dict[tuple[str, str], str] = {}
        for repo, versions in ((self.widget, ("v0.1", "v0.2")), (self.gadget, ("v0.1",))):
            for version in versions:
                self.shas[repo.name, version] = self.commit_and_tag(repo, version)
        self.note("widget", "v0.1", repo="widget")
        self.note("widget", "v0.2", repo="widget")
        self.note("Gadget Kit", "v0.1", repo="gadget-kit")

    def git(self, repo: Path, *args: str) -> str:
        done = subprocess.run(["git", "-C", str(repo), *args], env={**os.environ, **GIT_ENV}, capture_output=True, text=True, timeout=60)
        if done.returncode != 0:
            raise AssertionError(f"git {' '.join(args)}: {done.stderr}")
        return done.stdout.strip()

    def repo(self, name: str) -> Path:
        path = self.root / name
        path.mkdir(parents=True)
        self.git(path, "init", "-q", "-b", "main")
        return path

    def commit_and_tag(self, repo: Path, tag: str, message: str | None = None) -> str:
        (repo / "file.txt").write_text(f"{tag}\n", encoding="utf-8")
        self.git(repo, "add", "file.txt")
        self.git(repo, "commit", "-q", "-m", f"work for {tag}")
        self.git(repo, "tag", "-a", tag, "-m", message or f"{tag}: release gate green, 12 passed")
        return self.git(repo, "rev-parse", "--short", "HEAD")

    def note(self, subassembly: str, version: str, repo: str, evidence: str | None = None) -> Path:
        evidence = evidence if evidence is not None else f"{repo} @ {self.shas[repo, version]}, tag {version} pushed"
        path = self.folder / f"{subassembly} {version}.md"
        path.write_text(NOTE.format(slug=rn.slug(subassembly), vslug=rn.slug(version), subassembly=subassembly, version=version,
                                    evidence=evidence, repo=repo), encoding="utf-8")
        return path

    def check(self, **kwargs) -> rc.Report:
        kwargs.setdefault("repos", [self.widget, self.gadget])
        return rc.check([self.folder], **kwargs)

    def kinds(self, report: rc.Report) -> list[str]:
        return sorted(finding.kind for finding in report.findings)


class GreenTest(Fixture):
    def test_all_good_is_green(self) -> None:
        report = self.check()
        self.assertEqual(report.findings, [], [f.text for f in report.findings])
        self.assertTrue(report.ok)
        self.assertEqual((report.notes, report.tag_backed, report.tags), (3, 3, 3))

    def test_a_repo_is_found_under_a_root_by_its_name(self) -> None:
        report = rc.check([self.folder], repos=[], roots=[self.root])
        self.assertEqual(report.findings, [])
        self.assertEqual(report.tag_backed, 3)

    def test_a_note_whose_proof_is_a_file_is_not_asked_for_a_tag(self) -> None:
        """A hardware release whose evidence is a results file (Pendulum CAN 11 (tracking) v0.1) names no repo: nothing to resolve."""

        self.note("Pendulum CAN 11 (tracking)", "v0.1", repo="x", evidence="/somewhere/2026-11-30-results.md")
        report = self.check()
        self.assertEqual(report.findings, [])
        self.assertEqual((report.notes, report.tag_backed), (4, 3))

    def test_tags_from_before_the_register_are_history(self) -> None:
        """source_capture's register starts at v0.4; its v0.1 to v0.3 tags predate the register and are not findings."""

        (self.folder / "widget v0.1.md").unlink()
        self.assertEqual(self.check().findings, [])
        self.assertEqual(self.kinds(self.check(all_tags=True)), ["tag-without-note"], "unless every tag is asked for")

    def test_v0_1_0_and_v0_1_are_one_version(self) -> None:
        self.git(self.widget, "tag", "-a", "v0.1.0", "-m", "widget 0.1.0", f"{self.shas['widget', 'v0.1']}")
        self.assertEqual(self.check().findings, [])

    def test_a_tag_that_is_not_a_release_is_ignored(self) -> None:
        self.git(self.widget, "tag", "-a", "nightly", "-m", "nightly")
        self.git(self.widget, "tag", "-a", "v0.3-rc1", "-m", "candidate")
        self.assertEqual(self.check().findings, [])


class RedTest(Fixture):
    def test_an_unparseable_note_is_red(self) -> None:
        """The real one: a hand-written ``next:`` whose value holds ': ' is not YAML, so the note reads as no release at all."""

        path = self.folder / "widget v0.2.md"
        path.write_text(path.read_text(encoding="utf-8").replace("next: a harder gate", "next: Zach pushes the tag: git push origin v0.2"),
                        encoding="utf-8")
        report = self.check()
        self.assertFalse(report.ok)
        self.assertIn("unreadable", self.kinds(report))
        unreadable = next(f for f in report.findings if f.kind == "unreadable")
        self.assertEqual(unreadable.where, "widget v0.2.md")
        self.assertIn("can't be read", unreadable.text)
        # and the tag it was the note of now has no note that can be read
        self.assertIn(("tag-without-note", "widget v0.2"), [(f.kind, f.where) for f in report.findings])

    def test_a_tag_without_a_note_is_red(self) -> None:
        """The real one: datasheet-extractor moved on to tag v0.3 and the register stops at v0.2."""

        self.commit_and_tag(self.gadget, "v0.2", "v0.2: Source in, datasheet .py out")
        report = self.check()
        self.assertEqual([(f.kind, f.where) for f in report.findings], [("tag-without-note", "gadget-kit v0.2")])
        self.assertIn("vt release add", report.findings[0].text)

    def test_a_deleted_note_is_red(self) -> None:
        for name in ("widget v0.2.md", "Gadget Kit v0.1.md"):
            with self.subTest(name):
                path = self.folder / name
                text = path.read_text(encoding="utf-8")
                path.unlink()
                self.assertEqual(self.kinds(self.check()), ["tag-without-note"])
                path.write_text(text, encoding="utf-8")
        self.assertEqual(self.check().findings, [])

    def test_a_tag_is_only_looked_for_in_the_repos_passed_in(self) -> None:
        (self.folder / "Gadget Kit v0.1.md").unlink()
        self.assertEqual(self.check(repos=[self.widget], roots=[self.root]).findings, [], "gadget-kit was not passed in")

    def test_a_note_whose_tag_is_gone_is_red(self) -> None:
        self.git(self.widget, "tag", "-d", "v0.2")
        report = self.check()
        self.assertEqual([(f.kind, f.where) for f in report.findings], [("tag-missing", "widget v0.2.md")])

    def test_a_note_whose_tag_moved_is_red(self) -> None:
        (self.widget / "file.txt").write_text("later\n", encoding="utf-8")
        self.git(self.widget, "commit", "-q", "-am", "later work")
        self.git(self.widget, "tag", "-f", "-a", "v0.2", "-m", "v0.2: release gate green, 13 passed")
        report = self.check()
        self.assertEqual([(f.kind, f.where) for f in report.findings], [("tag-moved", "widget v0.2.md")])

    def test_a_note_whose_commit_is_gone_is_red(self) -> None:
        self.note("Gadget Kit", "v0.1", repo="gadget-kit", evidence="gadget-kit @ 0123abc, tag v0.1 pushed")
        self.assertEqual(self.kinds(self.check()), ["commit-missing"])
        # with no tag named, the commit alone is what the note stands on
        self.note("Gadget Kit", "v0.1", repo="gadget-kit", evidence="gadget-kit @ 0123abc")
        self.assertEqual(self.kinds(self.check()), ["commit-missing"])

    def test_a_note_whose_repo_can_t_be_found_is_red(self) -> None:
        """Not checked is not passed: a note that names a repo nobody can find has a tag nobody resolved."""

        report = rc.check([self.folder], repos=[self.widget], roots=[])
        self.assertEqual([(f.kind, f.where) for f in report.findings], [("repo-not-found", "Gadget Kit v0.1.md")])
        self.assertIn("--repo", report.findings[0].text)

    def test_a_note_with_no_rerun_line_is_red(self) -> None:
        path = self.folder / "widget v0.1.md"
        path.write_text("\n".join(line for line in path.read_text(encoding="utf-8").splitlines() if not line.startswith("rerun:")) + "\n",
                        encoding="utf-8")
        report = self.check()
        self.assertEqual([(f.kind, f.where) for f in report.findings], [("incomplete", "widget v0.1.md")])
        self.assertIn("rerun", report.findings[0].text)

    def test_a_second_note_for_one_release_is_red(self) -> None:
        shutil.copy(self.folder / "widget v0.1.md", self.folder / "widget v0.1 copy.md")
        self.assertEqual(self.kinds(self.check()), ["duplicate"])

    def test_no_register_is_red_not_green(self) -> None:
        """A gate's first test: with every input missing it must not pass."""

        for folders in ([], [self.base / "nowhere"], [self.base / "empty"]):
            (self.base / "empty").mkdir(exist_ok=True)
            with self.subTest(folders=folders):
                report = rc.check(folders, repos=[])
                self.assertFalse(report.ok)
                self.assertEqual(self.kinds(report), ["no-register"])

    def test_a_repo_passed_in_that_is_no_git_repo_is_red(self) -> None:
        (self.base / "plain").mkdir()
        self.assertEqual(self.kinds(self.check(repos=[self.widget, self.gadget, self.base / "plain"])), ["repo-not-found"])


class CliTest(Fixture):
    """``vt release check``: exit 0 when green, 1 on any finding, each finding one line; ``--folder`` reads a folder other than the
    configured one, and the checker writes nothing."""

    def setUp(self) -> None:
        super().setUp()
        (self.base / "tmp").mkdir()
        drop = ("CLAUDE", "CODEX", "VT_", "VIBETRACKS_", "FAKE_", "AI_AGENT")
        self.env = {**{k: v for k, v in os.environ.items() if not k.startswith(drop)}, **GIT_ENV, "HOME": str(self.base),
                    "VT_HOME": str(self.base / ".vibetracks"), "TMPDIR": str(self.base / "tmp"), "PYTHONPATH": str(REPO),
                    "PYTHONDONTWRITEBYTECODE": "1"}

    def vt(self, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, "-m", "vibetracks", *args], env=self.env, cwd=str(self.base), capture_output=True,
                              text=True, timeout=120)

    def snapshot(self) -> dict[str, tuple[int, int]]:
        return {str(p): (p.stat().st_mtime_ns, p.stat().st_size) for p in sorted(self.folder.rglob("*"))}

    def test_green_then_red_and_nothing_written(self) -> None:
        before = self.snapshot()
        flags = ["--folder", str(self.folder), "--repo", str(self.widget), "--repo", str(self.gadget)]
        done = self.vt("release", "check", *flags)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertIn("3 notes", done.stdout)
        self.assertIn("0 findings", done.stdout)

        self.commit_and_tag(self.gadget, "v0.2")
        done = self.vt("release", "check", *flags)
        self.assertEqual(done.returncode, 1, done.stdout + done.stderr)
        self.assertIn("gadget-kit v0.2", done.stdout)
        self.assertIn("1 finding", done.stdout)
        found = json.loads(self.vt("release", "check", *flags, "--json").stdout)
        self.assertEqual([(f["kind"], f["where"]) for f in found["findings"]], [("tag-without-note", "gadget-kit v0.2")])
        self.assertFalse(found["ok"])
        self.assertEqual(self.snapshot(), before, "the checker reads; it never repairs a note")

    def test_the_home_folder_is_the_default_root(self) -> None:
        """With no ``--root``, a repo a note names is looked for as ``~/<name>``, where packages live."""

        home = self.base / "home2"
        shutil.copytree(self.root, home)
        done = subprocess.run([sys.executable, "-m", "vibetracks", "release", "check", "--folder", str(self.folder)],
                              env={**self.env, "HOME": str(home)}, cwd=str(self.base), capture_output=True, text=True, timeout=120)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)

    def test_check_is_a_read_in_the_parity_table(self) -> None:
        self.assertIn("check", parity.RELEASE_READS)
        self.assertIn("check", rn.parser()._subparsers._group_actions[0].choices)  # noqa: SLF001


if __name__ == "__main__":
    unittest.main()
