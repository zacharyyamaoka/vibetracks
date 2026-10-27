"""Core lane F (PEP 0011 §2.5, §5, §7): the record verbs, who said it, and the writer host's ``vt apply``.

Every test runs on throwaway machines: each has its own HOME (so its own ``~/.folder-sync/host.json``), VT_HOME, TMPDIR
(so the fallback spool is its own) and a PATH holding only a fake adapter, ``vt-adapter-fake``, plus the system dirs.
WHY a fake adapter: the core never names an agent; it learns it is inside an agent session from the env var the
adapter names, and the fake one names ``FAKE_SESSION_ID``. Commands run as ``python3 -m vibetracks <verb>`` in a
subprocess, as a person or an agent would run them. ``sync()`` copies what folder-sync would: each machine's own files
into the other's ``hosts/<machine>/``.

The plan row's proofs, one test each:

- a stale-``base`` edit is shown as not applied;
- an agent's ``accept`` is ignored and flagged;
- a remote ``vibe-kpi`` edit is refused;
- an agent's ``vt set vibe-stall-hours`` becomes a proposal;
- ``vt new`` on a second host lands as a note only after the writer applies it;
- the person's verbs refuse inside an agent session;
- an agent adds a track without an accept, its provenance kept, and a person's reject archives it (PEP 0011 §15).
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parents[1]
PERSON = "owner@example.com"
FAKE_ADAPTER = textwrap.dedent('''\
    #!/usr/bin/env python3
    """A stand-in adapter: it names FAKE_SESSION_ID as its session env var, and sees no sessions."""
    import json, os, sys
    mode = sys.argv[1] if len(sys.argv) > 1 else ""
    if mode == "session-env":
        native = os.environ.get("FAKE_SESSION_ID")
        print(json.dumps({"agent": "fake", "env": "FAKE_SESSION_ID", "sid": f"fake:{native}" if native else None,
                          "model": "fake-model-1" if native else None, "account": "work" if native else None}))
        sys.exit(0 if native else 1)
    if mode == "poll":
        print(json.dumps({"schema": "vt-adapter/1", "name": "fake", "ok": True, "sees_all": True, "open": [],
                          "unsure": [], "session_env": "FAKE_SESSION_ID"}))
    ''')


def _clean_env() -> dict[str, str]:
    """This process's env without any agent's session vars: the test itself may run inside an agent session."""

    drop = ("CLAUDE", "CODEX", "VT_", "VIBETRACKS_", "FAKE_", "AI_AGENT")
    return {k: v for k, v in os.environ.items() if not k.startswith(drop)}


class Machine:
    def __init__(self, base: Path, name: str, bin_dir: Path) -> None:
        self.name = name
        self.home = base / name
        (self.home / "tmp").mkdir(parents=True)
        self.env = {**_clean_env(), "HOME": str(self.home), "USERPROFILE": str(self.home),
                    "VT_HOME": str(self.home / ".vibetracks"), "TMPDIR": str(self.home / "tmp"),
                    "PATH": f"{bin_dir}{os.pathsep}/usr/bin{os.pathsep}/bin", "PYTHONPATH": str(REPO),
                    "PYTHONDONTWRITEBYTECODE": "1"}

    def vt(self, *args: str, agent: str | None = None) -> subprocess.CompletedProcess:
        env = dict(self.env)
        if agent:
            env["FAKE_SESSION_ID"] = agent
        return subprocess.run([sys.executable, "-m", "vibetracks", *args], env=env, cwd=str(self.home),
                              capture_output=True, text=True, timeout=180)

    def ok(self, *args: str, agent: str | None = None) -> str:
        done = self.vt(*args, agent=agent)
        if done.returncode != 0:
            raise AssertionError(f"{self.name}: vt {' '.join(args)} exited {done.returncode}\n{done.stdout}\n{done.stderr}")
        return done.stdout

    def json(self, *args: str, agent: str | None = None):
        return json.loads(self.ok(*args, "--json", agent=agent))

    @property
    def host(self) -> str:
        return json.loads((self.home / ".folder-sync" / "host.json").read_text())["id"]

    def spool_files(self) -> list[Path]:
        roots = [self.home / ".vibetracks" / "spool", self.home / "tmp"]
        return sorted(p for r in roots if r.exists() for p in r.rglob("*.jsonl") if "bad" not in p.parts)

    def records(self, space: Path) -> list[dict]:
        out = []
        for path in sorted((space / "records").rglob("*.jsonl")):
            out += [json.loads(line) for line in path.read_text().splitlines() if line.strip()]
        return out


class TwoMachines(unittest.TestCase):
    """``ws`` is the writer host of the space ``work``; ``laptop`` joined it. Both are owner machines."""

    def setUp(self) -> None:
        self.base = Path(tempfile.mkdtemp(prefix="vt-laneF-")).resolve()
        self.addCleanup(shutil.rmtree, self.base, True)
        bin_dir = self.base / "bin"
        bin_dir.mkdir()
        adapter = bin_dir / "vt-adapter-fake"
        adapter.write_text(FAKE_ADAPTER)
        adapter.chmod(0o755)
        self.ws = Machine(self.base, "ws", bin_dir)
        self.laptop = Machine(self.base, "laptop", bin_dir)
        self.work = self.ws.home / "spaces" / "work"            # the writer's copy
        self.lap_work = self.laptop.home / "spaces" / "work"    # the laptop's copy of the same folder-sync project
        self.ws.ok("init", "--person", PERSON, "--home", "work", "--home-path", str(self.work), "--no-scan")
        self.laptop.ok("init", "--person", PERSON, "--home", "lap", "--home-path",
                       str(self.laptop.home / "spaces" / "lap"), "--no-scan")
        self.laptop.ok("space", "join", str(self.lap_work), "--writer", self.ws.host, "--name", "work")
        meta = yaml.safe_load((self.work / "space.yaml").read_text())
        meta["owner_hosts"] = [self.ws.host, self.laptop.host]
        (self.work / "space.yaml").write_text(yaml.safe_dump(meta, sort_keys=False))
        self.ws.ok("new", "work", "arm", "--title", "Arm tracking", "--goal", "Pick one object")
        self.note = self.work / "tracks" / "arm.md"
        self.sync()

    def sync(self) -> None:
        """What folder-sync does: each machine's own files into the other's hosts/<machine>/ (never the reverse)."""

        theirs = self.lap_work / "hosts" / self.ws.host
        for item in ("space.yaml", "tracks", f"records/{self.ws.host}", f"events/{self.ws.host}"):
            source = self.work / item
            if source.is_file():
                (theirs / item).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(source, theirs / item)
            elif source.is_dir():
                shutil.copytree(source, theirs / item, dirs_exist_ok=True)
        mine = self.work / "hosts" / self.laptop.host
        for item in (f"records/{self.laptop.host}",):
            source = self.lap_work / item
            if source.is_dir():
                shutil.copytree(source, mine / item, dirs_exist_ok=True)

    def drain(self, machine: Machine) -> None:
        machine.ok("ingest", "--once", "--no-adapters")

    def apply(self) -> list[dict]:
        return self.ws.json("apply")

    def front(self, path: Path | None = None) -> dict:
        text = (path or self.note).read_text()
        return yaml.safe_load(text.split("---")[1])


class NewOnASecondHostTest(TwoMachines):
    def test_lands_as_a_note_only_after_the_writer_applies_it(self) -> None:
        out = self.laptop.ok("new", "work", "grip", "--title", "Gripper", "--parent", "arm")
        self.assertIn("pending on", out)
        self.drain(self.laptop)
        self.assertFalse(list(self.base.rglob("grip.md")), "no machine wrote the note yet")
        made = [r for r in self.laptop.records(self.lap_work) if r["type"] == "create"]
        self.assertEqual([r["track"] for r in made], ["grip"], "the create record went to the space it names")
        self.sync()
        self.assertFalse((self.work / "tracks" / "grip.md").exists(), "synced, but not applied yet")
        decisions = self.apply()
        mine = [d for d in decisions if d["type"] == "create"]
        self.assertEqual([(d["track"], d["outcome"]) for d in mine], [("grip", "applied")])
        note = self.work / "tracks" / "grip.md"
        self.assertTrue(note.is_file())
        self.assertEqual(self.front(note)["vibe-parent"], "arm")
        before = note.read_bytes()
        again = [d for d in self.apply() if d["type"] == "create"]
        self.assertEqual([d["outcome"] for d in again], ["exists"], "a second pass never rewrites it")
        self.assertEqual(note.read_bytes(), before)
        self.sync()
        self.assertTrue((self.lap_work / "hosts" / self.ws.host / "tracks" / "grip.md").is_file(),
                        "the laptop reads the note from the writer's copy")
        check = self.ws.vt("check", "--strict", str(self.work))
        self.assertEqual(check.returncode, 0, check.stdout + check.stderr)

    def test_a_remote_create_may_not_point_at_files(self) -> None:
        text = textwrap.dedent("""\
            ---
            vibe-track: 1
            vibe-id: leak
            vibe-title: Leak
            vibe-kpi: [producers/anything]
            ---
            """)
        spool = self.laptop.home / ".vibetracks" / "spool"
        spool.mkdir(parents=True, exist_ok=True)
        line = {"schema": "vt-record/1", "id": "rec-leak-000001", "ts": "2026-10-20T12:00:00Z", "type": "create",
                "track": "leak", "by": {"person": PERSON, "via": "cli"}, "note": text, "spool_space": "work"}
        (spool / "x.jsonl").write_text(json.dumps(line) + "\n")
        self.drain(self.laptop)
        self.sync()
        mine = [d for d in self.apply() if d["track"] == "leak"]
        self.assertEqual(mine[0]["outcome"], "refused")
        self.assertIn("vibe-kpi points at files", mine[0]["why"])
        self.assertFalse((self.work / "tracks" / "leak.md").exists())


class StaleBaseTest(TwoMachines):
    def test_a_stale_base_edit_is_shown_as_not_applied(self) -> None:
        edit = self.laptop.json("set", "arm", "goal", "Pick two objects")
        self.drain(self.laptop)
        # meanwhile, the person edits the note on the writer itself
        self.note.write_text(self.note.read_text().replace("# Arm tracking", "# Arm tracking\n\nA new line."))
        self.sync()
        decisions = {d["record"]: d for d in self.apply()}
        self.assertEqual(decisions[edit["id"]]["outcome"], "stale")
        self.assertIn("not applied: the note changed after this edit was made", decisions[edit["id"]]["why"])
        self.assertEqual(self.front()["vibe-goal"], "Pick one object", "the stale edit never merged over the note")
        # shown, never dropped: the next pass says the same
        again = {d["record"]: d for d in self.apply()}
        self.assertEqual(again[edit["id"]]["outcome"], "stale")
        text = self.ws.ok("apply")
        self.assertIn(f"stale    {edit['id']} arm vibe-goal", text)

    def test_two_edits_from_the_laptop_chain(self) -> None:
        first = self.laptop.json("set", "arm", "title", "Arm tracking v2")
        second = self.laptop.json("set", "arm", "priority", "3")
        self.assertNotEqual(first["base"], second["base"], "the second edit is made against the first's result")
        self.drain(self.laptop)
        self.sync()
        decisions = {d["record"]: d["outcome"] for d in self.apply()}
        self.assertEqual((decisions[first["id"]], decisions[second["id"]]), ("applied", "applied"))
        self.assertEqual((self.front()["vibe-title"], self.front()["vibe-priority"]), ("Arm tracking v2", 3))

    def test_a_person_edit_on_the_writer_lands_at_once_and_only_its_span_changes(self) -> None:
        before = self.note.read_text()
        out = self.ws.ok("set", "arm", "stall-hours", "48")
        self.assertIn("applied", out)
        after = self.note.read_text()
        self.assertEqual(self.front()["vibe-stall-hours"], 48)
        self.assertEqual(after.replace("vibe-stall-hours: 48\n", ""), before, "only the key's span changed")
        self.ws.ok("set", "arm", "stall-hours", "--unset")
        self.assertEqual(self.note.read_text(), before, "unset removes exactly what set added")


class AgentAcceptTest(TwoMachines):
    def test_an_agents_accept_is_ignored_and_flagged(self) -> None:
        proposal = self.ws.json("set", "arm", "stall-hours", "72", agent="s-1")
        refused = self.ws.vt("accept", proposal["id"], agent="s-1")
        self.assertEqual(refused.returncode, 3, "the CLI refuses a person's verb inside an agent session")
        # an agent that writes the spool itself is not stopped by the CLI: the writer ignores its accept and says so
        spool = self.ws.home / ".vibetracks" / "spool"
        line = {"schema": "vt-record/1", "id": "rec-agent-accept-1", "ts": "2026-10-20T12:00:00Z", "type": "accept",
                "track": "arm", "by": {"person": PERSON, "agent": "fake", "sid": "fake:s-1", "via": "cli"},
                "of": {"kind": "record", "id": proposal["id"]}}
        (spool / "forged.jsonl").write_text(json.dumps(line) + "\n")
        self.drain(self.ws)
        decision = next(d for d in self.apply() if d["record"] == proposal["id"])
        self.assertEqual(decision["outcome"], "proposed", "still a proposal: nothing changed")
        self.assertTrue(any("rec-agent-accept-1" in flag and "ignored" in flag for flag in decision["flags"]),
                        decision)
        self.assertNotIn("vibe-stall-hours", self.front())
        state = json.loads(self.ws.ok("state", "--json"))
        flagged = [p for p in state["problems"] if "rec-agent-accept-1" in p.get("what", "")]
        self.assertTrue(flagged, "vt state flags the agent's accept too (persons only)")


class RemoteKpiEditTest(TwoMachines):
    def test_a_remote_vibe_kpi_edit_is_refused(self) -> None:
        done = self.laptop.vt("set", "arm", "kpi", "producers/elsewhere")
        self.assertEqual(done.returncode, 3)
        self.assertIn("edited on the writer host only", done.stderr)
        # a record that bypasses the CLI is refused by the writer, and shown, never dropped
        sha = __import__("hashlib").sha256((self.lap_work / "hosts" / self.ws.host / "tracks" / "arm.md")
                                           .read_bytes()).hexdigest()
        line = {"schema": "vt-record/1", "id": "rec-remote-kpi-1", "ts": "2026-10-20T12:00:00Z", "type": "edit",
                "host": self.laptop.host, "track": "arm", "by": {"person": PERSON, "via": "cli"}, "key": "vibe-kpi",
                "value": ["producers/elsewhere"], "base": sha}
        folder = self.lap_work / "records" / self.laptop.host
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "2026-10-20.jsonl").write_text(json.dumps(line) + "\n")
        self.sync()
        before = self.note.read_bytes()
        decision = next(d for d in self.apply() if d["record"] == "rec-remote-kpi-1")
        self.assertEqual(decision["outcome"], "refused")
        self.assertIn("edited on the writer host only", decision["why"])
        self.assertEqual(self.note.read_bytes(), before)

    def test_the_writer_host_person_edits_a_file_key_in_the_note(self) -> None:
        self.ws.ok("set", "arm", "kpi", "producers/arm")
        self.assertEqual(self.front()["vibe-kpi"], "producers/arm")
        done = self.ws.vt("set", "arm", "kpi", "producers/x", agent="s-2")
        self.assertEqual(done.returncode, 3, "not an agent, even on the writer")

    def test_an_unlisted_machine_is_refused(self) -> None:
        meta = yaml.safe_load((self.work / "space.yaml").read_text())
        meta["owner_hosts"] = [self.ws.host]
        (self.work / "space.yaml").write_text(yaml.safe_dump(meta, sort_keys=False))
        self.sync()
        edit = self.laptop.json("set", "arm", "goal", "Anything")
        self.drain(self.laptop)
        self.sync()
        decision = next(d for d in self.apply() if d["record"] == edit["id"])
        self.assertEqual(decision["outcome"], "refused")
        self.assertIn("not one of work's owner_hosts", decision["why"])


class AgentProposalTest(TwoMachines):
    def test_an_agents_set_of_stall_hours_becomes_a_proposal(self) -> None:
        out = self.ws.ok("set", "arm", "stall-hours", "48", agent="s-3")
        self.assertIn("proposal", out)
        self.drain(self.ws)
        proposal = next(r for r in self.ws.records(self.work) if r["type"] == "edit")
        self.assertEqual(proposal["by"], {"person": PERSON, "agent": "fake", "model": "fake-model-1",
                                          "sid": "fake:s-3", "account": "work", "via": "cli"})
        decision = next(d for d in self.apply() if d["record"] == proposal["id"])
        self.assertEqual(decision["outcome"], "proposed")
        self.assertNotIn("vibe-stall-hours", self.front(), "a proposal changes nothing")
        track = json.loads(self.ws.ok("state", "--json", "--track", "arm"))
        self.assertEqual([p["record"] for p in track["destination"]["proposals"]], [proposal["id"]],
                         "the page shows it as a proposal")
        brief = self.ws.ok("brief", "arm", "--no-bind")
        self.assertIn(f"{proposal['id']}: vibe-stall-hours → 48 by fake", brief)
        self.ws.ok("accept", proposal["id"])            # the person, in their own terminal
        self.assertEqual(self.front()["vibe-stall-hours"], 48)
        decision = next(d for d in self.apply() if d["record"] == proposal["id"])
        self.assertEqual(decision["outcome"], "already")

    def test_a_rejected_proposal_stays_shown_and_changes_nothing(self) -> None:
        proposal = self.ws.json("set", "arm", "goal", "Pick nothing", agent="s-4")
        self.ws.ok("reject", proposal["id"], "--why", "not the goal")
        self.drain(self.ws)
        decision = next(d for d in self.apply() if d["record"] == proposal["id"])
        self.assertEqual(decision["outcome"], "rejected")
        self.assertIn("not the goal", decision["why"])
        self.assertEqual(self.front()["vibe-goal"], "Pick one object")


class AgentAddsATrackTest(TwoMachines):
    """PEP 0011 §15 (Zach, 2026-10-26: "in the future no need to ask my permission of course to add new vibe tracks"):
    adding a track is an agent's verb; every other person's verb stays a person's."""

    AGENT_BY = {"person": PERSON, "agent": "fake", "model": "fake-model-1", "sid": "fake:s-6", "account": "work",
                "via": "cli"}

    def added(self, track: str) -> dict | None:
        return json.loads(self.ws.ok("state", "--json", "--track", track)).get("added_by")

    def test_an_agents_new_track_is_applied_on_the_writer_without_an_accept(self) -> None:
        out = self.ws.ok("new", "work", "grip", "--title", "Gripper", "--parent", "arm", agent="s-6")
        self.assertIn("added grip", out)
        self.assertIn("applied", out)
        note = self.work / "tracks" / "grip.md"
        self.assertTrue(note.is_file(), "written at once, no accept")
        self.assertEqual(self.front(note)["vibe-parent"], "arm")
        self.assertNotIn("vibe-status", self.front(note))
        create = next(r for r in self.ws.records(self.work) if r["type"] == "create")
        self.assertEqual(create["by"], self.AGENT_BY, "the record keeps who added it: agent, model, session")
        decision = next(d for d in self.apply() if d["record"] == create["id"])
        self.assertEqual(decision["outcome"], "exists", "a second pass never rewrites it")
        added = self.added("grip")
        self.assertEqual(added, {"record": create["id"], "by": self.AGENT_BY, "ts": create["ts"], "decision": None},
                         "the track file says an agent added it")
        self.assertIsNone(self.added("arm"), "a person's own track carries no added_by")
        check = self.ws.vt("check", "--strict", str(self.work))
        self.assertEqual(check.returncode, 0, check.stdout + check.stderr)

    def test_an_agents_new_track_on_a_second_host_needs_only_the_writers_pass(self) -> None:
        out = self.laptop.ok("new", "work", "wrist", "--title", "Wrist", agent="s-7")
        self.assertIn("pending on", out)
        self.drain(self.laptop)
        self.sync()
        mine = [d for d in self.apply() if d["track"] == "wrist"]
        self.assertEqual([d["outcome"] for d in mine], ["applied"], mine)
        self.assertEqual(mine[0]["by"]["sid"], "fake:s-7")
        self.assertTrue((self.work / "tracks" / "wrist.md").is_file())

    def test_an_agent_still_may_not_accept_anything(self) -> None:
        edit = self.ws.json("set", "arm", "stall-hours", "72", agent="s-6")
        self.ws.ok("new", "work", "grip", "--title", "Gripper", agent="s-6")
        self.drain(self.ws)
        create = next(r for r in self.ws.records(self.work) if r["type"] == "create")
        before = self.ws.spool_files()
        for verb in ("accept", "reject"):
            for record in (edit["id"], create["id"]):
                done = self.ws.vt(verb, record, agent="s-6")
                self.assertEqual(done.returncode, 3, f"{verb} {record}: {done.stdout} {done.stderr}")
                self.assertIn("is a person's verb", done.stderr)
        self.assertEqual(self.ws.spool_files(), before, "nothing was said")
        self.assertNotIn("vibe-stall-hours", self.front(), "the agent's edit is still only a proposal")

    def test_a_persons_reject_archives_the_track_once(self) -> None:
        self.ws.ok("new", "work", "grip", "--title", "Gripper", agent="s-6")
        note = self.work / "tracks" / "grip.md"
        create = next(r for r in self.ws.records(self.work) if r["type"] == "create")
        self.ws.ok("reject", create["id"], "--why", "not a track")      # the person, in their own terminal
        self.assertEqual(self.front(note)["vibe-status"], "archived")
        added = self.added("grip")
        self.assertEqual((added["decision"]["verb"], added["decision"]["by"]), ("reject", {"person": PERSON,
                                                                                            "via": "cli"}))
        before = note.read_bytes()
        decision = next(d for d in self.apply() if d["record"] == create["id"])
        self.assertEqual(decision["outcome"], "rejected")
        self.assertIn("not a track", decision["why"])
        self.assertEqual(note.read_bytes(), before, "a second pass changes nothing")
        self.ws.ok("accept", create["id"])                              # kept after all: the archive is the person's
        self.ws.ok("set", "grip", "status", "--unset")
        self.assertNotIn("vibe-status", self.front(note))
        self.assertEqual([d["outcome"] for d in self.apply() if d["record"] == create["id"]], ["exists"])
        self.assertNotIn("vibe-status", self.front(note), "an accepted track is never archived again")

    def test_a_reject_keeps_a_status_the_person_set(self) -> None:
        self.ws.ok("new", "work", "grip", "--title", "Gripper", agent="s-6")
        note = self.work / "tracks" / "grip.md"
        self.ws.ok("set", "grip", "status", "paused")
        create = next(r for r in self.ws.records(self.work) if r["type"] == "create")
        self.ws.ok("reject", create["id"])
        self.assertEqual(self.front(note)["vibe-status"], "paused")
        decision = next(d for d in self.apply() if d["record"] == create["id"])
        self.assertEqual(decision["outcome"], "rejected")
        self.assertIn("already carries vibe-status: paused", decision["why"])

    def test_rejecting_a_later_create_of_the_same_id_archives_nothing(self) -> None:
        self.ws.ok("new", "work", "grip", "--title", "Gripper", agent="s-6")
        note = self.work / "tracks" / "grip.md"
        spool = self.ws.home / ".vibetracks" / "spool"
        spool.mkdir(parents=True, exist_ok=True)
        # vt new refuses an id in use, so a second create of it only comes from a race with another host, or by hand
        line = {"schema": "vt-record/1", "id": "rec-late-create-1", "ts": "2099-01-01T00:00:00Z", "type": "create",
                "track": "grip", "by": {"person": PERSON, "agent": "fake", "sid": "fake:s-8", "via": "cli"},
                "note": note.read_text(), "spool_space": "work"}
        (spool / "late.jsonl").write_text(json.dumps(line) + "\n")
        self.drain(self.ws)
        self.ws.ok("reject", "rec-late-create-1", "--track", "grip")
        decision = next(d for d in self.apply() if d["record"] == "rec-late-create-1")
        self.assertEqual(decision["outcome"], "exists", "the first create added grip; this one never wrote it")
        self.assertNotIn("vibe-status", self.front(note))
        self.assertNotEqual(self.added("grip")["record"], "rec-late-create-1")


