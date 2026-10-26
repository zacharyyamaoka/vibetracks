"""``vibetracks install``: what every install line runs, in order (PEP 0011 §8).

    uvx vibetracks install [--from SOURCE] [--python VERSION] [--no-service] [--force] [--dry-run] [-- <vt init options>]

1. **Refuse inside a packaged app's process** (Windows: Claude Desktop's MSIX), and say to run the line in your own
   terminal (``windows.packaged_app``).
2. ``uv tool install --reinstall SOURCE``. SOURCE is ``vibetracks`` from PyPI by default; a wheel, a checkout or a git
   URL work too. WHY ``--reinstall``: running the line again is how you upgrade, so it must take the source it is given.
3. ``vt init`` with the options after ``--``.
4. ``vt sync engine --install``: the pinned folder-sync, checked against its SHA-256. A failure is printed, never fatal
   (``vt sync engine --install`` runs it again).
5. ``vt doctor``. Its warnings are printed, never fatal: a new machine has no sessions or account yet.
6. ``vt service install``, unless ``--no-service`` (a cloud VM: run ``vt tick`` at a session's start and end instead).
7. ``vt login``, last because it waits for the person to approve a code in a browser: only when stdout is a terminal
   (someone sees the code) and not ``--no-login``, and a failure is printed, never fatal. Otherwise it prints ``Sign in
   to sync: <vt> login``. WHY stdout and not stdin: the one-line install is ``curl … | sh``, whose stdin is the script
   itself; vt login reads nothing, it shows a code and waits.

Steps 3-5 run the ``vt`` shim that step 2 put in uv's tool bin folder, by its absolute path. WHY: that folder is often
not on this shell's PATH yet, and ``vt service install`` records the absolute path of the shim it runs as.
``--dry-run`` prints the commands and runs none of them (it only asks uv where its tool bin folder is).
uv's own variables (``UV_TOOL_DIR``, ``UV_TOOL_BIN_DIR``, ``UV_PYTHON_INSTALL_DIR``, ``UV_CACHE_DIR``) pass through:
``install.cmd`` sets them under ``%USERPROFILE%\\.vibetracks``.
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Callable, Mapping, Sequence

from .windows import packaged_app

DEFAULT_SOURCE = "vibetracks"
REFUSED_PACKAGED = 3


def find_uv(environ: Mapping[str, str] = os.environ, which: Callable[[str], str | None] = shutil.which) -> str | None:
    """uv: the one that started us (uv sets ``UV``), else PATH, else where its installers put it."""

    windows = os.name == "nt"
    name = "uv.exe" if windows else "uv"
    candidates = [environ.get("UV"), which("uv")]
    home = Path(environ.get("USERPROFILE") or environ.get("HOME") or Path.home())
    candidates += [str(home / ".vibetracks" / "uv" / name), str(home / ".local" / "bin" / name),
                   str(home / ".cargo" / "bin" / name)]
    for candidate in candidates:
        if candidate and Path(candidate).is_file():
            return candidate
    return None


def child_env(environ: Mapping[str, str], prefix: str = sys.prefix, base_prefix: str = sys.base_prefix) -> dict[str, str]:
    """The environment ``vt init``, ``vt doctor`` and ``vt service install`` run in: this one, without the throwaway
    environment ``uvx`` runs the installer from. WHY: uv puts that environment's bin folder first on PATH, so doctor
    would report the adapters and the ``vt`` in uv's cache, and the service would be written to run from there."""

    env = dict(environ)
    if prefix != base_prefix:
        own_bin = str(Path(prefix) / ("Scripts" if os.name == "nt" else "bin"))
        env["PATH"] = os.pathsep.join(entry for entry in environ.get("PATH", "").split(os.pathsep)
                                      if entry and os.path.normcase(entry) != os.path.normcase(own_bin))
        if os.path.normcase(environ.get("VIRTUAL_ENV", "")) == os.path.normcase(prefix):
            env.pop("VIRTUAL_ENV", None)
    return env


def _say_command(argv: Sequence[str]) -> str:
    return " ".join(f'"{arg}"' if (" " in arg or not arg) else arg for arg in argv)


