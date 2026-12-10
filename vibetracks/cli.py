"""Command line interface: two console scripts over one dispatcher (PEP 0011 §7, §8).

`vt` (vt_main) runs PEP 0011's verbs and only those; `vt` alone lists them. `vibetracks` (vibetracks_main, and
`python -m vibetracks`) runs the same verbs, plus the Aug 25 panel's by name (`serve <descriptor>`, `init`, `new`,
`status`, `comment`, `inspect`, `track`, `agent`) until close-out removes the panel (CORE-BUILD-PLAN 3.3, N3).
Neither has a default command any more. `spec` runs a track's checks and reads its computed feature tree
(docs/peps/0007). The agent's protocol is `vt brief <track>` (PEP 0011 §5).
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

from .edits import append_feature_comment, create_feature, update_feature_status
from .errors import VibeTracksError
from .project import TrackProject, load_project
from .scaffold import find_descriptors, init_project
from .server import probe_panel, serve
from .tracks import lane_table

SUBCOMMANDS = {"serve", "init", "new", "status", "comment", "inspect", "track", "agent", "spec"}


def discover_descriptor(start: Path) -> Path:
    """Find the nearest project descriptor: here, in ancestors, then one level down."""
    for folder in [start, *start.parents]:
        candidates = find_descriptors(folder)
        if len(candidates) == 1:
            return candidates[0]
        if len(candidates) > 1:
            names = ", ".join(path.name for path in candidates)
            raise VibeTracksError(f"Several descriptors in {folder}; pass one explicitly ({names})")
        if (folder / ".git").exists():
            break  # never walk past a repository boundary — including the start folder's own
    nested = sorted(
        candidate
        for child in start.iterdir()
        if child.is_dir() and not child.name.startswith(".")
        for candidate in find_descriptors(child)
    ) if start.is_dir() else []
    if len(nested) == 1:
        return nested[0]
    raise VibeTracksError(
        "No .vibetrack or .base descriptor found here, above, or one level down. "
        "Run `vibetracks init` to create one, or pass a descriptor path."
    )


def _resolve_descriptor(value: str | None) -> Path:
    if value:
        return Path(value).expanduser().resolve()
    return discover_descriptor(Path.cwd()).resolve()


def _current_revision(descriptor: Path, feature_id: str) -> str:
    item = load_project(descriptor).item_by_id(feature_id)
    if item is None:
        raise VibeTracksError(f"Unknown feature: {feature_id}")
    return item.revision


def _print_inspect(project: TrackProject, as_json: bool) -> None:
    if as_json:
        print(json.dumps(project.to_dict(), ensure_ascii=False, indent=2))
        return
    counts: dict[str, int] = {}
    for item in project.items:
        counts[item.status] = counts.get(item.status, 0) + 1
    print(f"{project.title} · {len(project.items)} features · revision {project.revision}")
    print(f"source: {project.source}")
    print("statuses: " + ", ".join(f"{key}={value}" for key, value in counts.items()))
    unresolved = [(item.id, token) for item in project.items for token in item.unresolved_dependencies]
    if unresolved:
        print("unresolved dependencies: " + ", ".join(f"{fid}→{token}" for fid, token in unresolved))


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="vibetracks",
        description="File-first feature tracking: Markdown notes rendered as Graph, Kanban, and Focus.",
    )
    commands = parser.add_subparsers(dest="command", required=True)

    serve_parser = commands.add_parser("serve", help="Serve the browser panel (default)")
    serve_parser.add_argument("descriptor", nargs="?", help="A .base or .vibetrack descriptor")
    serve_parser.add_argument("--host", default="127.0.0.1")
    serve_parser.add_argument("--port", type=int, default=None, help="Port (default 8777, walks forward if busy)")
    serve_parser.add_argument("--open-browser", action="store_true")
    serve_parser.add_argument("--inspect", action="store_true", help=argparse.SUPPRESS)

    init_parser = commands.add_parser("init", help="Scaffold a track in a folder")
    init_parser.add_argument("path", nargs="?", default=".", help="Target folder (default: here)")
    init_parser.add_argument("--title", help="Project title (default: folder name)")
    init_parser.add_argument("--base", action="store_true", help="Force a .base descriptor")
    init_parser.add_argument("--vibetrack", action="store_true", help="Force a .vibetrack descriptor")

    new_parser = commands.add_parser("new", help="Create a feature note with the next id")
    new_parser.add_argument("title")
    new_parser.add_argument("--descriptor", help="Descriptor path (default: discovered)")
    new_parser.add_argument("--status", default="ready")
    new_parser.add_argument("--area", action="append", default=[], help="Repeatable")
    new_parser.add_argument("--depends-on", action="append", default=[], help="Repeatable; id or title")
    new_parser.add_argument("--description", default="")
    new_parser.add_argument("--priority")
    new_parser.add_argument("--body", default="", help="Markdown body below the heading")

    fence_help = (
        "Note revision (from an earlier `inspect --json`) the edit is conditioned on; "
        "omitting it fences only against changes during this command"
    )
    status_parser = commands.add_parser("status", help="Set a feature's status")
    status_parser.add_argument("feature_id")
    status_parser.add_argument("status")
    status_parser.add_argument("--descriptor")
    status_parser.add_argument("--expected-revision", help=fence_help)

    comment_parser = commands.add_parser("comment", help="Append a feedback comment to a feature note")
    comment_parser.add_argument("feature_id")
    comment_parser.add_argument("text")
    comment_parser.add_argument("--descriptor")
    comment_parser.add_argument("--author", default="🤖 Agent", help="Callout author label")
    comment_parser.add_argument("--expected-revision", help=fence_help)

    inspect_parser = commands.add_parser("inspect", help="Print a project summary")
    inspect_parser.add_argument("descriptor", nargs="?")
    inspect_parser.add_argument("--json", action="store_true", help="Full snapshot as JSON (for agents)")

    track_parser = commands.add_parser(
        "track", help="List the Aug 25 lanes (an agent's brief is `vt brief <track>`)")
    track_parser.add_argument("area", nargs="?", help="Area name: the brief moved to `vt brief <track>`")
    track_parser.add_argument("--descriptor")
    track_parser.add_argument("--panel", help="Panel URL (default: probe for a running one)")

    commands.add_parser("agent", help="Where the agent's protocol is now: `vt brief <track>`")

    from .spec.cli import add_parser as add_spec_parser  # noqa: PLC0415

    add_spec_parser(commands)
    return parser


def _run(args: argparse.Namespace) -> None:
    if args.command == "serve":
        descriptor = _resolve_descriptor(args.descriptor)
        project = load_project(descriptor)
        if args.inspect:
            _print_inspect(project, as_json=False)
            return
        serve(
            descriptor,
            host=args.host,
            port=args.port if args.port is not None else 8777,
            open_browser=args.open_browser,
            port_is_explicit=args.port is not None,
        )
    elif args.command == "init":
        use_base = True if args.base else False if args.vibetrack else None
        descriptor = init_project(args.path, title=args.title, use_base=use_base)
        print(f"Initialized {descriptor}")
        print(f"Serve it with: vibetracks serve {descriptor}")
    elif args.command == "new":
        descriptor = _resolve_descriptor(args.descriptor)
        item = create_feature(
            descriptor,
            args.title,
            status=args.status,
            areas=args.area,
            depends_on=args.depends_on,
            description=args.description,
            priority=args.priority,
            body=args.body,
        )
        print(f"{item.id} · {item.title}")
        print(f"note: {item.path}")
    elif args.command == "status":
        descriptor = _resolve_descriptor(args.descriptor)
        revision = args.expected_revision or _current_revision(descriptor, args.feature_id)
        updated = update_feature_status(descriptor, args.feature_id, args.status, revision)
        print(f"{updated.id} → {updated.status}")
    elif args.command == "comment":
        descriptor = _resolve_descriptor(args.descriptor)
        revision = args.expected_revision or _current_revision(descriptor, args.feature_id)
        append_feature_comment(descriptor, args.feature_id, args.text, revision, author=args.author)
        print(f"Comment appended to {args.feature_id}")
    elif args.command == "inspect":
        descriptor = _resolve_descriptor(args.descriptor)
        _print_inspect(load_project(descriptor), as_json=args.json)
    elif args.command == "track":
        if args.area:
            # WHY folded: one way in for every agent (PEP 0011 §5); the Aug 25 lane brief described feature-note
            # claims and mtime heartbeats that adapters now observe instead
            raise VibeTracksError(f"the per-lane brief is folded into `vt brief <track>` (PEP 0011 §5): run "
                                  f"`python3 -m vibetracks brief {args.area}` for a track of that id, or `vibetracks "
                                  "track` for the Aug 25 lanes")
        descriptor = _resolve_descriptor(args.descriptor)
        project = load_project(descriptor)
        panel = args.panel or probe_panel(descriptor)
        print(lane_table(project, panel))
    elif args.command == "agent":
        from .core.brief import AGENT_POINTER  # noqa: PLC0415

        print(AGENT_POINTER)
    elif args.command == "spec":
        from .spec.cli import run as run_spec_command  # noqa: PLC0415

        run_spec_command(args)


#: PEP 0011 §7's core verbs: each has its own parser and exit status, outside the Aug 25 parser above.
CORE_VERBS = {
    "check": ("vibetracks.core.check", "main"),
    # PEP 0011 §8: what every install line runs (`uvx vibetracks install`); core lane H.
    "install": ("vibetracks.install.installer", "main"),
    # PEP 0011 §7: `vt state` is core plumbing too (files in, the owner bundle out); core lane A.
    "state": ("vibetracks.core.state", "main"),
    "ingest": ("vibetracks.core.ingest", "main"),
    "tick": ("vibetracks.core.service", "tick_main"),
    "service": ("vibetracks.core.service", "service_main"),
    "space": ("vibetracks.core.space", "main"),
    "doctor": ("vibetracks.core.init", "doctor_main"),
    # PEP 0011 §5, §7: the record verbs (core lane F), the same for an agent and a person since §16. WHY vt brief is
    # the one way in: "the agent is the engine, Vibe Tracks is the driver, and the human sets the destination" (Zach,
    # Oct 20).
    "brief": ("vibetracks.core.brief", "main"),
    "agents-md": ("vibetracks.core.brief", "agents_md_main"),
    "apply": ("vibetracks.core.apply", "main"),
    "bind": ("vibetracks.core.records", "bind_main"),
    "claim": ("vibetracks.core.records", "claim_main"),
    # PEP 0018: a row of a track's Feedback table, the same verb the page's act/feedback is
    "feedback": ("vibetracks.core.records", "feedback_main"),
    # PEP 0025: one feedback note in a box's own feedback/, the Feedback page's Add feedback; the one write into a box
    "box-feedback": ("vibetracks.core.rollups", "main"),
    "box-work": ("vibetracks.core.box_work", "main"),
    # PEP 0019: a candidate of the track's search, declared; vt state numbers it and computes its verdict
    "iteration": ("vibetracks.core.records", "iteration_main"),
    # PEP 0023: a property's type in the vault's .obsidian/types.json, the same write as the note panel's act/property
    "property-type": ("vibetracks.core.properties", "main"),
    # PEP 0034: the release register, one note per release; the Releases page's Add release is act/release, the same write
    "release": ("vibetracks.core.release_notes", "main"),
    "remember": ("vibetracks.core.records", "remember_main"),
    "answer": ("vibetracks.core.records", "answer_main"),
    "answers": ("vibetracks.core.records", "answers_main"),
    "set": ("vibetracks.core.records", "set_main"),
    "accept": ("vibetracks.core.records", "accept_main"),
    "reject": ("vibetracks.core.records", "reject_main"),
    "ack": ("vibetracks.core.records", "ack_main"),
    # PEP 0011 §4, §7: a share's view-only export and the steps that put it online; core lane G.
    "export": ("vibetracks.core.export", "main"),
    "share": ("vibetracks.core.share", "main"),
    # Built-in sync (sync-contract §6): sign this machine in with a device code, then folder-sync follows you.
    # WHY three verbs and no account code of our own: sign-in and sessions are Better Auth's on vibetracks.dev; the
    # files are folder-sync's. The old `vt publish` (PEP 0011a, one export per share through a Simple Hosted Files link)
    # is gone: a share's export is a folder in the space, so it syncs like any other.
    "login": ("vibetracks.core.sync", "login_main"),
    "logout": ("vibetracks.core.sync", "logout_main"),
    "sync": ("vibetracks.core.sync", "main"),
    # PEP 0024: boxes are the tracks. `vt add` lists a black-box agent repo that already exists (a folder, or a git URL
    # cloned first); `vt tree` is every other verb on Vibe Tracks' own tree file. Both write <vt home>/tree.json only.
    "add": ("vibetracks.core.boxes", "add_main"),
    "tree": ("vibetracks.core.boxes", "tree_main"),
    # PEP 0027: Pause / Resume a track, one signed record on its status list in the same file (``vt pause <track>
    # [--why]``, Zach's own name for it: "pause/resume"); the Agent Activity Agent reads who paused it
    "pause": ("vibetracks.core.boxes", "pause_main"),
    "resume": ("vibetracks.core.boxes", "resume_main"),
}
#: ``vt spec <track> add|edit|defer|activate|withdraw|list`` (PEP 0019) shares ``spec`` with PEP 0007's runner verbs
#: (``vt spec run|gaps|tree|brief|backfill``): the runner's verb comes first, a spec item's track comes first.
SPEC_RUNNER_VERBS = ("run", "gaps", "tree", "brief", "backfill")
#: ``vt new <space> <id> --title …`` (PEP 0011 §7) shares its name with the Aug 25 ``vibetracks new "<title>"``, and,
#: since PEP 0026, with ``vt new "<title>" [--parent …]``, a new box. The note form is told by its own flags (``--title``
#: is required there and never a box's); the box form by being ``vt``'s, or by a flag only it has.
NOTE_NEW_FLAGS = ("--title", "--goal", "--done-when", "--target", "--priority", "--body")
BOX_NEW_FLAGS = ("--parent", "--dir", "--from", "--publish", "--public", "--json")
NEW_FLAGS = NOTE_NEW_FLAGS + BOX_NEW_FLAGS


def main(argv: list[str] | None = None, prog: str | None = None) -> None:
    arguments = list(sys.argv[1:] if argv is None else argv)
    prog = prog or Path(sys.argv[0]).stem
    if arguments[:1] == ["spec"] and len(arguments) >= 3 and arguments[1] not in SPEC_RUNNER_VERBS \
            and not arguments[1].startswith("-"):
        from .core.records import SPEC_ACTIONS, spec_main  # noqa: PLC0415

        if arguments[2] in SPEC_ACTIONS:
            raise SystemExit(spec_main(arguments[1:]))
    if arguments[:2] == ["feedback", "mine"]:
        # PEP 0020: a verb across tracks, so it takes no track; a track cannot be called mine
        from .core.mine import main as mine_main  # noqa: PLC0415

        raise SystemExit(mine_main(arguments[2:]))
    if arguments[:2] == ["feedback", "migrate"]:
        # PEP 0023: once, across tracks: the rows records hold, as notes
        from .core.feedback_migrate import main as migrate_main  # noqa: PLC0415

        raise SystemExit(migrate_main(arguments[2:]))
    if arguments[:1] and arguments[0] in CORE_VERBS:
        import importlib  # noqa: PLC0415

        module, function = CORE_VERBS[arguments[0]]
        raise SystemExit(getattr(importlib.import_module(module), function)(arguments[1:]))
    if arguments[:1] == ["init"]:
        from .core.init import INIT_FLAGS, init_main  # noqa: PLC0415

        # WHY two inits for now: `vt init` (PEP 0011) sets a machine up; `vibetracks init` without its flags is still
        # the Aug 25 scaffold, which goes with the other Aug 25 verbs at close-out (3.3, N3).
        if prog == "vt" or any(arg.split("=", 1)[0] in INIT_FLAGS for arg in arguments[1:]):
            raise SystemExit(init_main(arguments[1:]))
    flags = {arg.split("=", 1)[0] for arg in arguments[1:]}
    if arguments[:1] == ["new"] and flags & set(NOTE_NEW_FLAGS):
        from .core import records  # noqa: PLC0415

        # WHY two news for now, as with init: the Aug 25 feature note (`vibetracks new "Title" --area …`) goes with
        # the Aug 25 verbs at close-out (step 3.3); any `--title` form is PEP 0011's new track note.
        raise SystemExit(records.new_main(arguments[1:]))
    if arguments[:1] == ["new"] and (prog == "vt" or flags & set(BOX_NEW_FLAGS)):
        from .core import boxes  # noqa: PLC0415

        # PEP 0026: `vt new "<title>"` (no --title) is a new box, from blackbox_agent's starter, listed in the tree
        raise SystemExit(boxes.new_main(arguments[1:]))
    args = build_parser().parse_args(arguments)
    try:
        _run(args)
    except VibeTracksError as exc:
        raise SystemExit(f"vibetracks: {exc}") from exc


#: Verbs only the Aug 25 panel has. ``vt`` refuses them: PEP 0011 §7 is its whole surface. ``vibetracks <verb>`` still
#: runs them until the panel is tagged and removed at close-out (CORE-BUILD-PLAN 3.3, N3); ``serve``, ``init`` and
#: ``new`` are PEP 0011 verbs under ``vt``.
AUG25_ONLY = ("status", "comment", "inspect", "track", "agent")


def usage(prog: str) -> str:
    """What ``vt`` alone prints: every PEP 0011 verb this install has (CORE_VERBS grows as the core lanes land)."""

    from . import __version__  # noqa: PLC0415

    verbs = sorted({*CORE_VERBS, "serve", "init", "new", "spec"} | ({"create"} if prog == "vt" else set()))
    lines, line = [], " "
    for verb in verbs:
        if len(line) + len(verb) > 78:
            lines.append(line)
            line = " "
        line += " " + verb
    lines.append(line)
    text = [f"usage: {prog} <command> [options]    Vibe Tracks {__version__} (docs/peps/0011 §7)", "", "commands:",
            *lines, "", f"{prog} <command> --help says what a command takes. Start with `vt init`, then `vt serve`."]
    if prog != "vt":
        text += ["", f"Under the name {prog}, serve, init and new are still the Aug 25 panel's (as are "
                 f"{', '.join(AUG25_ONLY)}) until it is removed; `vt <command>` is always PEP 0011's."]
    return "\n".join(text)


def vt_main(argv: list[str] | None = None) -> None:
    """The ``vt`` console script: PEP 0011's commands, and only those (core lane H, PEP 0011 §7, §8).

    WHY no default command: ``vibetracks`` alone used to serve the Aug 25 panel of the nearest descriptor; ``vt`` alone
    lists its commands, and ``vt serve`` is the page that reads the bundle (PEP 0011 §6)."""

    arguments = list(sys.argv[1:] if argv is None else argv)
    verb = arguments[0] if arguments else None
    if verb in (None, "-h", "--help", "help"):
        print(usage("vt"))
        raise SystemExit(0 if verb else 2)
    if verb == "serve":
        from .views.serve import main as serve_main  # noqa: PLC0415

        raise SystemExit(serve_main(arguments[1:]))
    if verb == "create":
        # WHY an alias: Zach, 2026-11-25, "the agent should have access to the vt cli where it can go like vt create
        # NEW_TRACK_NAME". `vt create` is `vt new` (PEP 0026), word for word; the /vibetrack skill uses it.
        arguments[0] = verb = "new"
    if verb in AUG25_ONLY:
        raise SystemExit(f"vt: `{verb}` is the Aug 25 panel's verb, not a vt command; it still runs as "
                         f"`vibetracks {verb}` until close-out. `vt --help` lists vt's commands.")
    if verb not in CORE_VERBS and verb not in ("init", "new", "spec"):
        raise SystemExit(f"vt: no command {verb!r}. `vt --help` lists them.")
    main(arguments, prog="vt")


def vibetracks_main(argv: list[str] | None = None) -> None:
    """The ``vibetracks`` console script and ``python -m vibetracks``: the same core verbs as ``vt``, plus the Aug 25
    panel's verbs by name until close-out. WHY no default any more: ``vibetracks`` alone, or with a descriptor, used to
    serve the Aug 25 panel (core lane H removes that default); it now lists the commands, like ``vt``."""

    arguments = list(sys.argv[1:] if argv is None else argv)
    verb = arguments[0] if arguments else None
    if verb in (None, "-h", "--help", "help"):
        print(usage("vibetracks"))
        raise SystemExit(0 if verb else 2)
    if verb not in CORE_VERBS and verb not in SUBCOMMANDS:
        hint = f" To serve the Aug 25 panel from {verb}, run `vibetracks serve {verb}`." if not verb.startswith("-") \
            else ""
        raise SystemExit(f"vibetracks: no command {verb!r}.{hint} `vibetracks --help` lists the commands.")
    main(arguments, prog="vibetracks")
