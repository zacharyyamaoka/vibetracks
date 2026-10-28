"""The owner's own view online (vibetracks/core/online.py; PEP 0011b, "The owner's view online", 2026-10-27).

    python3 -m pytest -q tests/test_online.py

- **The copy** is the owner bundle vt serve shows, byte for byte, except bundle.json: ``capabilities {}`` (display
  only) and ``online {host, name}``. Absolute paths and machine names stay (only their owner reads them).
- **The owner-audience scan** refuses a file that is not the bundle's own, a document the strict schemas refuse, a
  bundle that is not this machine's owner bundle, and this machine's session token anywhere.
- **Prompts and transcripts never go online**: a Claude transcript planted with ``VTCANARY-*`` strings in every field
  the PEP forbids goes through the real adapter, the event files, ``vt state`` and the copy; none reaches the copy, the
  copy does hold that replay's sessions (so the check is not vacuous), and the same check goes red on a planted leak.
- **The sync pass** puts the copy online only on the home space's writer: ``folder-sync init --project vibetracks``
  once, a round of ``<vt home>/online`` (the copy in its ``bundle/``), at most one new copy a minute; a refused copy
  never goes up and says why.
"""

from __future__ import annotations

import io
import json
import re
import shutil
import sys
import tempfile
import unittest
from datetime import timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import adapter_claude_replay as replay  # noqa: E402
from vibetracks.core import config as cfg  # noqa: E402
from vibetracks.core import export, online, schema, state, sync  # noqa: E402
from vt_adapters.claude_code.poll import poll  # noqa: E402

from .test_state import context as fixture_context  # noqa: E402
from .test_sync import NOW, POSIX_ONLY, SyncCase  # noqa: E402

REPO = Path(__file__).resolve().parents[1]
GOLDEN = REPO / "fixtures" / "expected" / "bundle"
HOST = "b55e9683-7854-4121-a56a-9bae7c3ab1da"
CANARY = re.compile(r"VTCANARY-[A-Z]+")


def everything(files: dict[str, bytes]) -> str:
    return "\n".join(data.decode("utf-8", errors="replace") for data in files.values())