def install(source: str = DEFAULT_SOURCE, *, python: str | None = None, service: bool = True, force: bool = False,
            dry_run: bool = False, init_args: Sequence[str] = (), login: bool = True,
            environ: Mapping[str, str] = os.environ, run: Callable[[Sequence[str], Mapping[str, str]], int] | None = None,
            capture: Callable[[Sequence[str]], str] | None = None, package: Callable[[], str | None] = packaged_app,
            is_terminal: Callable[[], bool] | None = None, say=None) -> int:
    """The steps in the module docstring. ``run``, ``capture``, ``package`` and ``is_terminal`` stand in for processes
    and the terminal in tests."""

    say = say or (lambda text: print(text, flush=True))
    is_terminal = is_terminal or (lambda: sys.stdout.isatty())
    inside = package()
    if inside:
        say(f"vibetracks install: this shell runs inside a packaged app ({inside}), which hides installed tools, the "
            "PATH change and the logon task from the rest of Windows. Open your own terminal (cmd.exe or "
            "PowerShell) and run the install line there.")
        return REFUSED_PACKAGED
    uv = find_uv(environ)
    if uv is None:
        say("vibetracks install: uv is not installed. Use the install line that fetches it "
            "(curl -LsSf https://vibetracks.dev/install.sh | sh), or install uv first: https://docs.astral.sh/uv/")
        return 1
    runner = run or (lambda argv, env: subprocess.run(list(argv), env=dict(env), stdin=subprocess.DEVNULL).returncode)
    env = child_env(environ)
    reader = capture or (lambda argv: subprocess.run(list(argv), env=env, capture_output=True, text=True, check=True,
                                                      stdin=subprocess.DEVNULL).stdout)

    def step(argv: Sequence[str], fatal: bool = True) -> int:
        say(f"{'would run' if dry_run else '$'} {_say_command(argv)}")
        if dry_run:
            return 0
        code = runner(argv, env)
        if code and fatal:
            say(f"vibetracks install: `{_say_command(argv)}` failed (exit {code})")
        return code

    tool = [uv, "tool", "install", "--reinstall"]
    if python:
        tool += ["--python", python]
    if force:
        tool.append("--force")
    code = step([*tool, source])
    if code:
        if not force:
            say("if uv says an executable already exists, it belongs to something else: rerun with --force to "
                "replace it")
        return code
    try:
        bin_dir = Path(reader([uv, "tool", "dir", "--bin"]).strip())
    except (OSError, subprocess.CalledProcessError) as exc:
        say(f"vibetracks install: `uv tool dir --bin` failed: {exc}")
        return 1
    vt = bin_dir / ("vt.exe" if os.name == "nt" else "vt")
    if not dry_run and not vt.is_file():
        say(f"vibetracks install: uv installed the tool but there is no {vt}")
        return 1
    code = step([str(vt), "init", *init_args])
    if code:
        return code
    if step([str(vt), "sync", "engine", "--install"], fatal=False):
        say("vibetracks install: the sync engine is not installed, so nothing syncs yet; "
            f"`{vt} sync engine --install` tries again")
    if step([str(vt), "doctor"], fatal=False):
        say("vibetracks install: doctor's FAIL lines above are what to fix next; the install itself is done")
    if service:
        code = step([str(vt), "service", "install"])
        if code:
            say(f"vibetracks install: the service is not installed; `{vt} service run` in a terminal does its work")
            return code
    # WHY last, and never fatal: it waits for the person to approve a code in a browser, so everything that does not
    # need them is already done; a machine that does not sign in now just does not sync yet
    if login and is_terminal():
        if step([str(vt), "login"], fatal=False):
            say(f"vibetracks install: not signed in; `{vt} login` tries again")
    else:
        say(f"Sign in to sync: {vt} login")
    say("")
    say(f"Vibe Tracks {'would be' if dry_run else 'is'} installed: {vt}")
    say(f"Open the page: {vt} serve   (http://127.0.0.1:4815/)")
    path = [Path(entry) for entry in env.get("PATH", "").split(os.pathsep) if entry]
    if bin_dir not in path:
        say(f"{bin_dir} is not on this shell's PATH yet: `{uv} tool update-shell`, then open a new terminal")
    return 0


def main(argv: list[str] | None = None) -> int:
    arguments = list(sys.argv[1:] if argv is None else argv)
    init_args: list[str] = []
    if "--" in arguments:
        cut = arguments.index("--")
        arguments, init_args = arguments[:cut], arguments[cut + 1:]
    parser = argparse.ArgumentParser(prog="vibetracks install",
                                     description="Install Vibe Tracks on this machine: uv tool install, vt init, "
                                                 "vt sync engine --install, vt doctor, vt service install, vt login. "
                                                 "Options after `--` go to vt init.")
    parser.add_argument("--from", dest="source", default=os.environ.get("VT_INSTALL_FROM") or DEFAULT_SOURCE,
                        help="what to install: a PyPI name, a wheel, a checkout or a git URL "
                             "(default: $VT_INSTALL_FROM, else vibetracks)")
    parser.add_argument("--python", help="the Python uv installs the tool with (default: uv's choice, 3.11 or newer)")
    parser.add_argument("--no-service", action="store_true",
                        help="skip `vt service install` (a cloud VM: run `vt tick` at a session's start and end)")
    parser.add_argument("--no-login", action="store_true",
                        help="skip `vt login` (it runs only in a terminal; otherwise the install prints the line to run)")
    parser.add_argument("--force", action="store_true", help="let uv replace executables another tool installed")
    parser.add_argument("--dry-run", action="store_true", help="print the commands; run none of them")
    args = parser.parse_args(arguments)
    return install(args.source, python=args.python, service=not args.no_service, force=args.force,
                   dry_run=args.dry_run, init_args=init_args, login=not args.no_login)


__all__ = ["DEFAULT_SOURCE", "REFUSED_PACKAGED", "child_env", "find_uv", "install", "main"]
