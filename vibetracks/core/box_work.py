"""Host-local idea ownership and freshness for Blackbox tracks."""

import argparse
import hashlib
import json
import re
import sys
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

from . import box_peers, box_sites, boxes, config, filecache, records, rules


ACTIONS = ("claim", "release", "done")
SCHEMA = "bb-live-work/1"


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _file(home: Path, track: str) -> Path:
    if not boxes.ID.fullmatch(track):
        raise boxes.TreeError("Invalid track ID")
    return home / "box-work" / track / "claims.json"


def _read(file: Path) -> dict:
    try:
        data = json.loads(file.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as exc:
        raise boxes.TreeError(f"Idea claims could not be read: {exc}", 503) from exc
    if not isinstance(data, dict) or not all(isinstance(row, dict) for row in data.values()):
        raise boxes.TreeError("Idea claims have an invalid format", 503)
    return data


def queue(home: Path, folder: Path) -> tuple[str | None, dict]:
    """The ideas in the currently served build, keyed by the IDs shown by the board."""
    site = box_sites.served_dir(folder, box_sites.root(home))
    if site is None:
        return None, {}
    try:
        rows = filecache.parsed(site / "data" / "state.json", _queue_rows)
    except (OSError, ValueError):
        return None, {}
    return box_sites.build_ref(site), rows


def _queue_rows(raw: bytes) -> dict:
    return {row.get("iid") or row["id"]: row for row in json.loads(raw).get("ideas", [])}


def _idea_key(row: dict) -> str:
    # WHY retain the title fingerprint: older boards derive IDs from position, so inserting a card can renumber them.
    return hashlib.sha256(row["title"].encode()).hexdigest()


def change(home: Path, folder: Path, track: str, action: str, idea: str, *, actor: str = "human",
           owner: str | None = None, rev: str | None = None, observation: dict | None = None) -> dict:
    if action not in ACTIONS or not isinstance(idea, str) or not idea or len(idea) > 128:
        raise boxes.TreeError("Use claim, release or done with an idea ID from the board")
    if owner is not None and (not isinstance(owner, str) or len(owner) > 200):
        raise boxes.TreeError("Owner must be a registered session ID")
    file = _file(home, track)
    with box_sites._locked(file.with_suffix(".json.lock")) as held_lock:
        if not held_lock:
            raise boxes.TreeError("Could not lock the idea claims file", 503)
        built, rows = queue(home, folder)
        if not built:
            raise boxes.TreeError("Open the box dashboard so Vibe Tracks can build its Ideas board", 503)
        if built != box_sites.head(folder) or (rev is not None and rev != built):
            raise boxes.TreeError("The Ideas board is updating. Wait for the current dashboard and try again.", 409)
        row = rows.get(idea)
        if row is None:
            raise boxes.TreeError(f"No idea {idea!r} on this board", 404)
        key = _idea_key(row)
        if sum(_idea_key(r) == key for r in rows.values()) != 1:
            raise boxes.TreeError("Two ideas have the same title. Give them distinct titles in the queue first.", 409)
        data = _read(file)
        held = data.get(key)
        agent = None
        if action == "claim":
            owner = owner or actor
            if actor != "human" and owner != actor:
                raise boxes.TreeError("An agent claims an idea for its own session", 403)
            if row.get("done") is True or (held and held.get("status") == "done"):
                raise boxes.TreeError("This idea is done", 409)
            if held:
                if held["owner"] == owner:
                    return {**held, "idea": idea}
                raise boxes.TreeError(f"{idea} is already claimed by {held['owner_name']}", 409)
            if owner != "human":
                agent = next((a for a in (observation or {}).get("agents", []) if a["sid"] == owner
                              and a.get("registered") and a.get("status") not in ("done", "archived")), None)
                if not agent:
                    raise boxes.TreeError("Register that session on this track before claiming an idea", 409)
        else:
            if not held:
                raise boxes.TreeError(f"{idea} has no claim", 409)
            if actor != "human" and held["owner"] != actor:
                raise boxes.TreeError("Only the claim owner or the local user can change this claim", 403)
            owner = held["owner"]

        said = {"owner": owner, "owner_name": held["owner_name"] if held else
                ((agent.get("title") or agent["agent"]) if agent else "You"), "updated_at": rules.fmt_ts(_now()),
                "status": {"claim": "in_progress", "release": "released", "done": "done"}[action]}
        if action == "release":
            del data[key]
        else:
            data[key] = said
        boxes.write(file, data)
        return {**said, "idea": idea}


def snapshot(home: Path, folder: Path, track: str, observation: dict) -> dict:
    checked = _now()
    built, rows = queue(home, folder)
    head = box_sites.head(folder)
    claims = _read(_file(home, track))
    agents = observation.get("agents", [])
    roster = {agent["sid"]: agent for agent in agents}
    activity = observation.get("status", "unknown")
    until = rules.parse_ts(observation["fresh_until"]) if observation.get("fresh_until") else None
    if activity == "stale" or (activity == "current" and until and checked > until):
        activity = "stale"
        agents = [{**agent, "status": "unknown"} if agent["status"] in ("working", "idle", "blocked", "error")
                  else agent for agent in agents]
        roster = {agent["sid"]: agent for agent in agents}
    activity = activity if activity in ("current", "stale") else "unknown"
    dashboard = "current" if head and head == built else "behind" if head and built else "unknown"
    issues = []
    if dashboard != "current":
        build = box_sites.state(folder, box_sites.root(home))
        issues.append({"source": "Dashboard", "since": None, "detail": build.get("error") or
                       ("The latest commit is building" if build.get("phase") == "building" else "Waiting for the current build")})
    if activity != "current":
        issues.append({"source": "Agent activity", "since": observation.get("observed_at"), "detail":
                       observation.get("error") or ("Agent activity hasn't checked in" if activity == "stale" else "Waiting for agent activity")})
    keys = {}
    ideas = []
    for idea, row in rows.items():
        key = _idea_key(row)
        keys[key] = keys.get(key, 0) + 1
        claim = claims.get(key)
        if claim is None:
            continue
        status = "done" if row.get("done") else claim["status"]
        ideas.append({**claim, "idea": idea, "status": status})
        owner = claim["owner"]
        if status == "in_progress" and owner != "human" and (roster.get(owner) or {}).get("status") in (None, "archived", "done", "unknown"):
            issues.append({"source": f"Idea {idea}", "since": claim["updated_at"], "detail":
                           f"The owner {claim['owner_name']} has no confirmed active session"})
    for key, claim in claims.items():
        if claim["status"] == "in_progress" and keys.get(key, 0) != 1:
            issues.append({"source": "Idea ownership", "since": claim["updated_at"], "detail":
                           f"A claim by {claim['owner_name']} no longer matches one idea title"})
    return {"schema": SCHEMA, "checked_at": rules.fmt_ts(checked), "observed_at": observation.get("observed_at"),
            "coverage": observation.get("coverage"), "history_pending": observation.get("history_pending", False),
            "agents": agents, "ideas": ideas,
            "freshness": {"head": head, "built": built, "dashboard": dashboard, "activity": activity, "issues": issues}}


class Observations:
    """Keep the adapter's observation timestamp while the local activity fold refreshes in the background."""

    def __init__(self, home: Path):
        self.home = home
        self.lock = threading.Lock()
        self.results = {}
        self.finished = -float("inf")
        self.running = False

    def get(self, track: str) -> dict:
        with self.lock:
            saved = self.results.get(track, {})
            # WHY asynchronous: reading weeks of native session events can take seconds on a cold process. PEP 0011's
            # local ingestion runs every ten seconds, so another concurrent fold cannot usually provide newer evidence.
            if not self.running and time.monotonic() - self.finished >= 10:
                self.running = True
                threading.Thread(target=self._refresh, daemon=True).start()
            return saved

    def _refresh(self) -> None:
        found = None
        try:
            cfg = config.read_config(self.home / "config.toml")
            ctx = records.Ctx(cfg, config.this_host(), None, _now())
            listed = box_peers.folders(boxes.read(boxes.tree_path(self.home)))
            if not self.results:
                preview = box_peers.observations(ctx, listed, live_first=True)
                with self.lock:
                    self.results = preview
                ctx.now = _now()
            found = box_peers.observations(ctx, listed)
        except (OSError, ValueError, config.ConfigError) as exc:
            with self.lock:
                found = {track: {**saved, "status": "stale", "error": str(exc)} for track, saved in self.results.items()}
        finally:
            with self.lock:
                if found is not None:
                    self.results = found
                self.finished = time.monotonic()
                self.running = False


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="vt box-work", description="Inspect or change local Blackbox idea ownership.")
    parser.add_argument("action", choices=("show", *ACTIONS))
    parser.add_argument("idea", nargs="?")
    location = parser.add_mutually_exclusive_group()
    location.add_argument("--box", type=Path, default=Path.cwd())
    location.add_argument("--track")
    parser.add_argument("--owner", help="registered session ID (for a human assigning the claim)")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    home = config.local_dir()
    try:
        listed = box_peers.folders(boxes.read(boxes.tree_path(home)))
        track = args.track or box_peers.track_for(args.box, listed)
        if track not in listed:
            raise boxes.TreeError("The selected box is not listed in Vibe Tracks")
        ctx = records.Ctx.load()
        if ctx.session and ctx.session.child and args.action != "show":
            raise boxes.TreeError("This shell exposes the parent session ID. Have the registered parent claim work.", 409)
        actor = ctx.session.sid if ctx.session else "human"
        observation = box_peers.observation(ctx, listed, track) if args.action == "show" or (
            args.action == "claim" and (args.owner or actor) != "human") else {}
        if args.action == "show":
            info = snapshot(home, listed[track], track, observation)
        else:
            info = change(home, listed[track], track, args.action, args.idea, actor=actor, owner=args.owner,
                          observation=observation)
    except (boxes.TreeError, config.ConfigError, OSError) as exc:
        print(f"vt box-work: {exc}", file=sys.stderr)
        return 1
    if args.json or args.action == "show":
        print(json.dumps(info, ensure_ascii=False, indent=2 if args.action == "show" else None))
    else:
        print(f"{info['idea']} · {info['status'].replace('_', ' ')} · {info['owner_name']}")
    return 0
