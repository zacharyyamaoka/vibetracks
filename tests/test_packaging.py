"""Packaging (PEP 0011 §8; core lane H): the import lint, the wheel's contents, the install steps and the service.

- **Import lint.** The core never imports the adapters, and the adapters never import the core: they meet at the
  file contracts. Importing any shipped module starts no process, opens no socket and writes no file. Each rule is
  shown able to fail on a planted case.
- **The wheel**, built from a copy of exactly what it ships: the page, the pinned Blackbox runtime, the schemas as
  ``vibetracks/core/schemas``, both adapters, and the five scripts. Repo tests, fixtures and workspace stay out.
- **``vibetracks install``** runs its steps in order, refuses inside a packaged app, and stops at a failed step.
- **``vt service install``** renders a systemd unit, a launchd agent and a Task Scheduler task that call the shim by
  its absolute path, writes only where told, and runs its commands in order (through a stand-in runner: no test
  here talks to a real service manager).
"""

from __future__ import annotations

import ast
import contextlib
import io
import json
import os
import plistlib
import shutil
import subprocess
import sys
import tempfile
import textwrap
import unittest
import xml.etree.ElementTree as ET
import zipfile
from hashlib import sha256
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from vibetracks.cli import usage, vibetracks_main, vt_main  # noqa: E402
from vibetracks.install import installer, service, windows  # noqa: E402

TASK_NS = {"t": "http://schemas.microsoft.com/windows/2004/02/mit/task"}


# ------------------------------------------------------------------------------------------------ import lint


def imports_of(path: Path) -> set[str]:
    """Every module name a file imports (``import a.b``, ``from a.b import c``), plus string constants that name a
    module for importlib (``"vt_adapters.x"`` in a dispatch table)."""

    tree = ast.parse(path.read_text(encoding="utf-8"), str(path))
    found: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            found.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            found.add(node.module)
        elif isinstance(node, ast.Call) and getattr(node.func, "attr", getattr(node.func, "id", "")) in (
                "import_module", "__import__") and node.args and isinstance(node.args[0], ast.Constant):
            found.add(str(node.args[0].value))
        elif isinstance(node, ast.Constant) and isinstance(node.value, str) and node.value.count(".") >= 1 \
                and " " not in node.value and node.value.split(".")[0] in ("vt_adapters", "vibetracks"):
            found.add(node.value)
    return found


def crossings(package: Path, forbidden: str) -> list[str]:
    out = []
    for path in sorted(package.rglob("*.py")):
        for name in sorted(imports_of(path)):
            if name == forbidden or name.startswith(forbidden + "."):
                out.append(f"{path.relative_to(package.parent).as_posix()} imports {name}")
    return out


#: The probe run in a fresh interpreter: import every module of both packages under an audit hook and report the
#: side effects. ``__main__`` modules are entry points (they run by design) and are not imported.
PROBE = textwrap.dedent('''
    import importlib, json, os, pkgutil, sys
    WATCH = {"subprocess.Popen", "os.system", "os.exec", "os.posix_spawn", "os.spawn", "os.fork", "socket.connect",
             "os.mkdir", "os.remove", "os.rename", "os.symlink", "shutil.rmtree", "os.truncate"}
    current, events = [None], []
    def hook(event, args):
        if current[0] is None:
            return
        if event in WATCH:
            events.append([current[0], event, repr(args)[:200]])
        elif event == "open":
            path, mode, flags = args
            writes = (isinstance(mode, str) and any(c in mode for c in "wax+")) or (
                mode is None and isinstance(flags, int) and flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT))
            if writes:
                events.append([current[0], "open for writing", repr(path)])
    sys.addaudithook(hook)
    names = []
    for package in sys.argv[1:]:
        names.append(package)
        module = importlib.import_module(package)
        names += [info.name for info in pkgutil.walk_packages(module.__path__, package + ".", onerror=lambda _: None)]
    failed = []
    for name in names:
        if name.endswith(".__main__") or ".tests" in name:
            continue
        current[0] = name
        try:
            importlib.import_module(name)
        except BaseException as exc:
            failed.append([name, f"{type(exc).__name__}: {exc}"])
        current[0] = None
    print(json.dumps({"modules": len(names), "events": events, "failed": failed}))
''')

#: Modules allowed a side effect at import, each with the step that deletes it. Only ever shrinks.
#: WHY allowed and not fixed: bam_loops is BAM's own dashboard adapter (``load_sources()`` at import resolves a
#: ``@worktree:`` source with ``git worktree list``); CORE-BUILD-PLAN 3.1 deletes it with its track's adapter.
KNOWN_SIDE_EFFECTS = {"vibetracks.dashboard.adapters.bam_loops": "CORE-BUILD-PLAN 3.1"}


