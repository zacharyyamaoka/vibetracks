"""In-process coverage of the early Overview on the actual cache and HTTP handler."""

from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
from types import SimpleNamespace
import unittest
from unittest import mock
from urllib.parse import urlencode

from vibetracks.core import box_overview_stage as stage, box_sites, boxes
from vibetracks.views import serve

from . import test_box_dashboard_first, test_box_sites
from .test_boxes import git


class EarlyOverviewFlagTest(unittest.TestCase):
    def test_default_runtime_and_explicit_opt_out(self):
        flag = "VT_EXPERIMENT_EARLY_OVERVIEW"
        with mock.patch.dict(os.environ):
            os.environ.pop(flag, None)
            exact = stage.runtime()
            self.assertIsNotNone(exact)
            os.environ[flag] = "1"
            self.assertEqual(stage.runtime(), exact)
            os.environ[flag] = "0"
            self.assertIsNone(stage.runtime())


class EarlyOverviewTest(unittest.TestCase):
    prefix = "/box/early_agent/"
    other = "/box/other_agent/"
    landing = b"<!doctype html><main>Authored landing</main>"
    dashboard = b"<!doctype html><main>Published Overview</main>"

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.home = Path(temporary.name)
        self.folder = test_box_sites.make_package_box(self.home, "early_agent", "Early agent")
        self.foreign = test_box_sites.make_package_box(self.home, "other_agent", "Other agent")
        self.cache = box_sites.root(self.home)
        self.where = box_sites.box_dir(self.cache, self.folder)
        self.ref = box_sites.head(self.folder)
        environment = mock.patch.dict(os.environ)
        environment.start().pop("VT_EXPERIMENT_EARLY_OVERVIEW", None)
        self.addCleanup(environment.stop)
        self.manifest, self.digest = stage.runtime()
        self.version = self.manifest["version"]
        self.builder = {"version": self.version, "where": f"vendored @ {self.manifest['commit'][:7]}", "argv": ["blackbox"]}
        self.selection = mock.patch.object(box_sites, "site_builder", return_value=self.builder)
        self.selection.start()
        self.addCleanup(self.selection.stop)
        self.ensure = mock.patch.object(box_sites, "ensure", return_value={"phase": "building", "head": self.ref})
        self.ensure.start()
        self.addCleanup(self.ensure.stop)
        self.owner = True
        self.handler = serve.make_handler(SimpleNamespace(
            config=SimpleNamespace(vt_home=self.home), owner=lambda: self.owner, hosts=lambda: {"localhost:8000"},
            tree=lambda: SimpleNamespace(track=lambda slug: self.entry(slug)),
        ))

    def entry(self, slug):
        folder = {"early_agent": self.folder, "other_agent": self.foreign}.get(slug)
        return {"folder": str(folder), "site_build": {"kind": "package", "phase": "building"}} if folder else None

    def get(self, url, *, head=False):
        handler = object.__new__(self.handler)
        handler.path = url
        handler.headers = {"Host": "localhost:8000"}
        replies = []
        handler._send = lambda status, body, headers, head=False: replies.append((status, headers, body, head))
        handler._get(head=head)
        return replies[0]

    def create_attempt(self):
        attempt = stage.begin(self.where, self.ref, self.version)
        self.addCleanup(stage.retire, attempt)
        return attempt

    def stage(self, attempt):
        # A private fixture does the publisher's final rename while the real app handler reads it.
        # Starting the real package command would conflict with the owned performance run.
        data = {"schema": "bb-state/1", "source": {"ref": attempt.ref}, "box": "Early Agent"}
        files = {"data/state.json": json.dumps(data).encode(),
                 "nav.json": (self.folder / "site/nav.json").read_bytes()}
        pending = self.where / f".fixture-{attempt.token}"
        (pending / "data").mkdir(parents=True)
        for name, body in files.items():
            (pending / name).write_bytes(body)
        receipt = {"schema": stage.SCHEMA, "ref": attempt.ref, "package": attempt.package,
                   "generation": attempt.output.name, "pending": ["ablation_study"],
                   "files": {name: sha256(body).hexdigest() for name, body in files.items()}}
        (pending / "overview.json").write_text(json.dumps(receipt), encoding="utf-8")
        pending.rename(attempt.stage)
        return files

    def put_final(self, out, ref=None):
        (out / "dashboard").mkdir(parents=True)
        (out / "index.html").write_bytes(self.landing)
        (out / "dashboard" / "index.html").write_bytes(self.dashboard)
        manifest = {"package": f"blackbox-agent {self.version}", "ref": ref or self.ref}
        (out / "blackbox-build.json").write_text(json.dumps(manifest), encoding="utf-8")

    def early(self, attempt, name="dashboard/", prefix=None):
        return (prefix or self.prefix) + name + "?" + urlencode({stage.QUERY: attempt.token})

    def test_only_implicit_empty_open_and_two_validated_bodies_read_the_stage(self):
        declared = self.prefix + "?__vt_default=1"
        attempt = self.create_attempt()
        self.assertIn(b'data-box-building="early_agent"', self.get(declared)[2])
        payload = self.stage(attempt)
        self.assertIn(b'data-box-building="early_agent"', self.get(self.prefix)[2])
        self.assertEqual(self.get(self.prefix + "dashboard/")[0], 404)
        status, headers, _, _ = self.get(declared)
        self.assertEqual((status, headers["Location"], headers["Cache-Control"]), (307, self.early(attempt), "no-store"))
        status, headers, body, _ = self.get(self.early(attempt))
        self.assertEqual(status, 200)
        self.assertEqual({key: headers[key] for key in attempt.headers}, attempt.headers)
        self.assertIn(f'data-vt-early-overview="{attempt.token}"'.encode(), body)
        self.assertIn(b'data-vt-early-pending="ablation_study"', body)
        self.assertIn(f'data-vt-early-nav="{self.early(attempt, "nav.json")}"'.encode(), body)
        self.assertIn(f'data-state="{self.early(attempt, "data/state.json")}"'.encode(), body)
        self.assertNotIn(b"vt-token", body)
        for name, expected in payload.items():
            status, headers, body, head = self.get(self.early(attempt, name), head=True)
            self.assertEqual((status, body, head), (200, expected, True))
            self.assertEqual({key: headers[key] for key in attempt.headers}, attempt.headers)
        for relative in ("overview.json", "index.html", "custom/foo.js", "data/live-work.json", "../nav.json"):
            self.assertEqual(self.get(self.early(attempt, relative))[0], 404, relative)
        self.assertEqual(self.get(self.early(attempt, "nav.json", self.other))[0], 404)
        self.assertEqual(self.get(self.early(attempt, "nav.json") + "&__vt_early=")[0], 404)
        self.assertEqual(self.get(self.prefix + "nav.json?__vt_early=")[0], 404)

    def test_retired_or_changed_generation_cannot_serve_a_provisional_body(self):
        attempt = self.create_attempt()
        self.stage(attempt)
        with mock.patch.object(box_sites, "head", return_value="a" * 40):
            self.assertEqual(self.get(self.early(attempt, "nav.json"))[0], 404)
            status, headers, _, _ = self.get(self.early(attempt))
            self.assertEqual((status, headers["Location"]), (307, self.prefix + "?__vt_default=1"))
        installed = {**self.builder, "where": "installed at /outside"}
        with mock.patch.object(box_sites, "site_builder", return_value=installed):
            self.assertEqual(self.get(self.early(attempt, "nav.json"))[0], 404)
        self.put_final(self.where / self.ref)
        self.assertEqual(self.get(self.early(attempt, "nav.json"))[0], 404)
        status, headers, _, _ = self.get(self.early(attempt))
        self.assertEqual((status, headers["Location"]), (307, self.prefix + "?__vt_default=1"))
        self.assertEqual(self.get(self.get(headers["Location"])[1]["Location"])[2], self.dashboard)
        self.assertEqual(self.get(self.prefix)[2], self.landing)

    def test_corrupt_or_symlinked_stage_body_is_retired_and_full_only_fallback_stays(self):
        attempt = self.create_attempt()
        self.stage(attempt)
        state = attempt.stage / "data/state.json"
        state.write_bytes(state.read_bytes() + b" ")
        self.assertEqual(self.get(self.early(attempt, "data/state.json"))[0], 404)
        self.assertIsNone(stage.ready(self.where, self.ref, self.version))
        self.assertIn(b'data-box-building="early_agent"', self.get(self.prefix + "?__vt_default=1")[2])
        second = self.create_attempt()
        self.stage(second)
        foreign = second.stage.parent / "outside.json"
        nav = second.stage / "nav.json"
        nav.rename(foreign)
        nav.symlink_to(foreign)
        self.assertEqual(self.get(self.early(second, "nav.json"))[0], 404)
        self.assertTrue(foreign.is_file())

    def test_real_cache_manager_invokes_one_build_and_retires_successful_stage(self):
        calls = []
        generations = []

        def fake_build(argv, out):
            calls.append(argv)
            attempt = stage._active(self.where)
            generations.append(attempt)
            self.assertEqual(out, attempt.output)
            self.stage(attempt)
            self.assertEqual(self.get(self.early(attempt))[0], 200)
            with box_sites._LOCK:
                key = (str(self.folder), self.ref, self.version)
                box_sites._PENDING[key] = self.cache
            try:
                row = boxes.facts(self.folder, self.cache)
            finally:
                with box_sites._LOCK:
                    del box_sites._PENDING[key]
            self.assertEqual((row["site_version"], row["site_overview"], row["site_default"]),
                             (attempt.token, attempt.token, "dashboard/"))
            self.put_final(out)
            return True, ""

        with mock.patch.object(box_sites, "_run_build", side_effect=fake_build):
            record = box_sites.build(self.folder, self.cache, builder=self.builder)
        self.assertEqual(len(calls), 1)
        self.assertIn("--early-overview", calls[0])
        self.assertTrue(record["ok"])
        self.assertEqual(self.get(self.prefix + "dashboard/")[2], self.dashboard)
        self.assertFalse(generations[0].stage.exists())
        self.assertNotIn("site_overview", boxes.facts(self.folder, self.cache))
        self.assertEqual(self.get(self.early(generations[0], "data/state.json"))[0], 404)

    def test_flag_off_override_newer_builder_and_share_keep_the_original_paths(self):
        versions = []

        def canonical_only(argv, out):
            versions.append(argv)
            self.assertIsNone(stage._active(self.where))
            self.put_final(out)
            return True, ""

        stage_attempt = self.create_attempt()
        self.stage(stage_attempt)
        self.owner = False
        self.assertEqual(self.get(self.early(stage_attempt))[0], 404)
        self.assertEqual(self.get(f"{stage.RUNTIME}{self.digest}/site/dashboard.js")[0], 404)
        self.owner = True
        with mock.patch.dict(os.environ, {"VT_EXPERIMENT_EARLY_OVERVIEW": "0"}):
            self.assertEqual(self.get(self.early(stage_attempt, "nav.json"))[0], 404)
            stage.retire(stage_attempt)
            with mock.patch.object(box_sites, "_run_build", side_effect=canonical_only):
                self.assertTrue(box_sites.build(self.folder, self.cache, builder=self.builder)["ok"])
        self.assertNotIn("--early-overview", versions[0])
        relative = "site/dashboard.js"
        status, headers, body, _ = self.get(f"{stage.RUNTIME}{self.digest}/{relative}")
        self.assertEqual((status, headers["Cache-Control"]), (200, "public, max-age=31536000, immutable"))
        self.assertEqual(sha256(body).hexdigest(), self.manifest["files"]["dashboard/viewer/" + relative])
        self.assertEqual(self.get(f"{stage.RUNTIME}{'a'*64}/{relative}")[0], 404)
        self.assertEqual(self.get(f"{stage.RUNTIME}{self.digest}/../overview_stage.py")[0], 404)
        override = self.foreign / "site/overrides/bb-headliner.js"
        override.parent.mkdir()
        override.write_text("export default class {}\n", encoding="utf-8")
        git(self.foreign, "add", "site/overrides/bb-headliner.js")
        git(self.foreign, "commit", "-qm", "stock component overridden")
        self.assertFalse(stage.supports(self.builder, self.foreign, box_sites.head(self.foreign)))

    @unittest.skipUnless(shutil.which("node"), "node is needed to drive the Overview entry")
    def test_overview_bootstrap_injects_exact_nav_before_the_stock_entry(self):
        runtime = self.home / "stock-runtime"
        module = runtime / "src/components/bb-site-nav.js"
        module.parent.mkdir(parents=True)
        module.write_text("globalThis.navDefined = true;", encoding="utf-8")
        entry = runtime / "site/dashboard.js"
        entry.parent.mkdir()
        entry.write_text("globalThis.openDashboard(document.mounted);", encoding="utf-8")
        bootstrap = test_box_dashboard_first.STATIC / "early-overview.js"
        exact = self.early(self.create_attempt(), "nav.json")
        script = """
import assert from 'node:assert/strict';
const {pathToFileURL} = await import('node:url');
const [bootstrap, runtime, url] = process.argv.slice(1);
const doc = {schema: 'bb-site-nav/1', site: {name: 'Early Agent'}};
const called = [];
const ready = new Promise(resolve => { globalThis.openDashboard = resolve; });
globalThis.location = {hash: ''};
globalThis.window = {__dash: {errors: []}};
globalThis.fetch = async (target) => { called.push(target); return {ok: true, json: async () => doc}; };
globalThis.document = {
  body: {dataset: {vtEarlyRuntime: runtime, vtEarlyNav: url}},
  addEventListener() {},
  createElement(tag) {
    assert.equal(tag, 'bb-site-nav');
    assert.equal(globalThis.navDefined, true);
    return {setAttribute(key, value) { this[key] = value; }};
  },
  querySelector(selector) {
    assert.equal(selector, '[data-vt-early-nav-placeholder]');
    return {replaceWith: bar => { this.mounted = bar; }};
  },
};
await import(pathToFileURL(bootstrap));
const bar = await ready;
assert.deepEqual(called, [url]);
assert.deepEqual(bar.nav, {doc, url});
assert.deepEqual([bar.current, bar.href, bar.inert], ['blackbox', '#{page}', true]);
assert.deepEqual(window.__dash.errors, []);
"""
        result = subprocess.run(["node", "--input-type=module", "-e", script, str(bootstrap),
                                 runtime.as_uri() + "/", exact], capture_output=True, text=True, timeout=5)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_route_helpers_remove_provisional_tokens_and_leave_canonical_routes_unstamped(self):
        token = "e" * 40
        actual = test_box_dashboard_first.routes(
            ["hrefOf", "early_agent", "dashboard/", None, None, False, token],
            ["hrefOf", "early_agent", "dashboard/", "next", {"hash": "#spec", "search": ""}],
            ["at", self.prefix + "dashboard/?__vt_early=" + token + "&keep=1#overview"],
            ["defaultKeyOf", self.prefix + "dashboard/?__vt_early=" + token],
        )
        self.assertEqual(actual, [self.prefix + "dashboard/?__vt_early=" + token,
                                  self.prefix + "dashboard/?v=next#spec",
                                  {"box": "early_agent", "path": "dashboard/", "search": "?keep=1", "hash": "#overview"}, token])
