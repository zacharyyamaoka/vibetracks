#!/usr/bin/env python3
"""Vendor the released blackbox_agent package, whole, into vibetracks/vendor/blackbox_agent/, pinned by release tag:

    python3 /home/bam/vibetracks/tools/vendor_blackbox.py --repo ~/blackbox_agent/outputs/public --ref v0.1.8

``--repo`` is a checkout of the RELEASE repo (github.com/zacharyyamaoka/blackbox_agent, what
``uvx --from git+…@v0 blackbox`` installs; the lab keeps one at ``outputs/public``), never the lab itself: the lab's
``package/src/blackbox_agent/`` holds only the CLI, and its fold, dashboard and template are assembled into the release by
the lab's tools/publish_package.py. Copied from a ``git archive`` of the tag, so the copy is that release's, never a
checkout's uncommitted edits: every file under ``src/blackbox_agent/`` (the CLI, ``scaffold/``, ``fold/``, ``dashboard/``,
``template/``, ``skill/``) and the LICENSE. Nothing is edited. tests/test_boxes_new.py holds every file to its sha256 in
VENDOR.json.

WHY the whole package (PEP 0028, which extends PEP 0026's copy of `blackbox new`): Vibe Tracks shows a box's site as the
box builds it, and Zach's boxes build theirs with ``blackbox build`` (it needs the fold, the dashboard and the stock
landing); one pinned copy serves both ``vt new`` and the site build, offline and in the acceptance stage (no network,
no ``blackbox`` on PATH). An installed ``blackbox`` newer than this copy is used instead (the newest at use time).
Re-run this when blackbox_agent releases.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import pathlib
import re
import shutil
import subprocess
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
TARGET = ROOT / "vibetracks" / "vendor" / "blackbox_agent"
DEFAULT_REPO = pathlib.Path.home() / "blackbox_agent" / "outputs" / "public"
PACKAGE = "src/blackbox_agent"
LICENSE = "LICENSE"
LAB_COMMIT = re.compile(r"from one lab commit \(([0-9a-f]{7,40})\)")


def git(repo: pathlib.Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, text=True).stdout.strip()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--repo", type=pathlib.Path, default=DEFAULT_REPO, help="a checkout of the release repo")
    parser.add_argument("--ref", default="HEAD", help="the release tag (v0.1.8) or commit")
    args = parser.parse_args()
    repo = args.repo.expanduser()
    commit = git(repo, "rev-parse", f"{args.ref}^{{commit}}")
    listed = [p for p in git(repo, "ls-tree", "-r", "--name-only", commit, PACKAGE).splitlines() if p]
    if not any(p == f"{PACKAGE}/site.py" for p in listed) or not any(p.startswith(f"{PACKAGE}/dashboard/") for p in listed):
        raise SystemExit(f"{repo} @ {args.ref} is not a blackbox_agent release (no {PACKAGE}/site.py and dashboard/): "
                         "point --repo at the release repo, not the lab")
    sources = {p: p[len(PACKAGE) + 1:] for p in listed if "__pycache__" not in p}
    sources[LICENSE] = "LICENSE"
    with tempfile.TemporaryDirectory() as work_name:
        work = pathlib.Path(work_name)
        archive = subprocess.run(["git", "-C", str(repo), "archive", "--format=tar", commit, *sorted(sources)],
                                 check=True, capture_output=True).stdout
        subprocess.run(["tar", "-x", "-C", str(work)], input=archive, check=True)
        if TARGET.exists():
            shutil.rmtree(TARGET)
        files = {}
        for src, dest in sorted(sources.items(), key=lambda kv: kv[1]):
            data = (work / src).read_bytes()
            (TARGET / dest).parent.mkdir(parents=True, exist_ok=True)
            (TARGET / dest).write_bytes(data)
            files[dest] = hashlib.sha256(data).hexdigest()
    version = re.search(r'__version__ = "([^"]+)"', (TARGET / "__init__.py").read_text(encoding="utf-8")).group(1)
    message = git(repo, "log", "-1", "--format=%B", commit)
    lab = LAB_COMMIT.search(message)
    tag = git(repo, "tag", "--points-at", commit).split()
    (TARGET / "VENDOR.json").write_text(json.dumps({
        "package": "blackbox-agent", "version": version,
        "repo": "github.com/zacharyyamaoka/blackbox_agent (the release repo; the lab keeps a checkout at "
                "~/blackbox_agent/outputs/public)",
        "released_as": "uvx --from git+https://github.com/zacharyyamaoka/blackbox_agent@v0 blackbox",
        "tag": next((t for t in tag if t.startswith("v") and t != "v0"), None),
        "commit": commit, "lab_commit": lab.group(1) if lab else None,
        "commit_date": git(repo, "show", "-s", "--format=%cI", commit),
        "subject": git(repo, "log", "-1", "--format=%s", commit),
        "copied": {"package": f"{PACKAGE}/ (every file: the CLI, scaffold/, fold/, dashboard/, template/, skill/)",
                   "license": LICENSE},
        "run_as": "python3 -I -B -c '…from blackbox_agent.cli import main…' new <dir> --name <title> [--owner <login>] "
                  "| build --box <box> --ref <sha> --out <vt home>/cache/box-sites/<box>/<sha>",
        "license": "MIT (LICENSE); the dashboard's own vendored parts keep theirs (dashboard/viewer/vendor/*/)",
        "files": files}, indent=1) + "\n", encoding="utf-8")
    print(f"vendored blackbox-agent {version} @ {commit[:7]} ({len(files)} files) into {TARGET.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
