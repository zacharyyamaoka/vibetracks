"""vt on Windows (PEP 0011 §8: "Linux, macOS and Windows"): every shipped module imports there, the OS lock is one lock
across processes, and vt serve's no-symlink open holds on Windows too. The windows CI job runs this file on a real
Windows runner; the Linux gate runs everything here that is not Windows-only.

- **Imports.** No module but ``vibetracks/oslock.py`` imports ``fcntl``, none reads a POSIX-only ``os``/``signal`` name
  at import time outside an ``os.name``/``sys.platform`` branch, and every module imports with the POSIX-only stdlib
  modules gone. No pid is probed with ``os.kill(pid, 0)`` where Windows can reach it (there it is Ctrl+C). WHY: ``safe_open``'s top-level ``import fcntl`` (and its ``os.O_DIRECTORY`` flags) kept
  ``tests/test_vt_serve.py`` from even being collected on Windows, so the windows job was red from its first run.
  Each rule is shown able to fail on a planted module.
- **Transcripts** are all found when a directory entry has no inode (Windows' ``DirEntry.stat``).
- **The lock** (``oslock``): another process holding it is seen, waited for, and let go of when it dies; the holder's
  line stays readable while it is held (Windows locks are mandatory, so it locks a byte past the content).
- **safe_open on Windows**: the canonical path opens; a junction or symlink at any component, a directory and a
  non-canonical spelling are refused.

    python3 -m pytest -q tests/test_portability.py      (from the repo root)
"""

from __future__ import annotations

import ast
import json
import os
import subprocess
import sys
import tempfile
import textwrap
import time
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from vibetracks import oslock  # noqa: E402
from vibetracks.safe_open import UnsafePath, _nt_components, open_no_symlinks  # noqa: E402

#: The stdlib modules Windows does not have.
POSIX_ONLY_MODULES = ("fcntl", "termios", "tty", "pty", "pwd", "grp", "resource", "syslog")
#: ``os`` and ``signal`` names Windows does not have, which a module must not read while it is imported.
POSIX_ONLY_NAMES = {
    "os": {"getuid", "geteuid", "getgid", "getegid", "setsid", "getsid", "killpg", "getpgid", "getpgrp", "fork",
           "O_DIRECTORY", "O_NOFOLLOW", "O_NONBLOCK", "O_CLOEXEC", "O_NOCTTY", "uname", "statvfs", "mkfifo", "chown",
           "getloadavg", "sysconf", "nice", "WNOHANG", "sync"},
    "signal": {"SIGKILL", "SIGHUP", "SIGUSR1", "SIGUSR2", "SIGALRM", "SIGCHLD", "SIGQUIT", "SIGPIPE", "SIGSTOP",
               "SIGCONT", "alarm", "setitimer", "pthread_kill", "pthread_sigmask", "SIG_BLOCK"},
}
#: The one module that imports ``fcntl`` (and only off Windows), and the ones that may import ``msvcrt``.
FCNTL_OWNER = "vibetracks/oslock.py"
MSVCRT_OWNERS = {"vibetracks/oslock.py", "vibetracks/safe_open.py"}
#: The functions that may probe a pid with ``os.kill(pid, 0)``: each is never reached on Windows, where signal 0 is
#: ``CTRL_C_EVENT`` and the probe sends Ctrl+C to the whole console (vt serve and the CI job's pytest got a
#: KeyboardInterrupt, 2026-11-25). ``alive`` returns ``_windows_alive`` first; ``verify`` never calls ``_posix_alive``
#: on Windows.
KILL_ZERO_OWNERS = {("vibetracks/spec/registry.py", "alive"), ("vt_adapters/claude_code/reader.py", "_posix_alive")}
PACKAGES = ("vibetracks", "vt_adapters")


def shipped_files(root: Path = REPO) -> list[Path]:
    return sorted(p for package in PACKAGES for p in (root / package).rglob("*.py"))


def imported_modules(tree: ast.AST) -> list[tuple[int, str]]:
    """Every module an ``import`` anywhere in the file names (lazy ones in a function too): (line, top-level name)."""

    out = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            out += [(node.lineno, alias.name.split(".")[0]) for alias in node.names]
        elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
            out.append((node.lineno, node.module.split(".")[0]))
    return out


def _is_platform_test(test: ast.AST) -> bool:
    text = ast.unparse(test)
    return "os.name" in text or "sys.platform" in text or "hasattr(" in text


