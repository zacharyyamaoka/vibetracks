"""PEP 0019 inside ``vt state``: a track's spec items with their results, its spec score, and its iterations.

Black-box design (Zach, 2026-10-29): "Its deinftily black box design though its the outside view. we have no idea what
is actually going on inside but even the iteration for us its just an iteration in design space that we evaluate...
agianst the objects the tets..." This module is the glue between what one pass of ``vt state`` read and the two pure
modules that judge it (:mod:`spec_items`, :mod:`iterations`): it builds the :class:`spec_items.Evidence` of "now, on
main" and of each candidate, and lays the results out the way the bundle carries them.

What is read, as vt state reads it everywhere else:

- **spec items**: ``vt-record/1`` type ``spec`` (any host, latest wins field by field);
- **tests**: the spec producer's runs (``runs_table.jsonl`` and each run's item file). "Now" is each suite's latest
  counted run (release, clean: PEP 0012), the same runs an issue's proof is read on; a main-line candidate is the
  release runs at its commit; a declared candidate is the clean runs (any channel) at its commits, because a candidate
  off main is evaluated by its own lane's run, which never enters main's headline;
- **KPIs**: "now" is each KPI row's latest counted value (the tile's number); a candidate's is the latest counted point
  whose ``source.code_sha`` names one of its commits, or what its producer measured (``iterations.jsonl``). WHY only a
  point stamped with the candidate's code: "if the number can move without a new iteration, it's monitoring, not
  evaluation" (the sharpened callout); an unstamped point is monitoring and is never attributed to a candidate.

Everything here is additive: a track with no spec item, no ``vibe-objective`` and no declared candidate gets nothing,
so every such bundle is byte for byte what it was.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from . import issues, iterations as it, rules, spec_items as si

PASSES = {True: "pass", False: "fail"}


def natural(sid: str) -> tuple:
    """``VT-076.2`` before ``VT-076.10``: the id's text and numbers, each part in its own kind."""

    return tuple((0, int(part), "") if part.isdigit() else (1, 0, part) for part in re.split(r"[.]", sid))


@dataclass
class RunRef:
    when: datetime
    run: dict
    path: Path | None
    channel: str
    sha: str
    suite: str
    order: int


