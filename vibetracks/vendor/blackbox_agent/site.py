"""`blackbox build`: one box at one git ref -> its whole static site, ready for GitHub Pages.

    <out>/index.html              the stock landing (template/site/index.html), or the box's site/overrides/index.html
    <out>/nav.json                the box's own site/nav.json, else the stock one (the Black box only)
    <out>/data/state.json         the fold of the ref (bb-state/1), the box export's `playback` slice kept
    <out>/data/files/<path>       each picture a box's .md shows from outside site/, at its path in the box (the notes
                                  viewer draws a note's pictures from here, and site/ ones from the site)
    <out>/dashboard/              the dashboard: this package's viewer, never a copy in the box
    <out>/simreal/index.html      the stock Sim × Real workspace, only when the box's nav.json names it (viewer CONTRACT §21)
    <out>/overrides/<tag>.js      the box's own version of one stock component, wired in by an import map
    <out>/...                     every other file of the box's site/ at the ref (its tabs, its domain dashboards)
    <out>/blackbox-sw.js          the site cache (viewer CONTRACT §18.5): the site bar registers it, so a dashboard switch
                                  asks the server for blackbox-build.json only; its digest names the build
    <out>/blackbox-build.json     what was built from what: the package version, the ref, the overrides, the digest

The landing is an override like any component (WHY, Zach 2026-11-24 on robot_sdk_agent's hand-written page: "the landing
page is not like the stock one I designed"): the stock one always builds, and only site/overrides/index.html replaces it,
counted with the box's other overrides on the dashboard. A box's plain site/index.html is not used (`blackbox check` says
so); it was the pre-package layout, where the box owned a copy of the template's landing.

Every box file is read from git at the ref, never the working tree (WHY: the same ref builds the same site, and a
peer's in-flight files never ship). The fold runs as its own process (its plug-ins load modules by path).
"""

from __future__ import annotations

from base64 import b64encode
from concurrent.futures import ThreadPoolExecutor
import gzip
import hashlib
import html
import io
import json
import os
import posixpath
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

from blackbox_agent import __version__
from blackbox_agent import overview_stage

PKG = Path(__file__).resolve().parent
FOLD = PKG / "fold" / "fold_state.py"
DASHBOARD = PKG / "dashboard"
TEMPLATE = PKG / "template"
COMPONENTS = DASHBOARD / "viewer" / "src" / "components"
RECORD = "blackbox-build.json"
# the stock Sim × Real workspace (viewer CONTRACT §21): a box opts in with one nav.json entry, {"id": "simreal", "label":
# "Sim × Real", "group": "box", "icon": "compare", "href": "simreal/"}, and the build writes the page there
SIMREAL = "simreal"
SIMREAL_PAGE = DASHBOARD / "viewer" / "site" / "simreal" / "index.html"
LANDING = "index.html"  # site/overrides/index.html: the box's own landing, the one override that is not a component
STRAY_LANDING = ("site/index.html is not used: move it to site/overrides/index.html to replace the stock landing, "
                 "or delete it")
STATE = "site/data/state.json"
JUNIT = "site/data/junit.xml"
JUNIT_DIR = "site/data/junit"  # one junit per commit (<sha7>.xml[.gz]) for the Spec page's History; a box opts in
EXPORT_SLICES = ("playback",)  # viewer CONTRACT §4: the one slice a box's own export writes into state.json
# a junit is published under the site: pytest writes the machine's hostname, and tracebacks with home paths, into it
JUNIT_LEAK = re.compile(r"hostname=|/h[o]me/")
# the README's live-page line: https://<owner>.github.io/<repo>/ (GitHub Pages; groups 1, 2 name the box), or, for a box
# hosted on Cloudflare, "Live landing page](https://<host>/)" (no groups: the box's name comes from its remote).
# WHY the label anchors the second form: the same line links github.com/…/blackbox_agent, which is no live page.
PAGES_LINE = re.compile(r"https://([A-Za-z0-9-]+)\.github\.io/([A-Za-z0-9_.-]+)/"
                        r"|Live landing page\]\(https://[a-z0-9-]+(?:\.[a-z0-9-]+)+/\)")