def import_time_names(tree: ast.Module) -> list[tuple[int, str]]:
    """The POSIX-only ``os.X``/``signal.X`` names read while the module is imported: module and class bodies, default
    values and decorators, but not function bodies, and not inside an ``if`` on ``os.name``/``sys.platform``/``hasattr``
    or a ``try`` (both are how a module says it knows)."""

    found: list[tuple[int, str]] = []

    def expressions(node: ast.AST) -> None:
        for sub in ast.walk(node):
            if (isinstance(sub, ast.Attribute) and isinstance(sub.value, ast.Name)
                    and sub.attr in POSIX_ONLY_NAMES.get(sub.value.id, ())):
                found.append((sub.lineno, f"{sub.value.id}.{sub.attr}"))

    def statements(body: list[ast.stmt]) -> None:
        for node in body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                for part in [*node.decorator_list, *node.args.defaults, *(d for d in node.args.kw_defaults if d)]:
                    expressions(part)
            elif isinstance(node, ast.ClassDef):
                for part in [*node.decorator_list, *node.bases]:
                    expressions(part)
                statements(node.body)
            elif isinstance(node, ast.If) and _is_platform_test(node.test):
                continue
            elif isinstance(node, ast.Try):
                continue
            elif isinstance(node, ast.If):
                expressions(node.test)
                statements(node.body)
                statements(node.orelse)
            else:
                expressions(node)

    statements(tree.body)
    return found


def kill_zero_calls(tree: ast.AST) -> list[tuple[int, str]]:
    """Every ``os.kill(<pid>, 0)``: (line, the function it is in)."""

    out: list[tuple[int, str]] = []

    def visit(node: ast.AST, where: str) -> None:
        for child in ast.iter_child_nodes(node):
            inside = child.name if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)) else where
            if (isinstance(child, ast.Call) and ast.unparse(child.func) == "os.kill" and len(child.args) == 2
                    and isinstance(child.args[1], ast.Constant) and child.args[1].value == 0):
                out.append((child.lineno, where))
            visit(child, inside)

    visit(tree, "<module>")
    return out


def lint(root: Path = REPO) -> list[str]:
    problems = []
    for path in shipped_files(root):
        rel = path.relative_to(root).as_posix()
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=rel)
        for line, module in imported_modules(tree):
            if module == "fcntl" and rel != FCNTL_OWNER:
                problems.append(f"{rel}:{line}: imports fcntl (take an OS lock with vibetracks.oslock)")
            if module == "msvcrt" and rel not in MSVCRT_OWNERS:
                problems.append(f"{rel}:{line}: imports msvcrt (take an OS lock with vibetracks.oslock)")
        for line, name in import_time_names(tree):
            problems.append(f"{rel}:{line}: reads {name} at import (Windows has no such name)")
        for line, function in kill_zero_calls(tree):
            if (rel, function) not in KILL_ZERO_OWNERS:
                problems.append(f"{rel}:{line}: os.kill(pid, 0) in {function} (on Windows that is Ctrl+C to the console)")
    return problems


#: Run in a fresh interpreter: import every shipped module with the POSIX-only stdlib modules gone. ``oslock`` is
#: imported first, as it is the one that may hold ``fcntl`` (off Windows).
IMPORT_ALL = textwrap.dedent("""
    import importlib, json, pkgutil, sys
    sys.path.insert(0, sys.argv[1])
    import vibetracks.oslock
    for name in sys.argv[2].split(","):
        sys.modules[name] = None
    failed = {}
    for package in sys.argv[3].split(","):
        for info in pkgutil.walk_packages(importlib.import_module(package).__path__, package + "."):
            if info.name.rsplit(".", 1)[-1] == "__main__":
                continue
            try:
                importlib.import_module(info.name)
            except Exception as error:
                failed[info.name] = f"{type(error).__name__}: {error}"
    print(json.dumps(failed))
""")


def import_all(root: Path, packages: tuple[str, ...] = PACKAGES) -> dict[str, str]:
    done = subprocess.run([sys.executable, "-c", IMPORT_ALL, str(root), ",".join(POSIX_ONLY_MODULES),
                           ",".join(packages)], capture_output=True, text=True, timeout=180, cwd=str(root),
                          stdin=subprocess.DEVNULL)
    assert done.returncode == 0, done.stderr[-4000:]
    return json.loads(done.stdout.strip().splitlines()[-1])


