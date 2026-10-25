"""``vt export``, ``vt serve --as`` and ``vt share apply`` (core lane G; PEP 0011 §4, §6).

    python3 -m pytest -q tests/test_export.py          (from the repo root)

Every test runs on a writable copy of ``fixtures/spaces`` with the fixture clock (fixtures/README.md). What must hold:

- **The canary.** Strings planted in every field the allowlist drops (an account, a cwd, open links, ask text, a
  machine's name, an adapter's problem, a proposal's value, an answer's choice, the person's email, a record's account,
  a catalog's links and media roots, a run's source and labels, a note's front matter, a problem line) are in the
  owner bundle or in a file the export copies, and in NO byte of either fixture share's export. Mutation-tested red
  once by hand: keeping a session row's ``account`` turns it red (see the lane's handoff).
- **A public share never gains a re-parented child**, and an emails share with ``subtree: true`` does.
- **Restricted, not stripped:** a project shared without its tracks reads its `` in <track>`` headline and done-when
  as unknown, and its roll-up covers the shared tracks only.
- **The leak scan runs before the first write**: a planted absolute path refuses the export and writes nothing, and
  each projection mutation (keeping a dropped field) is refused by the allowlist.
- **Rewrites only on change**, ``bundle.json`` included; a track that leaves the share leaves the export.
- Every export passes ``vt check --strict``; ``vt serve --as`` serves exactly the export with every capability off;
  ``vt share apply`` prints Access and Worker steps and writes nothing.
"""

from __future__ import annotations

import http.client
import io
import json
import re
import shutil
import tempfile
import threading
import unittest
from contextlib import redirect_stdout
from datetime import timedelta
from pathlib import Path
from unittest import mock

from vibetracks.core import check, export, rules, share, state

REPO = Path(__file__).resolve().parents[1]
FIXTURES = REPO / "fixtures"
CONTEXT = json.loads((FIXTURES / "expected" / "context.json").read_text(encoding="utf-8"))
H1, H2 = "b55e9683-7854-4121-a56a-9bae7c3ab1da", "0f1e2d3c-4b5a-4968-8776-5a4b3c2d1e0f"
NOW = rules.parse_ts(CONTEXT["now"])
EVENTS = Path("spaces/home/events") / H1
RECORDS = Path("spaces/work/records") / H1