class PersonVerbsTest(TwoMachines):
    def test_the_persons_verbs_refuse_inside_an_agent_session(self) -> None:
        before = self.ws.spool_files()
        for args in (("answer", "arm", "n1", "recommended"), ("accept", "rec-whatever-1", "--track", "arm"),
                     ("reject", "rec-whatever-1", "--track", "arm"), ("ack", "need", "arm", "n1")):
            done = self.ws.vt(*args, agent="s-5")
            self.assertEqual(done.returncode, 3, f"{args[0]}: {done.stdout} {done.stderr}")
            self.assertIn("is a person's verb", done.stderr)
            self.assertIn("fake:s-5", done.stderr)
        self.assertEqual(self.ws.spool_files(), before, "nothing was said")
        # the same verbs from the person's own terminal
        self.ws.ok("answer", "arm", "n1", "recommended")
        self.ws.ok("ack", "need", "arm", "n2")

    def test_answers_json_is_what_a_loop_reads(self) -> None:
        self.ws.ok("answer", "arm", "n1", "option", "B", "the cheaper one")
        self.ws.ok("answer", "arm", "n1", "recommended")              # a later answer wins
        self.ws.ok("answer", "arm", "n2", "other", "do neither")
        spool = self.ws.home / ".vibetracks" / "spool"
        forged = {"schema": "vt-record/1", "id": "rec-agent-answer-1", "ts": "2099-01-01T00:00:00Z", "type": "answer",
                  "track": "arm", "by": {"person": PERSON, "agent": "fake", "sid": "fake:s-6", "via": "cli"},
                  "of": {"kind": "need", "track": "arm", "id": "n2"}, "choice": "default"}
        (spool / "forged.jsonl").write_text(json.dumps(forged) + "\n")
        before = json.loads(self.ws.ok("answers", "arm", "--json"))
        self.assertEqual([(a["need"], a["choice"], a["pending"]) for a in before["answers"]],
                         [("n1", "recommended", True), ("n2", "other", True)])
        self.assertEqual(before["answers"][1]["text"], "do neither")
        self.assertEqual([i["record"] for i in before["ignored"]], ["rec-agent-answer-1"])
        self.drain(self.ws)
        after = json.loads(self.ws.ok("answers", "arm", "--json"))
        self.assertEqual([(a["need"], a["choice"], a["pending"]) for a in after["answers"]],
                         [("n1", "recommended", False), ("n2", "other", False)])


