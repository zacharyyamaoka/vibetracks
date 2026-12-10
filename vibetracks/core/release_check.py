"""``vt release check``: is the release register (PEP 0034) still true? Read-only: it repairs nothing.

A release note is a claim: "this sub-assembly passed this gate, at this commit, under this tag, and this line re-runs it". The checker asks
git and the notes whether each claim still stands, and whether a repo has moved on to a tag the register never heard of:

    unreadable         a note whose properties can't be parsed (it shows as '?' on the Releases page, with no gate)
    incomplete         a note that does not say what a release must say (``release_notes.REQUIRED``, the re-run line among them)
    duplicate          a second note for one sub-assembly and version
    repo-not-found     a note names a repo (``evidence: <repo> @ <sha>``) nobody can find, so nothing about it was resolved
    commit-missing     the commit a note names is not in its repo
    tag-missing        the tag a note names (``…, tag v0.2 pushed``) is not in its repo
    tag-moved          the tag is there and points at another commit than the note says
    tag-without-note   a repo passed in (``--repo``) carries a release-looking tag that no readable note covers
    no-register        there is no note to check: with every input missing, the check must not pass

WHY the repo and the tag come out of ``evidence`` and not out of new properties: PEP 0034 took the notes as they were ("nothing in it was
changed to suit vt"), and every tagged release already writes ``<repo> @ <sha>, tag <tag> pushed`` there. A note whose proof is a file (a
hardware run's results) names no repo, and is asked only to be readable and complete.

Any finding is exit 1. Tests name temp folders and temp repos: nothing here knows a vault.
"""

from __future__ import annotations

import json
import re
import subprocess
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Iterable, Sequence

from . import release_notes as rn

#: ``<repo> @ <sha>`` at the start of ``evidence``: the repo is a folder name (``datasheet-extractor``) or a path.
REPO_AT = re.compile(r"^\s*(?P<repo>[^\s@,]+)\s*@\s*(?P<sha>[0-9a-fA-F]{7,40})\b")
#: ``tag v0.2`` anywhere in ``evidence``.
TAG_NAMED = re.compile(r"\btag\s+(?P<tag>[^\s,;)]+)")
#: A release-looking tag: ``v0.2``, ``v1.0.3``, or one package of several in a repo, ``source_msgs-v0.1``. ``v0.3-rc1`` and ``nightly`` are not.
RELEASE_TAG = re.compile(r"^(?:(?P<prefix>.+?)[-/])?v(?P<numbers>\d+(?:\.\d+)*)$")


@dataclass(frozen=True)
class Finding:
    kind: str
    where: str      # the note's file name, or "<repo> <tag>" for a tag with no note
    text: str       # one line a person can act on


@dataclass
class Report:
    findings: list[Finding] = field(default_factory=list)
    notes: int = 0          # notes read
    tag_backed: int = 0     # notes that name a repo, so git was asked about them
    tags: int = 0           # release-looking tags looked at in the repos passed in

    @property
    def ok(self) -> bool:
        return not self.findings

    def as_dict(self) -> dict[str, Any]:
        return {"ok": self.ok, "notes": self.notes, "tag_backed": self.tag_backed, "tags": self.tags,
                "findings": [asdict(finding) for finding in self.findings]}


def git(repo: Path, *args: str) -> str | None:
    """One read-only git command's output, or None when git says no."""

    try:
        done = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, timeout=30, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return done.stdout.strip() if done.returncode == 0 else None


def is_repo(path: Path) -> bool:
    return Path(path).is_dir() and git(path, "rev-parse", "--git-dir") is not None


def commit_of(repo: Path, name: str) -> str | None:
    """The commit a tag or a short sha stands for; an annotated tag is peeled to its commit."""

    return git(repo, "rev-parse", "--quiet", "--verify", f"{name}^{{commit}}") or None


def same_name(a: str, b: str) -> bool:
    """``datasheet-extractor``, ``datasheet_extractor`` and ``Datasheet Extractor`` are one name."""

    return rn.slug(a) == rn.slug(b)


def version_key(version: str) -> tuple[int, ...]:
    """``v0.1.0`` and ``v0.1`` are one version: the numbers, trailing zeros aside."""

    numbers = [int(n) for n in re.findall(r"\d+", version or "")]
    while len(numbers) > 1 and numbers[-1] == 0:
        numbers.pop()
    return tuple(numbers)


def named_repo(release: rn.Release) -> tuple[str, str] | None:
    """(repo, sha) when the note's evidence says ``<repo> @ <sha>``."""

    match = REPO_AT.match(rn.text_of(release.data.get("evidence")))
    return (match.group("repo"), match.group("sha")) if match else None


def find_repo(name: str, repos: Sequence[Path], roots: Sequence[Path]) -> Path | None:
    """The repo a note names: a path as written, one of the repos passed in by its folder name, else ``<root>/<name>``."""

    as_path = Path(name).expanduser()
    if as_path.is_absolute():
        return as_path if is_repo(as_path) else None
    for repo in repos:
        if same_name(repo.name, name):
            return repo
    for root in roots:
        for candidate in (Path(root) / name, Path(root) / name.replace("-", "_"), Path(root) / name.replace("_", "-")):
            if is_repo(candidate):
                return candidate
    return None


def _note_paths(folder: Path) -> list[Path]:
    try:
        return sorted(p for p in Path(folder).iterdir() if p.suffix == ".md" and not p.name.startswith(".") and p.name != "README.md")
    except OSError:
        return []


