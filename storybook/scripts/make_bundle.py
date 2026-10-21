"""The page stories' bundle: ``vt state`` over the synthetic spaces at the fixture's clock, plus vt serve's shares.json.

    python3 storybook/scripts/make_bundle.py            (from anywhere; writes storybook/fixtures/bundle/)
    python3 storybook/scripts/make_bundle.py --check    (exit 1 when the committed copy differs from a fresh one)

It writes ``bundle.json``, ``state.json``, ``tracks/<id>.json`` (exactly what ``vt state`` writes: ``state.write_bundle``)
and ``shares.json`` (what ``GET /shares.json`` answers, ``views/shares.py``) into ``storybook/fixtures/bundle/``. Two runs
give the same bytes: the clock, the host and the spaces are ``fixtures/expected/context.json``'s.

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


def context() -> state.Context:
    ctx = json.loads((FIXTURES / "expected" / "context.json").read_text(encoding="utf-8"))
    spaces = [state.Space(name, FIXTURES / value["path"], value["writer"]) for name, value in sorted(ctx["spaces"].items())]
    return state.Context(now=rules.parse_ts(ctx["now"]), host=ctx["host"], host_name=ctx["host_name"], person=ctx["person"],
                         vt=ctx["vt"], home=ctx["home_space"], spaces=spaces, local_dir=None, hosts=ctx["hosts"])


def files() -> dict[str, str]:
    """Published path -> text, for the whole story bundle."""

    ctx = context()
    result = state.compute(ctx)
    out = state.bundle_files(result)
    config = ServeConfig(bundle=OUT, spool=OUT / "no-spool", vt_home=OUT / "no-home",
                         spaces={s.name: Space(s.name, s.path, s.writer) for s in ctx.spaces}, person=ctx.person,
                         host=ctx.host, host_name=ctx.host_name, home_space=ctx.home)
    out["shares.json"] = state.dumps_doc(shares.index(config, result["state"]))
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true", help="compare with the committed copy; write nothing")
    args = parser.parse_args(argv)
    fresh = files()
    if args.check:
        stale = [rel for rel, text in fresh.items() if not (OUT / rel).is_file() or (OUT / rel).read_text(encoding="utf-8") != text]
        extra = sorted(str(p.relative_to(OUT)) for p in OUT.rglob("*.json") if str(p.relative_to(OUT)) not in fresh)
        for rel in stale + extra:
            print(f"differs: {rel}", file=sys.stderr)
        return 1 if stale or extra else 0
    for rel, text in fresh.items():
        path = OUT / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8", newline="\n")
    for path in OUT.rglob("*.json"):
        if str(path.relative_to(OUT)) not in fresh:
            path.unlink()
    print(f"wrote {len(fresh)} files to {OUT.relative_to(REPO)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
