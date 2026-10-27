"""The Decisions tab's data (docs/peps/0014): ``vibe-decisions`` on a track note, ``vt state``'s ``decisions``, the
schemas, and ``vt remember --builds-on``.

Every test runs on a throwaway machine (its own HOME, VT_HOME and TMPDIR), as ``tests/test_core_records.py``'s do, and
runs ``vt`` in a subprocess as a person would. The track's records are the frozen oracle's folder
(``tests/fixtures/decisions/peps``), reached through config.toml ``[repos]``; the rows are held to
``tests/fixtures/decisions/oracle.json``, never to a second parse.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from vibetracks.core import schema, state

REPO = Path(__file__).resolve().parents[1]
RECORDS = REPO / "tests" / "fixtures" / "decisions"
ORACLE = {row["id"]: row for row in json.loads((RECORDS / "oracle.json").read_text(encoding="utf-8"))}
REPO_ID = "local/fixture-records"
PERSON = "owner@example.com"


def _clean_env() -> dict[str, str]:
    """This process's env without any agent's session vars: the test itself may run inside an agent session."""

    drop = ("CLAUDE", "CODEX", "VT_", "VIBETRACKS_", "FAKE_", "AI_AGENT", "SPS_")
    return {k: v for k, v in os.environ.items() if not k.startswith(drop)}


class OneMachine(unittest.TestCase):
    """A writer host with one space, ``work``, and one track, ``arm``; ``[repos]`` maps the records' repo."""

    def setUp(self) -> None:
        self.base = Path(tempfile.mkdtemp(prefix="vt-decisions-")).resolve()
        self.addCleanup(shutil.rmtree, self.base, True)
        self.home = self.base / "m"
        (self.home / "tmp").mkdir(parents=True)
        self.env = {**_clean_env(), "HOME": str(self.home), "USERPROFILE": str(self.home),
                    "VT_HOME": str(self.home / ".vibetracks"), "TMPDIR": str(self.home / "tmp"),
                    "PATH": f"/usr/bin{os.pathsep}/bin", "PYTHONPATH": str(REPO), "PYTHONDONTWRITEBYTECODE": "1"}
        self.work = self.home / "spaces" / "work"
        self.ok("init", "--person", PERSON, "--home", "work", "--home-path", str(self.work), "--no-scan")
        config = self.home / ".vibetracks" / "config.toml"
        config.write_text(config.read_text(encoding="utf-8") + f'\n[repos]\n"{REPO_ID}" = {json.dumps(str(RECORDS))}\n',
                          encoding="utf-8")
        self.ok("new", "work", "arm", "--title", "Arm tracking")

    def vt(self, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, "-c", "import sys; from vibetracks.cli import vt_main; "
                               "sys.argv[0] = 'vt'; vt_main()", *args], env=self.env, cwd=str(self.home),
                              capture_output=True, text=True, timeout=180)

    def ok(self, *args: str) -> str:
        done = self.vt(*args)
        if done.returncode != 0:
            raise AssertionError(f"vt {' '.join(args)} exited {done.returncode}\n{done.stdout}\n{done.stderr}")
        return done.stdout

    def declare(self, value: str) -> None:
        self.ok("set", "arm", "vibe-decisions", value)

    def doc(self) -> dict:
        out = self.base / "bundle"
        self.ok("ingest", "--once", "--no-adapters")
        self.ok("state", "--out", str(out))
        return json.loads((out / "tracks" / "arm.json").read_text(encoding="utf-8"))


class VtStateTest(OneMachine):
    def test_the_track_file_carries_one_row_per_record_as_the_oracle_reads_them(self) -> None:
        self.declare(f"{{repo: {REPO_ID}, path: peps}}")
        doc = self.doc()
        self.assertEqual(schema.validator("vt-state-track-1", "strict").errors(doc), [])
        rows = {row["id"].split(":", 1)[1]: row for row in doc["decisions"]}
        self.assertEqual(set(rows), {rid.split(":", 1)[1] for rid in ORACLE})
        for rid, want in ORACLE.items():
            got = rows[rid.split(":", 1)[1]]
            relabel = lambda ids: [i.replace("vibetracks:", "arm:") for i in ids]  # noqa: E731 - the track is arm here
            for key in ("ref", "title", "date", "status", "status_text"):
                self.assertEqual(got[key], want[key], (rid, key))
            for key in ("builds_on", "amends", "supersedes", "depends_on"):
                self.assertEqual(got[key], relabel(want[key]), (rid, key))
            self.assertEqual(got["track"], "arm")
        self.assertEqual(sum(len(r["depends_on"]) for r in rows.values()), 23)
        self.assertEqual(doc["problems"], [])

    def test_a_row_names_its_file_by_repo_and_a_servable_ref_never_an_absolute_path(self) -> None:
        self.declare(f"{{repo: {REPO_ID}, path: peps}}")
        doc = self.doc()
        key = state.local_key(RECORDS / "peps")
        row = next(r for r in doc["decisions"] if r["ref"] == "0011")
        self.assertEqual(row["source"], f"{REPO_ID}/peps/0011-file-contracts.md")
        self.assertEqual(row["url"], f"f/local/{key}/0011-file-contracts.md")
        self.assertNotIn(str(RECORDS), json.dumps(doc["decisions"]))
        # vt serve maps f/local/<key>/... only for a root a note declares (contract B): this folder is one, a DIR root
        old = {k: os.environ.get(k) for k in ("HOME", "VT_HOME")}
        os.environ.update(HOME=self.env["HOME"], VT_HOME=self.env["VT_HOME"])
        try:
            roots = state.local_roots(state.load_context(self.home / ".vibetracks" / "config.toml",
                                                              datetime.now(timezone.utc)))
        finally:
            for k, v in old.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v
        self.assertIn(key, roots)
        self.assertEqual((roots[key].kind, roots[key].path, roots[key].tracks), ("dir", RECORDS / "peps", ("arm",)))

    def test_a_list_of_folders_is_read_in_order(self) -> None:
        self.declare(f"[{{repo: {REPO_ID}, path: peps}}]")
        self.assertEqual(len(self.doc()["decisions"]), len(ORACLE))

    def test_a_missing_folder_is_a_problem_line_not_a_crash(self) -> None:
        self.declare(f"{{repo: {REPO_ID}, path: nowhere}}")
        doc = self.doc()
        self.assertEqual(doc["decisions"], [])
        self.assertEqual([p["what"] for p in doc["problems"]],
                         [f"vibe-decisions {REPO_ID}/nowhere is not on this host (no folder there)"])

    def test_a_repo_this_host_lacks_is_a_problem_line(self) -> None:
        self.declare("{repo: local/not-here, path: peps}")
        doc = self.doc()
        self.assertEqual(doc["decisions"], [])
        self.assertEqual([p["what"] for p in doc["problems"]],
                         ["vibe-decisions local/not-here is not checked out on this host ([repos] in config.toml)"])

    def test_a_track_without_the_key_has_no_decisions_field(self) -> None:
        self.assertNotIn("decisions", self.doc())