class Block:
    """One track's PEP 0019 block, computed once per pass (:func:`compute_all`)."""

    def __init__(self, st: Any, track: Any, items: list[dict], declared: list[it.Declared], lines: list[tuple[dict, dict]],
                 objective: Any) -> None:
        self.st, self.track, self.items, self.declared, self.lines, self.objective = st, track, items, declared, lines, objective
        self.rows_cache: dict[Path, list[dict]] = st.__dict__.setdefault("_blackbox_rows", {})
        self.kpi_rows = st.kpis_cached(track)
        self.problems: list[str] = []
        #: where each test of the latest evidence was measured: item id -> (sha, the run's time)
        self.at: dict[str, tuple[str, str]] = {}

    # -- what was measured
    def rows(self, path: Path | None) -> list[dict]:
        if path is None:
            return []
        if path not in self.rows_cache:
            out = []
            for line in _jsonl(path):
                if line.get("ran") is not False and isinstance(line.get("item_id"), str):
                    out.append(line)
            self.rows_cache[path] = out
        return self.rows_cache[path]

    def run_refs(self) -> list[RunRef]:
        """Every clean run of the track's producer folders that names its commit, of the suites the note declares (all
        of them when it declares none), each once (a folder read from two machines holds the same run twice)."""

        cache = self.st.__dict__.setdefault("_blackbox_runs", {})
        if self.track.id in cache:
            return cache[self.track.id]
        spec = self.track.data.get("vibe-spec")
        declared = set(spec["suites"]) if isinstance(spec, dict) and isinstance(spec.get("suites"), dict) else None
        out, seen, order = [], set(), 0
        for folder in [*self.track.folders, *self.track.spec_extra]:
            for run in folder["runs"]:
                facets = run.get("facets") if isinstance(run.get("facets"), dict) else {}
                sha, suite = facets.get("sha"), str(facets.get("suite"))
                if facets.get("dirty") is not False or not isinstance(sha, str) or not it.SHA.match(sha.lower()):
                    continue
                if declared is not None and suite not in declared:
                    continue
                key = (folder["ref"], run.get("run_id"))
                if run.get("run_id") is not None and key in seen:
                    continue
                seen.add(key)
                items = run.get("items") if isinstance(run.get("items"), dict) else {}
                rel = items.get("path")
                path = None
                if isinstance(rel, str) and not rel.startswith(("/", "~")) and ".." not in Path(rel).parts:
                    path = Path(folder["path"]) / rel
                out.append(RunRef(rules.parse_ts(run["t"]), run, path, "release" if facets.get("channel") == "release"
                                  else "lane", sha.lower(), suite, order))
                order += 1
        cache[self.track.id] = out
        return out

    def evidence(self, refs: list[RunRef], where: str, kpis: dict[str, Any], tests: dict[str, str] | None = None) -> si.Evidence:
        """The evidence of ``refs`` (each suite's latest among them), plus what a producer measured (``tests``)."""

        latest: dict[str, RunRef] = {}
        for ref in sorted(refs, key=lambda r: (r.when, r.order)):
            latest[ref.suite] = ref
        ev = si.Evidence(kpis=dict(kpis), where=where)
        self.at = {}
        for ref in latest.values():
            for row in self.rows(ref.path):
                item = row["item_id"]
                result = PASSES.get(row.get("success"), "not_run")
                held = ev.tests.get(item)
                ev.tests[item] = "fail" if "fail" in (held, result) else result if held in (None, "not_run") else held
                self.at[item] = (ref.sha, rules.as_written(ref.run["t"]))
                short = item.split(":", 1)[-1]
                if short != item:
                    ev.alias.setdefault(short, item)
                for name in row.get("features") or []:
                    if isinstance(name, str) and si.SPEC_ID.match(name):
                        ev.marked.setdefault(name, [])
                        if item not in ev.marked[name]:
                            ev.marked[name].append(item)
        for test, result in (tests or {}).items():
            ev.tests[ev.alias.get(test, test)] = result
        return ev

    def kpi_now(self) -> dict[str, Any]:
        return {row["id"]: row["latest"]["value"] for row in self.kpi_rows if isinstance(row.get("latest"), dict)}

    def counted_points(self, kpi: str) -> list[dict]:
        """The KPI's counted points (the headline-point rule, with its catalog's headline_role), the note's folders
        first, then its spec producer's."""

        cache = self.st.__dict__.setdefault("_blackbox_points", {})
        key = (self.track.id, kpi)
        if key not in cache:
            points: list[dict] = []
            for folders in (self.track.folders, self.track.spec_extra):
                if not folders:
                    continue
                kpis, _gates, _series = self.st.merged(folders)
                entry = next((e for e, _f in kpis if e.get("id") == kpi), None)
                role = (entry or {}).get("headline_role") if isinstance((entry or {}).get("headline_role"), str) else None
                points = self.st.headline_points(folders, kpi, role)
                if points:
                    break
            cache[key] = points
        return cache[key]

    def kpi_at_commits(self, kpi: str, commits: list[str]) -> Any:
        best = None
        for point in self.counted_points(kpi):
            stamped = ((point.get("source") or {}).get("code_sha") if isinstance(point.get("source"), dict) else None)
            names = [s.strip() for s in stamped.split(",")] if isinstance(stamped, str) else []
            if any(it.same_commit(name, commit) for name in names for commit in commits):
                best = point          # points are oldest first: the last match is the latest
        return best["value"] if best is not None else None

    # -- the items now
    def now(self) -> si.Evidence:
        release = [r for r in self.run_refs() if r.channel == "release"]
        return self.evidence(release, "on main", self.kpi_now())

    def item_rows(self) -> list[dict]:
        ev = self.now()
        out = []
        for view in self.items:
            item = view["_item"]
            public = {k: v for k, v in view.items() if not k.startswith("_")}
            judged = si.result_of(public, ev)
            tests = []
            for test in si.linked(public, ev):
                sha, t = self.at.get(test, (None, None))
                tests.append({"id": test, "result": ev.tests.get(test, "not_run"),
                              "from": "item" if test in [ev.alias.get(x, x) for x in public["tests"]] else "marker",
                              "sha": sha, "t": t})
            row = {**{k: public[k] for k in ("id", "statement") if k in public},
                   **({"description": public["description"]} if "description" in public else {}),
                   "verb": public["verb"], "verify": public["verify"], "status": public["status"],
                   **({"feature": public["feature"]} if "feature" in public else {}),
                   "sources": public["sources"], "tests": tests}
            if "kpi" in public:
                row["kpi"] = dict(public["kpi"])
                latest = ev.kpis.get(public["kpi"]["id"])
                row["kpi"]["latest"] = latest if isinstance(latest, (int, float)) and not isinstance(latest, bool) else None
            row.update({"result": judged["result"], "why": judged["why"]})
            if "value" in judged:
                row["value"] = judged["value"]
            if "direction" in judged:
                row["direction"] = judged["direction"]
            row["added"] = public["added"]
            row["added_by"] = issues.who_of(item.first.get("by") or {})
            if item.edits:
                row["edited"] = {"ts": rules.as_written(item.last["ts"]), "by": issues.who_of(item.last.get("by") or {})["name"]}
            out.append(row)
        return out

    # -- the iterations
    def candidates(self) -> list[it.Candidate]:
        refs = self.run_refs()
        explicit: list[it.Candidate] = []
        for order, entry in enumerate(self.declared):
            f = entry.fields
            explicit.append(it.Candidate(order=order,
                key=entry.key, t=rules.parse_ts(entry.first["ts"]), t_text=rules.as_written(entry.first["ts"]),
                source="record", commits=[c.lower() for c in f.get("commits") or [] if isinstance(c, str) and it.SHA.match(c.lower())],
                branch=f.get("branch") if isinstance(f.get("branch"), str) else None,
                title=f.get("title") if isinstance(f.get("title"), str) else None,
                parent=f.get("parent") if isinstance(f.get("parent"), str) else None,
                sibling_of=f.get("sibling_of") if isinstance(f.get("sibling_of"), str) else None,
                by=entry.first.get("by") or {}))
        for folder, line in self.lines:
            def scoped(name: Any) -> str | None:
                if not isinstance(name, str) or not name:
                    return None
                return name if name.startswith("main:") or it.RECORD_KEY.match(name) or "#" in name else f"{folder['ref']}#{name}"
            kpis = {k: v for k, v in (line.get("kpis") or {}).items()
                    if isinstance(k, str) and (v is None or (isinstance(v, (int, float)) and not isinstance(v, bool)))}
            tests = {k: v for k, v in (line.get("tests") or {}).items() if isinstance(k, str) and v in ("pass", "fail")}
            explicit.append(it.Candidate(
                order=line["_order"], key=f"{folder['ref']}#{line['id']}", t=rules.parse_ts(line["_first_t"]),
                t_text=rules.as_written(line["_first_t"]),
                source=folder["ref"],
                commits=[c.lower() for c in line.get("commits") or [] if isinstance(c, str) and it.SHA.match(c.lower())],
                branch=line.get("branch") if isinstance(line.get("branch"), str) else None,
                title=line.get("title") if isinstance(line.get("title"), str) else None,
                parent=scoped(line.get("parent")), sibling_of=scoped(line.get("sibling_of")), kpis=kpis, tests=tests))
        # WHY absorbed (one design point, one candidate): a declared candidate that names a main commit is that commit's
        # iteration, evaluated by its runs, never a second point beside it
        by_sha: dict[str, list[RunRef]] = {}
        for ref in refs:
            if ref.channel == "release":
                by_sha.setdefault(ref.sha[:it.SHA_LEN], []).append(ref)
        absorbed: dict[str, str] = {}
        for cand in explicit:
            for sha, group in by_sha.items():
                if any(it.same_commit(sha, c) for c in cand.commits) and it.main_key(sha) not in absorbed:
                    absorbed[it.main_key(sha)] = cand.key
                    # WHY its commit's place: a candidate declared after the fact stands where its commit was first
                    # evaluated, so declaring it never moves it, nor renumbers what came after
                    first = min(group, key=lambda r: (r.when, r.order))
                    if first.when < cand.t:
                        cand.t, cand.t_text = first.when, rules.as_written(first.run["t"])
        main = []
        for sha, group in by_sha.items():
            if it.main_key(sha) in absorbed:
                continue
            first = min(group, key=lambda r: (r.when, r.order))
            facets = first.run.get("facets") or {}
            main.append(it.Candidate(key=it.main_key(sha), t=first.when, t_text=rules.as_written(first.run["t"]),
                                     source="main", commits=[sha],
                                     branch=facets.get("branch") if isinstance(facets.get("branch"), str) else None,
                                     title=self.commit_titles().get(sha)))
        for cand in explicit:
            cand.parent = absorbed.get(cand.parent, cand.parent) if cand.parent else None
            cand.sibling_of = absorbed.get(cand.sibling_of, cand.sibling_of) if cand.sibling_of else None
        return main + explicit

    def commit_titles(self) -> dict[str, str]:
        """Commit titles from the spec producer's history grid (PEP 0012), when it has one: a name for a main point."""

        out: dict[str, str] = {}
        for folder in self.track.spec_folders:
            grid = _json(Path(folder["path"]) / "history_grid.json")
            for commit in (grid or {}).get("commits") or []:
                if isinstance(commit, dict) and isinstance(commit.get("sha"), str) and isinstance(commit.get("title"), str):
                    out.setdefault(commit["sha"].lower()[:it.SHA_LEN], commit["title"])
        return out

    def iterations(self, rows: list[dict]) -> dict[str, Any] | None:
        active = [r for r in rows if r["status"] == "active"]
        shall = [r for r in active if r["verb"] == "shall"]
        if not shall and self.objective is None and not self.declared and not self.lines:
            return None
        directions = {row["id"]: row.get("direction") for row in self.kpi_rows}
        titles = {row["id"]: row.get("title") for row in self.kpi_rows}
        views = [{k: v for k, v in view.items() if not k.startswith("_")} for view in self.items]
        ruler = it.ruler_of(self.objective, views, directions, titles)
        self.problems += [f"vibe-objective: {p}" if not p.startswith("vibe-objective") else p for p in ruler["problems"]]
        objective = ruler["objective"]
        needed = list(dict.fromkeys([*(t["id"] for t in objective["terms"]),
                                     *(r["kpi"]["id"] for r in active if isinstance(r.get("kpi"), dict))]))
        ordered = it.assign(self.candidates())
        by_view = {v["id"]: v for v in views if v["status"] == "active"}
        refs = self.run_refs()
        scores, details = [], []
        for cand in ordered:
            if cand.source == "main":
                mine = [r for r in refs if r.channel == "release" and it.same_commit(r.sha, cand.commits[0])]
            else:
                mine = [r for r in refs if any(it.same_commit(r.sha, c) for c in cand.commits)]
            kpis = {k: (cand.kpis[k] if k in cand.kpis else self.kpi_at_commits(k, cand.commits)) for k in needed}
            where = f"at {cand.commits[0][:7]}" if cand.commits else f"in {cand.source}"
            ev = self.evidence(mine, where, {k: v for k, v in kpis.items() if v is not None}, cand.tests)
            ev.kpi_where = where
            judged = {sid: si.result_of(view, ev)["result"] for sid, view in by_view.items()}
            failing = [r["id"] for r in shall if judged.get(r["id"]) == "fail"]
            passing = sum(1 for r in shall if judged.get(r["id"]) == "pass")
            shall_pct = si.pct(passing, len(shall))
            scores.append(it.Scored(failing, shall_pct, it.objective_of(objective, shall_pct, ev.kpis)))
            details.append({"shall_pct": shall_pct, "shall_passing": passing, "shall_total": len(shall),
                            "objective": scores[-1].objective, "kpis": {k: kpis[k] for k in needed},
                            **({"failing": failing} if failing else {})})
        judged_all = it.verdicts(scores, objective["direction"])
        ids = {cand.key: cand.id for cand in ordered}
        items, best = [], []
        for cand, score, verdict in zip(ordered, details, judged_all):
            item = {"id": cand.id, "gen": cand.gen, "variant": cand.variant, "key": cand.key,
                    "parent": ids.get(cand.parent_key) if cand.parent_key else None, "t": cand.t_text,
                    "commits": cand.commits, "source": cand.source}
            if cand.branch:
                item["branch"] = cand.branch
            if cand.title:
                item["title"] = cand.title
            if cand.by:
                item["by"] = issues.who_of(cand.by)
            item.update({"score": score, "verdict": verdict["verdict"], "why": verdict["why"],
                         "best_so_far": verdict["best_so_far"]})
            if cand.problems:
                self.problems += [f"iteration {cand.id} ({cand.key}): {p}" for p in cand.problems]
            items.append(item)
            # WHY the holder and its shall %: the chart's step line on either y (objective, shall %) is drawn from
            # these alone, so the page never folds the verdicts itself (PEP 0011 §6)
            holder = verdict["best_index"]
            best.append({"id": cand.id, "t": cand.t_text, "value": verdict["best_so_far"],
                         "holder": ordered[holder].id if holder is not None else None,
                         "shall_pct": details[holder]["shall_pct"] if holder is not None else None})
        frozen = self.frozen_at()
        return {"items": items, "best_so_far": best,
                "ruler": {"objective": objective, "shall": ruler["shall"], "should": ruler["should"],
                          "hash": ruler["hash"], "frozen_at": frozen}}

    def proof_timeline(self, sid: str) -> tuple[bool, list[tuple[datetime, str]], str]:
        """``(guarded, timeline, why when unguarded)`` of the spec item ``sid`` for a row that became it (PEP 0018's
        F-1): its verification at each counted measurement on main, ``pass`` | ``fail`` | ``not_run``, oldest first, so
        the row's proof follows the item through PEP 0016's lifecycle unchanged (green, watching, closed, regressed).
        Guarded only by evidence that can pass or fail: linked tests, or a KPI with a bound."""

        view = next(({k: v for k, v in v.items() if not k.startswith("_")} for v in self.items if v["id"] == sid), None)
        if view is None:
            return False, [], f"its spec item {sid} is withdrawn"
        if view["status"] == "deferred":
            return False, [], f"its spec item {sid} is deferred (Future)"
        release = [r for r in self.run_refs() if r.channel == "release"]
        now = self.evidence(release, "on main", self.kpi_now())
        kpi = view.get("kpi") if isinstance(view.get("kpi"), dict) else None
        if view["verify"] == "test" or (view["verify"] in si.INDIRECT and si.linked(view, now)):
            if not si.linked(view, now):
                return False, [], f"its spec item {sid} has no test linked yet"
            marks = []
            for when in sorted({r.when for r in release}):
                ev = self.evidence([r for r in release if r.when <= when], "on main", {})
                marks.append((when, {"pass": "pass", "fail": "fail"}.get(si.result_of(view, ev)["result"], "not_run")))
            return True, marks, ""
        if kpi is not None and kpi.get("op") not in si.DIRECTIONS:
            marks = []
            for point in self.counted_points(kpi["id"]):
                ok = si.holds(point.get("value"), kpi.get("op"), kpi)
                marks.append((rules.parse_ts(point["t"]), "pass" if ok else "fail" if ok is False else "not_run"))
            return True, marks, ""
        if kpi is not None:
            return False, [], f"its spec item {sid} is an objective: a direction to push, never pass or fail"
        return False, [], f"its spec item {sid} has no test or KPI that can verify it yet"

    def frozen_at(self) -> str | None:
        """Since when the ruler stands as it is: the newest spec record of this track that set a field the ruler reads
        (an add, a verb, a method, a status, tests, a KPI bound, a withdraw), or an edit of its vibe-objective. WHY not a
        statement's wording: a reworded requirement scores every candidate the same."""

        ruled = {"verb", "verify", "status", "tests", "kpi", "withdrawn"}
        times = [r["ts"] for r in self.st.records if r.get("track") == self.track.id and (
            (r["type"] == "spec" and (r.get("kind") == "added" or ruled & set(r)))
            or (r["type"] == "edit" and r.get("key") == "vibe-objective"))]
        return rules.as_written(max(times, key=rules.parse_ts)) if times else None


