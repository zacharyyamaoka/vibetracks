#!/usr/bin/env python3
"""Vendor data-ui (/home/bam/data-ui) into vibetracks/home/static/vendor/data-ui/, pinned by commit and sha256:

    python3 /home/bam/vibetracks/tools/vendor_data_ui.py                       # data-ui's main
    python3 /home/bam/vibetracks/tools/vendor_data_ui.py --ref lane/dashboards-land

- **What it copies:** data-ui's `npm run build` output (dist/), built from a `git archive` of the commit in a temporary
  folder (data-ui's own node_modules linked in), so the copy is that commit's, never a checkout's uncommitted edits.
  Every file of dist/manifest.json except source maps (`*.map`) and the map view's bundles (`views/map.js`,
  `views/maplibre-gl-worker.mjs`: 1.9 MB no Vibe Tracks screen asks for yet; a `.base` that names `type: map` fails
  the contract test until they are vendored with `--with-map`).
- **What it records:** VENDOR.json beside the files: the repo, the ref asked for, the commit, its date and subject,
  whether that commit is on data-ui's main (`on_main`), the manifest's sha256 and what was left out.
  tests/test_dataui_contract.py holds every vendored file to the manifest's sha256 and the manifest to VENDOR.json's,
  so an edit in place fails the gate.
- **Where it is served:** vt serve's `/vendor` mount (vibetracks/home/vendor.py) keeps dist's folder layout, so
  data-ui.js finds views/<type>.js beside itself.

WHY vendored and re-copied, never edited (data-ui docs/peps/0001 §8, and Zach 2026-10-26: "data-ui will continue to
update… the dataset and .base should be fairly fixed"): Vibe Tracks' contract with data-ui is its datasets and .base
files (docs/peps/0013); the kit underneath is replaced whole. To update: run this again, then the gate (pytest's
tests/test_dataui_contract.py and the browser check tests/browser/track_kpis_dataui.mjs). If the gate goes red,
data-ui changed the meaning of a key Vibe Tracks relies on: file it as a data-ui request, never patch the copy.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import pathlib
import shutil
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
TARGET = ROOT / "vibetracks" / "home" / "static" / "vendor" / "data-ui"
DEFAULT_REPO = pathlib.Path("/home/bam/data-ui")
MAP_FILES = {"views/map.js", "views/maplibre-gl-worker.mjs"}


def git(repo: pathlib.Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, text=True).stdout.strip()


def sha256(path: pathlib.Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def build(repo: pathlib.Path, commit: str, work: pathlib.Path) -> pathlib.Path:
    """data-ui's dist/ for `commit`, built in `work` from a git archive of it."""
    archive = subprocess.run(["git", "-C", str(repo), "archive", "--format=tar", commit], check=True, capture_output=True).stdout
    subprocess.run(["tar", "-x", "-C", str(work)], input=archive, check=True)
    (work / "node_modules").symlink_to(repo / "node_modules", target_is_directory=True)
    subprocess.run(["node", "build.mjs"], cwd=work, check=True, stdout=subprocess.DEVNULL)
    return work / "dist"


def vendor(dist: pathlib.Path, target: pathlib.Path, with_map: bool) -> tuple[list[str], dict[str, str]]:
    manifest = json.loads((dist / "manifest.json").read_text(encoding="utf-8"))
    skipped = {"*.map": "source maps: only a debugger asks for them",
               "site/": "data-ui's own docs site and gallery (not in the manifest)"}
    if not with_map:
        skipped.update({name: "the map view: no Vibe Tracks screen uses it yet (--with-map vendors it)" for name in sorted(MAP_FILES)})
    kept = [name for name in sorted(manifest["files"]) if not name.endswith(".map") and (with_map or name not in MAP_FILES)]
    for name in kept:
        if sha256(dist / name) != manifest["files"][name]["sha256"]:
            raise SystemExit(f"vendor data-ui: {name} does not match its manifest sha256")
    if target.exists():
        shutil.rmtree(target)
    for name in kept + ["manifest.json"]:
        (target / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(dist / name, target / name)
    return kept, skipped


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--repo", type=pathlib.Path, default=DEFAULT_REPO)
    parser.add_argument("--ref", default="main", help="the data-ui commit or branch to vendor (default main)")
    parser.add_argument("--with-map", action="store_true", help="also vendor the map view's bundles")
    args = parser.parse_args(argv)
    repo = args.repo.resolve()
    commit = git(repo, "rev-parse", "--verify", f"{args.ref}^{{commit}}")
    on_main = subprocess.run(["git", "-C", str(repo), "merge-base", "--is-ancestor", commit, "main"]).returncode == 0
    with tempfile.TemporaryDirectory(prefix="data-ui-") as work:
        dist = build(repo, commit, pathlib.Path(work))
        kept, skipped = vendor(dist, TARGET, args.with_map)
    record = {
        "repo": str(repo), "ref": args.ref, "commit": commit, "on_main": on_main,
        "commit_date": git(repo, "show", "-s", "--format=%cI", commit),
        "subject": git(repo, "show", "-s", "--format=%s", commit),
        "built_with": "node build.mjs (data-ui's npm run build) on a git archive of the commit",
        "manifest_sha256": sha256(TARGET / "manifest.json"), "files": len(kept), "skipped": skipped,
    }
    (TARGET / "VENDOR.json").write_text(json.dumps(record, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    total = sum((TARGET / name).stat().st_size for name in kept)
    where = "on data-ui main" if on_main else f"NOT on data-ui main yet (ref {args.ref})"
    print(f"vendored data-ui {commit[:7]} {where}: {len(kept)} files, {total / 1e6:.2f} MB -> {TARGET.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
