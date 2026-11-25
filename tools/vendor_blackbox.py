#!/usr/bin/env python3
"""Vendor blackbox_agent's `blackbox new` (the starter box) into vibetracks/vendor/blackbox_agent/, pinned by commit:

    python3 /home/bam/vibetracks/tools/vendor_blackbox.py --ref HEAD

Copied from a `git archive` of the commit, so the copy is that commit's, never a checkout's uncommitted edits: the
package modules `blackbox new` runs (cli, box, site, lint), its scaffold/ (the stock files of a box) and the three
template/ files it fills (the README's live-page line, its test, the site bar). Nothing is edited: `vt new` runs the
copy as `blackbox new` itself (core/boxes.py, `starter()`), and tests/test_boxes_new.py holds every file to its sha256
in VENDOR.json. WHY vendored (PEP 0026): `vt new` must work offline and in the acceptance stage, which has no network
and no `blackbox` on PATH, so `uvx --from git+…@v0 blackbox new` cannot run there; an installed `blackbox` that is
newer than this copy is used instead (the newest at use time). Re-run this when blackbox_agent releases.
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
DEFAULT_REPO = pathlib.Path.home() / "blackbox_agent"
PACKAGE = "package/src/blackbox_agent"
#: package/src/blackbox_agent/<these> -> <these>: the modules `blackbox new` imports, and its data
MODULES = ("__init__.py", "__main__.py", "cli.py", "box.py", "site.py", "lint.py")
#: template/<these> -> template/<these>: the files box.new() reads from the stock template
TEMPLATE = ("README.header.md", "site/nav.json", "tests/test_readme_landing_link.py")
LICENSE = "package/LICENSE"


def git(repo: pathlib.Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, text=True).stdout.strip()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--repo", type=pathlib.Path, default=DEFAULT_REPO)
    parser.add_argument("--ref", default="HEAD")
    args = parser.parse_args()
    repo = args.repo.expanduser()
    commit = git(repo, "rev-parse", f"{args.ref}^{{commit}}")
    sources = {f"{PACKAGE}/{m}": m for m in MODULES}
    sources.update({f"template/{t}": f"template/{t}" for t in TEMPLATE})
    sources[LICENSE] = "LICENSE"
    scaffold = [p for p in git(repo, "ls-tree", "-r", "--name-only", commit, f"{PACKAGE}/scaffold").splitlines() if p]
    sources.update({p: p[len(PACKAGE) + 1:] for p in scaffold if "__pycache__" not in p})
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
    (TARGET / "VENDOR.json").write_text(json.dumps({
        "package": "blackbox-agent", "version": version, "repo": "~/blackbox_agent (the blackbox_agent lab)",
        "released_as": "uvx --from git+https://github.com/zacharyyamaoka/blackbox_agent@v0 blackbox",
        "commit": commit, "commit_date": git(repo, "show", "-s", "--format=%cI", commit),
        "subject": git(repo, "log", "-1", "--format=%s", commit),
        "copied": {"modules": f"{PACKAGE}/{{{','.join(MODULES)}}}", "scaffold": f"{PACKAGE}/scaffold/",
                   "template": [f"template/{t}" for t in TEMPLATE], "license": LICENSE},
        "skipped": {"dashboard/, fold/, skill/": "`blackbox new` never reads them (the site build does)",
                    "template/ (the rest)": "box.new() reads only the three files above"},
        "run_as": "python3 -I -B -c '…from blackbox_agent.cli import main…' new <dir> --name <title> [--owner <login>]",
        "license": "MIT (LICENSE)", "files": files}, indent=1) + "\n", encoding="utf-8")
    print(f"vendored blackbox-agent {version} @ {commit[:7]} ({len(files)} files) into {TARGET.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