def compute_all(st: Any) -> dict[str, dict[str, Any]]:
    """``{track id: {"items", "score", "iterations", "index"}}`` for every track with something to say (a spec item, a
    ``vibe-objective`` or a declared candidate); the rest are left out, so their bundles stay byte for byte."""

    folded, problems = si.fold(st.records)
    for problem in problems:
        track = st.tracks.get(problem["track"])
        if track is not None:
            track.problems.append({"where": "records", "what": problem["what"]})
    views: dict[str, list[dict]] = {}
    for (tid, _sid), item in folded.items():
        if tid in st.tracks:
            view = si.view(item)
            if view is not None:
                view["_item"] = item
                views.setdefault(tid, []).append(view)
    declared = it.fold_records(st.records)
    out: dict[str, dict[str, Any]] = {}
    for tid in sorted(st.tracks):
        track = st.tracks[tid]
        items = sorted(views.get(tid, []), key=lambda v: natural(v["id"]))
        # in the order said (the fold's), so two candidates declared in one second keep that order
        mine = [d for (t, _k), d in declared.items() if t == tid and d.fields.get("withdrawn") is not True]
        # each producer line once: a folder read from two machines (the writer's copy first) holds the same lines
        lines, keys = [], set()
        for folder in [*track.folders, *track.spec_extra]:
            for line in it.latest_lines(folder.get("iterations") or []):
                if (folder["ref"], line["id"]) not in keys:
                    keys.add((folder["ref"], line["id"]))
                    lines.append((folder, line))
        objective = track.data.get("vibe-objective")
        if not items and not mine and not lines and objective is None:
            continue
        block = Block(st, track, items, mine, lines, objective)
        rows = block.item_rows()
        result: dict[str, Any] = {"items": rows, "score": si.score_of(rows) if rows else None,
                                  "index": {row["id"]: row for row in rows}, "block": block}
        result["iterations"] = block.iterations(rows)
        for problem in block.problems:
            track.problems.append({"where": f"tracks/{tid}.md", "what": problem})
        out[tid] = result
    return out


