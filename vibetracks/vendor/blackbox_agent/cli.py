"""The `blackbox` command: build, serve, new and check a black-box agent box; answer its questions and review what its
agents decided (the Receipt, viewer CONTRACT §23)."""

from __future__ import annotations

import argparse
import errno
import functools
import http.server
import json
import posixpath
import re
import shutil
import signal
import sys
import tempfile
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

from blackbox_agent import __version__
from blackbox_agent.site import PKG, BoxError, build

SKILL = PKG / "skill" / "SKILL.md"
DEFAULT_PORT = 8765


def _build(a: argparse.Namespace) -> int:
    record = build(Path(a.box), Path(a.out), a.ref, handoff_local=a.handoff_local, site_cache=a.site_cache,
                   early_overview=a.early_overview)
    print(f"{a.out}: {record['box']} @ {record['ref'][:7]}; landing {record['landing']}, nav.json {record['nav']}, "
          f"overrides: {', '.join(record['overrides']) or 'none'}"
          + (f"; kept {', '.join(record['kept'])} from the committed state.json" if record["kept"] else "")
          + (f"; dropped {'; '.join(record['dropped'])}" if record["dropped"] else "")
          + (f"; carried {len(record['carried'])} picture(s) the docs show into data/files/" if record.get("carried") else ""))
    return 0


def _server(port: int | None, handler) -> http.server.ThreadingHTTPServer:
    """A server on 127.0.0.1: the port asked for; with none asked, 8765, else any free one.
    WHY (Zach hit it, 2026-11-24): many servers run on this machine, and a handoff command must work on the first click;
    only a port the user named may refuse to start, and it says which."""
    try:
        return http.server.ThreadingHTTPServer(("127.0.0.1", DEFAULT_PORT if port is None else port), handler)
    except OSError as e:
        if e.errno != errno.EADDRINUSE:
            raise
        if port is not None:
            raise BoxError(f"port {port} is in use: name another --port, or leave --port out to get a free one") from None
        return http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)


def _serve(a: argparse.Namespace) -> int:
    tmp = Path(tempfile.mkdtemp(prefix="blackbox-serve-"))
    # WHY: a plain `kill` (SIGTERM) must remove the temporary build too, as Ctrl-C does
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    try:
        out = tmp / "site"
        snapshot = {}
        handler = functools.partial(_workspace_handler(Path(a.box).expanduser().resolve(), snapshot, not a.public),
                                    directory=str(out))
        with _server(a.port, handler) as server:  # bound before the build: a busy --port fails at once
            # WHY local by default: on the author's machine every citation should open at its words (the linking ask:
            # "when I look at it locally I want it to all be fully fully linked"); --public previews what Pages shows
            record = build(Path(a.box), out, a.ref, local=not a.public, site_cache=a.site_cache)
            snapshot["ref"] = record["ref"]
            port = server.server_address[1]
            lk = record.get("links") or {}
            linked = (f"; sources: {lk['located']} of {lk['private']} private resolve, {lk['broken']} broken"
                      if lk.get("mode") == "local" else "; sources: public (labels only)" if lk else "")
            print(f"http://127.0.0.1:{port}/  {record['box']} @ {record['ref'][:7]} (dashboard: /dashboard/; "
                  f"Ctrl-C stops it)" + (f"; {DEFAULT_PORT} was busy" if a.port is None and port != DEFAULT_PORT else "")
                  + linked, flush=True)
            try:
                server.serve_forever()
            except KeyboardInterrupt:
                pass
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return 0