class RememberBuildsOnTest(OneMachine):
    def test_builds_on_is_on_the_line_and_on_the_track_files_memory_as_said(self) -> None:
        first = json.loads(self.ok("remember", "arm", "decision", "Edges only where a record states them", "--json"))
        said = json.loads(self.ok("remember", "arm", "dead_end", "Every four-digit number as an edge", "--builds-on",
                                  first["id"], "--builds-on", "arm:0013", "--builds-on", first["id"], "--json"))
        self.assertEqual(said["builds_on"], [first["id"], "arm:0013"], "repeatable, deduped, in the order given")
        self.assertNotIn("builds_on", first, "absent when the record names none")
        memory = {m["id"]: m for m in self.doc()["memory"]}
        self.assertEqual(memory[said["id"]]["builds_on"], [first["id"], "arm:0013"])
        self.assertNotIn("builds_on", memory[first["id"]])
        lines = [json.loads(line) for path in sorted((self.work / "records").rglob("*.jsonl"))
                 for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
        self.assertEqual([r.get("builds_on") for r in lines if r["id"] == said["id"]], [[first["id"], "arm:0013"]])

    def test_a_builds_on_that_is_no_id_is_refused(self) -> None:
        done = self.vt("remember", "arm", "decision", "x", "--builds-on", "not an id")
        self.assertNotEqual(done.returncode, 0)
        self.assertIn("not a vt-record/1 line", done.stdout + done.stderr)


class SchemaTest(unittest.TestCase):
    NOTE = {"vibe-track": 1, "vibe-id": "arm", "vibe-title": "Arm"}

    def errors(self, name: str, doc: dict) -> list:
        return schema.validator(name, "strict").errors(doc)

    def test_the_key_is_repo_and_path_or_a_list_of_them(self) -> None:
        one = {"repo": REPO_ID, "path": "docs/peps"}
        self.assertEqual(self.errors("vt-track-1", {**self.NOTE, "vibe-decisions": one}), [])
        self.assertEqual(self.errors("vt-track-1", {**self.NOTE, "vibe-decisions": [one, one]}), [])
        for bad in ("docs/peps", {"local": "/x/peps"}, {"repo": REPO_ID}, [], {**one, "extra": 1}):
            self.assertNotEqual(self.errors("vt-track-1", {**self.NOTE, "vibe-decisions": bad}), [], bad)

    def test_a_row_is_the_oracles_shape_and_nothing_invented(self) -> None:
        row = {**next(iter(ORACLE.values())), "superseded_by": [], "relations_text": None,
               "url": "f/local/0123456789abcdef/0001-home.md"}
        doc = {"schema": "vt-state-track/1", "id": "vibetracks", "summary": {}, "decisions": [row]}
        base = self.errors("vt-state-track-1", doc)
        self.assertEqual([e for e in base if "decisions" in str(e)], [])
        for bad in ({**row, "kind": "memory"}, {**row, "weight": 1}, {**row, "date": "Oct 9"},
                    {k: v for k, v in row.items() if k != "depends_on"}, {**row, "url": "/abs/0001.md"}):
            got = self.errors("vt-state-track-1", {**doc, "decisions": [bad]})
            self.assertTrue([e for e in got if "decisions" in str(e)], bad)

    def test_a_memory_line_builds_on_ids(self) -> None:
        line = {"schema": "vt-record/1", "id": "rec-0000000001", "ts": "2026-10-27T12:00:00Z",
                "host": "b55e9683-7854-4121-a56a-9bae7c3ab1da", "type": "memory", "track": "arm",
                "by": {"person": PERSON}, "kind": "decision", "text": "t"}
        self.assertEqual(self.errors("vt-record-1", {**line, "builds_on": ["rec-0000000002", "vibetracks:0011"]}), [])
        for bad in ([], ["two words"], ["x" * 200]):
            self.assertNotEqual(self.errors("vt-record-1", {**line, "builds_on": bad}), [], bad)


if __name__ == "__main__":
    unittest.main()
