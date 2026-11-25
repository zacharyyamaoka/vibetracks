"""``vt service install``: run ``vt service run`` at every login, on Linux, macOS and Windows (PEP 0011 §8).

    vt service install [--dry-run] [--no-start] [--vt PATH]

| OS | What is written | Then |
|---|---|---|
| Linux | a systemd user unit, ``~/.config/systemd/user/vibetracks.service`` | ``systemctl --user daemon-reload``, ``enable``, ``restart`` |
| macOS | a launchd agent, ``~/Library/LaunchAgents/dev.vibetracks.service.plist`` | ``launchctl bootout`` (when loaded), ``bootstrap gui/<uid>`` |
| Windows | a Task Scheduler task ``Vibe Tracks`` at this user's logon, from ``<vt home>\\service\\task.xml`` | ``schtasks /Create /XML … /F``, ``/End``, ``/Run`` |

- **The absolute path of the vt shim**, never a PATH lookup (PEP 0011 §8): ``--vt`` names it, otherwise it is the shim
  this command runs as. On Windows the task runs its windowless twin ``vtw.exe`` from the same folder.
- **PATH**: a small, fixed one, never this shell's: the shim's folder, the folders of the ``vt-adapter-*``
  executables this shell's PATH finds now, then the system folders of the OS (``SYSTEM_DIRS``). WHY: ``vt service
  run`` finds the adapters on PATH the way a terminal does (§2.7), and systemd and launchd start a service with a bare
  PATH that holds neither. WHY not the whole PATH (found on a Mac, 2026-10-25): it baked in version-named folders
  (an nvm node, a venv) that vanish at the next upgrade, and the unit then differed on every install. A Windows task
  gets the user's own environment, PATH included.
- **VT_HOME** is passed on when this shell sets it, so the service reads the config this shell reads.
- **Idempotent**: a second run rewrites the same file and restarts the service, so an upgrade takes effect.
- ``--dry-run`` prints the file and the commands and changes nothing; ``--no-start`` registers it without starting it.
- Nothing here removes a service; the output names the commands that do.
"""

from __future__ import annotations

import argparse
import getpass
import os
import plistlib
import shutil
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import Callable, Mapping, Sequence
from xml.sax.saxutils import escape

UNIT = "vibetracks.service"
LABEL = "dev.vibetracks.service"
TASK = "Vibe Tracks"
#: sys.platform -> the service manager it gets
KINDS = {"linux": "systemd", "darwin": "launchd", "win32": "schtasks"}
LOG_ROLL_BYTES = 4 * 1024 * 1024
HEADER = "Written by `vt service install` (PEP 0011 §8). Run it again to rewrite this file: edits here are lost."


@dataclass
class Step:
    argv: list[str]
    #: a step whose failure is expected and harmless (unloading an agent that isn't loaded, ending a task that isn't
    #: running)
    may_fail: bool = False

    def text(self) -> str:
        return " ".join(f'"{arg}"' if (" " in arg or not arg) else arg for arg in self.argv)


@dataclass
class Plan:
    kind: str
    #: the file written: the unit, the agent's plist, or the task's XML
    path: Path
    content: bytes
    steps: list[Step]
    #: what the service runs, for the message
    command: list[str]
    log: str
    #: the commands that undo it, as text; never run here
    remove: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


class ServiceError(Exception):
    """The service can't be installed here; the message says what to do instead."""


# ------------------------------------------------------------------------------------------------ where things are


def vt_home(environ: Mapping[str, str] = os.environ) -> Path:
    raw = environ.get("VT_HOME")
    return Path(raw).expanduser() if raw else Path.home() / ".vibetracks"


