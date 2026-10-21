"""The install smoke test (PEP 0011 §8; CORE-BUILD-PLAN lane H): a wheel, installed the way a person installs it,
into folders nobody else uses, gives a working ``vt`` and a page.

    python install/smoke.py [--wheel PATH] [--port N] [--work DIR] [--keep]

1. Builds the wheel from a copy of exactly what it ships (pyproject.toml, setup.py, MANIFEST.in, README.md, schemas/,
   vibetracks/, vt_adapters/), unless ``--wheel`` names one.
2. ``uv tool run --from <wheel> vibetracks install --from <wheel> --no-service -- --home-path … --no-scan``, with
   ``UV_TOOL_DIR``, ``UV_TOOL_BIN_DIR`` and ``VT_HOME`` inside the work folder: what the one line runs.
3. Checks the five shims; that the installed ``vt`` imports its code from the tool folder, not this checkout; that
   ``vt check --strict`` passes on the fixture spaces (so the schemas shipped); and ``vt service install --dry-run``.
4. Starts the installed ``vt serve`` on the fixture bundle, records its pid, fetches the page, the bundle, a track,
   ECharts and Perspective's WebAssembly (so ``static/vendor/**`` shipped), then stops that pid.

It writes only inside the work folder (a new temporary one unless ``--work``), plus ``~/.folder-sync/host.json`` when
this machine has none yet, as ``vt init`` does; outside CI it refuses to mint that id unless ``--allow-machine-id``.
It never installs a service and never touches uv's own tool folder. Exit 0 when every check passes.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
SHIPPED = ("pyproject.toml", "setup.py", "MANIFEST.in", "README.md", "schemas", "vibetracks", "vt_adapters")
FIXTURE_HOST = "b55e9683-7854-4121-a56a-9bae7c3ab1da"
WINDOWS = os.name == "nt"
SHIMS = ("vt", "vibetracks", "vtw", "vt-adapter-claude-code", "vt-adapter-codex")

results: list[tuple[bool, str]] = []


def check(ok: bool, message: str) -> bool:
    results.append((bool(ok), message))
    print(f"{'ok  ' if ok else 'FAIL'} {message}", flush=True)
    return bool(ok)


def run(argv: list[str], env: dict[str, str], cwd: Path, timeout: float = 600) -> subprocess.CompletedProcess:
    print(f"$ {' '.join(argv)}", flush=True)
    done = subprocess.run(argv, env=env, cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace",
                          timeout=timeout, stdin=subprocess.DEVNULL)
    for line in (done.stdout + done.stderr).splitlines()[-25:]:
        print(f"    {line}")
    return done


def build_wheel(uv: str, work: Path) -> Path:
    source = work / "src"
    for name in SHIPPED:
        origin = REPO / name
        if origin.is_dir():
            shutil.copytree(origin, source / name, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        else:
            source.mkdir(parents=True, exist_ok=True)
            shutil.copy2(origin, source / name)
    done = run([uv, "build", "--wheel", "--out-dir", str(work / "dist"), str(source)], dict(os.environ), work)
    wheels = sorted((work / "dist").glob("vibetracks-*.whl"))
    if done.returncode or not wheels:
        raise SystemExit(f"FAIL the wheel did not build (exit {done.returncode})")
    return wheels[-1]


def free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def fetch(url: str, timeout: float = 10) -> tuple[int, dict[str, str], bytes]:
    try:
        with urllib.request.urlopen(url, timeout=timeout) as answer:  # noqa: S310 - loopback only
            return answer.status, dict(answer.headers), answer.read()
    except urllib.error.HTTPError as error:
        return error.code, dict(error.headers), error.read()


def serve_checks(vt: Path, env: dict[str, str], work: Path, port: int) -> None:
    fixtures = REPO / "fixtures"
    argv = [str(vt), "serve", "--port", str(port), "--bundle", str(fixtures / "expected" / "bundle"),
            "--space", f"home={fixtures / 'spaces' / 'home'}", "--space", f"work={fixtures / 'spaces' / 'work'}",
            "--person", "owner@example.com", "--host-id", FIXTURE_HOST, "--spool", str(work / "spool")]
    base = f"http://127.0.0.1:{port}"
    try:
        fetch(f"{base}/health", timeout=1)
        check(False, f"port {port} was free before vt serve started (something else answers there)")
        return
    except (OSError, urllib.error.URLError):
        pass
    print(f"$ {' '.join(argv)}", flush=True)
    log = open(work / "serve.log", "w", encoding="utf-8")  # noqa: SIM115
    server = subprocess.Popen(argv, env=env, cwd=work, stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL)
    print(f"    vt serve pid {server.pid}", flush=True)
    try:
        health = None
        for _ in range(100):
            if server.poll() is not None:
                break
            try:
                status, _, body = fetch(f"{base}/health", timeout=1)
                if status == 200:
                    health = json.loads(body)
                    break
            except (OSError, urllib.error.URLError):
                time.sleep(0.2)
        if not check(health is not None and health.get("ok") is True, f"vt serve answers /health on port {port}"):
            return
        check(health.get("audience") == "owner", f"it serves the owner bundle (audience {health.get('audience')!r})")
        status, headers, body = fetch(f"{base}/")
        check(status == 200 and b'name="vt-token"' in body, f"GET / is the page with this launch's token ({status})")
        status, _, body = fetch(f"{base}/bundle.json")
        check(status == 200 and json.loads(body).get("state") == "state.json", f"GET /bundle.json ({status})")
        status, _, body = fetch(f"{base}/tracks/t-claim.json")
        kpis = json.loads(body).get("kpis") if status == 200 else None
        check(bool(kpis), f"GET /tracks/t-claim.json holds the KPIs a chart draws ({len(kpis or [])})")
        status, _, _ = fetch(f"{base}/static/kpi-chart.js")
        check(status == 200, f"GET /static/kpi-chart.js, the page's chart code ({status})")
        shipped = REPO / "vibetracks" / "home" / "static" / "vendor"
        status, _, body = fetch(f"{base}/static/vendor/echarts/echarts.common.min.js")
        check(status == 200 and body == (shipped / "echarts" / "echarts.common.min.js").read_bytes(),
              f"ECharts is served from the wheel, byte for byte ({status}, {len(body)} bytes)")
        status, headers, body = fetch(f"{base}/vendor/perspective/wasm/perspective-server.wasm")
        check(status == 200 and headers.get("Content-Type") == "application/wasm"
              and body == (shipped / "perspective" / "wasm" / "perspective-server.wasm").read_bytes(),
              f"Perspective's WebAssembly is served from the wheel ({status}, {headers.get('Content-Type')})")
    finally:
        server.terminate()
        try:
            server.wait(timeout=10)
        except subprocess.TimeoutExpired:
            server.kill()
            server.wait(timeout=10)
        log.close()
        print(f"    stopped vt serve pid {server.pid} (exit {server.returncode})", flush=True)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--wheel", help="install this wheel instead of building one")
    parser.add_argument("--port", type=int, default=0, help="the port vt serve uses (default: a free one)")
    parser.add_argument("--work", help="the work folder (default: a new temporary one)")
    parser.add_argument("--keep", action="store_true", help="keep the work folder")
    parser.add_argument("--allow-machine-id", action="store_true",
                        help="let vt init write ~/.folder-sync/host.json when this machine has none")
    args = parser.parse_args(argv)
    uv = shutil.which("uv")
    if uv is None:
        print("FAIL uv is not on PATH")
        return 1
    host_file = Path.home() / ".folder-sync" / "host.json"
    if not host_file.is_file() and not os.environ.get("CI") and not args.allow_machine_id:
        print(f"FAIL {host_file} is missing and this is not CI: vt init would give this machine its id. Rerun with "
              "--allow-machine-id if that is what you want.")
        return 1
    work = Path(args.work).resolve() if args.work else Path(tempfile.mkdtemp(prefix="vt-install-smoke-"))
    work.mkdir(parents=True, exist_ok=True)
    print(f"work folder {work}", flush=True)
    try:
        wheel = Path(args.wheel).resolve() if args.wheel else build_wheel(uv, work)
        check(wheel.is_file(), f"the wheel: {wheel.name}")
        bin_dir, tools = work / "bin", work / "tools"
        env = {key: value for key, value in os.environ.items() if key not in ("PYTHONPATH", "VIRTUAL_ENV")}
        env.update({"UV_TOOL_DIR": str(tools), "UV_TOOL_BIN_DIR": str(bin_dir), "VT_HOME": str(work / "vthome"),
                    "PYTHONDONTWRITEBYTECODE": "1", "PYTHONUTF8": "1"})
        # the tool folder first, as `uv tool update-shell` leaves a new terminal: doctor finds the adapters there
        env["PATH"] = os.pathsep.join([str(bin_dir), env.get("PATH", "")])
        done = run([uv, "tool", "run", "--from", str(wheel), "vibetracks", "install", "--from", str(wheel),
                    "--no-service", "--", "--home-path", str(work / "space"), "--no-scan", "--person",
                    "smoke@example.com"], env, work)
        check(done.returncode == 0, f"`vibetracks install` exits 0 ({done.returncode})")
        suffix = ".exe" if WINDOWS else ""
        for shim in SHIMS:
            check((bin_dir / f"{shim}{suffix}").is_file(), f"shim {shim}{suffix} is in the tool bin folder")
        vt = bin_dir / f"vt{suffix}"
        if not vt.is_file():
            return 1
        python = tools / "vibetracks" / ("Scripts/python.exe" if WINDOWS else "bin/python")
        done = run([str(python), "-c", "import vibetracks; print(vibetracks.__file__)"], env, work)
        where = Path(done.stdout.strip() or ".").resolve()
        check(done.returncode == 0 and tools.resolve() in where.parents, f"the installed vt runs the wheel's code ({where})")
        done = run([str(vt), "--help"], env, work)
        check(done.returncode == 0 and "serve" in done.stdout and "install" in done.stdout, "`vt --help` lists serve and install")
        check((work / "vthome" / "config.toml").is_file() and (work / "space" / "space.yaml").is_file(),
              "vt init wrote config.toml in VT_HOME and the home space")
        fixtures = REPO / "fixtures"
        done = run([str(vt), "check", "--strict", str(fixtures / "spaces" / "home"), str(fixtures / "spaces" / "work"),
                    str(fixtures / "expected" / "bundle")], env, work)
        check(done.returncode == 0, f"`vt check --strict` passes on the fixture spaces: the schemas shipped ({done.returncode})")
        done = run([str(vt), "service", "install", "--dry-run"], env, work)
        check(done.returncode == 0 and str(bin_dir) in done.stdout,
              "`vt service install --dry-run` names the shim by its absolute path, and installs nothing")
        serve_checks(vt, env, work, args.port or free_port())
    finally:
        if args.keep or args.work:
            print(f"kept {work}")
        else:
            shutil.rmtree(work, ignore_errors=True)
    failed = [message for ok, message in results if not ok]
    print(f"{len(results) - len(failed)} of {len(results)} checks passed" + (f"; FAILED: {failed}" if failed else ""))
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