def _workspace_handler(box: Path, snapshot: dict, local: bool):
    from blackbox_agent import transcripts, workspace_files

    class Handler(http.server.SimpleHTTPRequestHandler):
        def do_GET(self):
            if not self._workspace():
                super().do_GET()

        def do_HEAD(self):
            if not self._workspace(head=True):
                super().do_HEAD()

        def _workspace(self, *, head: bool = False) -> bool:
            url = urlsplit(self.path)
            private_root = f"/{transcripts.SITE_PATH.as_posix()}"
            path = '/' + posixpath.normpath(unquote(url.path)).lstrip('/')
            private = path == private_root or path.startswith(private_root + '/')
            if not private and url.path not in (workspace_files.INDEX, workspace_files.FILE):
                return False
            hosts = {f"127.0.0.1:{self.server.server_port}", f"localhost:{self.server.server_port}"}
            host = self.headers.get("Host")
            origin = self.headers.get("Origin")
            if (not local or host not in hosts or self.headers.get("Sec-Fetch-Site") == "cross-site"
                    or (origin is not None and origin != f"http://{host}")):
                self.send_error(404)
                return True
            query = parse_qs(url.query)
            current = snapshot.get("ref")
            ref = query.get("ref", [current])
            if not current or ref != [current]:
                self.send_error(404)
                return True
            if private:
                name = path.removeprefix(private_root + '/')
                if not re.fullmatch(rf"(?:index|{transcripts.SESSION}-\d+)\.json", name):
                    self.send_error(404)
                    return True
                try:
                    body = (Path(self.directory) / transcripts.SITE_PATH / name).read_bytes()
                except OSError:
                    self.send_error(404)
                    return True
                self._json_body(body, head)
                return True
            try:
                if url.path == workspace_files.INDEX:
                    result = workspace_files.manifest(box, current)
                else:
                    path, = query.get("path", [""])
                    result = workspace_files.preview(box, current, path)
            except (ValueError, workspace_files.WorkspaceFileNotFound):
                self.send_error(404)
                return True
            except workspace_files.WorkspaceFilesError:
                self.send_error(500, "The Git snapshot could not be read.")
                return True
            self._json_body(json.dumps(result, ensure_ascii=False).encode("utf-8"), head)
            return True

        def _json_body(self, body: bytes, head: bool):
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Cross-Origin-Resource-Policy", "same-origin")
            self.end_headers()
            if not head:
                self.wfile.write(body)

    return Handler


def _new(a: argparse.Namespace) -> int:
    from blackbox_agent.box import new

    files = new(Path(a.dir), a.name, a.owner, a.repo, a.objective, a.direction, commit=not a.no_git)
    print(f"{a.dir}: {len(files)} files ({', '.join(files)})" + ("" if a.no_git else ", committed on main"))
    print("next: write OBJECTIVES.md (the objective, the gates, the ruler), then AGENTS.md's domain rules; "
          "`blackbox serve --box " + a.dir + "` shows the page")
    return 0


LINT_LISTED = 20  # per lint; `--all` lists every one


def _check(a: argparse.Namespace) -> int:
    import re

    from blackbox_agent.box import check

    problems, notes = check(Path(a.box), a.ref)
    for n in notes:
        print(f"note: {n}")
    # WHY capped per lint, with the count: a box new to the lints can have a hundred of one kind, and the first screen
    # must still show every kind of problem (and the fix for each)
    by_lint: dict[str, list[str]] = {}
    for p in problems:
        m = re.match(r"\[([a-z-]+)\] ", p)
        by_lint.setdefault(m.group(1) if m else "", []).append(p)
    for lint, found in by_lint.items():
        shown = found if a.all or not lint else found[:LINT_LISTED]
        for p in shown:
            print(f"PROBLEM: {p}")
        if len(found) > len(shown):
            print(f"PROBLEM: [{lint}] ... and {len(found) - len(shown)} more ({len(found)} in all; "
                  f"`blackbox check --all` lists every one)")
    print(f"{len(problems)} problem(s)" if problems else "the box is in the format")
    return 1 if problems else 0


def _answer(a: argparse.Namespace) -> int:
    from blackbox_agent.box import answer

    row = answer(Path(a.box), a.need, a.option, by=a.by)
    print(f"needs.jsonl: answered {row['id']} with {a.option} (by {row['answer']['by']['human']}); commit it, and the "
          "next build's Receipt shows it")
    return 0


def _review(a: argparse.Namespace) -> int:
    from blackbox_agent.box import review

    row = review(Path(a.box), a.verdict, a.ids, by=a.by)
    print(f"actions.jsonl: {a.verdict} {', '.join(row['of'])} (by {row['by']['human']}); commit it, and the next "
          "build's Receipt shows it")
    return 0


def _skill(a: argparse.Namespace) -> int:
    path = SKILL if a.name == "blackbox" else SKILL.parent / a.name / "SKILL.md"
    if a.path:
        print(path)
    else:
        sys.stdout.write(path.read_text())
    return 0


def parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        prog="blackbox",
        description="The shared half of every black-box agent repo: fold a box's git history into its page, "
                    "build the landing + dashboard, start a box, check one.")
    ap.add_argument("--version", action="version", version=f"blackbox-agent {__version__}")
    sub = ap.add_subparsers(dest="command", required=True, metavar="command")

    p = sub.add_parser("build", help="fold the box's ref into state.json and write its whole site to --out")
    p.add_argument("--box", default=".", help="the box (a git repo; default: the current directory)")
    p.add_argument("--out", required=True, help="the folder to write the site to (e.g. _site)")
    p.add_argument("--ref", default="HEAD", help="the box commit to build (default HEAD; never the working tree)")
    p.add_argument("--site-cache", action="store_true",
                   help="opt in to the site cache (a service worker: a dashboard switch asks the server for the build record only); "
                        "off by default, which removes a worker an earlier build installed (viewer CONTRACT §18.5)")
    p.add_argument("--handoff-local", action="store_true", help="include agent context and private transcripts for trusted loopback serving")
    p.add_argument("--early-overview", action="store_true", help=argparse.SUPPRESS)
    p.set_defaults(run=_build)

    p = sub.add_parser("serve", help="build the box into a temporary folder and serve it on 127.0.0.1")
    p.add_argument("--box", default=".")
    p.add_argument("--port", type=int, default=None,
                   help=f"default {DEFAULT_PORT}, or a free port when {DEFAULT_PORT} is busy; a port you name must be free "
                        "(0 picks a free one)")
    p.add_argument("--ref", default="HEAD")
    p.add_argument("--public", action="store_true",
                   help="serve the public build (private sources as labels), as GitHub Pages shows it")
    p.add_argument("--site-cache", action="store_true",
                   help="opt in to the site cache (a service worker: a dashboard switch asks the server for the build record only); "
                        "off by default, which removes a worker an earlier build installed (viewer CONTRACT §18.5)")
    p.set_defaults(run=_serve)

    p = sub.add_parser("new", help="write a box skeleton (the stock files, an empty ledger) into a new folder")
    p.add_argument("dir")
    p.add_argument("--name", help="the box's display name (default: from the folder's name)")
    p.add_argument("--owner", help="its GitHub owner, for the README's live-page line")
    p.add_argument("--repo", help="its GitHub repo name (default: the folder's name)")
    p.add_argument("--objective", default="score", help="the one number the box optimizes (default: score)")
    p.add_argument("--direction", choices=["lower", "higher"], default="lower")
    p.add_argument("--no-git", action="store_true", help="do not git init and commit the skeleton")
    p.set_defaults(run=_new)

    p = sub.add_parser("check", help="is the box in the format (every named file is a link, every relative link lands, "
                                     "the required paths exist), does its site build, what does the package replace")
    p.add_argument("--box", default=".")
    p.add_argument("--ref", default="HEAD")
    p.add_argument("--all", action="store_true", help=f"list every lint finding (default: the first {LINT_LISTED} of each)")
    p.set_defaults(run=_check)

    p = sub.add_parser("answer", help="answer one of the box's questions: append his answer line to needs.jsonl "
                                      "(the command the Receipt's Copy button shows)")
    p.add_argument("need", help="the question's id (needs.jsonl)")
    p.add_argument("option", help="the option's id")
    p.add_argument("--box", default=".")
    p.add_argument("--by", help="who answers (default: the box's git user.name)")
    p.set_defaults(run=_answer)

    p = sub.add_parser("review", help="confirm or undo lines an agent decided for you: append a review row to "
                                      "actions.jsonl (the Receipt's All look right / Undo)")
    p.add_argument("verdict", choices=["confirmed", "undone"])
    p.add_argument("ids", nargs="+", help="the decided lines' ids (the Receipt lists them)")
    p.add_argument("--box", default=".")
    p.add_argument("--by", help="who reviews (default: the box's git user.name)")
    p.set_defaults(run=_review)

    p = sub.add_parser("skill", help="print the blackbox loop (the skill: read, propose, evaluate, rebuild, commit)")
    p.add_argument("name", nargs="?", default="blackbox", choices=["blackbox", "landing-page"])
    p.add_argument("--path", action="store_true", help="print the SKILL.md path instead (to link it as a skill)")
    p.set_defaults(run=_skill)
    return ap


def main(argv: list[str] | None = None) -> int:
    a = parser().parse_args(argv)
    try:
        return a.run(a)
    except BoxError as e:
        print(f"blackbox {a.command}: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