# the site cache (viewer CONTRACT §18.5): the worker, copied from the dashboard to the site's root (its scope), and the
# one line of the site bar's switch the build turns on in its copy. WHY (Zach, 2026-11-25, on TTA's dashboard switcher):
# "I don't like how long it takes to switch between workspaces.. can you not like cache the result or something?"
SITE_CACHE_WORKER = "blackbox-sw.js"
SITE_CACHE_MODULE = Path("dashboard") / "viewer" / "src" / "core" / "site-cache.js"
SITE_CACHE_LINE = "export const SITE_CACHE = null;"
# WHY opt-in (0.1.19): inside Vibe Tracks the worker made a warm switch slower, median 763 ms (0.1.12) -> 1142 ms (0.1.18),
# its agent's measurement on six real boxes; so a default build turns the switch 'off' (it removes an installed worker)
IMPORTMAP = re.compile(r'(<script\b[^>]*\btype=["\']importmap["\'][^>]*>)(.*?)(</script>)', re.S | re.I)
DASHBOARD_SCRIPT = '<script type="module" src="viewer/site/dashboard.js"></script>'
DASHBOARD_BUNDLE = "viewer/site/dashboard.bundle.js"
NATIVE_BUNDLE_FILE = PKG / "native-dashboard.bundle.js"
# These are the modules externalized by viewer/tools/build_dist.mjs. The first two are static.
DASHBOARD_EXTERNALS = ("viewer/src/core/kit.js", "viewer/src/core/site-cache.js",
                       "viewer/src/scenes/vendor/three/three.bundle.js")


class BoxError(Exception):
    """A box that cannot be built as it is; the message says what to change."""


def git(repo: Path, *args: str, binary: bool = False):
    out = subprocess.run(["git", "-C", str(repo), *args], capture_output=True)
    if out.returncode != 0:
        raise BoxError(f"git {' '.join(args[:3])} in {repo.name}: {out.stderr.decode(errors='replace').strip()}")
    return out.stdout if binary else out.stdout.decode()


def need(path: Path, what: str) -> Path:
    if not path.exists():
        raise BoxError(f"{what} is missing from this blackbox_agent install ({path.name}); reinstall the package")
    return path


def identity(box: Path, sha: str) -> dict[str, str | None]:
    """The box's display name, GitHub owner and repo: from its origin remote, the CI's GITHUB_REPOSITORY, or its README's
    live-page line, in that order; the name from the README's title."""
    owner = repo = None
    run = subprocess.run(["git", "-C", str(box), "remote", "get-url", "origin"], capture_output=True, text=True)
    m = re.search(r"github\.com[:/]([^/]+)/([^/]+?)(?:\.git)?/?$", run.stdout.strip()) if run.returncode == 0 else None
    if m:
        owner, repo = m.group(1), m.group(2)
    elif "/" in os.environ.get("GITHUB_REPOSITORY", ""):
        owner, repo = os.environ["GITHUB_REPOSITORY"].split("/", 1)
    readme = subprocess.run(["git", "-C", str(box), "show", f"{sha}:README.md"], capture_output=True, text=True).stdout
    if not owner:
        line = PAGES_LINE.search(readme)
        if line:
            owner, repo = line.group(1), line.group(2)
    repo = repo or box.name
    title = next((l[2:].strip() for l in readme.splitlines() if l.startswith("# ")), None)
    return {"name": title or repo.replace("_", " ").replace("-", " ").title(), "owner": owner, "repo": repo}


def fill(text: str, values: dict, kind: str) -> str:
    """{{name}} / {{owner}} / {{repo}} filled, escaped for the file they land in (html or json)."""
    def one(m: re.Match) -> str:
        v = str(values.get(m.group(1)) or m.group(1).upper())
        return html.escape(v) if kind == "html" else json.dumps(v)[1:-1] if kind == "json" else v
    return re.sub(r"\{\{(\w+)\}\}", one, text)


def _relative(target: str, page_dir: str) -> str:
    r = posixpath.relpath(target, page_dir or ".")
    return r if r.startswith("../") else "./" + r


def with_import_map(page: str, imports: dict[str, str], *, integrity: dict[str, str] | None = None) -> str:
    """The page with `imports` in its import map: merged into the page's own (its own entries win), else a new map
    placed before the page's first script (or at the end of its <head>), as the packaging spike's override page has it."""
    m = IMPORTMAP.search(page)
    if m:
        try:
            doc = json.loads(m.group(2) or "{}")
        except json.JSONDecodeError as e:
            raise BoxError(f"a page's own import map is not JSON ({e}): fix it, or drop site/overrides/") from e
        merged = {**imports, **(doc.get("imports") or {})}
        doc["imports"] = merged
        if integrity:
            doc["integrity"] = {**integrity, **(doc.get("integrity") or {})}
        return page[:m.start(2)] + "\n" + json.dumps(doc, indent=1) + "\n" + page[m.end(2):]
    doc = {"imports": imports}
    if integrity:
        doc["integrity"] = integrity
    tag = ('<script type="importmap" data-blackbox-overrides>\n' + json.dumps(doc, indent=1)
           + "\n</script>\n")
    low = page.lower()
    head_end, first_script = low.find("</head>"), low.find("<script")
    if head_end != -1 and (first_script == -1 or head_end < first_script):
        at = head_end
    elif first_script != -1:
        at = first_script
    else:
        at = max(low.find("<body"), 0)
    return page[:at] + tag + page[at:]