class ImportTest(unittest.TestCase):
    def test_no_shipped_module_imports_fcntl_or_reads_a_posix_only_name_at_import(self) -> None:
        self.assertEqual(lint(), [])

    def test_every_shipped_module_imports_without_the_posix_only_stdlib(self) -> None:
        self.assertEqual(import_all(REPO), {})

    def test_the_rules_fail_on_a_planted_module(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "vibetracks").mkdir()
            (root / "vt_adapters").mkdir()
            for package in ("vibetracks", "vt_adapters"):
                (root / package / "__init__.py").write_text("")
            (root / "vibetracks" / "oslock.py").write_text("")
            (root / "vibetracks" / "top.py").write_text("import fcntl\n")
            (root / "vibetracks" / "lazy.py").write_text("def f():\n    import msvcrt\n")
            (root / "vibetracks" / "flags.py").write_text("import os\nFLAGS = os.O_RDONLY | os.O_DIRECTORY\n")
            (root / "vibetracks" / "default.py").write_text("import signal\ndef stop(sig=signal.SIGKILL):\n    pass\n")
            (root / "vibetracks" / "guarded.py").write_text(
                "import os, signal\nif os.name != 'nt':\n    FLAGS = os.O_NOFOLLOW\n"
                "try:\n    import pwd\nexcept ImportError:\n    pwd = None\n"
                "def later():\n    return signal.SIGKILL, os.getuid()\n")
            (root / "vt_adapters" / "users.py").write_text("import pwd\n")
            (root / "vibetracks" / "probe.py").write_text("import os\ndef running(pid):\n    os.kill(pid, 0)\n")
            said = lint(root)
            self.assertEqual(len(said), 5, said)
            for planted in ("top.py:1: imports fcntl", "lazy.py:2: imports msvcrt", "flags.py:2: reads os.O_DIRECTORY",
                            "default.py:2: reads signal.SIGKILL", "probe.py:3: os.kill(pid, 0) in running"):
                self.assertTrue(any(planted in line for line in said), (planted, said))
            self.assertFalse(any("guarded.py" in line for line in said), said)
            failed = import_all(root)
            expected = {"vibetracks.top", "vt_adapters.users"}
            if os.name == "nt":  # there, the two names the lint flags really are missing: the lint names real failures
                expected |= {"vibetracks.flags", "vibetracks.default"}
            self.assertEqual(set(failed), expected, failed)


HOLD = textwrap.dedent("""
    import sys, time
    sys.path.insert(0, sys.argv[1])
    from vibetracks import oslock
    handle = open(sys.argv[2], "a+", encoding="utf-8")
    oslock.lock(handle)
    print("held", flush=True)
    hold = float(sys.argv[3])
    if hold < 0:
        sys.stdin.readline()
    else:
        time.sleep(hold)
    oslock.unlock(handle)
    print("free", flush=True)
    time.sleep(60)
""")


class OsLockTest(unittest.TestCase):
    def setUp(self) -> None:
        # WHY ignore_cleanup_errors: on Windows a killed holder's handle (or the virus scanner's) can outlive its
        # wait() for a moment, and the delete then fails with WinError 32 (vibetracks-dev run 45617145091)
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self._tmp.cleanup)
        self.path = Path(self._tmp.name) / "a.lock"
        self.path.write_text("pid 1 since 2026-11-25T00:00:00Z\n", encoding="utf-8")

    def holder(self, hold_s: float) -> subprocess.Popen:
        process = subprocess.Popen([sys.executable, "-c", HOLD, str(REPO), str(self.path), str(hold_s)],
                                   stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)

        def end() -> None:
            process.kill()
            process.wait()
            process.stdin.close()
            process.stdout.close()

        self.addCleanup(end)
        self.assertEqual(process.stdout.readline().strip(), "held")
        return process

    def test_another_process_holding_it_is_seen_and_its_line_stays_readable(self) -> None:
        holder = self.holder(-1)
        with open(self.path, "a+", encoding="utf-8") as mine:
            self.assertFalse(oslock.try_lock(mine), "another process holds it")
            mine.seek(0)
            self.assertEqual(mine.read(), "pid 1 since 2026-11-25T00:00:00Z\n", "the holder's line reads while held")
            holder.stdin.write("\n")
            holder.stdin.flush()
            self.assertEqual(holder.stdout.readline().strip(), "free")
            self.assertTrue(oslock.try_lock(mine), "free once it lets go")
            mine.write("pid 2\n")
            mine.flush()
            oslock.unlock(mine)
        self.assertTrue(self.path.read_text(encoding="utf-8").endswith("pid 2\n"))

    def test_lock_waits_until_the_holder_lets_go(self) -> None:
        self.holder(1.0)
        with open(self.path, "a+", encoding="utf-8") as mine:
            started = time.monotonic()
            oslock.lock(mine)
            waited = time.monotonic() - started
            oslock.unlock(mine)
        self.assertGreater(waited, 0.5, "it waited for the holder")
        self.assertLess(waited, 20, "and took it once the holder let go")

    def test_the_lock_goes_with_the_process(self) -> None:
        holder = self.holder(60)
        holder.kill()
        holder.wait()
        with open(self.path, "a+", encoding="utf-8") as mine:
            until = time.monotonic() + 5   # WHY a short wait: Windows lets a dead process's locks go soon, not at once
            while not oslock.try_lock(mine):
                self.assertLess(time.monotonic(), until, "the kernel never let the dead holder's lock go")
                time.sleep(0.05)
            oslock.unlock(mine)