def probe(root: Path, *packages: str) -> dict:
    env = {key: value for key, value in os.environ.items() if key != "PYTHONPATH"}
    env.update({"PYTHONPATH": str(root), "PYTHONDONTWRITEBYTECODE": "1"})
    with tempfile.TemporaryDirectory() as cwd:
        done = subprocess.run([sys.executable, "-B", "-c", PROBE, *packages], cwd=cwd, env=env, capture_output=True,
                              text=True, timeout=300, stdin=subprocess.DEVNULL)
    if done.returncode:
        raise AssertionError(f"the probe failed: {done.stderr[-2000:]}")
    return json.loads(done.stdout.strip().splitlines()[-1])


class ImportLintTest(unittest.TestCase):
    def test_the_core_never_imports_the_adapters(self) -> None:
        self.assertEqual(crossings(REPO / "vibetracks", "vt_adapters"), [])

    def test_the_adapters_never_import_the_core(self) -> None:
        self.assertEqual(crossings(REPO / "vt_adapters", "vibetracks"), [])

    def test_a_planted_import_either_way_is_caught(self) -> None:
        # the ruler can fail: each form a crossing can take is found
        with tempfile.TemporaryDirectory() as raw:
            folder = Path(raw)
            (folder / "a.py").write_text("from vt_adapters.claude_code import cli\n", encoding="utf-8")
            (folder / "b.py").write_text("import vt_adapters\n", encoding="utf-8")
            (folder / "c.py").write_text("VERBS = {'poll': ('vt_adapters.codex.cli', 'main')}\n", encoding="utf-8")
            (folder / "d.py").write_text("import importlib\nimportlib.import_module('vt_adapters')\n", encoding="utf-8")
            found = crossings(folder, "vt_adapters")
            self.assertEqual(len(found), 4, found)

    def test_importing_any_shipped_module_has_no_side_effect(self) -> None:
        report = probe(REPO, "vibetracks", "vt_adapters")
        self.assertGreater(report["modules"], 100)
        self.assertEqual(report["failed"], [], "every shipped module imports")
        unknown = [event for event in report["events"] if event[0] not in KNOWN_SIDE_EFFECTS]
        self.assertEqual(unknown, [], "a module starts a process, opens a socket or writes a file when imported")

    def test_a_planted_side_effect_is_caught(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            package = Path(raw) / "planted"
            package.mkdir()
            (package / "__init__.py").write_text("", encoding="utf-8")
            (package / "calls_git.py").write_text("import subprocess\nsubprocess.run(['git', '--version'], "
                                                  "capture_output=True)\n", encoding="utf-8")
            (package / "writes.py").write_text(f"open({str(Path(raw) / 'x.txt')!r}, 'w').close()\n", encoding="utf-8")
            report = probe(Path(raw), "planted")
        caught = {(module, event) for module, event, _ in report["events"]}
        self.assertIn(("planted.calls_git", "subprocess.Popen"), caught)
        self.assertIn(("planted.writes", "open for writing"), caught)


# ------------------------------------------------------------------------------------------------ the wheel

SHIPPED = ("pyproject.toml", "setup.py", "MANIFEST.in", "README.md", "schemas", "vibetracks", "vt_adapters")
BLACKBOX_VENDOR = "vibetracks/vendor/blackbox_agent/"


@unittest.skipIf(shutil.which("uv") is None, "uv is not on PATH: the wheel can't be built here")
class WheelTest(unittest.TestCase):
    wheel: zipfile.ZipFile
    names: list[str]

    @classmethod
    def setUpClass(cls) -> None:
        cls.tmp = tempfile.TemporaryDirectory()
        work = Path(cls.tmp.name)
        for name in SHIPPED:
            origin = REPO / name
            if origin.is_dir():
                shutil.copytree(origin, work / "src" / name, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
            else:
                (work / "src").mkdir(exist_ok=True)
                shutil.copy2(origin, work / "src" / name)
        done = subprocess.run(["uv", "build", "--wheel", "--out-dir", str(work / "dist"), str(work / "src")],
                              capture_output=True, text=True, timeout=600, stdin=subprocess.DEVNULL)
        if done.returncode:
            raise AssertionError(f"uv build failed: {done.stderr[-3000:]}")
        (path,) = (work / "dist").glob("vibetracks-*.whl")
        cls.wheel = zipfile.ZipFile(path)
        cls.names = cls.wheel.namelist()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.wheel.close()
        cls.tmp.cleanup()

    def _same_files(self, folder: Path, prefix: str) -> None:
        expected = sorted(p for p in folder.rglob("*") if p.is_file() and "__pycache__" not in p.parts)
        self.assertTrue(expected, folder)
        names = set(self.names)
        wanted = {prefix + path.relative_to(folder).as_posix(): path for path in expected}
        self.assertEqual(sorted(set(wanted) - names), [], "missing from the wheel")
        for name, path in wanted.items():
            self.assertEqual(self.wheel.read(name), path.read_bytes(), name)

    def test_it_ships_the_page_and_every_vendor_file(self) -> None:
        static = REPO / "vibetracks" / "home" / "static"
        self._same_files(static / "vendor", "vibetracks/home/static/vendor/")
        # 23 before PEP 0013, plus data-ui's vendored copy (its manifest's files, manifest.json and VENDOR.json), counted
        # from the copy so a re-vendor that adds or drops a view bundle does not need this number edited
        dataui = len([p for p in (static / "vendor" / "data-ui").rglob("*") if p.is_file() and "__pycache__" not in p.parts])
        self.assertGreater(dataui, 5)
        viewer = len([p for p in (static / "vendor" / "like-obsidian").rglob("*") if p.is_file()])
        # PEP 0025: the blackbox_agent viewer's parts the roll-up pages draw with (bb-needs-you, its core, feedback.base)
        box_viewer = len([p for p in (static / "vendor" / "blackbox-viewer").rglob("*") if p.is_file()])
        self.assertGreater(box_viewer, 5)
        # PEP 0030: Headless Tree's core under the sidebar's tree and drag (index.mjs, package.json, LICENSE, manifest, VENDOR)
        tree = len([p for p in (static / "vendor" / "headless-tree").rglob("*") if p.is_file()])
        self.assertEqual(tree, 5)
        # PEP 0031: MiniSearch under the search palette's quick switch (index.js, package.json, LICENSE.txt, manifest, VENDOR)
        minisearch = len([p for p in (static / "vendor" / "minisearch").rglob("*") if p.is_file()])
        self.assertEqual(minisearch, 5)
        self.assertEqual(len([n for n in self.names if n.startswith("vibetracks/home/static/vendor/")]),
                         23 + dataui + viewer + box_viewer + tree + minisearch)
        for path in static.iterdir():
            if path.is_file():
                self.assertIn(f"vibetracks/home/static/{path.name}", self.names)

    def test_it_ships_the_complete_pinned_blackbox_runtime(self) -> None:
        manifest_name = BLACKBOX_VENDOR + "VENDOR.json"
        manifest = (REPO / manifest_name).read_bytes()
        payload = json.loads(manifest)["files"]
        self.assertTrue(payload)
        actual = {name for name in self.names if name.startswith(BLACKBOX_VENDOR) and not name.endswith("/")}
        self.assertEqual(actual, {manifest_name, *(BLACKBOX_VENDOR + relative for relative in payload)})
        self.assertEqual(self.wheel.read(manifest_name), manifest)
        for relative, digest in payload.items():
            self.assertEqual(sha256(self.wheel.read(BLACKBOX_VENDOR + relative)).hexdigest(), digest, relative)

    def test_it_ships_the_engine_pin(self) -> None:
        self.assertEqual(self.wheel.read("vibetracks/sync_engine.json"), (REPO / "vibetracks" / "sync_engine.json").read_bytes())

    def test_it_ships_the_contracts_inside_the_package(self) -> None:
        self._same_files(REPO / "schemas", "vibetracks/core/schemas/")

    def test_its_scripts_and_their_targets(self) -> None:
        dist = next(n.split("/")[0] for n in self.names if n.endswith(".dist-info/entry_points.txt"))
        text = self.wheel.read(f"{dist}/entry_points.txt").decode()
        sections: dict[str, dict[str, str]] = {}
        current = None
        for line in text.splitlines():
            if line.startswith("["):
                current = sections.setdefault(line.strip("[]"), {})
            elif "=" in line and current is not None:
                key, value = (part.strip() for part in line.split("=", 1))
                current[key] = value
        self.assertEqual(sections["console_scripts"], {
            "vt": "vibetracks.cli:vt_main", "vibetracks": "vibetracks.cli:vibetracks_main",
            "vt-adapter-claude-code": "vt_adapters.claude_code.cli:main", "vt-adapter-codex": "vt_adapters.codex.cli:main",
            "vt-adapter-notes": "vt_adapters.notes.cli:main"})
        self.assertEqual(sections["gui_scripts"], {"vtw": "vibetracks.install.service:windowless_main"})
        import importlib  # noqa: PLC0415

        for target in [*sections["console_scripts"].values(), *sections["gui_scripts"].values()]:
            module, function = target.split(":")
            self.assertTrue(callable(getattr(importlib.import_module(module), function)), target)
        metadata = self.wheel.read(f"{dist}/METADATA").decode()
        from vibetracks import __version__  # noqa: PLC0415

        self.assertIn(f"Version: {__version__}", metadata.splitlines())   # CRLF when the wheel is built on Windows

    def test_it_holds_the_two_packages_and_nothing_else(self) -> None:
        tops = {name.split("/")[0] for name in self.names}
        self.assertEqual({t for t in tops if not t.endswith(".dist-info")}, {"vibetracks", "vt_adapters"})
        self.assertIn("vt_adapters/claude_code/cli.py", self.names)
        self.assertIn("vt_adapters/codex/cli.py", self.names)
        # Blackbox copies these template tests into a new track. The vendor inventory checks their exact paths.
        stray = [n for n in self.names if ("/tests/" in n or n.startswith(("fixtures/", "workspace/", "tests/")))
                 and not n.startswith(BLACKBOX_VENDOR + "template/tests/")]
        self.assertEqual(stray, [])


# ------------------------------------------------------------------------------------------------ vibetracks install


class Recorder:
    def __init__(self, fail: dict[str, int] | None = None) -> None:
        self.calls: list[list[str]] = []
        self.envs: list[dict[str, str]] = []
        self.fail = fail or {}

    def __call__(self, argv, env) -> int:
        self.calls.append(list(argv))
        self.envs.append(dict(env))
        verb = " ".join(Path(argv[0]).name.split(".")[:1] + list(argv[1:3]))
        return next((code for key, code in self.fail.items() if verb.startswith(key)), 0)


class InstallerTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.bin = self.root / "bin"
        self.bin.mkdir()
        self.vt = self.bin / ("vt.exe" if os.name == "nt" else "vt")
        self.vt.write_text("", encoding="utf-8")
        self.uv = self.root / "uv"
        self.uv.write_text("", encoding="utf-8")
        self.lines: list[str] = []

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def install(self, recorder: Recorder, **kwargs) -> int:
        environ = {"UV": str(self.uv), "PATH": "/usr/bin"}
        return installer.install(environ=environ, run=recorder, capture=lambda argv: f"{self.bin}\n",
                                 package=kwargs.pop("package", lambda: None),
                                 is_terminal=kwargs.pop("is_terminal", lambda: False), say=self.lines.append, **kwargs)

    def test_the_steps_in_order(self) -> None:
        recorder = Recorder()
        code = self.install(recorder, source="/wheels/vibetracks.whl", init_args=["--no-scan", "--person", "a@b.co"])
        self.assertEqual(code, 0, self.lines)
        self.assertEqual(recorder.calls, [
            [str(self.uv), "tool", "install", "--reinstall", "/wheels/vibetracks.whl"],
            [str(self.vt), "init", "--no-scan", "--person", "a@b.co"],
            [str(self.vt), "sync", "engine", "--install"],
            [str(self.vt), "doctor"],
            [str(self.vt), "service", "install"],
        ])
        self.assertIn(f"Sign in to sync: {self.vt} login", self.lines, "no terminal: the line to run, not the login")
        self.assertIn(f"Vibe Tracks is installed: {self.vt}", self.lines)
        self.assertTrue(any("tool update-shell" in line for line in self.lines), "the bin folder is not on PATH")

    def test_no_service_skips_only_the_service(self) -> None:
        recorder = Recorder()
        self.assertEqual(self.install(recorder, service=False), 0)
        self.assertEqual([call[1:3] for call in recorder.calls],
                         [["tool", "install"], ["init"], ["sync", "engine"], ["doctor"]])

    def test_a_failed_tool_install_stops_before_init(self) -> None:
        recorder = Recorder(fail={"uv tool install": 2})
        self.assertEqual(self.install(recorder), 2)
        self.assertEqual(len(recorder.calls), 1)
        self.assertTrue(any("--force" in line for line in self.lines))

    def test_a_terminal_ends_with_login_and_its_failure_is_not_fatal(self) -> None:
        recorder = Recorder()
        self.assertEqual(self.install(recorder, is_terminal=lambda: True), 0)
        self.assertEqual(recorder.calls[-1], [str(self.vt), "login"], "last: it waits for the person")
        self.assertFalse(any(line.startswith("Sign in to sync:") for line in self.lines))
        failing = Recorder(fail={"vt login": 1})
        self.assertEqual(self.install(failing, is_terminal=lambda: True), 0)
        self.assertTrue(any("not signed in" in line for line in self.lines), self.lines)

    def test_no_login_and_a_pipe_both_skip_it(self) -> None:
        for kwargs in ({"is_terminal": lambda: True, "login": False}, {"is_terminal": lambda: False}):
            recorder = Recorder()
            self.assertEqual(self.install(recorder, **kwargs), 0)
            self.assertNotIn("login", [call[1] for call in recorder.calls if len(call) > 1])
            self.assertIn(f"Sign in to sync: {self.vt} login", self.lines)
            self.lines.clear()

    def test_curl_pipe_sh_still_signs_in_because_the_code_goes_to_stdout(self) -> None:
        """The one-line install is `curl … | sh`: stdin is the script, stdout the person's terminal. vt login reads
        nothing; it shows a code. So the default asks stdout, not stdin (the end-to-end walk found the login skipped)."""

        recorder = Recorder()
        environ = {"UV": str(self.uv), "PATH": "/usr/bin"}
        with mock.patch.object(sys.stdin, "isatty", return_value=False), mock.patch.object(sys.stdout, "isatty", return_value=True):
            code = installer.install(environ=environ, run=recorder, capture=lambda argv: f"{self.bin}\n",
                                     package=lambda: None, say=self.lines.append)
        self.assertEqual(code, 0, self.lines)
        self.assertEqual(recorder.calls[-1], [str(self.vt), "login"])

    def test_a_failed_engine_install_is_printed_and_never_fatal(self) -> None:
        recorder = Recorder(fail={"vt sync engine": 1})
        self.assertEqual(self.install(recorder), 0)
        self.assertEqual(recorder.calls[-1][1:], ["service", "install"], "the install went on")
        self.assertTrue(any("sync engine is not installed" in line for line in self.lines), self.lines)

    def test_doctor_problems_never_stop_the_install(self) -> None:
        recorder = Recorder(fail={"vt doctor": 1})
        self.assertEqual(self.install(recorder), 0)
        self.assertEqual(recorder.calls[-1][1:], ["service", "install"])

    def test_it_refuses_inside_a_packaged_app_and_runs_nothing(self) -> None:
        recorder = Recorder()
        code = self.install(recorder, package=lambda: "Claude_1.0.0.0_x64__pzs8sxrjxfjjc")
        self.assertEqual(code, installer.REFUSED_PACKAGED)
        self.assertEqual(recorder.calls, [])
        self.assertIn("Claude_1.0.0.0_x64__pzs8sxrjxfjjc", self.lines[0])
        self.assertIn("your own terminal", self.lines[0])

    def test_dry_run_runs_nothing(self) -> None:
        recorder = Recorder()
        self.assertEqual(self.install(recorder, dry_run=True), 0)
        self.assertEqual(recorder.calls, [])
        self.assertTrue(self.lines[0].startswith("would run "))

    def test_children_run_outside_the_throwaway_uvx_environment(self) -> None:
        # WHY: uvx puts its throwaway env's bin folder first on PATH; doctor and the service must not see it
        own = os.path.join("/cache/uv/archive-v0/abc", "Scripts" if os.name == "nt" else "bin")
        environ = {"PATH": os.pathsep.join([own, "/usr/bin"]), "VIRTUAL_ENV": "/cache/uv/archive-v0/abc"}
        env = installer.child_env(environ, prefix="/cache/uv/archive-v0/abc", base_prefix="/usr")
        self.assertEqual(env["PATH"], "/usr/bin")
        self.assertNotIn("VIRTUAL_ENV", env)
        # a system Python's own folder is never dropped
        system = installer.child_env({"PATH": os.pathsep.join(["/usr/bin", "/bin"])}, prefix="/usr", base_prefix="/usr")
        self.assertEqual(system["PATH"], os.pathsep.join(["/usr/bin", "/bin"]))

    def test_main_passes_what_follows_the_double_dash_to_init(self) -> None:
        with mock.patch.object(installer, "install", return_value=0) as called:
            self.assertEqual(installer.main(["--from", "x.whl", "--no-service", "--", "--home-path", "/s"]), 0)
        args, kwargs = called.call_args
        self.assertEqual(args, ("x.whl",))
        self.assertEqual(kwargs["init_args"], ["--home-path", "/s"])
        self.assertFalse(kwargs["service"])
        self.assertTrue(kwargs["login"])
        with mock.patch.object(installer, "install", return_value=0) as called:
            installer.main(["--no-login"])
        self.assertFalse(called.call_args.kwargs["login"])

    def test_find_uv_prefers_the_uv_that_started_it(self) -> None:
        self.assertEqual(installer.find_uv({"UV": str(self.uv)}, which=lambda _: "/elsewhere/uv"), str(self.uv))


class PackagedAppTest(unittest.TestCase):
    def test_only_windows_has_packages(self) -> None:
        def boom():
            raise AssertionError("the probe must not run off Windows")

        self.assertIsNone(windows.packaged_app(boom, platform="linux"))

    def test_the_two_answers_of_get_current_package_full_name(self) -> None:
        self.assertIsNone(windows.packaged_app(lambda: (windows.APPMODEL_ERROR_NO_PACKAGE, None), platform="win32"))
        self.assertEqual(windows.packaged_app(lambda: (windows.ERROR_INSUFFICIENT_BUFFER, "Claude_1_x64__abc"),
                                              platform="win32"), "Claude_1_x64__abc")
        self.assertEqual(windows.packaged_app(lambda: (windows.ERROR_INSUFFICIENT_BUFFER, None), platform="win32"),
                         "a packaged app")
        self.assertIsNone(windows.packaged_app(lambda: (87, None), platform="win32"))

    @unittest.skipUnless(sys.platform == "win32", "kernel32 is Windows'")
    def test_this_process_is_not_packaged(self) -> None:
        # the real call, on Windows CI: an ordinary process answers APPMODEL_ERROR_NO_PACKAGE
        self.assertIsNone(windows.packaged_app())


# ------------------------------------------------------------------------------------------------ vt service install


class ServiceRenderTest(unittest.TestCase):
    SHIM = "/home/someone/.local/bin/vt"

    @unittest.skipIf(os.name == "nt", "a systemd unit names POSIX paths")
    def test_the_systemd_unit_calls_the_absolute_shim_and_escapes_what_systemd_expands(self) -> None:
        env = {"PATH": "/usr/bin:relative/bin:/usr/bin", "VT_HOME": "/data/100% vt $HOME"}
        unit = service.render_systemd("/opt/my tools/vt", env)
        self.assertIn('ExecStart="/opt/my tools/vt" "service" "run"', unit)
        self.assertIn('Environment="PATH=/opt/my tools:/usr/local/bin:/usr/bin:/bin"', unit)
        self.assertIn('Environment="VT_HOME=/data/100%% vt $HOME"', unit)
        self.assertIn("WantedBy=default.target", unit)
        self.assertIn("Restart=on-failure", unit)
        self.assertNotIn("VT_HOME", service.render_systemd(self.SHIM, {"PATH": "/usr/bin"}))
        with self.assertRaises(service.ServiceError):
            service.render_systemd("/a\nb/vt", {})

    @unittest.skipIf(shutil.which("systemd-analyze") is None, "no systemd-analyze here")
    def test_systemd_itself_accepts_the_unit(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            shim = Path(raw) / "bin dir" / "vt"
            shim.parent.mkdir()
            shim.write_text("#!/bin/sh\n", encoding="utf-8")
            shim.chmod(0o755)
            unit = Path(raw) / "vibetracks.service"
            unit.write_text(service.render_systemd(str(shim), {"PATH": "/usr/bin", "VT_HOME": f"{raw}/100% home"}),
                            encoding="utf-8")
            done = subprocess.run(["systemd-analyze", "--user", "verify", str(unit)], capture_output=True, text=True,
                                  timeout=60, stdin=subprocess.DEVNULL)
            self.assertEqual((done.returncode, done.stderr.strip()), (0, ""))
            # and the ruler can fail: a unit whose program is missing is refused
            shim.unlink()
            done = subprocess.run(["systemd-analyze", "--user", "verify", str(unit)], capture_output=True, text=True,
                                  timeout=60, stdin=subprocess.DEVNULL)
            self.assertNotEqual(done.returncode, 0)

    def callers_path(self, root: Path, *entries: str) -> dict[str, str]:
        """A caller's environment whose PATH holds a version-named node folder, a venv and an adapter folder, as the
        Mac the finding came from did (nvm, a project venv, uv's tool bin)."""

        return {"PATH": os.pathsep.join([str(root / ".nvm/versions/node/v24.0.0/bin"), str(root / "proj/.venv/bin"),
                                         *entries, "/opt/homebrew/bin", "/usr/bin", "/bin"])}

    @unittest.skipIf(os.name == "nt", "a POSIX PATH")
    def test_the_service_path_is_small_and_never_the_callers_whole_path(self) -> None:
        """Found on a Mac 2026-10-25: the unit baked in the caller's nvm node folder, which the next node upgrade
        deletes, and the unit changed on every install."""

        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            adapters = root / "tools" / "bin"
            adapters.mkdir(parents=True)
            adapter = adapters / "vt-adapter-demo"
            adapter.write_text("#!/bin/sh\n", encoding="utf-8")
            adapter.chmod(0o755)
            plain = root / "other" / "bin"
            plain.mkdir(parents=True)
            (plain / "vt-adapter-not-runnable").write_text("", encoding="utf-8")          # not executable: ignored
            env = self.callers_path(root, str(adapters), str(plain))
            unit = service.render_systemd(self.SHIM, env)
            self.assertIn(f'Environment="PATH=/home/someone/.local/bin:{adapters}:/usr/local/bin:/usr/bin:/bin"', unit)
            for leaked in (".nvm", ".venv", "node", str(plain), "/opt/homebrew"):
                self.assertNotIn(leaked, unit, f"{leaked} leaked out of the caller's PATH")
            agent = plistlib.loads(service.render_launchd(self.SHIM, env, "/v/logs/s.log"))
            self.assertEqual(agent["EnvironmentVariables"]["PATH"].split(":"), [
                "/home/someone/.local/bin", str(adapters), "/opt/homebrew/bin", "/usr/local/bin", "/usr/bin", "/bin",
                "/usr/sbin", "/sbin"])

    @unittest.skipIf(os.name == "nt", "a POSIX PATH")
    def test_an_upgrade_that_moves_the_callers_node_changes_nothing_in_the_unit(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            before = self.callers_path(root)
            after = {"PATH": before["PATH"].replace("v24.0.0", "v24.1.0")}
            self.assertEqual(service.render_systemd(self.SHIM, before), service.render_systemd(self.SHIM, after))
            self.assertEqual(service.render_launchd(self.SHIM, before, "/l"), service.render_launchd(self.SHIM, after, "/l"))

    def test_the_launchd_agent(self) -> None:
        agent = plistlib.loads(service.render_launchd(self.SHIM, {"PATH": "/usr/bin", "VT_HOME": "/v"}, "/v/logs/s.log"))
        self.assertEqual(agent["Label"], service.LABEL)
        self.assertEqual(agent["ProgramArguments"], [self.SHIM, "service", "run"])
        self.assertTrue(agent["RunAtLoad"])
        self.assertEqual(agent["KeepAlive"], {"SuccessfulExit": False})
        self.assertEqual(agent["EnvironmentVariables"], {
            "PATH": "/home/someone/.local/bin:/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin",
            "VT_HOME": "/v"})
        self.assertEqual(agent["StandardOutPath"], "/v/logs/s.log")

    def test_the_windows_task_runs_the_windowless_shim_at_this_users_logon(self) -> None:
        environ = {"USERDOMAIN": "DESK", "USERNAME": "zed & co", "USERPROFILE": r"C:\Users\zed"}
        plan = service.plan("schtasks", r"C:\Users\zed\.vibetracks\bin\vt.exe", environ, home=Path("/v"),
                            exists=lambda _p: True)
        self.assertEqual(plan.content[:2], b"\xff\xfe", "UTF-16 with its byte order mark")
        root = ET.fromstring(plan.content.decode("utf-16"))
        get = lambda path: root.find(path, TASK_NS).text  # noqa: E731
        self.assertEqual(get(".//t:Exec/t:Command"), r"C:\Users\zed\.vibetracks\bin\vtw.exe")
        self.assertEqual(get(".//t:Exec/t:Arguments"), "service run")
        self.assertEqual(get(".//t:LogonTrigger/t:UserId"), "DESK\\zed & co")
        self.assertEqual(get(".//t:Principal/t:RunLevel"), "LeastPrivilege")
        self.assertEqual(get(".//t:Settings/t:ExecutionTimeLimit"), "PT0S")
        self.assertEqual(get(".//t:Exec/t:WorkingDirectory"), r"C:\Users\zed\.vibetracks")
        self.assertEqual([step.argv[1] for step in plan.steps], ["/Create", "/End", "/Run"])
        self.assertTrue(plan.steps[1].may_fail)
        # without vtw.exe the plain shim still runs, and the plan says it shows a console window
        plain = service.plan("schtasks", r"C:\x\vt.exe", environ, home=Path("/v"), exists=lambda _p: False)
        self.assertEqual(plain.command[0], r"C:\x\vt.exe")
        self.assertTrue(any("console window" in note for note in plain.notes))


class ServiceInstallTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.shim = self.root / "bin" / "vt"
        self.shim.parent.mkdir()
        self.shim.write_text("", encoding="utf-8")
        self.environ = {"PATH": "/usr/bin", "XDG_CONFIG_HOME": str(self.root / "config"),
                        "VT_HOME": str(self.root / "vthome")}

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_apply_writes_the_unit_then_runs_the_steps_in_order_and_again_unchanged(self) -> None:
        plan = service.plan("systemd", str(self.shim), self.environ, home=self.root / "vthome")
        self.assertEqual(plan.path, self.root / "config" / "systemd" / "user" / "vibetracks.service")
        calls, lines = [], []
        code = service.apply(plan, self.root / "vthome", run=lambda argv: calls.append(list(argv)) or 0,
                             say=lines.append)
        self.assertEqual(code, 0)
        self.assertEqual(plan.path.read_bytes(), plan.content)
        self.assertTrue((self.root / "vthome" / "logs").is_dir())
        self.assertEqual(calls, [["systemctl", "--user", "daemon-reload"],
                                 ["systemctl", "--user", "enable", "vibetracks.service"],
                                 ["systemctl", "--user", "restart", "vibetracks.service"]])
        self.assertTrue(lines[0].startswith("vt service install: wrote"))
        lines.clear()
        service.apply(plan, self.root / "vthome", run=lambda argv: 0, say=lines.append)
        self.assertTrue(lines[0].startswith("vt service install: unchanged"))

    def test_a_failed_step_stops_and_an_expected_failure_does_not(self) -> None:
        plan = service.plan("launchd", str(self.shim), self.environ, home=self.root / "vthome")
        plan.path = self.root / "agents" / f"{service.LABEL}.plist"
        calls = []

        def run(argv):
            calls.append(argv[1])
            return 3 if argv[1] in ("bootout", "bootstrap") else 0

        self.assertEqual(service.apply(plan, self.root / "vthome", run=run, say=lambda _l: None), 3)
        self.assertEqual(calls, ["bootout", "bootstrap"], "bootout may fail (not loaded); bootstrap may not")

    def test_no_start_registers_without_starting(self) -> None:
        plan = service.plan("systemd", str(self.shim), self.environ, start=False)
        self.assertEqual([step.argv[2] for step in plan.steps], ["daemon-reload", "enable"])

    @unittest.skipIf(os.name == "nt", "a systemd unit names POSIX paths")
    def test_dry_run_prints_and_writes_nothing(self) -> None:
        lines: list[str] = []
        code = service.install_main(["--dry-run", "--platform", "linux", "--vt", str(self.shim)], environ=self.environ,
                                    say=lines.append)
        self.assertEqual(code, 0)
        text = "\n".join(lines)
        self.assertIn(f'ExecStart="{self.shim}" "service" "run"', text)
        self.assertIn("would run: systemctl --user enable vibetracks.service", text)
        self.assertIn("to remove it (run these yourself)", text)
        self.assertFalse((self.root / "config").exists())
        self.assertFalse((self.root / "vthome").exists())

    def test_another_os_is_only_previewed(self) -> None:
        other = "darwin" if sys.platform != "darwin" else "linux"
        lines: list[str] = []
        self.assertEqual(service.install_main(["--platform", other, "--vt", str(self.shim)], environ=self.environ,
                                              say=lines.append), 2)
        self.assertIn("needs --dry-run", lines[0])

    def test_the_shim_is_the_vt_beside_the_running_script(self) -> None:
        (self.root / "bin" / "vibetracks").write_text("", encoding="utf-8")
        found = service.find_shim(argv0=str(self.root / "bin" / "vibetracks"), which=lambda _: None, windows=False)
        self.assertEqual(found, str(self.shim))
        self.assertEqual(service.find_shim("/explicit/vt"), str(Path("/explicit/vt").absolute()))
        with self.assertRaises(service.ServiceError):
            service.find_shim(argv0="/usr/bin/python3", which=lambda _: None, windows=False)

    def test_vt_service_install_reaches_it(self) -> None:
        from vibetracks.core import service as core_service  # noqa: PLC0415

        out = io.StringIO()
        with contextlib.redirect_stdout(out), mock.patch.dict(os.environ, self.environ):
            code = core_service.service_main(["install", "--dry-run", "--platform", "linux", "--vt", str(self.shim)])
        self.assertEqual(code, 0)
        self.assertIn("[Service]", out.getvalue())

    def test_vtw_writes_to_the_log_when_there_is_no_console(self) -> None:
        # pythonw starts a GUI script with no stdout or stderr at all; vtw puts them in <vt home>/logs/service.log
        script = ("import sys\nsys.stdout = None\nsys.stderr = None\nsys.argv = ['vtw', '--help']\n"
                  "from vibetracks.install.service import windowless_main\n"
                  "try:\n    windowless_main()\nexcept SystemExit:\n    pass\n")
        env = {**os.environ, "PYTHONPATH": str(REPO), "VT_HOME": str(self.root / "vthome"),
               "PYTHONDONTWRITEBYTECODE": "1"}
        subprocess.run([sys.executable, "-c", script], env=env, cwd=self.root, timeout=60, check=True,
                       stdin=subprocess.DEVNULL, capture_output=True)
        log = (self.root / "vthome" / "logs" / "service.log").read_text(encoding="utf-8")
        self.assertIn("usage: vt <command>", log)


# ------------------------------------------------------------------------------------------------ the two commands


class EntryPointTest(unittest.TestCase):
    def run_main(self, entry, *argv: str) -> tuple[int | str | None, str]:
        out = io.StringIO()
        with contextlib.redirect_stdout(out), self.assertRaises(SystemExit) as done:
            entry(list(argv))
        return done.exception.code, out.getvalue()

    def test_vt_alone_lists_its_commands_and_serves_nothing(self) -> None:
        code, text = self.run_main(vt_main)
        self.assertEqual(code, 2)
        for verb in ("serve", "install", "state", "check", "service", "init", "spec"):
            self.assertIn(f" {verb}", text)
        self.assertEqual(self.run_main(vt_main, "--help"), (0, text))

    def test_vt_serve_is_the_views_page(self) -> None:
        code, text = self.run_main(vt_main, "serve", "--help")
        self.assertEqual(code, 0)
        self.assertIn("usage: vt serve", text)
        self.assertIn("--bundle", text)

    def test_vt_refuses_the_aug25_verbs(self) -> None:
        for verb in ("comment", "inspect", "track", "agent", "status"):
            code, _ = self.run_main(vt_main, verb, "x")
            self.assertIn(f"`vibetracks {verb}`", str(code))
        code, _ = self.run_main(vt_main, "Project.base")
        self.assertIn("no command 'Project.base'", str(code))

    def test_vibetracks_has_no_default_command_any_more(self) -> None:
        code, text = self.run_main(vibetracks_main)
        self.assertEqual(code, 2)
        self.assertIn("still the Aug 25 panel's", text)
        code, _ = self.run_main(vibetracks_main, "examples/Project.base")
        self.assertIn("vibetracks serve examples/Project.base", str(code))
        code, _ = self.run_main(vibetracks_main, "--open-browser")
        self.assertIn("no command '--open-browser'", str(code))

    def test_install_is_a_verb_of_both(self) -> None:
        for entry in (vt_main, vibetracks_main):
            with mock.patch.object(installer, "install", return_value=0) as called:
                code, _ = self.run_main(entry, "install", "--dry-run", "--from", "w.whl")
            self.assertEqual(code, 0)
            self.assertTrue(called.call_args.kwargs["dry_run"])

    def test_usage_names_the_install_version(self) -> None:
        from vibetracks import __version__  # noqa: PLC0415

        self.assertIn(f"Vibe Tracks {__version__}", usage("vt"))


if __name__ == "__main__":
    unittest.main()