def _extract(box: Path, sha: str, paths: list[str], into: Path) -> None:
    if not paths:
        return
    blob = git(box, "archive", "--format=tar", sha, "--", *paths, binary=True)
    with tarfile.open(fileobj=io.BytesIO(blob)) as tar:
        tar.extractall(into, filter="data")


def _stage_overview_inputs(box: Path, sha: str, root: Path) -> list[bytes] | None:
    """Stage the early navigation and the fold's relative inputs from the committed archive."""
    try:
        entries = git(box, "ls-tree", "-rz", sha, "--", "site", binary=True).split(b"\0")[:-1]
        # WHY: links may resolve to a different part of the authored site. Preserve the full archive path for them.
        if any(not entry.startswith((b"100644 blob ", b"100755 blob ")) for entry in entries):
            return None
        names = [entry.partition(b"\t")[2] for entry in entries]
        inputs = []
        for path in ("site/nav.json", JUNIT, JUNIT_DIR):
            name = path.encode()
            if any(entry == name or entry.startswith(name + b"/") for entry in names):
                inputs.append(path)
        (root / "site").mkdir(parents=True)
        _extract(box, sha, inputs, root)
    except (BoxError, tarfile.TarError):
        return None
    return names


def _stage_authored_site(box: Path, sha: str, tracked: list[str], root: Path, record: dict) -> None:
    site = root / "site"
    site.mkdir()
    _extract(box, sha, ["site"] if any(p.startswith("site/") for p in tracked) else [], root)
    # the package's slot: a box's vendored copy of the viewer (the pre-package layout) is replaced, never served
    if (site / "dashboard").exists():
        shutil.rmtree(site / "dashboard")
        record["dropped"].append("site/dashboard/ (the box's copy of the viewer); this package's replaces it")
    # WHY: a note's picture is read from the note's own folder, as GitHub reads it; one under site/ is already in the
    # site, any other the box tracks is carried here, where viewer/src/core/notes.js (mediaUrl) looks for it
    from blackbox_agent.lint import named_pictures

    record["carried"] = [p for p in named_pictures(box, sha, set(tracked)) if not p.startswith("site/")]
    _extract(box, sha, record["carried"], site / "data" / "files")


def _stage_junit(site: Path, sha: str) -> tuple[str | None, str | None, Path | None]:
    junit = site / "data" / "junit.xml"
    junit_arg = junit_dir_arg = None
    generated = None
    if junit.exists():
        if JUNIT_LEAK.search(junit.read_text(errors="replace")):
            raise BoxError(f"{JUNIT} names a host or a home path: rebuild it with the box's own site build")
        junit_arg = JUNIT
    history = site / "data" / "junit"
    if history.is_dir():
        # WHY the ref's own run from the committed junit.xml: the run committed with a commit is that commit's run
        if junit.exists() and not any((history / f"{sha[:7]}{ext}").exists() for ext in (".xml", ".xml.gz")):
            generated = history / f"{sha[:7]}.xml.gz"
            generated.write_bytes(gzip.compress(junit.read_bytes(), mtime=0))
        for f in sorted(history.iterdir()):
            raw = gzip.decompress(f.read_bytes()) if f.name.endswith(".gz") else f.read_bytes()
            if JUNIT_LEAK.search(raw.decode(errors="replace")):
                raise BoxError(f"{JUNIT_DIR}/{f.name} names a host or a home path: rebuild it with the box's site build")
        junit_dir_arg = JUNIT_DIR
    return junit_arg, junit_dir_arg, generated


def _prepare_out(box: Path, out: Path, tracked: list[str]) -> None:
    """Refuse an --out that would overwrite the box, or a folder this command did not write."""
    if out == box or box.is_relative_to(out):
        raise BoxError(f"--out {out} would hold the box itself: pick a folder of its own (e.g. _site)")
    if out.is_relative_to(box):
        rel = out.relative_to(box).as_posix()
        if any(p == rel or p.startswith(rel + "/") for p in tracked):
            raise BoxError(f"--out {rel} holds files the box tracks: pick an untracked folder (e.g. _site)")
    if out.exists() and any(out.iterdir()) and not (out / RECORD).exists():
        raise BoxError(f"--out {out} is not empty and was not written by blackbox build: refusing to replace it")


def _fold_with_overview(cmd, cwd, signal, when_ready):
    """Drain the one fold process while its atomic side file is being watched."""
    with ThreadPoolExecutor(max_workers=1) as reader:
        completed = reader.submit(subprocess.run, cmd, capture_output=True, text=True, cwd=cwd)
        while not signal.is_file() and not completed.done():
            try:
                completed.result(timeout=.025)
            except TimeoutError:
                continue
        if signal.is_file():
            when_ready(signal)
        return completed.result()


