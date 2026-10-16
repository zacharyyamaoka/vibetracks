"""``spec brief VT-0xx``: one feature's context pack, for an agent starting work on it (docs/peps/0007).

    python3 -m vibetracks spec brief VT-012

Prints, short: the feature's own words (``vibe-description`` and its first paragraph), each test linked to it with
its purpose and last result (pass or fail, the commit it ran on, how long ago), the bugs reported on it that no test
reproduces yet, each regression check's red-first verdict, and the PEPs that mention it. All of it is read from the
feature note, the latest runs and ``docs/peps/``; nothing is stored.

WHY (the Oct 16 process proposals, Proposal E, step 3): "the tree is the agents' memory". A fresh agent reads this
instead of last week's chat.
"""

from __future__ import annotations

import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

from .config import SpecConfig
from .tree import STATE_WORDS, build_tree, walk

WIDTH = 110


def _ago(iso: str | None, now: datetime | None = None) -> str:
    if not iso:
        return "never"
    try:
        then = datetime.fromisoformat(iso.replace("Z", "+00:00"))
    except ValueError:
        return iso
    then = then if then.tzinfo else then.replace(tzinfo=timezone.utc)
    seconds = max(0, ((now or datetime.now(timezone.utc)) - then).total_seconds())
    for size, unit in ((86400, "d"), (3600, "h"), (60, "min")):
        if seconds >= size:
            return f"{int(seconds // size)} {unit} ago"
    return "just now"


def _clip(text: str, width: int = WIDTH) -> str:
    text = " ".join(str(text or "").split())
    return text if len(text) <= width else text[: width - 1] + "…"


def peps_mentioning(root: Path, feature_id: str) -> list[tuple[str, int]]:
    """``[(docs/peps/<file>, mentions)]`` of every PEP that names ``feature_id`` (a whole word)."""

    pattern = re.compile(rf"(?<![\w-]){re.escape(feature_id)}(?!\w)")
    out = []
    for path in sorted((root / "docs" / "peps").glob("*.md")):
        try:
            hits = len(pattern.findall(path.read_text(encoding="utf-8")))
        except (OSError, UnicodeDecodeError):
            continue
        if hits:
            out.append((path.relative_to(root).as_posix(), hits))
    return out


def brief(config: SpecConfig, feature_id: str, tree: Mapping[str, Any] | None = None) -> str:
    tree = tree or build_tree(config)
    node = next((n for n in walk(tree["root"]) if n["kind"] == "feature" and n["feature"]["id"] == feature_id), None)
    if node is None:
        raise LookupError(f"no feature {feature_id} in {config.track}'s tree (an archived feature is not shown)")
    feature = node["feature"]
    areas = [n["title"] for n in walk(tree["root"]) if n["kind"] == "area"
             and any(c.get("id") == node["id"] for c in n["children"])]
    lines = [f"{feature_id} · {node['title']}",
             f"vibe-status {feature['status']} · {', '.join(areas) or 'under ' + str(feature.get('parent'))} · "
             f"{STATE_WORDS.get(node['state'], node['state'])}, {node['passed']}/{node['total']} tests passed · "
             f"{feature['path']}"]
    if feature.get("description"):
        lines += ["", _clip(feature["description"], 600)]
    if feature.get("intent"):
        lines += ["", _clip(feature["intent"], 900)]

    tests = []
    for child in walk(node):
        if child["kind"] == "check" and child["id"] not in {t["id"] for t in tests}:
            tests.append(child)
    lines += ["", f"Tests ({len(tests)}):"]
    if not tests:
        lines.append(f"  none yet: add one with @proves(\"{feature_id}\", purpose=\"…\") and run "
                     "`python3 -m vibetracks spec run`")
    for test in tests:
        where = f"{test['file']}:{test['line']}" if test.get("line") else str(test.get("file") or "")
        result = STATE_WORDS.get(test["state"], test["state"]).lower()
        ran = f"ran on {test.get('sha') or '?'}{' + dirty' if test.get('dirty') else ''}, {_ago(test.get('run_t'))}" \
            if test.get("run_id") else "never ran"
        stale = ", before the latest change" if test.get("stale") else ""
        purpose = test.get("purpose") or "(no purpose in words)"
        under = test.get("feature")
        lines.append(f"  {result:<11} {_clip(purpose, 96)}")
        lines.append(f"              {test['suite']} · {_clip(where or test['title'], 70)} · {ran}{stale}"
                     + (f" · via {under}" if under and under != feature_id else ""))
        if test.get("bug"):
            bug = test["bug"]
            lines.append(f"              🐞 reported {bug.get('reported')}: \"{bug.get('bug')}\" ({bug.get('source')})")
            verdict = test.get("red_first") or {}
            red, green = verdict.get("first_red"), verdict.get("first_green")
            if verdict.get("never_red"):
                lines.append("              never seen red: no run has seen this test fail")
            elif red:
                lines.append(f"              red first on {red.get('sha')} ({_ago(red.get('t'))})"
                             + (f", first green on {green.get('sha')} ({_ago(green.get('t'))})" if green else
                                ", not green yet"))
            if verdict.get("changed_with_fix"):
                lines.append("              test changed with the fix — check it wasn't weakened")
        if test.get("state") == "fail" and test.get("message"):
            lines.append(f"              {_clip(test['message'].strip().splitlines()[-1], 96)}")

    open_reports = [r for r in feature.get("bug_reports") or [] if not r.get("guarded")]
    lines += ["", f"Bugs reported, no failing test yet ({len(open_reports)}):"]
    lines += [f"  {r['reported']} · \"{_clip(r['bug'], 90)}\"" + (f" ({r['source']})" if r.get("source") else "")
              for r in open_reports] or ["  none"]

    peps = peps_mentioning(config.root, feature_id)
    lines += ["", f"PEPs that mention {feature_id} ({len(peps)}):"]
    lines += [f"  {path} ({hits}×)" for path, hits in peps] or ["  none"]
    return "\n".join(lines)


__all__ = ["brief", "peps_mentioning"]
