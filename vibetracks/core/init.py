"""``vt init`` and ``vt doctor``: set this machine up, and say what it has (PEP 0011 §7, §8).

    vt init [--person EMAIL] [--home NAME] [--home-path DIR] [--scan DIR ...] [--no-scan] [--json]
    vt doctor [--json]

``vt init`` is idempotent; a second run changes nothing. In order:

1. **The machine id.** ``~/.folder-sync/host.json`` is read, or written in folder-sync's own format when it is absent
   (``config.ensure_host``), so folder-sync later adopts the same id.
2. **config.toml** (``$VT_HOME``, else ``~/.vibetracks``): ``person`` (``--person``, else what is there, else git's
   ``user.email``), ``home`` and the home space's ``[spaces.<home>]``. WHY the writer pin goes to this machine: "vt init
   on the first machine pins itself as the writer of the spaces it creates" (PEP 0011 §7); a second machine runs
   ``vt space join <path> --writer <machine>`` instead.
3. **The home space folder** (default ``~/vt/<home>``) with ``tracks/`` and, on its writer, ``space.yaml``
   (``vt-space/1``: the owner and this machine in ``owner_hosts``). An existing space.yaml is never rewritten.
4. **[repos]**, from git remotes: every checkout at or one level below each ``--scan`` folder (default: your home
   folder), its id the normalised origin or ``local/<name>`` from the realpath of git's common dir. An id already
   mapped keeps its path; a conflict is reported, never overwritten.

It never touches folder-sync's own files: syncing a space is ``folder-sync init`` in its folder, which ``vt doctor``
says when it is missing.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

import yaml

from . import config as cfg
from . import space as spaces_mod

EMAIL = re.compile(r"^[^@ ]+@[^@ ]+[.][^@ ]+$")


def _git_email() -> str | None:
    try:
        done = subprocess.run(["git", "config", "--global", "user.email"], capture_output=True, text=True, timeout=10,
                              stdin=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired):
        return None
    value = done.stdout.strip()
    return value if done.returncode == 0 and EMAIL.match(value) else None


def _space_yaml_text(name: str, owner: str, host: str) -> str:
    return yaml.safe_dump({"schema": "vt-space/1", "name": name, "owner": owner, "owner_hosts": [host]},
                          sort_keys=False, default_flow_style=None, width=1000)


def init(person: str | None = None, home: str | None = None, home_path: str | None = None,
         scan: list[str] | None = None, no_scan: bool = False) -> dict[str, Any]:
    """Set this machine up (see the module docstring). Returns what it found and what it changed."""

    host, minted = cfg.ensure_host()
    me = host["id"]
    config = cfg.read_config()
    out: dict[str, Any] = {"host": me, "host_name": host["name"], "host_minted": minted, "host_file": str(cfg.host_file()),
                           "config": str(config.path), "changes": [], "notes": []}
    # person
    chosen = person or config.person or _git_email()
    if person and not EMAIL.match(person):
        raise cfg.ConfigError(f"--person {person!r} is not an email")
    if chosen and chosen != config.person:
        config.data["person"] = chosen
        out["changes"].append(f"person = {chosen}")
    if not chosen:
        out["notes"].append("no person yet: run `vt init --person you@example.com` (records are stamped with it)")
    # the home space
    name = home or config.home or "home"
    problem = cfg.space_name_problem(name)
    if problem:
        raise cfg.ConfigError(f"--home: {problem}")
    entry = config.spaces.get(name)
    if entry is None:
        path = Path(home_path).expanduser().resolve() if home_path else Path.home() / "vt" / name
        config.set_space(name, path, me)
        out["changes"].append(f"[spaces.{name}] path = {path}, writer = this machine")
        entry = config.spaces[name]
    elif home_path and Path(home_path).expanduser().resolve() != entry.path.expanduser().resolve():
        out["notes"].append(f"space {name} is already pinned at {entry.path}; --home-path ignored "
                            "(use `vt space join --force` to repoint it)")
    if config.home != name:
        config.data["home"] = name
        out["changes"].append(f"home = {name}")
    root = entry.path.expanduser()
    if not root.exists():
        root.mkdir(parents=True)
        out["changes"].append(f"created {root}")
    if entry.writer == me or entry.writer is None:
        (root / "tracks").mkdir(exist_ok=True)
        if not (root / "space.yaml").exists():
            if chosen:
                (root / "space.yaml").write_text(_space_yaml_text(name, chosen, me), encoding="utf-8")
                out["changes"].append(f"wrote {root / 'space.yaml'}")
            else:
                out["notes"].append("space.yaml not written: it names its owner, and there is no person yet")
        else:
            data = spaces_mod._space_yaml(root / "space.yaml") or {}
            if me not in (data.get("owner_hosts") or []):
                out["notes"].append(f"{root / 'space.yaml'}: this machine is not in owner_hosts")
    else:
        out["notes"].append(f"space {name}'s writer is {entry.writer}: its notes are read from hosts/{entry.writer}/")
    if not (root / ".folder-sync.toml").exists():
        out["notes"].append(f"{root} is not synced yet: run `folder-sync init --project {name} --bucket <bucket>` there")
    # [repos]
    if not no_scan:
        roots = [Path(p).expanduser() for p in (scan or [str(Path.home())])]
        found, problems = cfg.scan_repos(roots)
        repos = config.data.setdefault("repos", {})
        added = 0
        for repo_id, checkout in sorted(found.items()):
            current = repos.get(repo_id)
            if current is None:
                repos[repo_id] = str(checkout)
                added += 1
            elif Path(os.path.expanduser(current)).resolve() != checkout.resolve():
                problems.append(f"{repo_id}: kept {current}; also found {checkout}")
        if added:
            out["changes"].append(f"[repos] +{added}")
        out["repos"] = len(repos)
        out["notes"] += problems[:10] + ([f"{len(problems) - 10} more repo notes"] if len(problems) > 10 else [])
    out["config_changed"] = cfg.write_config(config)
    out["home"] = name
    out["home_path"] = str(root)
    return out


# ------------------------------------------------------------------------------------------------ vt doctor


def _login_path() -> str:
    """The PATH a new login starts from before its profile runs: ``/etc/environment``'s (pam_env), else os.defpath."""

    try:
        for line in Path("/etc/environment").read_text(encoding="utf-8").splitlines():
            found = re.match(r'^\s*PATH\s*=\s*"?([^"]*)"?\s*$', line)
            if found:
                return found.group(1)
    except OSError:
        pass
    return os.defpath