class StampTest(TwoMachines):
    def test_vt_stamps_by_and_a_claim_names_its_target(self) -> None:
        mine = self.ws.json("remember", "arm", "gotcha", "The gripper slips on wet cans", "--why", "seen twice")
        self.assertEqual(mine["by"], {"person": PERSON, "via": "cli"})
        theirs = self.ws.json("claim", "arm", "done", "The floor holds", "--target", "kpi:success_rate >= 0.55",
                              agent="s-7")
        self.assertEqual(theirs["by"]["agent"], "fake")
        self.assertEqual(theirs["by"]["sid"], "fake:s-7")
        self.assertEqual(theirs["target"], {"kind": "kpi", "id": "success_rate", "op": ">=", "value": 0.55})
        audit = self.ws.json("claim", "arm", "audit", "--verdict", "mixed", "--file", "tracks/arm/audit-r1.md")
        self.assertEqual((audit["kind"], audit["verdict"], audit["text"]), ("audit", "mixed", "Audit: mixed"))
        here_only = self.ws.json("claim", "arm", "note", "Judge notes kept locally", "--file", "/tmp/judge-r1.md")
        self.assertEqual(here_only["file"], {"local": "/tmp/judge-r1.md"}, "an absolute path is a {local} ref")
        bad = self.ws.vt("claim", "arm", "done", "No target")
        self.assertEqual(bad.returncode, 1)
        self.assertIn("--target", bad.stderr)
        top = self.ws.json("remember", "arm", "convention", "Units are SI", "--top")
        self.assertEqual(top["track"], "arm", "arm is its own top-level track (no parent)")
        # PEP 0011 §14: --project is the hidden, deprecated alias of --top; scripts written before Oct 25 keep working
        alias = self.ws.json("remember", "arm", "convention", "Units are SI, still", "--project")
        self.assertEqual(alias["track"], "arm")
        self.assertNotIn("project", self.ws.vt("remember", "--help").stdout.lower())
        self.drain(self.ws)
        check = self.ws.vt("check", "--strict", str(self.work))
        self.assertEqual(check.returncode, 0, check.stdout)

    def test_bind_spools_the_sessions_bind(self) -> None:
        line = self.ws.json("bind", "arm", agent="s-8")
        self.assertEqual((line["type"], line["sid"], line["track"], line["by"], line["src"]),
                         ("bind", "fake:s-8", "arm", "agent", "vt/cli"))
        done = self.ws.vt("bind", "arm")
        self.assertEqual(done.returncode, 1, "a person's terminal names the session it binds")
        human = self.ws.json("bind", "arm", "--sid", "fake:s-8")
        self.assertEqual(human["by"], "human")
        cleared = self.ws.json("bind", "--clear", "--sid", "fake:s-8")
        self.assertIsNone(cleared["track"])


