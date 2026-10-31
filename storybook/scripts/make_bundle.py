"""The page stories' bundles: ``vt state`` over synthetic spaces at the fixture's clock, plus vt serve's shares.json.

    python3 storybook/scripts/make_bundle.py            (from anywhere; writes storybook/fixtures/bundle/, bundle-lines/, bundle-issues/,
                                                         bundle-feedback/, bundle-iterations/ and bundle-hist/)
    python3 storybook/scripts/make_bundle.py --check    (exit 1 when a committed copy differs from a fresh one)

Each set is ``bundle.json``, ``state.json``, ``tracks/<id>.json`` (exactly what ``vt state`` writes: ``state.write_bundle``)
and ``shares.json`` (what ``GET /shares.json`` answers, ``views/shares.py``). Two runs give the same bytes: the clock, the
host and the spaces are each set's context file's.

- ``storybook/fixtures/bundle/``: ``fixtures/spaces``, the golden spaces (``fixtures/expected/context.json``).
- ``storybook/fixtures/bundle-lines/``: ``fixtures/lines``, VT-076's one-track space whose KPIs draw several lines in
  one chart (``fixtures/lines/context.json``); the story ``Pages/Track · KPI lines`` reads it.
- ``storybook/fixtures/bundle-issues/``: ``fixtures/issues``, PEP 0016's one-track space with an issue of every kind,
  proof state and work state (``fixtures/issues/context.json``); the story ``Pages/Issues`` reads it.
- ``storybook/fixtures/bundle-feedback/``: ``fixtures/feedback``, PEP 0018's copy of that space with a person's and an
  agent's feedback rows, an edit, a withdrawn row and an override (``fixtures/feedback/context.json``); the story
  ``Pages/Feedback`` reads it.
- ``storybook/fixtures/bundle-iterations/``: ``fixtures/iterations``, PEP 0019's black-box track: spec items of every
  verb and method with their results, feedback that became spec items, and iterations of every source and verdict
  (``fixtures/iterations/context.json``); the four-tab track page (Overview's score chart, Spec, Feedback, Iterations)
  reads it.
- ``storybook/fixtures/bundle-hist/``: ``fixtures/hist``, a bench and an app's own live timings (a KPI's distribution,
  a producer's group, a write that is no activity; ``fixtures/hist/context.json``); ``Pages/Track · KPI histogram``.

WHY a computed copy beside the golden (``fixtures/expected/bundle``): the golden leaves out the two parts it does not
pin, the timeline and the KPI slices (fixtures/README.md), and the Activity tab and the side peek show exactly those.
``tests/test_state.py`` proves everything else equals the golden byte for byte; ``tests/test_views_shares.py`` holds this
copy to a fresh computation, so a story never shows what ``vt state`` would not write. Everything here is synthetic.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from vibetracks.core import rules, state  # noqa: E402
from vibetracks.views import shares  # noqa: E402
from vibetracks.views.config import ServeConfig, Space  # noqa: E402

FIXTURES = REPO / "fixtures"
OUT = REPO / "storybook" / "fixtures" / "bundle"
#: (context file, the folder its space paths are relative to, where the set is written)
SETS = [(FIXTURES / "expected" / "context.json", FIXTURES, OUT),
        (FIXTURES / "lines" / "context.json", FIXTURES / "lines", REPO / "storybook" / "fixtures" / "bundle-lines"),
        (FIXTURES / "issues" / "context.json", FIXTURES / "issues", REPO / "storybook" / "fixtures" / "bundle-issues"),
        (FIXTURES / "feedback" / "context.json", FIXTURES / "feedback", REPO / "storybook" / "fixtures" / "bundle-feedback"),
        (FIXTURES / "iterations" / "context.json", FIXTURES / "iterations",
         REPO / "storybook" / "fixtures" / "bundle-iterations"),
        (FIXTURES / "hist" / "context.json", FIXTURES / "hist", REPO / "storybook" / "fixtures" / "bundle-hist")]


def context(path: Path = SETS[0][0], root: Path = FIXTURES) -> state.Context:
    ctx = json.loads(path.read_text(encoding="utf-8"))
    spaces = [state.Space(name, root / value["path"], value["writer"]) for name, value in sorted(ctx["spaces"].items())]
    return state.Context(now=rules.parse_ts(ctx["now"]), host=ctx["host"], host_name=ctx["host_name"], person=ctx["person"],
                         vt=ctx["vt"], home=ctx["home_space"], spaces=spaces, local_dir=None, hosts=ctx["hosts"])


def files(path: Path = SETS[0][0], root: Path = FIXTURES, out: Path = OUT) -> dict[str, str]:
    """Published path -> text, for one whole story bundle."""

    ctx = context(path, root)
    result = state.compute(ctx)
    text = state.bundle_files(result)
    config = ServeConfig(bundle=out, spool=out / "no-spool", vt_home=out / "no-home",
                         spaces={s.name: Space(s.name, s.path, s.writer) for s in ctx.spaces}, person=ctx.person,
                         host=ctx.host, host_name=ctx.host_name, home_space=ctx.home)
    text["shares.json"] = state.dumps_doc(shares.index(config, result["state"]))
    return text


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true", help="compare with the committed copies; write nothing")
    args = parser.parse_args(argv)
    bad = 0
    for path, root, out in SETS:
        fresh = files(path, root, out)
        if args.check:
            stale = [rel for rel, text in fresh.items() if not (out / rel).is_file() or (out / rel).read_text(encoding="utf-8") != text]
            extra = sorted(str(p.relative_to(out)) for p in out.rglob("*.json") if str(p.relative_to(out)) not in fresh)
            for rel in stale + extra:
                print(f"differs: {out.relative_to(REPO)}/{rel}", file=sys.stderr)
            bad += len(stale) + len(extra)
            continue
        for rel, text in fresh.items():
            target = out / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(text, encoding="utf-8", newline="\n")
        for target in out.rglob("*.json"):
            if str(target.relative_to(out)) not in fresh:
                target.unlink()
        print(f"wrote {len(fresh)} files to {out.relative_to(REPO)}")
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