def check(folders: Iterable[Path], repos: Iterable[Path] = (), roots: Iterable[Path] = (), all_tags: bool = False) -> Report:
    """The register's findings. ``folders`` hold the notes; ``repos`` are looked through for tags with no note; a repo a note names is one
    of ``repos`` or lies under one of ``roots``. ``all_tags`` also asks for a note for tags older than a repo's first registered release."""

    report = Report()
    folders = [Path(f) for f in folders]
    passed = [Path(r).expanduser().resolve() for r in repos]
    roots = [Path(r).expanduser() for r in roots]
    found = report.findings.append

    good_repos = []
    for repo in passed:
        if is_repo(repo):
            good_repos.append(repo)
        else:
            found(Finding("repo-not-found", str(repo), f"{repo} was passed in with --repo and is not a git repository"))

    releases = rn.read_all(folders)
    read_paths = {release.path for release in releases}
    for folder in folders:
        for path in _note_paths(folder):
            if path not in read_paths:
                found(Finding("unreadable", path.name, f"{path.name} can't be read as text"))
    report.notes = len(releases)
    if not releases and not any(f.kind == "unreadable" for f in report.findings):
        where = ", ".join(str(f) for f in folders) or "no folder"
        # WHY red: a gate's first test is that it does not pass with every input missing
        found(Finding("no-register", where, f"no release note in {where}: nothing was checked"))

    readable: list[rn.Release] = []     # notes git can be asked about: parsed, with a sub-assembly and a version
    for release in releases:
        name = release.path.name
        parsed = True
        for problem in release.problems:
            if problem.startswith("it says no "):
                continue
            if problem.startswith("a second note"):
                found(Finding("duplicate", name, f"{name}: {problem}"))
            else:
                parsed = False
                found(Finding("unreadable", name, f"{name}: {problem}"))
        if not parsed:
            continue
        missing = [key for key in rn.REQUIRED if not rn.text_of(release.data.get(key))]
        if missing:
            found(Finding("incomplete", name, f"{name}: it says no {', '.join(missing)}"))
        if release.subassembly and release.version:
            readable.append(release)

    # each note that names a repo: its commit and its tag still stand
    for release in readable:
        named = named_repo(release)
        if named is None:
            continue
        report.tag_backed += 1
        name, (repo_name, sha) = release.path.name, named
        repo = find_repo(repo_name, good_repos, roots)
        if repo is None:
            found(Finding("repo-not-found", name, f"{name}: it names the repo {repo_name!r}, which was not found, so its commit and tag "
                          f"were not checked; pass --repo <path to {repo_name}> or --root <its parent folder>"))
            continue
        commit = commit_of(repo, sha)
        if commit is None:
            found(Finding("commit-missing", name, f"{name}: commit {sha} is not in {repo}"))
        tag = TAG_NAMED.search(rn.text_of(release.data.get("evidence")))
        if tag is None:
            continue
        tag_commit = commit_of(repo, f"refs/tags/{tag.group('tag')}")
        if tag_commit is None:
            found(Finding("tag-missing", name, f"{name}: tag {tag.group('tag')} is not in {repo}"))
        elif commit is not None and tag_commit != commit:
            found(Finding("tag-moved", name, f"{name}: tag {tag.group('tag')} in {repo} points at {tag_commit[:7]}, and the note says {sha}"))

    # each repo passed in: a release-looking tag has a note
    for repo in good_repos:
        of_repo = [r for r in readable if same_name(r.subassembly, repo.name) or ((named_repo(r) or ("", ""))[0] and
                   same_name(Path((named_repo(r) or ("", ""))[0]).name, repo.name))]
        groups: dict[str, list[tuple[tuple[int, ...], str]]] = {}
        for tag in (git(repo, "tag", "--list") or "").splitlines():
            match = RELEASE_TAG.match(tag.strip())
            if match:
                groups.setdefault(match.group("prefix") or "", []).append((version_key(match.group("numbers")), tag.strip()))
        for prefix, tags in sorted(groups.items()):
            report.tags += len(tags)
            if prefix:  # one package of several in the repo: its notes are the ones named after it
                notes = [r for r in readable if rn.slug(r.subassembly) == rn.slug(prefix) or rn.slug(r.subassembly).startswith(rn.slug(prefix) + "-")]
            else:
                notes = of_repo
            noted = {version_key(r.version) for r in notes}
            # WHY tags older than the first registered release pass: the register began on 2026-12-10 and repos have older tags
            # (source_capture v0.1 to v0.3); they were never releases in its sense. --all-tags asks for them too.
            first = min(noted) if noted and not all_tags else None
            for key, tag in sorted(tags):
                if key in noted or (first is not None and key < first):
                    continue
                found(Finding("tag-without-note", f"{repo.name} {tag}", f"{repo.name} {tag}: the repo has this tag and the register has no "
                              f"readable note for it; file one with `vt release add --subassembly … --version {tag[len(prefix) + 1:] if prefix else tag} …`"))
    return report


def render(report: Report) -> str:
    lines = [f"{finding.kind:17} {finding.text}" for finding in report.findings]
    count = len(report.findings)
    lines.append(f"{report.notes} notes ({report.tag_backed} name a repo), {report.tags} release tags in the repos passed in: "
                 f"{count} finding{'' if count == 1 else 's'}")
    return "\n".join(lines)


def run(folders: Sequence[Path], repos: Sequence[Path], roots: Sequence[Path], all_tags: bool, as_json: bool) -> int:
    report = check(folders, repos, roots, all_tags)
    print(json.dumps(report.as_dict(), ensure_ascii=False, indent=1) if as_json else render(report))
    return 0 if report.ok else 1


__all__ = ["Finding", "Report", "check", "find_repo", "render", "run", "version_key"]
