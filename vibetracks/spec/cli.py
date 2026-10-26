"""``python3 -m vibetracks spec ...``: run the checks, print the gaps, dump the tree (docs/peps/0007).

    python3 -m vibetracks spec run  [--suite python|storybook|browser|all ...] [--target lane|preview|<url>]
                                    [--mode headless|debug]
    python3 -m vibetracks spec gaps [-v] [--json]
    python3 -m vibetracks spec tree [--write]       (--write: <results>/tree.json, the file the bundle refs: the
                                                     release checkout's spec, whatever --checkout says)
    python3 -m vibetracks spec brief VT-012
    vt spec run bernini3d [--checkout <path>] [--space <name|path>]
    vt spec backfill bernini3d [--commits N]       (docs/peps/0012 §2.3: each suite at each first-parent commit of the
                                                     history window with no release run, oldest first, each in a
                                                     throwaway worktree under ~/.cache/vibetracks/backfill/)

The track is ``vt spec run <id>`` (or ``--track <id>``): its note is found in this host's spaces (config.toml, writer
copies; ``--space`` names one), and its suites run in the checkout ``vibe-spec.repo`` maps to in ``[repos]``, or in
``--checkout`` (a lane worktree of that repo). A track no space holds, or ``--workspace`` /
``$VIBETRACKS_WORKSPACE``, reads the pre-0011 workspace (default: this checkout's ``workspace/``); ``--note <path>``
names a note directly. With no track, the one track in the workspace whose note declares ``vibe-spec``.
"""

from __future__ import annotations

import argparse
import json
import os
import signal
import subprocess
import sys
from pathlib import Path

from ..errors import VibeTracksError
from . import registry
from .api import PROCESS_ENV, label, log_url, results_url, spec_notes
from .artifacts import MODES
from .brief import brief
from .config import SpecConfig, SpecError, find_note, read_spec, select
from .run import BUSY_EXIT, CANCEL_EXIT, CONTROL, Busy, check_url, run_backfill, run_spec
from .tree import build_tree, format_gaps, gaps, write_tree


def add_parser(commands: argparse._SubParsersAction) -> None:
    spec = commands.add_parser("spec", help="Run a track's checks and show its computed feature tree (docs/peps/0007)")
    verbs = spec.add_subparsers(dest="spec_command", required=True)
    for name, text in (("run", "Run suites headless and write the results (a vt-kpi/1 producer)"),
                       ("gaps", "Features with no checks, unlinked checks, done features without a green"),
                       ("tree", "Print the feature tree (vt-spec-tree/1) as JSON"),
                       ("brief", "One feature's words, tests with purposes and last results, open bugs, and PEPs"),
                       ("backfill", "Run the suites at each first-parent commit of the history window that has no "
                                    "release run (docs/peps/0012)")):
        verb = verbs.add_parser(name, help=text)
        if name == "brief":
            verb.add_argument("feature", help="A feature id, such as VT-012")
        else:
            verb.add_argument("track_id", nargs="?", metavar="track", help="Track id (same as --track)")
        verb.add_argument("--track", help="Track id (default: the one track declaring vibe-spec)")
        verb.add_argument("--note", help="The track note itself, instead of --track")
        verb.add_argument("--space", help="The space to find the track in (a name from config.toml, or a path)")
        verb.add_argument("--checkout", help="Run in this checkout of vibe-spec.repo (a lane worktree) instead of "
                          "the one [repos] maps")
        verb.add_argument("--workspace", help="A pre-0011 workspace (default: $VIBETRACKS_WORKSPACE, else "
                          "<checkout>/workspace)")
        if name == "run":
            verb.add_argument("--suite", nargs="+", default=["all"], help="Suite ids from the note's vibe-spec, or all")
            verb.add_argument("--target", default="lane",
                              help="lane (vt serve from this checkout over the fixture bundle, for the .py browser "
                                   "harnesses), preview, or a loopback URL")
            verb.add_argument("--mode", default="headless", choices=MODES,
                              help="headless (the results), or debug: also screenshots, video and traces per test")
        if name == "backfill":
            verb.add_argument("--commits", type=int, default=None, metavar="N",
                              help="The newest N first-parent commits of the release branch (default: the history "
                                   "window, 30)")
            verb.add_argument("--target", default="lane",
                              help="As for run: lane, preview, or a loopback URL (the .py browser harnesses)")
        if name == "gaps":
            verb.add_argument("-v", "--verbose", action="store_true", help="List every unlinked check")
            verb.add_argument("--json", action="store_true")
        if name == "tree":
            verb.add_argument("--write", action="store_true",
                              help="Write <results>/tree.json (what the bundle refs; only when its bytes change) "
                                   "instead of printing the tree: the release checkout's spec at the release "
                                   "branch's tip, whatever --checkout says")


