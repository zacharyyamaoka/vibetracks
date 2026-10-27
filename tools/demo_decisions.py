#!/usr/bin/env python3
"""The Decisions tab on this checkout's own PEPs (docs/peps/0014), in a scratch machine that never touches yours:

    python3 /home/bam/vibetracks-decisions/tools/demo_decisions.py --port 4391

Rebuilds ``~/.cache/vibetracks/demo-decisions/`` from nothing on every run (idempotent): a scratch HOME (its own
``~/.folder-sync/host.json``) and VT_HOME (its own config.toml, spool and bundle), one space ``demo`` with one track,
``vibetracks``, whose ``vibe-decisions`` is this checkout's ``docs/peps`` through ``[repos]`` (set with ``vt set`` on
the writer host, as a person would), and two ``vt remember`` lines that build on the records. Then ``vt state --out
<scratch>/bundle`` and ``vt serve --bundle <scratch>/bundle --no-tick --port N`` in the foreground (Ctrl-C stops it).

WHY a scratch HOME and VT_HOME, and every agent variable dropped: ``config_dir()`` is ``$VT_HOME`` (else
``~/.vibetracks``) and the machine id is ``~/.folder-sync/host.json``, so nothing here reads or writes Zach's config,
spaces, spool or owner bundle; and ``vt set`` of a key that points at files is a person's verb, refused inside an agent
session (PEP 0011 §2.5). WHY ``--no-tick``: a demo shows what it computed once; it never ingests or applies.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
SCRATCH = Path.home() / ".cache" / "vibetracks" / "demo-decisions"
PERSON = "demo@example.com"
REPO_ID = "local/vibetracks"
#: What a person or an agent said on the track while building the tab (real-looking, written by this demo).
MEMORY = [
    ("decision", "An edge exists only where a record's header states it: Builds on, Amends, Supersedes or Superseded by",
     ["--why", "Zach's rule: never invent a relationship; 0013 names data-ui's PEP 0004, not ours",
      "--builds-on", "vibetracks:0014", "--builds-on", "vibetracks:0013"]),
    ("dead_end", "Taking every four-digit number in a relation line as an edge: dates and other repos' PEPs became edges",
     ["--why", "the oracle counts 23 declared edges; the naive reader found more"]),
]


def env_for(home: Path) -> dict[str, str]:
    drop = ("CLAUDE", "CODEX", "VT_", "VIBETRACKS_", "AI_AGENT", "SPS_")
    env = {k: v for k, v in os.environ.items() if not k.startswith(drop)}
    env.update({"HOME": str(home), "USERPROFILE": str(home), "VT_HOME": str(home / ".vibetracks"),
                "TMPDIR": str(home / "tmp"), "PYTHONPATH": str(REPO), "PYTHONDONTWRITEBYTECODE": "1"})
    return env


def vt(env: dict[str, str], *args: str) -> str:
    done = subprocess.run([sys.executable, "-c", "import sys; from vibetracks.cli import vt_main; sys.argv[0] = 'vt'; "
                           "vt_main()", *args], env=env, cwd=str(REPO), capture_output=True, text=True)
    if done.returncode != 0:
        raise SystemExit(f"demo: vt {' '.join(args)} exited {done.returncode}\n{done.stdout}{done.stderr}")
    return done.stdout


def build(scratch: Path) -> tuple[dict[str, str], Path]:
    """The scratch machine, from nothing; returns its env and its bundle folder."""

    if scratch.exists():
        shutil.rmtree(scratch)
    home = scratch / "home"
    (home / "tmp").mkdir(parents=True)
    env = env_for(home)
    space = scratch / "space"
    vt(env, "init", "--person", PERSON, "--home", "demo", "--home-path", str(space), "--no-scan")
    config = home / ".vibetracks" / "config.toml"
    config.write_text(config.read_text(encoding="utf-8") + f'\n[repos]\n"{REPO_ID}" = {json.dumps(str(REPO))}\n',
                      encoding="utf-8")
    vt(env, "new", "demo", "vibetracks", "--title", "Vibe Tracks", "--goal", "See every decision and what it builds on")
    vt(env, "set", "vibetracks", "vibe-decisions", f"{{repo: {REPO_ID}, path: docs/peps}}")
    first = None
    for kind, text, extra in MEMORY:
        if first and kind == "dead_end":
            extra = [*extra, "--builds-on", first]
        said = json.loads(vt(env, "remember", "vibetracks", kind, text, *extra, "--json"))
        first = first or said["id"]
    vt(env, "ingest", "--once", "--no-adapters")
    bundle = scratch / "bundle"
    vt(env, "state", "--out", str(bundle))
    return env, bundle


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--port", type=int, default=4391, help="a free port in 4390-4393 (a lane's range)")
    parser.add_argument("--scratch", type=Path, default=SCRATCH, help=f"the scratch folder (default {SCRATCH})")
    parser.add_argument("--build-only", action="store_true", help="build the scratch machine and its bundle, then stop")
    args = parser.parse_args(argv)
    env, bundle = build(args.scratch)
    doc = json.loads((bundle / "tracks" / "vibetracks.json").read_text(encoding="utf-8"))
    print(f"demo: {len(doc.get('decisions', []))} records, {len(doc.get('memory', []))} memory lines -> {bundle}")
    for problem in doc.get("problems", []):
        print(f"demo: problem: {problem}")
    if args.build_only:
        return 0
    print(f"demo: http://127.0.0.1:{args.port}/#/track/vibetracks?tab=decisions", flush=True)
    serve = [sys.executable, "-c", "import sys; from vibetracks.cli import vt_main; sys.argv[0] = 'vt'; vt_main()",
             "serve", "--bundle", str(bundle), "--no-tick", "--port", str(args.port)]
    os.execve(sys.executable, serve, env)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