class Scratch(unittest.TestCase):
    """A writable copy of fixtures/spaces, and the fixture machine's context over it."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        shutil.copytree(FIXTURES / "spaces", self.root / "spaces")

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def ctx(self, now=NOW, host: str = H1, writers: dict[str, str] | None = None) -> state.Context:
        spaces = [state.Space(name, self.root / value["path"], (writers or {}).get(name, value["writer"]))
                  for name, value in sorted(CONTEXT["spaces"].items())]
        return state.Context(now=now, host=host, host_name=CONTEXT["host_name"], person=CONTEXT["person"],
                             vt=CONTEXT["vt"], home=CONTEXT["home_space"], spaces=spaces, hosts=CONTEXT["hosts"])

    def share(self, ctx: state.Context, name: str) -> export.Share:
        return export.find_share(export.load_shares(ctx)[0], name)

    def edit_lines(self, rel: Path, change) -> None:
        for path in sorted((self.root / rel).glob("*.jsonl")):
            lines = [json.loads(body) for body in path.read_text(encoding="utf-8").splitlines() if body.strip()]
            path.write_text("".join(json.dumps(change(line)) + "\n" for line in lines), encoding="utf-8")

    def edit_json(self, rel: str, change) -> None:
        path = self.root / rel
        path.write_text(json.dumps(change(json.loads(path.read_text(encoding="utf-8"))), indent=1) + "\n",
                        encoding="utf-8")

    def write_share(self, space: str, sid: str, body: str) -> None:
        (self.root / "spaces" / space / "shares" / f"{sid}.yaml").write_text(body, encoding="utf-8")

    def built(self, ctx: state.Context, name: str) -> export.Built:
        return export.build(ctx, self.share(ctx, name))


def every_byte(files: dict[str, bytes]) -> str:
    return "\n".join(f"== {path}\n" + data.decode("utf-8", errors="replace") for path, data in sorted(files.items()))


def written(folder: Path) -> dict[str, bytes]:
    return {p.relative_to(folder).as_posix(): p.read_bytes() for p in sorted(folder.rglob("*")) if p.is_file()}


# ---------------------------------------------------------------- the canary


class CanaryTest(Scratch):
    def plant(self) -> None:
        def event(line: dict) -> dict:
            if line["type"] in ("session.start", "session.update"):
                line["account"] = "canary-account"
                if line.get("open"):
                    line["open"] = [{"label": "Resume", "command": "claude --resume canary-open-command"}]
            if line["type"] == "ask.open" and line.get("text"):
                line["text"] = "canary-ask-text"
            return line

        self.edit_lines(EVENTS, event)

        def live(doc: dict) -> dict:
            for adapter in doc.get("adapters") or []:
                adapter["problem"] = "canary-adapter-problem in /home/canary/.claude"
            return doc

        self.edit_json(f"{EVENTS}/live.json", live)
        laptop = f"spaces/home/hosts/{H2}/events/{H2}/live.json"
        self.edit_json(laptop, lambda doc: {**doc, "host_name": "canary-laptop-name"})

        def record(line: dict) -> dict:
            line["by"]["account"] = "canary-by-account"
            if line["type"] == "edit":
                line["value"] = "canary-proposal-value"
            if line["type"] == "answer":
                line.update(choice="other", text="canary-answer-text")
            return line

        self.edit_lines(RECORDS, record)

        def catalog(doc: dict) -> dict:
            doc["links"] = {"run": "https://canary.invalid/canary-catalog-link/{run_id}"}
            doc["media_roots"] = ["/home/canary-media-root"]
            doc["kpis"][0]["links"] = {"page": "https://canary.invalid/canary-kpi-link"}
            return doc

        self.edit_json("spaces/work/producers/syn/kpi_catalog.json", catalog)
        self.edit_lines(Path("spaces/work/producers/syn"), lambda line: {
            **line, "labels": {**(line.get("labels") or {}), "canary": "canary-run-label"},
            "source": {"canary": "canary-run-source"}} if line.get("schema") == "vt-run/1" else line)
        note = self.root / "spaces/work/tracks/t-claim.md"
        note.write_text(note.read_text(encoding="utf-8").replace("vibe-track: 1\n", "vibe-track: 1\nx-canary: "
                                                                 "canary-note-front-matter\n", 1), encoding="utf-8")
        # a note whose parent is missing: its problem line (owner bundle only) names the canary
        (self.root / "spaces/work/tracks/orphan.md").write_text(
            "---\nvibe-track: 1\nvibe-id: orphan\nvibe-title: Orphan\nvibe-parent: canary-missing-parent\n---\n",
            encoding="utf-8")
        # contract C: a spec block whose failing tests and tree ref stay home (v1); contract B: host-local refs
        spec = self.root / "spaces/work/producers/spec-canary-slug"
        (spec / "items").mkdir(parents=True)
        (spec / "runs_table.jsonl").write_text(json.dumps({
            "schema": "vt-run/1", "run_id": "r1", "t": "2026-10-09T10:00:00Z", "items": {"path": "items/r1.jsonl"},
            "facets": {"suite": "unit", "channel": "release", "sha": "abc1234", "branch": "main", "dirty": False},
            "metrics": {"run": 2, "passed": 1, "failed": 1, "skipped": 0}}) + "\n", encoding="utf-8")
        (spec / "items" / "r1.jsonl").write_text(json.dumps({
            "schema": "vt-spec-check/1", "item_id": "unit:canary-failing-test", "title": "canary-failing-title",
            "success": False, "purposes": {"F-1": "canary-failing-purpose"}}) + "\n", encoding="utf-8")
        (spec / "tree.json").write_text('{"schema": "vt-spec-tree/1"}\n', encoding="utf-8")
        local = self.root / "canary-local"
        local.mkdir()
        (local / "README.md").write_text("# canary-local-readme\n", encoding="utf-8")
        busy = self.root / "spaces/work/tracks/t-busy.md"
        busy.write_text(busy.read_text(encoding="utf-8").replace("vibe-track: 1\n", "vibe-track: 1\n"
                        f"vibe-readme: {{local: {json.dumps(str(local / 'README.md'))}}}\n"
                        f"vibe-tabs: [{{title: Local, path: {{local: {json.dumps(str(local / 'README.md'))}}}}}]\n", 1),
                        encoding="utf-8")
        note.write_text(note.read_text(encoding="utf-8").replace("vibe-track: 1\n", "vibe-track: 1\nvibe-spec: {repo: "
                        "github.com/example/robot, slug: canary-slug, suites: {unit: {runner: pytest, start: t}}}\n", 1),
                        encoding="utf-8")

    #: Never in an export, at any include level: what the canary planted, and what the fixture already holds there.
    NEVER = ["canary", "owner@example.com", H1, H2, "/home/", "claude://", "--resume", "example.invalid", "audits/",
             "fixa", "11111111-0000-4000-8000", "22222222-0000-4000-8000", "toolu_fix0005", "Which gripper should",
             "f/local/"]

    def test_no_dropped_field_reaches_either_share(self) -> None:
        self.plant()
        ctx = self.ctx()
        owner = state.compute(ctx)
        owner_bytes = every_byte({k: v.encode() for k, v in state.bundle_files(owner).items()})
        # the canary is planted where the owner bundle shows it (or in a file the export copies): never vacuous
        for planted in ("canary-account", "canary-ask-text", "canary-open-command", "canary-adapter-problem",
                        "canary-laptop-name", "canary-by-account", "canary-proposal-value", "canary-missing-parent", "owner@example.com", "/home/fix", "claude --resume",
                        "canary-failing-test", "canary-failing-title", "canary-failing-purpose",
                        "producers/spec-canary-slug/tree.json", "f/local/"):
            self.assertIn(planted, owner_bytes, f"{planted} never reached the owner bundle: the canary is vacuous")
        self.assertEqual(owner["tracks"]["t-claim"]["spec"]["pass"], 1, "the spec counts themselves do travel")
        for rel, planted in (("producers/syn/kpi_catalog.json", "canary-catalog-link"),
                             ("producers/syn/kpi_catalog.json", "canary-media-root"),
                             ("producers/syn/runs_table.jsonl", "canary-run-source"),
                             ("tracks/t-claim.md", "canary-note-front-matter")):
            self.assertIn(planted, (self.root / "spaces/work" / rel).read_text(encoding="utf-8"))
        for name in ("me", "public"):
            built = self.built(ctx, name)
            self.assertEqual(built.findings, [], f"{name}: the clean projection was refused")
            text = every_byte(built.files)
            leaked = [s for s in self.NEVER if s.lower() in text.lower()]
            self.assertEqual(leaked, [], f"{name} export holds dropped strings: {leaked}")
            out = self.root / "out" / name
            export.write(built, out, ctx.now)
            self.assertEqual(written(out), built.files)
        me = self.built(ctx, "me").files
        # the me share includes runs and reports; the copies were projected, not stripped by luck
        self.assertIn("evidence/work/producers/syn/runs_table.jsonl", me)
        self.assertIn("evidence/work/producers/syn/kpi_catalog.json", me)
        self.assertNotIn("links", json.loads(me["evidence/work/producers/syn/kpi_catalog.json"]))
        spec = json.loads(me["tracks/t-claim.json"])["spec"]
        self.assertEqual((spec["pass"], spec["fail"], spec["sha"]), (1, 1, "abc1234"), "contract C: the counts travel")
        self.assertEqual(set(spec) & {"failing", "tree"}, set(), "contract C: failing tests and the tree stay home")

    def test_session_rows_are_hashed_and_stable(self) -> None:
        ctx = self.ctx()
        doc = json.loads(self.built(ctx, "me").files["tracks/t-openask.json"])
        sids = [s["sid"] for s in doc["sessions"]]
        self.assertTrue(all(re.fullmatch(r"claude-code:[0-9a-f]{12}", s) for s in sids), sids)
        self.assertEqual(sids, [s["sid"] for s in json.loads(self.built(ctx, "me").files["tracks/t-openask.json"])
                                ["sessions"]])
        self.assertNotEqual(export.hash_sid("claude-code:x", "vt-share/1 home/me"),
                            export.hash_sid("claude-code:x", "vt-share/1 work/public"), "linkable across shares")
        for row in doc["sessions"]:
            self.assertFalse({"host", "host_name", "account", "open"} & set(row), row)
        # an ask's opt-in text stays home: the why says the label
        self.assertNotIn("Ship the probe", doc["summary"]["state"]["why"])
        self.assertIn("(Decide)", doc["summary"]["state"]["why"])


# ---------------------------------------------------------------- restricted to the share's tracks


class RestrictedTest(Scratch):
    def test_a_public_share_never_gains_a_reparented_child(self) -> None:
        note = self.root / "spaces/work/tracks/t-busy.md"
        note.write_text(note.read_text(encoding="utf-8").replace("vibe-parent: fixture-robotics",
                                                                 "vibe-parent: t-claim"), encoding="utf-8")
        self.write_share("work", "company", "schema: vt-share/1\nid: company\naudience:\n  domains: [example.org]\n"
                         "tracks: [t-claim]\n")
        ctx = self.ctx()
        owner = {t["id"]: t for t in state.compute(ctx)["state"]["tracks"]}
        self.assertEqual(owner["t-claim"]["children"], ["t-busy"], "the re-parenting didn't take")
        for name in ("public", "company"):
            files = self.built(ctx, name).files
            summary = json.loads(files["state.json"])["tracks"]
            self.assertEqual([t["id"] for t in summary], ["t-claim"], name)
            self.assertEqual(summary[0]["children"], [], name)
            self.assertIsNone(summary[0]["rollup"], name)
            self.assertNotIn("tracks/t-busy.json", files)
            self.assertNotIn("t-busy", every_byte(files), name)
        # the owner's own emails share with subtree: true does take the child, as it comes
        me = json.loads(self.built(ctx, "me").files["state.json"])["tracks"]
        self.assertIn("t-busy", next(t for t in me if t["id"] == "t-claim")["children"])

    def test_a_project_without_its_tracks_reads_unknown_never_their_numbers(self) -> None:
        self.write_share("home", "board", "schema: vt-share/1\nid: board\naudience:\n  emails: [board@example.org]\n"
                         "tracks: [fixture-robotics]\n")
        ctx = self.ctx()
        owner = state.compute(ctx)
        project = next(t for t in owner["state"]["tracks"] if t["id"] == "fixture-robotics")
        self.assertEqual(project["headline"]["track"], "t-claim")
        self.assertTrue(project["children"])
        files = self.built(ctx, "board").files
        summary = json.loads(files["state.json"])["tracks"]
        self.assertEqual([t["id"] for t in summary], ["fixture-robotics"])
        self.assertIsNone(summary[0]["headline"], "a number read from a track the share leaves out")
        self.assertEqual(summary[0]["children"], [])
        self.assertIsNone(summary[0]["rollup"], "a roll-up over tracks the share leaves out")
        detail = json.loads(files["tracks/fixture-robotics.json"])
        self.assertEqual(detail["destination"]["conditions"],
                         [{"cond": "gate:gate.success_floor in a track this share leaves out", "met": None,
                           "why": "read from a track this share leaves out"}])
        self.assertNotIn("t-claim", every_byte(files))
        self.assertEqual(json.loads(files["bundle.json"])["audience"],
                         {"kind": "share", "space": "home", "share": "board", "public": False})

    def test_only_the_home_space_may_name_another_spaces_tracks(self) -> None:
        self.write_share("work", "mixed", "schema: vt-share/1\nid: mixed\naudience:\n  public: true\n"
                         "tracks: [t-claim, side-project]\n")
        ctx = self.ctx()
        built = self.built(ctx, "mixed")
        self.assertEqual([t["id"] for t in json.loads(built.files["state.json"])["tracks"]], ["t-claim"])
        self.assertTrue(any("side-project" in n and "own space" in n for n in built.notes), built.notes)
        me = self.built(ctx, "me")      # home: names fixture-robotics of space work
        self.assertIn("tracks/fixture-robotics.json", me.files)

    def test_subtree_leaves_out_archived_tracks_unless_named(self) -> None:
        note = self.root / "spaces/work/tracks/t-paused.md"
        text = note.read_text(encoding="utf-8")
        note.write_text(re.sub(r"vibe-status: \w+", "vibe-status: archived", text), encoding="utf-8")
        ctx = self.ctx()
        self.assertIn("vibe-status: archived", note.read_text(encoding="utf-8"))
        self.assertNotIn("tracks/t-paused.json", self.built(ctx, "me").files)
        self.write_share("home", "named", "schema: vt-share/1\nid: named\naudience:\n  emails: [owner@example.com]\n"
                         "tracks: [fixture-robotics, t-paused]\nsubtree: true\n")
        self.assertIn("tracks/t-paused.json", self.built(ctx, "named").files)


# ---------------------------------------------------------------- the leak scan and the writes


class ScanTest(Scratch):
    def test_a_planted_path_refuses_the_export_and_writes_nothing(self) -> None:
        ctx = self.ctx()
        out = self.root / "spaces/work/exports/public"
        rows = export.run(ctx, ["public"])
        self.assertEqual(rows[0]["status"], "done")
        before = written(out)
        readme = self.root / "spaces/work/tracks/t-claim/README.md"
        readme.write_text(readme.read_text(encoding="utf-8") + "\nThe bench lives in /home/someone/bench.\n",
                          encoding="utf-8")
        rows = export.run(ctx, ["public"])
        self.assertEqual(rows[0]["status"], "refused")
        self.assertEqual({(f["file"], f["kind"]) for f in rows[0]["findings"]},
                         {("evidence/work/tracks/t-claim/README.md", "absolute path")})
        self.assertEqual(written(out), before, "a refused export changed bytes in the space")
        shutil.rmtree(out)
        self.assertEqual(export.run(ctx, ["public"])[0]["status"], "refused")
        self.assertFalse(out.exists(), "the first write happened before the scan")

    def test_each_projection_mutation_is_refused(self) -> None:
        """Keep one dropped field in the projection: the allowlist and the scan refuse every one."""

        ctx = self.ctx()
        real_session, real_bundle, real_copy = export.Projector.session, export.Projector.bundle, export.Projector.copy_bytes
        keep_account = lambda self_, row: {**real_session(self_, row), "account": "fixa"}  # noqa: E731
        keep_person = lambda self_, by: dict(by)  # noqa: E731
        keep_names = lambda self_: {**real_bundle(self_), "as_of": [{"name": "ws", "as_of": None}]}  # noqa: E731

        def keep_links(self_, path, item):
            data = real_copy(self_, path, item)
            if item.kind == "catalog":
                doc = json.loads(data)
                doc["links"] = {"run": "https://example.invalid/r"}
                data = json.dumps(doc).encode()
            return data

        real_summary = export.Projector.summary
        keep_inputs = lambda self_, s: {**real_summary(self_, s), "inputs": []}  # noqa: E731
        cases = [("session", keep_account, "me", "sessions[0].account"),
                 ("by", keep_person, "me", "by.person"),
                 ("bundle", keep_names, "public", "as_of[0].name"),
                 ("copy_bytes", keep_links, "public", "links"),
                 ("summary", keep_inputs, "public", "inputs")]
        for attribute, mutant, name, needle in cases:
            with mock.patch.object(export.Projector, attribute, mutant):
                findings = self.built(ctx, name).findings
            self.assertTrue(any(needle in f["what"] and f["kind"] == "field outside the allowlist" for f in findings),
                            f"keeping {needle} was not refused: {findings[:3]}")

    def test_a_timeline_ref_never_adds_a_file_the_levels_leave_out(self) -> None:
        ctx = self.ctx()
        st = export.ShareState(ctx, self.share(ctx, "public"))       # evidence: summary (catalog and series only)
        projector = export.Projector(ctx, st.share, st, st.compute())
        projector.build()
        self.assertIsNone(projector.copied("f/work/self/producers/syn/runs_table.jsonl"))
        self.assertNotIn("evidence/work/producers/syn/runs_table.jsonl", projector.copies)
        self.assertEqual(projector.copied("f/work/self/producers/syn/kpi_series.jsonl"),
                         "evidence/work/producers/syn/kpi_series.jsonl")

    def test_the_scan_names_each_kind(self) -> None:
        share_ = export.Share("work", "public", {"audience": {"public": True}, "tracks": ["t-claim"]}, Path("x"))
        secrets = export.Secrets(hosts={H1}, names={"laptop"}, sids={"claude-code:abc12345", "abc12345"})
        text = {"evidence/a.md": ("C:\\Users\\x and ~/notes and file:///etc and a@b.example and logo@2x.png and "
                                  f"{H1} on laptop for claude-code:abc12345\n").encode()}
        found = {f["kind"] for f in export.scan(export.Built(share_, text), secrets)}
        self.assertEqual(found, {"absolute path", "email outside the audience", "machine id", "machine name",
                                 "raw session id"})
        fine = {"evidence/b.md": b"https://example.com/home/x and laptops and logo@2x.png\n"}
        self.assertEqual(export.scan(export.Built(share_, fine), secrets), [])

    def test_rewrites_only_on_change(self) -> None:
        ctx = self.ctx()
        first = export.run(ctx, ["public", "me"])
        self.assertTrue(all(r["status"] == "done" and r["written"] for r in first))
        again = export.run(ctx, ["public", "me"])
        self.assertEqual([r["written"] for r in again], [[], []], "an unchanged export was rewritten")
        later = export.run(self.ctx(now=NOW + timedelta(minutes=2)), ["public"])
        self.assertEqual(later[0]["written"], [], "only the clock moved; bundle.json must not be rewritten")
        point = {"schema": "vt-kpi-point/1", "t": "2026-10-09T18:30:00Z", "status": "measured",
                 "labels": {"role": "champion"}, "kpi": "sppm", "value": 15.0, "n": 30}
        with (self.root / "spaces/work/producers/syn/kpi_series.jsonl").open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(point) + "\n")
        changed = export.run(self.ctx(now=NOW + timedelta(minutes=3)), ["public"])[0]["written"]
        self.assertIn("evidence/work/producers/syn/kpi_series.jsonl", changed)
        self.assertIn("tracks/t-claim.json", changed)
        self.assertEqual(changed[-1], "bundle.json", "bundle.json goes last, after the files it points at")
        self.assertNotIn("evidence/work/producers/syn/models_catalog.json", changed)

    def test_a_track_that_leaves_the_share_leaves_the_export(self) -> None:
        ctx = self.ctx()
        export.run(ctx, ["me"])
        out = self.root / "spaces/home/exports/me"
        self.assertTrue((out / "tracks/side-project.json").is_file())
        self.write_share("home", "me", "schema: vt-share/1\nid: me\naudience:\n  emails: [owner@example.com]\n"
                         "tracks: [fixture-robotics]\nsubtree: true\n")
        row = export.run(ctx, ["me"])[0]
        self.assertIn("tracks/side-project.json", row["removed"])
        self.assertFalse((out / "tracks/side-project.json").exists())

    def test_exports_pass_the_strict_check(self) -> None:
        ctx = self.ctx()
        self.assertTrue(all(r["status"] == "done" for r in export.run(ctx)))
        with redirect_stdout(io.StringIO()):
            code, report, _args = check.run(["--strict", str(self.root / "spaces/home/exports"),
                                             str(self.root / "spaces/work/exports")])
        self.assertEqual(report.count("error"), 0, report.as_dict())
        self.assertEqual(code, 0)

    def test_vt_tick_runs_the_export_through_its_seam(self) -> None:
        from vibetracks.core import config as core_config
        from vibetracks.core import service

        path = self.root / "vthome" / "config.toml"
        path.parent.mkdir()
        path.write_text(f'home = "home"\n[spaces.home]\npath = "{self.root / "spaces/home"}"\nwriter = "{H1}"\n'
                        f'[spaces.work]\npath = "{self.root / "spaces/work"}"\nwriter = "{H1}"\n', encoding="utf-8")
        with mock.patch("vibetracks.core.state._this_host", return_value=(H1, "ws")):
            row = service.run_step("export", "vibetracks.core.export", "G", core_config.read_config(path), NOW)
        self.assertEqual(row["status"], "done", row)
        self.assertEqual({r["share"]: r["status"] for r in row["detail"]["shares"]}, {"home/me": "done", "work/public": "done"})
        self.assertTrue((self.root / "spaces/work/exports/public/bundle.json").is_file())

    def test_only_the_writer_writes_and_expired_shares_are_not_written(self) -> None:
        # space work's writer is the laptop now; this machine (ws) reads its notes and shares from the laptop's copy
        peer = self.root / "spaces/work/hosts" / H2
        for name in ("tracks", "shares"):
            shutil.copytree(self.root / "spaces/work" / name, peer / name)
        shutil.copyfile(self.root / "spaces/work/space.yaml", peer / "space.yaml")
        ctx = self.ctx(writers={"work": H2})
        self.assertEqual([r["share"] for r in export.run(ctx)], ["home/me"], "only the spaces this machine writes")
        rows = export.run(ctx, ["public"])
        self.assertEqual(rows[0]["status"], "refused")
        self.assertIn("not the writer", rows[0]["text"])
        self.assertEqual(export.run(ctx, ["public"], to=self.root / "preview")[0]["status"], "done")
        self.write_share("work", "old", "schema: vt-share/1\nid: old\naudience:\n  public: true\ntracks: [t-claim]\n"
                         "expires: 2026-10-01\n")
        row = next(r for r in export.run(self.ctx()) if r["share"] == "work/old")
        self.assertEqual(row["status"], "expired")
        self.assertFalse((self.root / "spaces/work/exports/old").exists())


# ---------------------------------------------------------------- vt serve --as, vt share apply


class ServeAsTest(Scratch):
    def test_serve_as_shows_exactly_the_export_with_no_capability(self) -> None:
        from vibetracks.views import config as serve_config
        from vibetracks.views import serve

        home = self.root / "vthome"
        home.mkdir()
        (home / "config.toml").write_text(
            f'person = "owner@example.com"\nhome = "home"\n[spaces.home]\npath = "{self.root / "spaces/home"}"\n'
            f'writer = "{H1}"\n[spaces.work]\npath = "{self.root / "spaces/work"}"\nwriter = "{H1}"\n', encoding="utf-8")
        config = serve_config.load(home=home, host=H1, host_json=self.root / "no-host.json")
        with redirect_stdout(io.StringIO()):
            bundle = serve.preview_bundle(config, "public", CONTEXT["now"])
        self.assertEqual(bundle, home / "preview" / "work-public")
        expected = self.built(self.ctx(), "public").files
        self.assertEqual(written(bundle), expected, "--as must serve exactly the export")
        self.assertFalse((self.root / "spaces/work/exports").exists(), "a preview never writes into the space")
        config.bundle = bundle
        httpd, served = serve.serve(config, 0)
        thread = threading.Thread(target=httpd.serve_forever, daemon=True)
        thread.start()
        try:
            def call(method: str, path: str, body: bytes | None = None, headers: dict | None = None):
                conn = http.client.HTTPConnection("127.0.0.1", served.port, timeout=10)
                conn.request(method, path, body=body, headers={"Host": f"127.0.0.1:{served.port}", **(headers or {})})
                answer = conn.getresponse()
                return answer.status, answer.read()

            status, body = call("GET", "/health")
            health = json.loads(body)
            self.assertEqual(health["audience"], "share")
            self.assertEqual(set(health["capabilities"].values()), {False})
            self.assertEqual(call("GET", "/tracks/t-claim.json")[1], expected["tracks/t-claim.json"])
            self.assertEqual(call("GET", "/evidence/work/producers/syn/kpi_series.jsonl")[0], 200)
            self.assertEqual(call("GET", "/f/work/self/tracks/t-claim.md")[0], 404)
            self.assertEqual(call("GET", "/processes")[0], 404)
            status, _ = call("POST", "/act/answer", json.dumps({"track": "t-claim"}).encode(),
                             {"Origin": f"http://127.0.0.1:{served.port}", "X-VT-Token": served.token,
                              "Content-Type": "application/json"})
            self.assertEqual(status, 403)
        finally:
            httpd.shutdown()
            httpd.server_close()

    def test_serve_as_refuses_a_leaking_export(self) -> None:
        from vibetracks.views import config as serve_config
        from vibetracks.views import serve

        readme = self.root / "spaces/work/tracks/t-claim/README.md"
        readme.write_text("see C:\\Users\\someone\\bench\n", encoding="utf-8")
        home = self.root / "vthome"
        home.mkdir()
        (home / "config.toml").write_text(f'home = "home"\n[spaces.work]\npath = "{self.root / "spaces/work"}"\n'
                                          f'writer = "{H1}"\n', encoding="utf-8")
        config = serve_config.load(home=home, host=H1, host_json=self.root / "no-host.json")
        with self.assertRaises(SystemExit) as raised:
            serve.preview_bundle(config, "work/public", CONTEXT["now"])
        self.assertIn("absolute path", str(raised.exception))
        self.assertFalse((home / "preview" / "work-public").exists())


class ShareApplyTest(Scratch):
    def test_it_prints_the_access_and_worker_steps_and_applies_nothing(self) -> None:
        ctx = self.ctx()
        before = written(self.root / "spaces")
        plan = share.plan(ctx)
        text = share.render(plan)
        self.assertEqual(written(self.root / "spaces"), before)
        rows = {r["share"]: r for r in plan["shares"]}
        self.assertEqual(rows["work/public"]["policy"]["action"], "bypass")
        self.assertEqual(rows["home/me"]["policy"]["include"], {"emails": ["owner@example.com"]})
        self.assertEqual(plan["worker"]["SHARES"]["home/me"]["writer"], H1)
        self.assertNotIn("aud", plan["worker"]["SHARES"]["work/public"])
        self.assertIn("vibetracks.dev/s/home/me/*, policy Allow, Include Emails: owner@example.com", text)
        self.assertIn("vibetracks.dev/s/work/public/*, policy Bypass", text)
        self.assertIn("workers_dev = false and preview_urls = false", text)
        self.assertIn("--as home/me", text)
        self.assertIn("wrangler deploy", text)


if __name__ == "__main__":
    unittest.main()