class CopyTest(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.bundle = Path(folder.name) / "bundle"
        shutil.copytree(GOLDEN, self.bundle)

    def build(self, token: str | None = None) -> online.Copy:
        return online.build(self.bundle, HOST, "ws", token)

    def test_the_copy_is_the_owner_bundle_told_where_it_is_shown(self) -> None:
        copy = self.build()
        self.assertEqual(copy.findings, [])
        owner = {p.relative_to(GOLDEN).as_posix(): p.read_bytes() for p in GOLDEN.rglob("*.json")}
        self.assertEqual(sorted(copy.files), sorted(owner))
        for path, data in owner.items():
            if path != "bundle.json":
                self.assertEqual(copy.files[path], data, f"{path} goes online byte for byte")
        shown, theirs = json.loads(copy.files["bundle.json"]), json.loads(owner["bundle.json"])
        self.assertEqual((shown.pop("capabilities"), shown.pop("online")), ({}, {"host": HOST, "name": "ws"}))
        theirs.pop("capabilities")
        self.assertEqual(shown, theirs, "nothing else in bundle.json changes")
        self.assertEqual(schema.validator("vt-bundle-1").errors(json.loads(copy.files["bundle.json"])), [])

    def test_absolute_paths_and_machine_names_stay_for_their_owner(self) -> None:
        """vt export's strict scan refuses both; the owner's own copy keeps them (the brief, 2026-10-27)."""

        text = everything(self.build().files)
        self.assertIn('"/home/fix"', text)          # a cwd join rule: a path on this machine
        self.assertIn('"name": "ws"', text)
        self.assertTrue(list(export.ABSOLUTE.finditer(text)), "the share scan would refuse this copy")

    def test_the_scan_refuses_a_stray_file_a_bad_document_another_audience_and_the_token(self) -> None:
        cases = []
        (self.bundle / "evidence").mkdir()
        (self.bundle / "evidence" / "x.json").write_text("{}\n")
        cases.append(("evidence/x.json", "not a bundle file"))
        track = self.bundle / "tracks" / "t-claim.json"
        doc = json.loads(track.read_text())
        doc["transcript"] = "a field no schema has"
        track.write_text(json.dumps(doc))
        cases.append(("tracks/t-claim.json", "refused by the strict schema"))
        memory = self.bundle / "tracks" / "side-project.json"
        memory.write_text(memory.read_text().replace('"side-project"', '"side-project", "x": "tok-secret-9f3"', 1))
        cases.append(("tracks/side-project.json", "this machine's session token"))
        findings = self.build(token="tok-secret-9f3").findings
        for path, kind in cases:
            self.assertIn((path, kind), {(f["file"], f["kind"]) for f in findings}, findings)
        share = json.loads((self.bundle / "bundle.json").read_text())
        share["audience"] = {"kind": "share", "space": "home", "share": "me"}
        (self.bundle / "bundle.json").write_text(json.dumps(share))
        self.assertIn("not an owner bundle", {f["kind"] for f in self.build().findings})

    def test_no_bundle_yet_is_a_finding_never_an_empty_copy(self) -> None:
        shutil.rmtree(self.bundle)
        self.assertEqual([f["kind"] for f in online.build(self.bundle, HOST, "ws").findings], ["no bundle"])

    def test_write_changes_only_what_changed_and_keeps_folder_syncs_own_files(self) -> None:
        out = self.bundle.parent / "online"
        first = online.write(self.build(), out)
        self.assertIn("bundle.json", first["written"])
        self.assertEqual(first["written"][-1], "bundle.json", "bundle.json last")
        (out / ".folder-sync.toml").write_text('project = "vt.bundle"\n')
        (out / "hosts" / "peer").mkdir(parents=True)
        (out / "hosts" / "peer" / "bundle.json").write_text("{}\n")
        again = online.write(self.build(), out)
        self.assertEqual(again["written"], [])
        (self.bundle / "tracks" / "t-busy.json").unlink()
        gone = online.write(self.build(), out)
        self.assertEqual(gone["removed"], ["tracks/t-busy.json"])
        self.assertTrue((out / ".folder-sync.toml").is_file() and (out / "hosts" / "peer" / "bundle.json").is_file())


class PromptsNeverGoOnlineTest(unittest.TestCase):
    """The brief: "Prompts and transcripts never go online; they aren't in the bundle anyway, so assert that"."""

    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp = tempfile.TemporaryDirectory()
        root = Path(cls._tmp.name)
        home, proc = root / "claude-replay", root / "proc"
        replay.Materializer(replay.build(), home, proc).to(replay.T_END)
        cls.planted = set(CANARY.findall("".join(p.read_text() for p in home.rglob("*.json*"))))
        out = io.StringIO()
        poll([home], now=replay.T_END.timestamp(), host=HOST, base=None, backfill=True, proc_root=proc,
             pid_domain="linux:replay:pid:[4026531836]", ask_text=False, out=out)
        lines = [json.loads(line) for line in out.getvalue().splitlines()][:-1]
        space = root / "spaces" / "home"
        days: dict[str, list[str]] = {}
        for line in lines:
            days.setdefault(line["ts"][:10], []).append(json.dumps(line))
        (space / "events" / HOST).mkdir(parents=True)
        for day, rows in days.items():
            (space / "events" / HOST / f"{day}.jsonl").write_text("\n".join(rows) + "\n")
        (space / "tracks").mkdir()
        (space / "tracks" / "replay.md").write_text("---\nvibe-track: 1\nvibe-id: replay\nvibe-title: The replay\n"
                                                    "vibe-sessions:\n  cwds:\n  - /home/r\n---\n\nThe replayed sessions.\n")
        (space / "space.yaml").write_text(f"schema: vt-space/1\nname: home\nowner: owner@example.com\nowner_hosts: [{HOST}]\n")
        ctx = state.Context(now=replay.T_END + timedelta(minutes=1), host=HOST, host_name="ws", person="owner@example.com",
                            home="home", spaces=[state.Space("home", space, HOST)])
        bundle = root / "bundle"
        state.write_bundle(state.compute(ctx), bundle)
        cls.copy = online.build(bundle, HOST, "ws")
        cls.events = "\n".join(json.dumps(line) for line in lines)

    @classmethod
    def tearDownClass(cls) -> None:
        cls._tmp.cleanup()

    def test_the_replay_plants_prompts_replies_tool_io_and_answers(self) -> None:
        self.assertTrue({"VTCANARY-PROMPT", "VTCANARY-REPLY", "VTCANARY-TOOLIN", "VTCANARY-TOOLOUT", "VTCANARY-THINK",
                         "VTCANARY-ANSWER", "VTCANARY-SUBPROMPT"} <= self.planted, self.planted)

    def test_no_canary_reaches_the_online_copy(self) -> None:
        self.assertEqual(self.copy.findings, [])
        self.assertEqual(CANARY.findall(everything(self.copy.files)), [])

    def test_the_copy_holds_the_replays_sessions_so_the_check_is_not_vacuous(self) -> None:
        track = json.loads(self.copy.files["tracks/replay.json"])
        titles = {row.get("title") for row in track.get("sessions") or []}
        self.assertTrue({"Alpha two"} & titles or len(track.get("sessions") or []) >= 2, track.get("sessions"))
        self.assertGreater(len(self.events), 1000)

    def test_the_check_goes_red_when_a_transcript_line_reaches_the_copy(self) -> None:
        leaked = dict(self.copy.files)
        leaked["tracks/replay.json"] += b'{"leak": "VTCANARY-PROMPT build the thing"}'
        self.assertEqual(CANARY.findall(everything(leaked)), ["VTCANARY-PROMPT"])


@POSIX_ONLY
class PassTest(SyncCase):
    """The sync pass on a machine that writes its home space, with the stand-in folder-sync."""

    def setUp(self) -> None:
        super().setUp()
        self.use_engine()
        self.me = cfg.ensure_host()[0]["id"]
        self.space = self.add_space()
        config = cfg.read_config()
        config.data["home"] = "home"
        config.set_space("home", self.space, self.me)
        cfg.write_config(config)
        shutil.copytree(GOLDEN, self.vt_home / "bundle")
        self.sign_in_state()

    def tick(self, now=NOW) -> dict:
        return sync.tick(config=cfg.read_config(), now=now)

    def online_calls(self) -> list[list[str]]:
        target = str(self.vt_home / "online")
        return [c["argv"] for c in self.engine.calls() if target in c["argv"]]

    def test_the_writer_puts_its_view_online_once_a_minute(self) -> None:
        doc = self.tick()
        self.assertEqual(doc["state"], "synced")
        target = str(self.vt_home / "online")
        self.assertEqual(self.online_calls(), [["init", "--project", "vibetracks", "--dir", target],
                                               ["sync", "--once", "--dir", target]])
        row = self.status_file()["online"]
        self.assertEqual((row["ok"], row["error"], row["project"], row["as_of"]), (True, None, "vibetracks",
                                                                                  "2026-10-09T19:00:00Z"))
        shown = json.loads((self.vt_home / "online" / "bundle" / "bundle.json").read_text())
        self.assertEqual((shown["capabilities"], shown["online"]["host"]), ({}, self.me))
        # within the minute: no new copy and no round; past it, with nothing changed, no round either
        self.tick(NOW + timedelta(seconds=30))
        self.tick(NOW + timedelta(seconds=90))
        self.assertEqual(len(self.online_calls()), 2)
        # a changed bundle past the minute goes up in the next round
        track = self.vt_home / "bundle" / "tracks" / "t-busy.json"
        track.write_text(track.read_text().replace('"t-busy"', '"t-busy" ', 1))
        self.tick(NOW + timedelta(seconds=200))
        self.assertEqual(self.online_calls()[-1], ["sync", "--once", "--dir", target])
        self.assertEqual(len(self.online_calls()), 3)

    def test_a_machine_that_does_not_write_the_home_space_puts_nothing_online(self) -> None:
        config = cfg.read_config()
        config.set_space("home", self.space, "11111111-1111-4111-8111-111111111111")
        cfg.write_config(config)
        self.assertEqual(self.tick()["state"], "synced")
        self.assertEqual(self.online_calls(), [])
        self.assertIsNone(self.status_file()["online"])
        self.assertFalse((self.vt_home / "online").exists())
        code, out, _ = self.invoke(sync.sync_main)
        self.assertIn("online: this machine does not put your tracks on", out)

    def test_a_refused_copy_never_goes_up_and_says_why(self) -> None:
        track = self.vt_home / "bundle" / "tracks" / "t-busy.json"
        doc = json.loads(track.read_text())
        doc["prompt"] = "a field no schema has"
        track.write_text(json.dumps(doc))
        doc = self.tick()
        self.assertEqual(doc["state"], "synced", "the spaces still sync")
        self.assertEqual(self.online_calls(), [])
        row = self.status_file()["online"]
        self.assertEqual(row["ok"], False)
        self.assertIn("not put online: tracks/t-busy.json: refused by the strict schema", row["error"])
        self.assertFalse((self.vt_home / "online" / "bundle" / "bundle.json").exists())

    def test_the_token_never_reaches_the_copy_or_the_engine(self) -> None:
        token = json.loads(sync.account_path().read_text())["token"]
        self.tick()
        written = "\n".join(p.read_text() for p in (self.vt_home / "online").rglob("*") if p.is_file())
        self.assertNotIn(token, written)
        self.assertNotIn(token, json.dumps(self.engine.calls()))


class ProjectNameTest(unittest.TestCase):
    def test_the_project_can_never_be_a_space(self) -> None:
        """A machine joining the account's spaces skips it (sync.join_account_spaces filters on the space rule), and the
        page online reads the same project and folder (worker/site/account.js)."""

        self.assertIn("reserved", cfg.space_name_problem(online.PROJECT) or "")
        self.assertIn("reserved", cfg.space_name_problem("local") or "")
        page = (REPO / "worker" / "site" / "account.js").read_text(encoding="utf-8")
        self.assertIn(f"const PROJECT = '{online.PROJECT}';", page, "the page reads the same project")
        self.assertIn(f"const BUNDLE = '{online.BUNDLE}/';", page, "and the copy in the same folder")


if __name__ == "__main__":
    unittest.main()