def find_shim(explicit: str | None = None, argv0: str | None = None, which: Callable[[str], str | None] = shutil.which,
              windows: bool = os.name == "nt") -> str:
    """The absolute path of the ``vt`` shim: ``--vt``, else the ``vt`` beside the script running now (``vt``,
    ``vibetracks`` or ``vtw``: they are installed together), else the one PATH finds now, at install time."""

    if explicit:
        return str(Path(explicit).expanduser().absolute())
    name = "vt.exe" if windows else "vt"
    running = Path(argv0 if argv0 is not None else (sys.argv[0] or ""))
    candidates = []
    if running.name and running.stem.lower() in ("vt", "vibetracks", "vtw"):
        candidates.append(running.parent / name)
    found = which("vt")
    if found:
        candidates.append(Path(found))
    for candidate in candidates:
        if candidate.is_file():
            # WHY absolute and not resolved: uv's tool bin folder holds links into the tool's venv; the link's path
            # stays put across a reinstall, the venv's may not
            return str(candidate.absolute())
    raise ServiceError("no `vt` shim found beside this command or on PATH: pass --vt /absolute/path/to/vt")


#: What a service started by systemd or launchd may need beside the shim's folder and the adapters': the OS's own
#: folders (``ps`` and ``git`` live here; Homebrew's two prefixes on a Mac).
SYSTEM_DIRS = {"systemd": ("/usr/local/bin", "/usr/bin", "/bin"),
               "launchd": ("/opt/homebrew/bin", "/usr/local/bin", "/usr/bin", "/bin", "/usr/sbin", "/sbin")}
#: vibetracks.core.ingest.ADAPTER_PREFIX (the installer does not import the core)
ADAPTER_PREFIX = "vt-adapter-"


def _absolute(entry: str) -> bool:
    return bool(entry) and (entry.startswith("/") or PureWindowsPath(entry).is_absolute())


def adapter_dirs(environ: Mapping[str, str], separator: str) -> list[str]:
    """The folders on this shell's PATH that hold a ``vt-adapter-*`` executable, in PATH order: the only part of the
    caller's PATH the service needs."""

    out: list[str] = []
    for entry in environ.get("PATH", "").split(separator):
        if not _absolute(entry) or entry in out:
            continue
        try:
            with os.scandir(entry) as listing:
                if any(item.name.startswith(ADAPTER_PREFIX) and item.is_file() and os.access(item.path, os.X_OK)
                       for item in listing):
                    out.append(entry)
        except OSError:
            continue
    return out


def service_path(shim_dir: str, environ: Mapping[str, str], separator: str, system: Sequence[str] = ()) -> str:
    """The service's PATH: the shim's folder, the folders of the adapters this shell finds, then ``system``: absolute
    entries only, each once, in that order. The rest of this shell's PATH is left out on purpose (see the module doc)."""

    seen: list[str] = []
    for entry in [shim_dir, *adapter_dirs(environ, separator), *system]:
        if _absolute(entry) and entry not in seen:
            seen.append(entry)
    return separator.join(seen)


# ------------------------------------------------------------------------------------------------ the three files


def _unit_word(text: str, exec_line: bool = False) -> str:
    """One quoted word of a unit file (systemd.syntax(7)): backslash and quote escaped, ``%`` doubled (a specifier
    otherwise), and ``$`` doubled on an Exec line (a variable otherwise)."""

    if "\n" in text or "\r" in text:
        raise ServiceError(f"a unit file value can't hold a line break: {text!r}")
    out = text.replace("\\", "\\\\").replace('"', '\\"').replace("%", "%%")
    if exec_line:
        out = out.replace("$", "$$")
    return f'"{out}"'


def render_systemd(shim: str, environ: Mapping[str, str]) -> str:
    env = [f"PATH={service_path(str(PurePosixPath(shim).parent), environ, ':', SYSTEM_DIRS['systemd'])}"]
    if environ.get("VT_HOME"):
        env.append(f"VT_HOME={vt_home(environ).as_posix()}")   # WHY as_posix: a systemd unit's path, wherever rendered
    lines = [
        f"# {HEADER}",
        "[Unit]",
        "Description=Vibe Tracks: ingest every 10 s, state on change, export on the writer host (vt service run)",
        "",
        "[Service]",
        "Type=simple",
        "ExecStart=" + " ".join(_unit_word(word, exec_line=True) for word in (shim, "service", "run")),
        "Restart=on-failure",
        "RestartSec=10",
        *(f"Environment={_unit_word(item)}" for item in env),
        "",
        "[Install]",
        "WantedBy=default.target",
        "",
    ]
    return "\n".join(lines)