def fresh_vt(timeout: float = 20.0) -> tuple[str | None, str]:
    """Where ``vt`` resolves from a fresh login process, and what it said: ``(path or None, detail)``.

    WHY a fresh login shell, not ``shutil.which`` (fix round C-17): this process's PATH is the terminal's (or an agent's,
    or a venv's), so it found a ``vt`` that a hook, a new terminal or the service never would. The shell starts from
    the login PATH and the person's own profile, with nothing of this process's environment but HOME and the user.
    On Windows (no login shell) it is this process's lookup, said so: hooks and the task call the shim's absolute path.
    """

    if os.name == "nt":
        found = shutil.which("vt")
        return found, "this process's PATH (Windows: no login shell to ask)"
    shell = os.environ.get("SHELL") or ""
    if not (os.path.isabs(shell) and os.access(shell, os.X_OK)):
        shell = "/bin/sh"
    env = {key: os.environ[key] for key in ("HOME", "USER", "LOGNAME", "LANG") if key in os.environ}
    env.update(PATH=_login_path(), SHELL=shell)
    try:
        done = subprocess.run([shell, "-l", "-c", "command -v vt && vt --version 2>&1"], env=env, capture_output=True,
                              text=True, timeout=timeout, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return None, f"no fresh login shell to ask: {exc}"
    lines = [line.strip() for line in done.stdout.splitlines() if line.strip()]
    path = next((line for line in lines if line.startswith("/") and line.rstrip("/").endswith("/vt")), None)
    if path is None:
        return None, f"{shell} -l finds none"
    said = next((line for line in lines[lines.index(path) + 1:]), "")
    return path, said[:120] or "no --version output"


def _check(rows: list[dict], level: str, what: str, text: str) -> None:
    rows.append({"level": level, "what": what, "text": text})


def doctor() -> list[dict[str, str]]:
    """What this machine has: its id, config, spaces and pins, ingest, adapters, folder-sync, vt on PATH, repos."""

    from . import ingest  # noqa: PLC0415

    rows: list[dict[str, str]] = []
    try:
        host = cfg.load_host()
        me = host["id"]
        schema_word = "" if host["schema"] == cfg.HOST_SCHEMA else f" (schema {host['schema']!r})"
        _check(rows, "ok", "machine", f"{host['name'] or '?'} {me}, from {cfg.host_file()}{schema_word}")
    except cfg.ConfigError as exc:
        me = None
        _check(rows, "fail", "machine", f"{exc}")
    try:
        config = cfg.read_config()
    except cfg.ConfigError as exc:
        _check(rows, "fail", "config", str(exc))
        return rows
    if not config.exists:
        _check(rows, "fail", "config", f"no {config.path}: run `vt init`")
        return rows
    _check(rows, "ok" if config.person else "warn", "person",
           config.person or "not set: `vt init --person you@example.com`")
    home = config.home_space()
    _check(rows, "ok" if home else "fail", "home", f"{config.home} at {home.path}" if home else
           "no home space: run `vt init`")
    for space in spaces_mod.spaces(config):
        root = space.root.expanduser()
        if not root.is_dir():
            _check(rows, "warn", f"space {space.name}", f"{root} is missing")
            continue
        if space.writer is None:
            writer = "unpinned: `vt space join <path> --writer <machine>`"
        elif space.writer == me:
            writer = "this machine"
        else:
            writer = f"{spaces_mod.known_machines(root).get(space.writer) or '?'} ({space.writer})"
        source = space.writer_root(me)
        notes = len(list((source / "tracks").glob("*.md")))
        declared = spaces_mod._space_yaml(source / "space.yaml")
        level = "ok"
        extra = []
        if declared is None:
            level = "warn"
            extra.append("no space.yaml from the writer here yet")
        elif space.writer == me and me not in (declared.get("owner_hosts") or []):
            level = "warn"
            extra.append("this machine is not in space.yaml's owner_hosts")
        sync = root / ".folder-sync.toml"
        if not sync.is_file():
            level = "warn" if level == "ok" else level
            extra.append(f"not synced: `folder-sync init --project {space.name} --bucket <bucket>` in {root}")
        else:
            text = sync.read_text(encoding="utf-8", errors="replace")
            if re.search(r'^\s*peers_dir\s*=\s*"(?!hosts")', text, re.M):
                level = "fail"
                extra.append("peers_dir is not \"hosts\": vt reads peers' copies only from hosts/")
        peers = sorted(p.name for p in (root / "hosts").iterdir() if p.is_dir()) if (root / "hosts").is_dir() else []
        _check(rows, level, f"space {space.name}", f"{root} · writer {writer} · {notes} notes · {len(peers)} peer copies"
               + ("" if not extra else " · " + "; ".join(extra)))
    # ingest
    local = cfg.local_dir()
    state = ingest._read_state(local / "cursors" / "ingest.json")
    backlog = sum(len([p for p in folder.glob("*.jsonl")]) for folder in ingest.spool_dirs(config) if folder.is_dir())
    pending = ingest.Pending(local / "pending.jsonl")
    if state.get("last_pass"):
        failures = int(state.get("failures") or 0)
        _check(rows, "warn" if failures or backlog > 50 else "ok", "ingest",
               f"last pass {state['last_pass']} · {len(pending.lines)} pending · {backlog} spool file(s)"
               + (f" · {failures} failed pass(es): {state.get('last_problem')}" if failures else ""))
    else:
        _check(rows, "warn", "ingest", f"never run on this machine · {backlog} spool file(s) waiting: `vt ingest --once`"
               " (or `vt service run`)")
    # adapters
    adapters = ingest.find_adapters(config)
    if not adapters:
        _check(rows, "warn", "adapters", "no vt-adapter-* on PATH: sessions on this machine read unknown, never idle")
    for name, exe in adapters.items():
        try:
            done = subprocess.run(ingest.adapter_command(exe, "doctor"), capture_output=True, text=True, timeout=30,
                                  stdin=subprocess.DEVNULL, env=ingest.adapter_env(exe, dict(os.environ)))
            first = (done.stdout.strip().splitlines() or [f"exit {done.returncode}"])[0][:160]
            level = "ok" if done.returncode == 0 else "warn"
        except (OSError, subprocess.TimeoutExpired) as exc:
            first, level = f"doctor failed: {exc}", "warn"
        _check(rows, level, f"adapter {name}", f"{exe} · {first}")
    # tools
    fsync = shutil.which("folder-sync")
    _check(rows, "ok" if fsync else "warn", "folder-sync", fsync or "not on PATH: spaces stay on this machine until it is "
           "installed (its own repo; vt never imports it)")
    vt, seen = fresh_vt()
    here = shutil.which("vt")
    _check(rows, "ok" if vt else "warn", "vt", f"{vt} from a fresh login ({seen})" if vt else
           "`vt` does not resolve from a fresh login process"
           + (f" (only this process's PATH has {here})" if here else "") + f" ({seen}): hooks and the service call "
           "the absolute path of the vt shim")
    repos = config.repos
    missing = [repo for repo, path in repos.items() if not path.is_dir()]
    _check(rows, "warn" if missing else "ok", "repos", f"{len(repos)} mapped in [repos]"
           + (f"; missing on this machine: {', '.join(missing[:5])}" if missing else ""))
    if os.name == "nt":
        try:
            import winreg  # noqa: PLC0415

            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Control\FileSystem") as key:
                enabled = winreg.QueryValueEx(key, "LongPathsEnabled")[0] == 1
            _check(rows, "ok" if enabled else "warn", "long paths",
                   "enabled" if enabled else "disabled: keep space paths short (a relative path is at most 150 chars)")
        except OSError:
            _check(rows, "warn", "long paths", "unknown (could not read LongPathsEnabled)")
    fonts = [d for d in cfg.font_dirs(config) if d.is_dir() and any(d.glob("*.woff2"))]
    _check(rows, "ok", "fonts", f"local fonts in {fonts[0]}" if fonts else "no local fonts: the page uses system-ui")
    return rows


# ------------------------------------------------------------------------------------------------ commands


def init_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="vt init", description="Set this machine up for Vibe Tracks (idempotent).")
    parser.add_argument("--person", help="your email; records are stamped with it (default: git's user.email)")
    parser.add_argument("--home", help="the home space's name (default: the configured one, else 'home')")
    parser.add_argument("--home-path", help="where the home space lives (default: ~/vt/<home>)")
    parser.add_argument("--scan", action="append", help="a folder whose git checkouts fill [repos] (repeatable; "
                        "default: your home folder, one level deep)")
    parser.add_argument("--no-scan", action="store_true", help="leave [repos] as it is")
    parser.add_argument("--json", action="store_true")
    return parser