class _AsNt:
    """``os`` as seen from ``oslock`` on Windows: the real module, with ``name`` "nt"."""

    name = "nt"

    def __getattr__(self, attr: str):
        return getattr(os, attr)


class NtLockGraceTest(unittest.TestCase):
    """WHY: Windows lets a terminated holder's byte-range lock go asynchronously (LockFileEx docs), so ``try_lock``
    asks again for a short grace before saying held. Proved here on any OS with a fake ``msvcrt``."""

    def run_try(self, busy_asks: float, grace: float = 0.3):
        import errno
        from unittest import mock

        asks = []

        class FakeMsvcrt:
            LK_NBLCK, LK_UNLCK = 1, 0
            started = time.monotonic()

            @staticmethod
            def locking(fd, mode, size):
                asks.append(mode)
                if time.monotonic() - FakeMsvcrt.started < busy_asks:
                    raise OSError(errno.EACCES, "held")

        with tempfile.TemporaryFile() as handle, \
                mock.patch.object(oslock, "os", _AsNt()), mock.patch.object(oslock, "msvcrt", FakeMsvcrt), \
                mock.patch.object(oslock, "_NT_GRACE_S", grace):
            FakeMsvcrt.started = time.monotonic()
            return oslock.try_lock(handle), len(asks)

    def test_a_lock_the_os_is_still_letting_go_of_is_taken_within_the_grace(self) -> None:
        taken, asks = self.run_try(busy_asks=0.1)
        self.assertTrue(taken)
        self.assertGreater(asks, 1, "it asked again instead of giving up on the first refusal")

    def test_a_lock_that_stays_held_is_reported_held_after_the_grace(self) -> None:
        started = time.monotonic()
        taken, _ = self.run_try(busy_asks=60)
        self.assertFalse(taken)
        self.assertGreaterEqual(time.monotonic() - started, 0.3, "it waited the whole grace first")


class _NoInodeEntry:
    """An ``os.DirEntry`` as Windows gives one: its ``stat()`` has ``st_ino`` and ``st_dev`` 0 (the file's own
    ``os.stat`` has them)."""

    def __init__(self, entry: os.DirEntry) -> None:
        self._entry, self.name, self.path = entry, entry.name, entry.path

    def is_dir(self, follow_symlinks: bool = True) -> bool:
        return self._entry.is_dir(follow_symlinks=follow_symlinks)

    def is_file(self, follow_symlinks: bool = True) -> bool:
        return self._entry.is_file(follow_symlinks=follow_symlinks)

    def is_symlink(self) -> bool:
        return self._entry.is_symlink()

    def stat(self, follow_symlinks: bool = True) -> os.stat_result:
        info = self._entry.stat(follow_symlinks=follow_symlinks)
        return os.stat_result((info.st_mode, 0, 0, info.st_nlink, info.st_uid, info.st_gid, info.st_size,
                               int(info.st_atime), int(info.st_mtime), int(info.st_ctime)))