def attach_feedback(blocks: dict[str, dict[str, Any]], rows: list[dict]) -> None:
    """Each spec item lists the feedback rows (and issues) that say they became it, as sources, without a second copy
    of their words: the row's id, which way it cut and its title. Then each item's lint, which reads its sources."""

    for row in rows:
        became = row.get("became")
        if not isinstance(became, dict) or became.get("missing"):
            continue
        block = blocks.get(row["track"])
        item = (block or {}).get("index", {}).get(became.get("id"))
        if item is None:
            continue
        if any(s.get("kind") == "feedback" and s.get("ref") == row["id"] for s in item["sources"]):
            continue
        item["sources"].append({"kind": "feedback", "ref": row["id"], "auto": True,
                                "polarity": row.get("polarity", "negative"), "title": row["title"][:200]})
    for block in blocks.values():
        for item in block["items"]:
            lint = si.lint_of(item)
            if lint:
                item["lint"] = lint


def _jsonl(path: Path) -> list[dict]:
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return []
    bodies = text.split("\n")
    if bodies and bodies[-1].strip():
        bodies = bodies[:-1]
    out = []
    for body in bodies:
        try:
            line = json.loads(body) if body.strip() else None
        except ValueError:
            continue
        if isinstance(line, dict):
            out.append(line)
    return out


def _json(path: Path) -> dict | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else None
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


__all__ = ["Block", "attach_feedback", "compute_all", "natural"]