def fold(box: Path, sha: str, cwd: Path, junit: str | None, junit_dir: str | None, *,
         overview_exports: dict | None = None, when_ready=None) -> dict:
    """bb-state/1 of the box at sha, by the package's fold, run in its own process from `cwd` (the junit paths are
    relative to it, and land in state.json as written: never an absolute path, which would name the runner's home)."""
    cmd = [sys.executable, str(need(FOLD, "the fold")), "--repo", str(box), "--ref", sha]
    if junit:
        cmd += ["--junit", junit]
    if junit_dir:
        cmd += ["--junit-dir", junit_dir]
    out = cwd / "state.fold.json"
    cmd += ["--out", str(out)]
    if when_ready is None:
        run = subprocess.run(cmd, capture_output=True, text=True, cwd=cwd)
    else:
        exports, signal = cwd / "overview-input.json", cwd / "overview-signal.json"
        exports.write_bytes(overview_stage.wire(overview_exports))
        cmd += ["--overview-input", str(exports), "--overview-signal", str(signal)]
        run = _fold_with_overview(cmd, cwd, signal, when_ready)
    if run.returncode != 0 or not out.exists():
        raise BoxError(f"the fold failed (exit {run.returncode}):\n{run.stderr.strip()[-3000:]}")
    state = json.loads(out.read_text())
    out.unlink()
    if state.get("schema") != "bb-state/1" or (state.get("source") or {}).get("ref") != sha:
        raise BoxError(f"the fold's output is not a bb-state/1 fold of {sha[:7]}")
    return state