class NoInodeTest(unittest.TestCase):
    """Both transcript walks dedupe by (st_dev, st_ino), for a transcript linked in twice. With Windows' DirEntry stat
    every transcript had the key (0, 0), so the first hid all the others (the windows CI job, 2026-11-25)."""

    def test_every_transcript_is_found_when_a_dir_entry_has_no_inode(self) -> None:
        from vibetracks.activity import harness  # noqa: PLC0415
        from vt_adapters.claude_code import reader  # noqa: PLC0415

        home = REPO / "tests" / "fixtures" / "home" / "claude-fixa"
        scandir = os.scandir
        for name, walk in (("adapter", lambda: [t.path for t in reader.walk_transcripts([home])[0]]),
                           ("harness", lambda: [str(t[0]) for t in harness.walk_transcripts([home])[0]])):
            with self.subTest(walk=name):
                expected = walk()
                self.assertGreater(len(expected), 5)
                with mock.patch("os.scandir", lambda path: [_NoInodeEntry(e) for e in scandir(path)]):
                    self.assertEqual(walk(), expected)


class NtPathTest(unittest.TestCase):
    """The canonical-path rules of the Windows open, which are plain string rules and run everywhere."""

    def test_canonical_windows_paths_split_into_their_names(self) -> None:
        self.assertEqual(_nt_components("C:\\a\\b.md"), ("C:", ["a", "b.md"]))
        self.assertEqual(_nt_components("\\\\srv\\share\\b.md"), ("\\\\srv\\share", ["b.md"]))
        self.assertEqual(_nt_components("\\\\?\\C:\\a\\b.md"), ("C:", ["a", "b.md"]), "realpath's long-path prefix")
        self.assertEqual(_nt_components("\\\\?\\UNC\\srv\\share\\b.md"), ("\\\\srv\\share", ["b.md"]))

    def test_anything_else_is_refused(self) -> None:
        for path in ("C:/a/b.md", "C:\\a\\..\\b.md", "C:\\a\\.\\b.md", "C:\\a\\\\b.md", "C:\\a\\", "a\\b.md", "C:",
                     "C:a\\b.md", "\\\\.\\pipe\\x", "\\\\?\\Volume{0}\\a", "C:\\a\x00b"):
            with self.subTest(path=path), self.assertRaises(UnsafePath):
                _nt_components(path)


@unittest.skipUnless(os.name == "nt", "the Windows open (GetFinalPathNameByHandleW): the windows CI job runs it")
class SafeOpenWindowsTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(os.path.realpath(self._tmp.name))
        (self.root / "real").mkdir()
        self.file = self.root / "real" / "file.md"
        self.file.write_bytes(b"hello\n")

    def read(self, path: str) -> bytes:
        fd = open_no_symlinks(path)
        with os.fdopen(fd, "rb") as handle:
            return handle.read()

    def test_the_canonical_path_opens(self) -> None:
        self.assertEqual(self.read(os.path.realpath(self.file)), b"hello\n")
        self.assertEqual(self.read(str(self.file).upper()), b"hello\n", "NTFS names are case-insensitive")

    def test_a_junction_at_a_parent_is_refused(self) -> None:
        import _winapi  # noqa: PLC0415

        _winapi.CreateJunction(str(self.root / "real"), str(self.root / "via"))
        self.assertEqual((self.root / "via" / "file.md").read_bytes(), b"hello\n", "the junction resolves")
        with self.assertRaises(UnsafePath):
            open_no_symlinks(str(self.root / "via" / "file.md"))

    def test_a_symlink_at_a_parent_or_as_the_file_is_refused(self) -> None:
        try:
            os.symlink(self.root / "real", self.root / "link", target_is_directory=True)
            os.symlink(self.file, self.root / "real" / "alias.md")
        except OSError as error:  # no SeCreateSymbolicLinkPrivilege (not an admin, no developer mode)
            self.skipTest(f"this account cannot make a symlink: {error}")
        for path in (self.root / "link" / "file.md", self.root / "real" / "alias.md"):
            with self.subTest(path=path), self.assertRaises(UnsafePath):
                open_no_symlinks(str(path))

    def test_a_directory_a_missing_file_and_other_spellings(self) -> None:
        with self.assertRaises(UnsafePath):
            open_no_symlinks(str(self.root / "real"))
        with self.assertRaises(FileNotFoundError) as caught:
            open_no_symlinks(str(self.root / "real" / "gone.md"))
        self.assertNotIsInstance(caught.exception, UnsafePath, "gone stays distinguishable from substituted")
        for path in (str(self.file).replace("\\", "/"), str(self.root / "real" / ".." / "real" / "file.md"),
                     "real\\file.md"):
            with self.subTest(path=path), self.assertRaises(UnsafePath):
                open_no_symlinks(path)


if __name__ == "__main__":
    unittest.main()