class ApplyIdempotentTest(TwoMachines):
    def test_two_passes_give_the_same_notes(self) -> None:
        self.laptop.ok("set", "arm", "priority", "4")
        self.laptop.ok("new", "work", "base", "--title", "Base", "--parent", "arm")
        self.drain(self.laptop)
        self.sync()
        first = self.apply()
        snapshot = {p.name: p.read_bytes() for p in (self.work / "tracks").glob("*.md")}
        second = self.apply()
        self.assertEqual({p.name: p.read_bytes() for p in (self.work / "tracks").glob("*.md")}, snapshot)
        self.assertEqual(sorted(d["outcome"] for d in first), ["applied", "applied"])
        self.assertEqual(sorted(d["outcome"] for d in second), ["already", "exists"])
        tick = self.ws.json("tick")
        apply_row = next(row for row in tick if row["step"] == "apply")
        self.assertEqual(apply_row["status"], "done")
        self.assertEqual(apply_row["detail"]["decided"], 2)


class SpecClaimsTest(unittest.TestCase):
    """Claims on tests and features are checked against clean spec runs, and memory citing a test goes stale when the
    test now says otherwise (PEP 0011 §2.5). On a scratch copy of the barrier's fixture spaces, through ``vt state``."""

    def setUp(self) -> None:
        from vibetracks.core import rules, state

        self.state, self.rules = state, rules
        self.tmp = Path(tempfile.mkdtemp(prefix="vt-laneF-spec-")).resolve()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        fixtures = REPO / "fixtures"
        shutil.copytree(fixtures / "spaces", self.tmp / "spaces")
        self.context = json.loads((fixtures / "expected" / "context.json").read_text())
        work = self.tmp / "spaces" / "work"
        spec = work / "producers" / "spec-t-claim"
        (spec / "items").mkdir(parents=True)
        runs = []
        # an older clean run where test_slow passed; the newest clean run where it fails; a newer dirty run that
        # "passes" everything (a claim, never the measurement)
        for run_id, t, dirty, results in (
                ("r1", "2026-10-07T10:00:00Z", False, {"test_ok": "pass", "test_slow": "pass"}),
                ("r2", "2026-10-08T10:00:00Z", False, {"test_ok": "pass", "test_slow": "fail"}),
                ("r3", "2026-10-09T10:00:00Z", True, {"test_ok": "pass", "test_slow": "pass", "test_new": "pass"})):
            rows = [{"schema": "vt-spec-check/1", "item_id": f"python:tests/test_arm.py::Arm::{name}", "title": name,
                     "suite": "python", "features": ["VT-001"], "status": status, "success": status == "pass",
                     "ran": True} for name, status in results.items()]
            (spec / "items" / f"{run_id}.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
            runs.append({"schema": "vt-run-1", "run_id": run_id, "t": t,
                         "facets": {"suite": "python", "channel": "lane", "sha": f"abc{run_id}", "dirty": dirty,
                                    "branch": "vt/t-claim-x"},
                         "metrics": {}, "items": {"path": f"items/{run_id}.jsonl", "n": len(rows)}})
        (spec / "runs_table.jsonl").write_text("".join(json.dumps(r) + "\n" for r in runs))
        note = work / "tracks" / "t-claim.md"
        text = note.read_text()
        self.assertIn("vibe-kpi:\n- producers/syn\n", text)
        note.write_text(text.replace("vibe-kpi:\n- producers/syn\n", "vibe-kpi:\n- producers/syn\n- producers/spec-t-claim\n"))
        host = self.context["host"]
        by = {"person": "owner@example.com", "agent": "claude-code", "sid": "claude-code:x", "via": "cli"}
        lines = [
            {"id": "rec-spec-0001", "ts": "2026-10-09T12:00:00Z", "type": "claim", "kind": "done", "text": "ok passes",
             "target": {"kind": "test", "id": "tests/test_arm.py::Arm::test_ok", "op": "passes"}},
            {"id": "rec-spec-0002", "ts": "2026-10-09T12:00:01Z", "type": "claim", "kind": "done",
             "text": "VT-001 is done", "target": {"kind": "feature", "id": "VT-001", "op": "passes"}},
            {"id": "rec-spec-0003", "ts": "2026-10-09T12:00:02Z", "type": "claim", "kind": "done",
             "text": "the new test passes", "target": {"kind": "test", "id": "test_new", "op": "passes"}},
            {"id": "rec-spec-0004", "ts": "2026-10-07T12:00:00Z", "type": "memory", "kind": "gotcha",
             "text": "test_slow holds only below 2 s", "evidence": ["test:python:tests/test_arm.py::Arm::test_slow"]},
            {"id": "rec-spec-0005", "ts": "2026-10-08T12:00:00Z", "type": "memory", "kind": "gotcha",
             "text": "test_ok is the smoke test", "evidence": ["test:tests/test_arm.py::Arm::test_ok"]},
        ]
        day = work / "records" / host / "2026-10-09.jsonl"
        with day.open("a") as handle:
            for line in lines:
                handle.write(json.dumps({"schema": "vt-record/1", "host": host, "track": "t-claim", "by": by,
                                         **line}) + "\n")

    def compute(self) -> dict:
        ctx = self.context
        spaces = [self.state.Space(name, self.tmp / value["path"], value["writer"])
                  for name, value in sorted(ctx["spaces"].items())]
        result = self.state.compute(self.state.Context(
            now=self.rules.parse_ts(ctx["now"]), host=ctx["host"], host_name=ctx["host_name"], person=ctx["person"],
            vt=ctx["vt"], home=ctx["home_space"], spaces=spaces, hosts=ctx["hosts"]))
        return result["tracks"]["t-claim"]

    def test_done_claims_on_tests_and_features_are_checked_on_clean_runs(self) -> None:
        claims = {c["id"]: c for c in self.compute()["claims"]}
        self.assertEqual(claims["rec-spec-0001"]["check"], "agrees")
        self.assertIn("passed in the lane run on vt/t-claim-x at abcr2", claims["rec-spec-0001"]["why"])
        self.assertEqual(claims["rec-spec-0002"]["check"], "disagrees", "one of VT-001's tests fails in r2")
        self.assertIn("1 of 2 tests failed", claims["rec-spec-0002"]["why"])
        self.assertEqual(claims["rec-spec-0003"]["check"], "unchecked",
                         "only the dirty run ran it: a claim, not a measurement")
        self.assertEqual(claims["rec-fixture-0004"]["check"], "disagrees", "the gate claim is unchanged")

    def test_memory_citing_a_test_that_now_says_otherwise_is_stale(self) -> None:
        memory = {m["id"]: m["status"] for m in self.compute()["memory"]}
        self.assertEqual(memory["rec-spec-0004"], "stale", "test_slow passed when it was written, fails now")
        self.assertEqual(memory["rec-spec-0005"], "current", "test_ok passed then and passes now")
        self.assertEqual(memory["rec-fixture-0003"], "current")


if __name__ == "__main__":
    unittest.main()