def _workspace(value: str | None) -> Path:
    if value:
        return Path(value).expanduser().resolve()
    if os.environ.get("VIBETRACKS_WORKSPACE"):
        return Path(os.environ["VIBETRACKS_WORKSPACE"]).resolve()
    try:
        top = subprocess.run(["git", "rev-parse", "--show-toplevel"], capture_output=True, text=True, check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        top = str(Path.cwd())
    return Path(top) / "workspace"


def resolve(args: argparse.Namespace) -> SpecConfig:
    track = getattr(args, "track_id", None) or args.track
    if getattr(args, "track_id", None) and args.track and args.track_id != args.track:
        raise VibeTracksError(f"two tracks named: {args.track_id} and --track {args.track}")
    args.track = track
    checkout = getattr(args, "checkout", None)
    if args.note:
        config = read_spec(args.note, args.track, checkout=checkout)
        if config is None:
            raise VibeTracksError(f"{args.note} declares no vibe-spec")
        return config
    legacy = bool(args.workspace or os.environ.get("VIBETRACKS_WORKSPACE"))
    if args.track and not legacy:
        # PEP 0011 §2.1: the note is found in this host's spaces; its suites run where vibe-spec.repo maps
        note = find_note(args.track, getattr(args, "space", None))
        if note is not None:
            config = read_spec(note, args.track, checkout=checkout)
            if config is None:
                raise VibeTracksError(f"track {args.track} ({note}) declares no vibe-spec")
            return config
        if getattr(args, "space", None):
            raise VibeTracksError(f"no track {args.track!r} in space {args.space}")
    notes = spec_notes(_workspace(args.workspace))
    if args.track:
        if args.track not in notes:
            raise VibeTracksError(f"no track {args.track!r} declaring vibe-spec in {_workspace(args.workspace)}"
                                  + (f" (these do: {', '.join(notes)})" if notes else ""))
        note = notes[args.track]
    elif len(notes) == 1:
        note = next(iter(notes.values()))
    else:
        raise VibeTracksError(f"pass --track: {len(notes)} tracks declare vibe-spec in {_workspace(args.workspace)}"
                              + (f" ({', '.join(notes)})" if notes else ""))
    config = read_spec(note, checkout=checkout)
    assert config is not None
    return config


def _process(config: SpecConfig, suites: list[str], target: str, mode: str):
    """This run as a process in the registry (docs/peps/0007, "Processes"): ``(say, finish(state, exit_code, note))``.

    Started by the backend (``POST /spec-run``), the record exists (``$VT_PROCESS_ID``) and stdout is its combined log;
    from a terminal, a record is written here with ``cancel: null`` (this backend did not start it) and the combined log
    is ``logs/<process id>.txt`` beside the terminal's own output. SIGTERM stops the run either way."""

    signal.signal(signal.SIGTERM, lambda _signum, _frame: CONTROL.stop.set())
    process_id = os.environ.get(PROCESS_ENV)
    if process_id and registry.read(process_id) is not None:
        CONTROL.process_id = process_id
        CONTROL.mirror = sys.stdout.buffer
        registry.update(process_id, state="running", pid=os.getpid())
        return (lambda text: print(text, flush=True)), _finisher(process_id)
    process_id = registry.new_id()
    log = config.out / "logs" / f"{process_id}.txt"
    log.parent.mkdir(parents=True, exist_ok=True)
    sink = open(log, "ab")
    registry.create({
        "id": process_id, "kind": "spec-run", "label": label(config, suites, mode), "track": config.track,
        "state": "running", "started_at": registry.now_iso(), "ended_at": None, "pid": os.getpid(), "origin": "terminal",
        "suites": suites, "target": target, "mode": mode, "log": str(log.relative_to(config.out.parent)),
        "log_url": log_url(config.track, process_id), "results_url": results_url(config.track, process_id),
        "cancel": None})
    CONTROL.process_id = process_id
    CONTROL.mirror = sink

    def say(text: str) -> None:
        print(text, flush=True)
        sink.write((text + "\n").encode("utf-8"))
        sink.flush()

    finish = _finisher(process_id)

    def done(state: str, code: int | None, note: str | None) -> None:
        finish(state, code, note)
        sink.close()

    return say, done


def _finisher(process_id: str):
    def finish(state: str, code: int | None, note: str | None) -> None:
        CONTROL.note(state=state, ended_at=registry.now_iso(), exit_code=code, child_pid=None, cancel=None,
                     **({"note": note} if note else {}))
    return finish


def run(args: argparse.Namespace) -> None:
    try:
        config = resolve(args)
    except SpecError as error:
        raise VibeTracksError(str(error)) from error
    if args.spec_command == "run":
        try:
            suites = select(config, args.suite)
            if args.target not in ("lane", "preview"):
                check_url(args.target)
        except (SpecError, ValueError) as error:
            raise VibeTracksError(str(error)) from error
        print(f"{config.track}: {', '.join(suites)} · target {args.target} · mode {args.mode} · results {config.out}",
              flush=True)
        print(f"checkout {config.root}" + (f" ({config.repo}, release branch {config.branch or 'none'})"
                                           if config.repo else ""), flush=True)
        say, finish = _process(config, suites, args.target, args.mode)
        try:
            done = run_spec(config, suites, args.target, say=say, mode=args.mode)
        except Busy as error:
            finish("failed", BUSY_EXIT, str(error))
            print(f"vibetracks: {error}", file=sys.stderr)
            raise SystemExit(BUSY_EXIT) from error
        except BaseException as error:
            finish("cancelled" if CONTROL.cancelled else "failed", None, f"{type(error).__name__}: {error}")
            raise
        print(done["head_line"])
        failed = sum(int((row.get("metrics") or {}).get("failed") or 0) for row in done["rows"])
        problems = [row["problem"] for row in done["rows"] if row.get("problem")]
        print(f"{done['invocation']}: {len(done['rows'])} suite run(s), {failed} failing check(s)"
              + (f"; problems: {'; '.join(problems)}" if problems else ""), flush=True)
        if done["cancelled"]:
            finish("cancelled", CANCEL_EXIT, None)
            raise SystemExit(CANCEL_EXIT)
        finish("failed" if failed or problems else "passed", 0, None)
        return
    if args.spec_command == "backfill":
        try:
            if args.commits is not None and args.commits < 1:
                raise ValueError("--commits takes a positive number")
            if args.target not in ("lane", "preview"):
                check_url(args.target)
        except ValueError as error:
            raise VibeTracksError(str(error)) from error
        print(f"{config.track}: backfill · results {config.out}", flush=True)
        print(f"checkout {config.root}" + (f" ({config.repo}, release branch {config.branch or 'none'})"
                                           if config.repo else ""), flush=True)
        say, finish = _process(config, list(config.suites), args.target, "headless")
        try:
            done = run_backfill(config, args.commits, args.target, say=say)
        except SpecError as error:
            finish("failed", 1, str(error))
            raise VibeTracksError(str(error)) from error
        except BaseException as error:
            finish("cancelled" if CONTROL.cancelled else "failed", None, f"{type(error).__name__}: {error}")
            raise
        failed = sum(int((row.get("metrics") or {}).get("failed") or 0) for row in done["rows"])
        print(f"backfill: {len(done['rows'])} suite run(s) at {len({r['facets']['sha'] for r in done['rows']})} "
              f"commit(s), {failed} failing check(s)", flush=True)
        if done["stopped"]:
            finish("failed", BUSY_EXIT, done["stopped"])
            print(f"vibetracks: {done['stopped']}", file=sys.stderr)
            raise SystemExit(BUSY_EXIT)
        if done["cancelled"]:
            finish("cancelled", CANCEL_EXIT, None)
            raise SystemExit(CANCEL_EXIT)
        finish("failed" if failed else "passed", 0, None)
        return
    if args.spec_command == "tree" and args.write:
        try:
            path, written, source = write_tree(config)
        except SpecError as error:
            raise VibeTracksError(f"feature tree not written: {error}") from error
        print(f"{path}: {'written' if written else 'unchanged'} ({source})")
        return
    tree = build_tree(config)
    if args.spec_command == "brief":
        try:
            print(brief(config, args.feature.strip().upper(), tree))
        except LookupError as error:
            raise VibeTracksError(str(error)) from error
    elif args.spec_command == "tree":
        print(json.dumps(tree, ensure_ascii=False, indent=1))
    elif args.json:
        print(json.dumps(gaps(tree), ensure_ascii=False, indent=1))
    else:
        print(format_gaps(tree, verbose=args.verbose))


__all__ = ["add_parser", "resolve", "run"]