#: The flags only the PEP 0011 ``vt init`` takes: ``vibetracks init`` with one of them, or run as ``vt``, is this init;
#: without them it is still the Aug 25 scaffold until close-out removes the Aug 25 verbs (3.3, N3).
INIT_FLAGS = ("--person", "--home", "--home-path", "--scan", "--no-scan", "--json")


def init_main(argv: list[str] | None = None) -> int:
    args = init_parser().parse_args(argv)
    try:
        result = init(args.person, args.home, args.home_path, args.scan, args.no_scan)
    except cfg.ConfigError as exc:
        print(f"vt init: {exc}", file=sys.stderr)
        return 1
    except OSError as exc:
        print(f"vt init: {exc}", file=sys.stderr)
        return 1
    if args.json:
        print(json.dumps(result, indent=1))
        return 0
    print(f"machine {result['host_name']} {result['host']}"
          + (" (new id, written in folder-sync's format)" if result["host_minted"] else ""))
    print(f"home space {result['home']}: {result['home_path']}")
    print(f"config {result['config']}" + ("" if result["config_changed"] else " (unchanged)"))
    for change in result["changes"]:
        print(f"  + {change}")
    for note in result["notes"]:
        print(f"  · {note}")
    print("next: `vt doctor`")
    return 0


def doctor_main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="vt doctor", description="What this machine has for Vibe Tracks.")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    rows = doctor()
    if args.json:
        print(json.dumps(rows, indent=1))
    else:
        marks = {"ok": "ok  ", "warn": "warn", "fail": "FAIL"}
        for row in rows:
            print(f"{marks[row['level']]} {row['what']}: {row['text']}")
    return 1 if any(row["level"] == "fail" for row in rows) else 0


__all__ = ["INIT_FLAGS", "doctor", "doctor_main", "init", "init_main"]
