#!/usr/bin/env python3
"""Vendor Zach's Obsidian-parity markdown viewer into vibetracks/home/static/vendor/like-obsidian/, pinned by commit and sha256:

    python3 /home/bam/vibetracks/tools/vendor_like_obsidian.py --ref lane/vt-embed

Built from a `git archive` of the commit (npm run build:embed), so the copy is that commit's, never a checkout's uncommitted edits.
VENDOR.json says which commit, and its manifest hash is the version in the page's module URLs (vibetracks/home/vendor.py), so a page
never links one build's chunk to another's. tests/test_feedback_page.py holds every file to its hash. WHY vendored whole, as data-ui
is (PEP 0013, 0023): the panel must keep working offline, and the viewer is replaced whole, never patched here.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import pathlib
import shutil
import subprocess
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
TARGET = ROOT / "vibetracks" / "home" / "static" / "vendor" / "like-obsidian"
DEFAULT_REPO = pathlib.Path("/home/bam/like_obsidian_md_viewer")


def git(repo: pathlib.Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, text=True).stdout.strip()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--repo", type=pathlib.Path, default=DEFAULT_REPO)
    parser.add_argument("--ref", default="main")
    args = parser.parse_args()
    commit = git(args.repo, "rev-parse", args.ref)
    with tempfile.TemporaryDirectory() as work_name:
        work = pathlib.Path(work_name)
        archive = subprocess.run(["git", "-C", str(args.repo), "archive", "--format=tar", commit], check=True, capture_output=True).stdout
        subprocess.run(["tar", "-x", "-C", str(work)], input=archive, check=True)
        # WHY the commit's own lockfile, not the repo checkout's node_modules: the checkout may sit on another branch whose packages
        # differ (yaml arrived with the editable Properties panel and was missing there), and the build must be the commit's alone.
        subprocess.run(["npm", "ci", "--no-audit", "--no-fund", "--ignore-scripts", "--prefer-offline"], cwd=work, check=True,
                       stdout=subprocess.DEVNULL)
        subprocess.run(["npx", "vite", "build", "--config", "embed.vite.config.js"], cwd=work, check=True, stdout=subprocess.DEVNULL)
        dist = work / "dist" / "embed"
        files = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(dist.iterdir())}
        if TARGET.exists():
            shutil.rmtree(TARGET)
        TARGET.mkdir(parents=True)
        for name in files:
            shutil.copyfile(dist / name, TARGET / name)
    manifest = json.dumps({"files": files}, indent=1, sort_keys=True) + "\n"
    (TARGET / "manifest.json").write_text(manifest, encoding="utf-8")
    (TARGET / "VENDOR.json").write_text(json.dumps({
        "repo": str(args.repo), "ref": args.ref, "commit": commit, "subject": git(args.repo, "log", "-1", "--format=%s", commit),
        "built_with": "npm run build:embed on a git archive of the commit", "manifest_sha256": hashlib.sha256(manifest.encode()).hexdigest(),
        "files": len(files), "license": "MIT (fork of kenforthewin/atomic-editor; see its LICENSE)"}, indent=1) + "\n", encoding="utf-8")
    print(f"vendored {commit[:7]} ({len(files)} files)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