def render_launchd(shim: str, environ: Mapping[str, str], log: str) -> bytes:
    env = {"PATH": service_path(str(PurePosixPath(shim).parent), environ, ":", SYSTEM_DIRS["launchd"])}
    if environ.get("VT_HOME"):
        env["VT_HOME"] = vt_home(environ).as_posix()             # a launchd agent's path, wherever it is rendered
    agent = {
        "Label": LABEL,
        "ProgramArguments": [shim, "service", "run"],
        "RunAtLoad": True,
        # restart after a crash, not after a clean stop
        "KeepAlive": {"SuccessfulExit": False},
        "ThrottleInterval": 10,
        "ProcessType": "Background",
        "EnvironmentVariables": env,
        "StandardOutPath": log,
        "StandardErrorPath": log,
    }
    return plistlib.dumps(agent, sort_keys=False)


def windowless(shim: str) -> str:
    """``vtw.exe`` beside ``vt.exe``: the same commands with no console window (pyproject's gui-scripts)."""

    path = PureWindowsPath(shim)
    return str(path.with_name("vtw" + (path.suffix or ".exe")))


def render_task(command: str, user: str, workdir: str) -> str:
    """The Task Scheduler task (schema 1.2, Windows 7 on): at this user's logon, as this user, without elevation.

    WHY ExecutionTimeLimit PT0S: Task Scheduler's default stops a task after 72 h, and this one runs for the whole
    session. WHY LeastPrivilege and a trigger on this user's own logon: a task for one's own account needs no admin."""

    def x(text: str) -> str:
        return escape(text, {'"': "&quot;"})

    return f"""<?xml version="1.0" encoding="UTF-16"?>
<!-- {x(HEADER)} -->
<Task version="1.2" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
  <RegistrationInfo>
    <Description>Vibe Tracks: ingest every 10 s, state on change, export on the writer host (vt service run).</Description>
  </RegistrationInfo>
  <Triggers>
    <LogonTrigger>
      <Enabled>true</Enabled>
      <UserId>{x(user)}</UserId>
    </LogonTrigger>
  </Triggers>
  <Principals>
    <Principal id="Author">
      <UserId>{x(user)}</UserId>
      <LogonType>InteractiveToken</LogonType>
      <RunLevel>LeastPrivilege</RunLevel>
    </Principal>
  </Principals>
  <Settings>
    <MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>
    <DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>
    <StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>
    <StartWhenAvailable>true</StartWhenAvailable>
    <ExecutionTimeLimit>PT0S</ExecutionTimeLimit>
    <RestartOnFailure>
      <Interval>PT1M</Interval>
      <Count>999</Count>
    </RestartOnFailure>
    <Enabled>true</Enabled>
  </Settings>
  <Actions Context="Author">
    <Exec>
      <Command>{x(command)}</Command>
      <Arguments>service run</Arguments>
      <WorkingDirectory>{x(workdir)}</WorkingDirectory>
    </Exec>
  </Actions>
</Task>
"""


# ------------------------------------------------------------------------------------------------ the plan