def build(box: Path, out: Path, ref: str = "HEAD", local: bool = False, *, handoff_local: bool = False,
          site_cache: bool = False, early_overview: bool = False) -> dict:
    """Write the box's site at `ref` into `out` (replacing an earlier build there); returns blackbox-build.json.

    Public by default: a box's private sources (sources.py) are their labels and quotes only, and on a machine with a
    roots file the build refuses to write a site that carries anything private (the leak gate). `local=True` (what
    `blackbox serve` builds) resolves each private source through this machine's ledger and stages it beside the page,
    so every citation opens at its words; such a site is never published."""
    box, out = Path(box).expanduser().resolve(), Path(out).expanduser().resolve()
    if not box.is_dir():
        raise BoxError(f"{box}: no such folder")
    if Path(git(box, "rev-parse", "--show-toplevel").strip()).resolve() != box:
        raise BoxError(f"{box} is not the top of a git repository (a box is one repo)")
    sha = git(box, "rev-parse", f"{ref}^{{commit}}").strip()
    tracked = git(box, "ls-tree", "-r", "--name-only", sha).splitlines()
    _prepare_out(box, out, tracked)
    early = overview_stage.output_for(out) if early_overview else None
    if early is not None and (local or site_cache or not out.name.startswith(".tmp-") or os.path.lexists(early)):
        raise BoxError("the Overview handoff requires an unused private build path and the stock public data format")
    who = identity(box, sha)
    record = {"schema": "blackbox-build/1", "package": f"blackbox-agent {__version__}", "box": who["name"],
              "repo": f"{who['owner']}/{who['repo']}" if who["owner"] else who["repo"], "ref": sha,
              "landing": None, "nav": None, "simreal": None, "overrides": [], "dropped": [], "junit": None, "kept": [],
              "carried": [], "links": None, "site_cache": None, "preload": None, "digest": None}
    with tempfile.TemporaryDirectory(prefix="blackbox-build-") as tmp, overview_stage.retire_if_failed(early) as owned:
        root = Path(tmp)
        site = root / "site"
        overview_root = root / "overview-inputs"
        overview_inputs = _stage_overview_inputs(box, sha, overview_root) if early is not None else None
        defer_site = overview_inputs is not None
        fold_root = overview_root if defer_site else root
        if not defer_site:
            _stage_authored_site(box, sha, tracked, root, record)
        junit_arg, junit_dir_arg, generated_junit = _stage_junit(fold_root / "site", sha)
        record["junit"] = junit_arg
        if early is None:
            fresh = fold(box, sha, root, junit_arg, junit_dir_arg)

        from blackbox_agent import sources

        reference = f"https://github.com/{who['owner']}/{who['repo']}/blob/{sha}/" if who["owner"] else ""
        here = sources.machine() if early is not None else None
        reviewed = []

        def check_leaks(candidate, links, stock_handoff=""):
            if here is None:
                return
            if not reviewed or reviewed[0] != links:
                side = sources.private_side(links, who["repo"], lambda: sources.box_text(box, sha) + "\n"
                                            + sources.package_text(TEMPLATE, FOLD.parent), here)
                reviewed[:] = [links, side]
            hits = [h for h in sources.leak_scan(candidate, reviewed[1], public_blob_prefix=reference,
                                                 stock_handoff=stock_handoff)
                    if "a private name" in h or "private text" in h]
            if hits:
                raise BoxError(f"refusing to write a public build: {len(hits)} private item(s) would leave this machine "
                               f"({'; '.join(hits[:5])}); `blackbox check` names the box's lines (private-ref)")

        values = {"name": who["name"], "owner": who["owner"], "repo": who["repo"]}
        shown = subprocess.run(["git", "-C", str(box), "show", f"{sha}:{STATE}"], capture_output=True, text=True)
        committed = json.loads(shown.stdout) if shown.returncode == 0 and shown.stdout.strip() else {}
        if early is not None:
            def publish_overview(state, *, completed=False):
                try:
                    nav = fold_root / "site" / "nav.json"
                    nav_bytes = (nav.read_bytes() if nav.is_file()
                                 else fill(need(TEMPLATE / "site" / "nav.json", "nav.json").read_text(), values, "json").encode())
                    owned.append(overview_stage.publish(early, state, nav_bytes, sha, __version__, check_leaks,
                                                        completed=completed))
                except (BoxError, OSError, ValueError):
                    # A refused preview falls back to the ordinary full build, which retains its own leak verdict.
                    return

            def when_ready(signal):
                try:
                    state = overview_stage.validate_signal(json.loads(signal.read_bytes()), sha)
                except (OSError, ValueError):
                    return
                publish_overview(state)

            fresh = fold(box, sha, fold_root, junit_arg, junit_dir_arg,
                         overview_exports={key: committed[key] for key in EXPORT_SLICES if key in committed},
                         when_ready=when_ready)
        carry = {k: committed[k] for k in EXPORT_SLICES if k in committed and k not in fresh}
        state: dict = {}
        for key, value in fresh.items():
            if key == "source":
                state.update(carry)
            state[key] = value
        state.update({k: v for k, v in carry.items() if k not in state})
        record["kept"] = sorted(carry)
        if overview_inputs is not None:
            # WHY boxes without a Study can show the very same state before the authored site, viewer and media are assembled.
            if (os.environ.get(overview_stage.COMPLETED_FLAG, "1") == "1" and not owned
                    and overview_stage.STUDY not in state and "tabs" not in state
                    and not any(path.startswith(b"site/tabs/") or re.fullmatch(rb"site/overrides/[^_/][^/]*\.js", path)
                                for path in overview_inputs)):
                publish_overview(state, completed=True)
            _stage_authored_site(box, sha, tracked, root, record)
            if generated_junit is not None:
                shutil.copy2(generated_junit, root / JUNIT_DIR / generated_junit.name)
        (site / "data").mkdir(parents=True, exist_ok=True)
        from blackbox_agent import transcripts
        if early is None:
            here = sources.machine()
        if (site / transcripts.SITE_PATH).exists() or (site / transcripts.SITE_PATH).is_symlink():
            raise BoxError(f"site/{transcripts.SITE_PATH} is reserved for machine-local transcript exports")
        if any(path.startswith("sources/local/") for path in tracked):
            raise BoxError("sources/local/ holds private working copies and must stay out of Git")
        transcript_rows = []
        if transcripts.MANIFEST in tracked:
            try:
                transcript_rows = transcripts.catalog(git(box, "show", f"{sha}:{transcripts.MANIFEST}"))
            except ValueError as error:
                raise BoxError(f"{transcripts.MANIFEST}: {error}") from error
        if transcript_rows and (local or handoff_local):
            state["source"]["local_transcripts"] = True
        links = state.get("links")
        if links is not None:
            n_private = len(sources.private_keys(links))
            if local and here is not None:
                res = sources.resolve(links, who["repo"], here)
                state["links"] = sources.stage(site, links, res)
                record["links"] = {"mode": "local", "sources": len(links.get("sources") or []), "private": n_private,
                                   "located": n_private - res.broken, "broken": res.broken}
            else:
                record["links"] = {"mode": "public", "sources": len(links.get("sources") or []), "private": n_private,
                                   "located": None, "broken": None}
        (site / "data" / "state.json").write_text(json.dumps(state, indent=1, ensure_ascii=False) + "\n")

        if (site / "index.html").exists():
            (site / "index.html").unlink()
            record["dropped"].append(f"site/index.html ({STRAY_LANDING.split(': ', 1)[1]})")
        own = site / "overrides" / LANDING
        if own.is_file():
            # the box's landing is served at the site's root, so its relative links are written as from site/
            own.replace(site / "index.html")
            if not any(own.parent.iterdir()):
                own.parent.rmdir()
            record["landing"] = f"the box's own (site/overrides/{LANDING})"
        else:
            (site / "index.html").write_text(fill(need(TEMPLATE / "site" / "index.html", "the landing").read_text(), values, "html"))
            record["landing"] = "stock"
        if (site / "nav.json").exists():
            record["nav"] = "the box's own (site/nav.json)"
        else:
            (site / "nav.json").write_text(fill(need(TEMPLATE / "site" / "nav.json", "nav.json").read_text(), values, "json"))
            record["nav"] = "stock"
        from blackbox_agent import handoff

        stock_handoff = handoff.write(box, sha, set(tracked), site, who, include_context=local or handoff_local)
        shutil.copytree(need(DASHBOARD, "the dashboard"), site / "dashboard",
                        ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        record["simreal"] = _simreal(site, record)
        _site_cache(site, record, site_cache)

        components = _overrides(site)
        record["overrides"] = sorted(components + ([LANDING] if record["landing"] != "stock" else []))
        stock_preloads = None
        if components:
            _wire_overrides(site, components)
        else:
            stock_preloads = _wire_dashboard_bundle(site, state)
        if record["overrides"]:
            _count_overrides(site, record["overrides"])
        record["preload"] = _preload(site) if stock_preloads is None else stock_preloads
        (site / ".nojekyll").write_text("")
        if (record["links"] or {}).get("mode") != "local":
            check_leaks(site, links, stock_handoff)
        # WHY after public validation and preload: these views are only for a trusted loopback build.
        # A transcript never becomes a state slice, public asset or generated first-screen payload.
        if local or handoff_local:
            transcripts.stage(site, box, sha, transcript_rows, here)
        record["digest"] = digest(site)
        (site / RECORD).write_text(json.dumps(record, indent=1) + "\n")
        if out.exists():
            shutil.rmtree(out)
        out.parent.mkdir(parents=True, exist_ok=True)
        shutil.copytree(site, out)
    return record


def _wire_dashboard_bundle(site: Path, state: dict) -> int | None:
    if not NATIVE_BUNDLE_FILE.is_file():
        return
    page = site / "dashboard" / "index.html"
    if not page.is_file():
        return
    # WHY native for authored modules: their URL identity applies import maps and lets them share
    # the stock component registry. A bundled page has its own copy of that registry.
    for tab in state.get("tabs") or ():
        template = tab.get("template")
        if template and template.get("imports"):
            return
    text = page.read_text()
    if IMPORTMAP.search(text) or text.count(DASHBOARD_SCRIPT) != 1:
        return
    bundle = NATIVE_BUNDLE_FILE.read_bytes()
    (page.parent / DASHBOARD_BUNDLE).write_bytes(bundle)
    checksum = hashlib.sha256(bundle)
    digest = checksum.hexdigest()
    prefix = f"/__vt_stock/{digest}/"
    imports = {prefix + path: "./" + path for path in DASHBOARD_EXTERNALS}
    local, shared = f"./{DASHBOARD_BUNDLE}", prefix + DASHBOARD_BUNDLE
    expected = "sha256-" + b64encode(checksum.digest()).decode("ascii")
    # WHY one immutable URL for stock code: Vibe Tracks can reuse its bytes across track documents.
    # The built site owns the fallback bytes and maps each external to its document's own viewer.
    text = with_import_map(text, imports, integrity={local: expected, shared: expected})
    static = [path for path in DASHBOARD_EXTERNALS[:2] if (page.parent / path).is_file()]
    preloads = "".join(f'<link rel="modulepreload" href="{path}">\n' for path in static)
    launch = f'''<script data-bb-stock-launch>
(() => {{
  window.__dash = {{ ready: false, page: null, errors: [] }};
  async function entry() {{
    const local = "{local}", shared = "{shared}";
    try {{
      const host = window.parent;
      if (host === window || host.location.pathname !== "/static/box-frame.html"
          || host.document.querySelector('meta[name="vt-stock-dashboard"]')?.content !== "{digest}") return local;
    }} catch {{
      return local;
    }}
    // WHY a retained wrapper may advertise an earlier process's digest. Decide before any module can run.
    const response = await fetch(shared, {{mode: "same-origin", redirect: "error"}});
    if (response.status === 404 || response.status === 410) return local;
    if (response.status !== 200) throw new Error(`Stock dashboard request failed (${{response.status}})`);
    await response.arrayBuffer();
    return shared;
  }}
  entry().then((url) => import(url)).catch((error) => {{
    const message = String(error?.message || error);
    window.__dash.errors.push(message);
    document.querySelector("main[data-view]").textContent = message;
  }});
}})();
</script>'''
    page.write_text(text.replace(DASHBOARD_SCRIPT, preloads + launch, 1))
    return len(static)


def _site_cache(site: Path, record: dict, enabled: bool) -> None:
    """The site cache's switch in the build's copy of the site bar: 'on' with the worker at the site's root when the build
    asks for it (--site-cache), else 'off', which unregisters a worker an earlier build installed and writes none. A box's
    own site/blackbox-sw.js is replaced when on (the name is the package's) and said so. A dashboard without the switch (a
    test's stub dashboard) builds as before; record["site_cache"] names the worker when on."""
    source, module = site / "dashboard" / "viewer" / "site" / SITE_CACHE_WORKER, site / SITE_CACHE_MODULE
    record["site_cache"] = None
    if not module.is_file():
        return
    text = module.read_text()
    if text.count(SITE_CACHE_LINE) != 1:
        raise BoxError(f"{SITE_CACHE_MODULE}: no `{SITE_CACHE_LINE}` line to set; reinstall the package")
    if not enabled:
        module.write_text(text.replace(SITE_CACHE_LINE, "export const SITE_CACHE = 'off';"))
        return
    worker = site / SITE_CACHE_WORKER
    if worker.exists():
        record["dropped"].append(f"site/{SITE_CACHE_WORKER} (the box's own; the package's site cache takes the name)")
    shutil.copyfile(need(source, "the site cache"), worker)
    module.write_text(text.replace(SITE_CACHE_LINE, "export const SITE_CACHE = 'on';"))
    record["site_cache"] = SITE_CACHE_WORKER


def digest(site: Path) -> str:
    """sha256 over every file of the built site (its path, then its bytes), the record aside: the name of this build.
    WHY every file: the site cache keeps a build's files until the record changes, and the same commit rebuilt by a newer
    package, or with other private sources resolved, is another build."""
    h = hashlib.sha256()
    for path in sorted(p for p in site.rglob("*") if p.is_file() and p.name != RECORD):
        rel = path.relative_to(site).as_posix()
        h.update(rel.encode() + b"\0" + str(path.stat().st_size).encode() + b"\0")
        with path.open("rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                h.update(chunk)
    return h.hexdigest()


def _simreal(site: Path, record: dict) -> str | None:
    """The Sim × Real workspace's page at the href nav.json gives it ("simreal/"), when nav.json names the dashboard; None
    (and no folder) when it does not. WHY only then: a box with no simulator has nothing to show there, and a page no bar
    links to would be a dead end. The package's page takes the slot, as the dashboard's does: a box's own simreal/index.html
    there is replaced and said so. The page loads ../dashboard/viewer/, so its href is one folder deep."""
    try:
        nav = json.loads((site / "nav.json").read_text())
    except (OSError, json.JSONDecodeError):
        return None  # a nav.json the bar cannot read says so on every page; nothing to add here
    entry = next((d for d in nav.get("dashboards") or [] if isinstance(d, dict) and d.get("id") == SIMREAL), None)
    if entry is None:
        return None
    href = entry.get("href")
    if not (isinstance(href, str) and re.fullmatch(r"[a-z0-9][a-z0-9_-]*/", href)):
        raise BoxError(f"site/nav.json: the Sim × Real dashboard's href is {json.dumps(href)}; write \"simreal/\" (a folder "
                       "beside dashboard/, where the build puts the page)")
    page = site / href / "index.html"
    if page.exists():
        record["dropped"].append(f"site/{href}index.html (the box's own; the stock Sim × Real page replaces it)")
    page.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(need(SIMREAL_PAGE, "the Sim × Real page"), page)
    return href


def _overrides(site: Path) -> list[str]:
    """The stock components the box overrides: site/overrides/<tag>.js, one per component (an _underscore file is a
    helper they share, not an override)."""
    folder = site / "overrides"
    if not folder.is_dir():
        return []
    stock = {p.stem for p in COMPONENTS.glob("*.js")}
    tags = sorted(p.stem for p in folder.glob("*.js") if not p.name.startswith("_"))
    unknown = [t for t in tags if t not in stock]
    if unknown:
        raise BoxError(f"site/overrides/{unknown[0]}.js names no stock component (the stock ones: "
                       f"{', '.join(sorted(stock))}); a shared helper's name starts with _")
    return tags


def _wire_overrides(site: Path, tags: list[str]) -> None:
    """One import map per page that loads the viewer: each stock component's URL -> the box's file (the packaging
    spike's mechanism). The override reaches the stock module by the same URL plus ?stock, which the map leaves alone."""
    for page in sorted(site.rglob("*.html")):
        rel = page.relative_to(site).as_posix()
        if rel.startswith("dashboard/viewer/"):
            continue
        text = page.read_text(errors="replace")
        if rel != "dashboard/index.html" and "dashboard/viewer/" not in text:
            continue
        page_dir = posixpath.dirname(rel)
        imports = {_relative(f"dashboard/viewer/src/components/{t}.js", page_dir): _relative(f"overrides/{t}.js", page_dir)
                   for t in tags}
        page.write_text(with_import_map(text, imports))


# a static import or re-export at the start of a statement: import x from '…', import {a,\n b} from '…', import '…',
# export * from '…'. WHY anchored to a statement start: a comment that quotes an import (` * import x from 'y'`) is not one
STATIC_IMPORT = re.compile(r"""(?:^|[;}])[ \t]*(?:import|export)\s*(?:[\w$*{}\s,]+?\s*from\s*)?['"]([^'"\n]+)['"]""", re.M)
MODULE_SCRIPT = re.compile(r"""<script\b[^>]*\btype=["']module["'][^>]*\bsrc=["']([^"']+)["'][^>]*>""", re.I)


def _preload(site: Path) -> int | None:
    """One <link rel="modulepreload"> per module the dashboard reaches by static import, before its module script.

    WHY (Vibe Tracks' agent, 2026-11-25, CDP on three real boxes): a warm dashboard load spends its time on the module
    waterfall, not bytes or parsing (blackbox_agent_agent: 632 ms to ready, 95 requests, 27 KB of JS, script 193 ms): the
    browser finds each import level only after its parent arrives and parses, so ~6 levels of round trips run one after
    another. Listed up front, every request goes out at once.
    The page's import map is read and kept: an overridden component is preloaded at the URL the map sends it to (the
    box's file), never the stock URL, which the browser would then fetch as well; the override's own imports (the stock
    module at …?stock) join the closure. Dynamic import() is not followed: those load on demand. Returns the count."""
    page_path = site / "dashboard" / "index.html"
    if not page_path.is_file():
        return None
    page = page_path.read_text()
    m = IMPORTMAP.search(page)
    imap: dict[str, str] = {}
    if m:
        for k, v in (json.loads(m.group(2) or "{}").get("imports") or {}).items():
            imap[posixpath.normpath(posixpath.join("dashboard", k))] = posixpath.normpath(posixpath.join("dashboard", v))
    entries = [posixpath.normpath(posixpath.join("dashboard", src)) for src in MODULE_SCRIPT.findall(page)
               if "://" not in src and not src.startswith("/")]
    seen: list[str] = []
    todo = list(reversed(entries))
    while todo:
        url = todo.pop()
        if url in seen:
            continue
        seen.append(url)
        path = site / url.split("?")[0]
        if not path.is_file():
            continue
        here = posixpath.dirname(url.split("?")[0])
        for spec in STATIC_IMPORT.findall(path.read_text(errors="replace")):
            if not spec.startswith((".", "/")) or spec.startswith("//"):
                continue  # a bare name or another origin: not a file of this site
            base, _, query = spec.partition("?")
            target = posixpath.normpath(posixpath.join(here, base)) if not base.startswith("/") else None
            if target is None or target.startswith(".."):
                continue
            target = imap.get(target, target) if not query else target  # …?stock is the map's way past itself
            todo.append(target + (f"?{query}" if query else ""))
    links = [u for u in seen if (site / u.split("?")[0]).is_file()]  # the entry too: the same URL, fetched once
    if not links:
        return 0
    rel = lambda u: posixpath.relpath(u.split("?")[0], "dashboard") + ("?" + u.split("?", 1)[1] if "?" in u else "")
    block = "".join(f'<link rel="modulepreload" href="{html.escape(rel(u))}">\n' for u in links)
    first = MODULE_SCRIPT.search(page)
    at = first.start() if first else page.lower().rfind("</body>")
    page_path.write_text(page[:at] + block + page[at:])
    return len(links)


def _count_overrides(site: Path, overrides: list[str]) -> None:
    """The dashboard says how many stock parts the box replaces (its components and its landing), and which."""
    # WHY on the page: drift is a number you can see, not a surprise (packaging report, "Hackable in three steps")
    page = site / "dashboard" / "index.html"
    text = page.read_text(errors="replace")
    words = ", ".join(f"<code>{html.escape(t)}</code>" for t in overrides)
    note = (f'<p data-blackbox-overrides style="max-width:1120px;margin:24px auto;padding:0 16px;box-sizing:border-box;'
            f'color:var(--bb-muted,#71717a);font:12px/1.5 var(--bb-font,system-ui,sans-serif)">'
            f'{len(overrides)} override{"s" if len(overrides) != 1 else ""} (site/overrides/): {words}</p>\n')
    at = text.lower().rfind("</body>")
    page.write_text(text[:at] + note + text[at:] if at != -1 else text + note)