def plan(kind: str, shim: str, environ: Mapping[str, str] = os.environ, start: bool = True,
         home: Path | None = None, exists: Callable[[str], bool] = os.path.isfile) -> Plan:
    """What installing the service means on ``kind`` (systemd, launchd or schtasks): the file and the commands.
    ``exists`` says whether ``vtw.exe`` is beside the shim (a preview of another OS passes ``lambda _: True``)."""

    home = home or vt_home(environ)
    log_dir = home / "logs"
    if kind == "systemd":
        config_home = Path(environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
        path = config_home / "systemd" / "user" / UNIT
        steps = [Step(["systemctl", "--user", "daemon-reload"]), Step(["systemctl", "--user", "enable", UNIT])]
        if start:
            steps.append(Step(["systemctl", "--user", "restart", UNIT]))
        return Plan(kind, path, render_systemd(shim, environ).encode("utf-8"), steps, [shim, "service", "run"],
                    f"journalctl --user -u {UNIT.removesuffix('.service')}",
                    remove=[f"systemctl --user disable --now {UNIT}", f"rm {path}"],
                    notes=["a systemd user service stops when you log out; `loginctl enable-linger` keeps it running"])
    if kind == "launchd":
        uid = getattr(os, "getuid", lambda: 501)()
        path = Path.home() / "Library" / "LaunchAgents" / f"{LABEL}.plist"
        log = str(log_dir / "service.log")
        steps = [Step(["launchctl", "bootout", f"gui/{uid}/{LABEL}"], may_fail=True)]
        if start:
            steps.append(Step(["launchctl", "bootstrap", f"gui/{uid}", str(path)]))
        return Plan(kind, path, render_launchd(shim, environ, log), steps, [shim, "service", "run"], log,
                    remove=[f"launchctl bootout gui/{uid}/{LABEL}", f"rm {path}"])
    if kind == "schtasks":
        command = windowless(shim)
        notes = []
        if not exists(command):
            notes.append(f"{command} is missing, so the task runs {shim}, which shows a console window at every logon")
            command = shim
        domain, name = environ.get("USERDOMAIN"), environ.get("USERNAME") or getpass.getuser()
        user = f"{domain}\\{name}" if domain else name
        workdir = environ.get("VT_HOME") or str(PureWindowsPath(environ.get("USERPROFILE") or str(Path.home()),
                                                                  ".vibetracks"))
        path = home / "service" / "task.xml"
        steps = [Step(["schtasks", "/Create", "/TN", TASK, "/XML", str(path), "/F"])]
        if start:
            steps += [Step(["schtasks", "/End", "/TN", TASK], may_fail=True), Step(["schtasks", "/Run", "/TN", TASK])]
        # WHY UTF-16 with its BOM: what Task Scheduler itself exports, and what schtasks /XML reads without complaint
        return Plan(kind, path, render_task(command, user, workdir).encode("utf-16"), steps, [command, "service", "run"],
                    str(log_dir / "service.log"),
                    remove=[f'schtasks /Delete /TN "{TASK}" /F'], notes=notes)
    raise ServiceError(f"no service manager for {kind!r}")


def kind_for(platform: str = sys.platform) -> str:
    kind = KINDS.get(platform)
    if kind is None:
        raise ServiceError(f"no logon service on {platform}: start `vt service run` from your session's startup "
                           "instead")
    return kind


# ------------------------------------------------------------------------------------------------ doing it


def _write(path: Path, content: bytes) -> bool:
    """Write ``content`` to ``path`` through a temporary file and a rename; False when the bytes are already there."""

    try:
        if path.read_bytes() == content:
            return False
    except OSError:
        pass
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    temporary.write_bytes(content)
    os.replace(temporary, path)
    return True


def apply(the_plan: Plan, home: Path, run: Callable[[Sequence[str]], int] | None = None, say=print) -> int:
    """Write the file, then run the steps in order; the first step that fails (and may not) stops it."""

    if the_plan.kind == "systemd" and run is None and shutil.which("systemctl") is None:
        raise ServiceError("no systemctl here (no systemd): start `vt service run` from your session's startup instead")
    # WHY made here: launchd writes its log file but never creates the folder, and vtw appends to the same file
    (home / "logs").mkdir(parents=True, exist_ok=True)
    changed = _write(the_plan.path, the_plan.content)
    say(f"vt service install: {'wrote' if changed else 'unchanged'} {the_plan.path}")
    runner = run or (lambda argv: subprocess.run(list(argv), stdin=subprocess.DEVNULL).returncode)
    for step in the_plan.steps:
        say(f"  $ {step.text()}")
        code = runner(step.argv)
        if code and not step.may_fail:
            say(f"vt service install: `{step.text()}` failed (exit {code}); the file is written, run it again by hand")
            return code
    return 0


def _report(the_plan: Plan, say=print, dry_run: bool = False) -> None:
    runs = " ".join(the_plan.command)
    say(f"{'would run' if dry_run else 'runs'} at every login: {runs}")
    say(f"log: {the_plan.log}")
    for note in the_plan.notes:
        say(f"note: {note}")
    say("to remove it (run these yourself): " + "; ".join(the_plan.remove))


def install_main(argv: list[str] | None = None, environ: Mapping[str, str] = os.environ, run=None, say=print) -> int:
    parser = argparse.ArgumentParser(prog="vt service install",
                                     description="Run `vt service run` at every login (systemd user unit, launchd "
                                                 "agent, or Task Scheduler task).")
    parser.add_argument("--dry-run", action="store_true", help="print the file and the commands; change nothing")
    parser.add_argument("--no-start", action="store_true", help="register it without starting it now")
    parser.add_argument("--vt", help="the absolute path of the vt shim (default: the one running this command)")
    parser.add_argument("--platform", choices=sorted(KINDS), help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    platform = args.platform or sys.platform
    try:
        if platform != sys.platform and not args.dry_run:
            raise ServiceError("--platform previews another OS's service: it needs --dry-run")
        kind = kind_for(platform)
        shim = find_shim(args.vt, windows=platform == "win32")
        home = vt_home(environ)
        # a preview of another OS can't look for vtw.exe; this wheel ships it
        exists = os.path.isfile if platform == sys.platform else (lambda _path: True)
        the_plan = plan(kind, shim, environ, start=not args.no_start, home=home, exists=exists)
        if args.dry_run:
            say(f"vt service install --dry-run: would write {the_plan.path}:")
            text = the_plan.content.decode("utf-16" if kind == "schtasks" else "utf-8")
            say(text.rstrip("\n"))
            for step in the_plan.steps:
                say(f"  would run: {step.text()}")
            _report(the_plan, say, dry_run=True)
            return 0
        code = apply(the_plan, home, run=run, say=say)
    except ServiceError as exc:
        say(f"vt service install: {exc}")
        return 2
    except OSError as exc:
        say(f"vt service install: {exc}")
        return 1
    if code == 0:
        _report(the_plan, say)
    return code


# ------------------------------------------------------------------------------------------------ vtw


def _log_stream(home: Path):
    log = home / "logs" / "service.log"
    log.parent.mkdir(parents=True, exist_ok=True)
    try:
        if log.stat().st_size > LOG_ROLL_BYTES:
            os.replace(log, log.with_name("service.log.1"))
    except OSError:
        pass
    return open(log, "a", encoding="utf-8", buffering=1)  # noqa: SIM115 - lives as long as the process


def windowless_main() -> None:
    """The ``vtw`` GUI script: ``vt``, with its output in ``<vt home>/logs/service.log`` when there is no console
    (pythonw gives the process no stdout or stderr at all)."""

    if sys.stdout is None or sys.stderr is None:
        stream = _log_stream(vt_home())
        sys.stdout = sys.stdout or stream
        sys.stderr = sys.stderr or stream
    from ..cli import vt_main  # noqa: PLC0415

    vt_main()


__all__ = ["LABEL", "TASK", "UNIT", "Plan", "ServiceError", "Step", "apply", "find_shim", "install_main", "kind_for",
           "plan", "render_launchd", "render_systemd", "render_task", "windowless_main"]
