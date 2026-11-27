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
        flags = environment.start()
        flags.pop("VT_EXPERIMENT_EARLY_OVERVIEW", None)
        flags[stage.COMPLETED_FLAG] = "0"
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

    def stage(self, attempt, *, completed=False):
        # A private fixture does the publisher's final rename while the real app handler reads it.
        # Starting the real package command would conflict with the owned performance run.
        data = {"schema": "bb-state/1", "source": {"ref": attempt.ref}, "box": "Early Agent"}
        files = {"data/state.json": json.dumps(data).encode(),
                 "nav.json": (self.folder / "site/nav.json").read_bytes()}
        pending = self.where / f".fixture-{attempt.token}"
        (pending / "data").mkdir(parents=True)
        for name, body in files.items():
            (pending / name).write_bytes(body)
        receipt = {"schema": stage.COMPLETED_SCHEMA if completed else stage.SCHEMA,
                   "ref": attempt.ref, "package": attempt.package, "generation": attempt.output.name,
                   "pending": ["canonical_site" if completed else "ablation_study"],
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
        self.assertNotIn(b'rel="modulepreload"', body)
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
            for name in ("nav.json", "data/state.json"):
                self.assertEqual(self.get(self.early(attempt, name))[0], 404)
            status, headers, _, _ = self.get(self.early(attempt))
            self.assertEqual((status, headers["Location"]), (307, self.prefix + "?__vt_default=1"))
        installed = {**self.builder, "where": "installed at /outside"}
        with mock.patch.object(box_sites, "site_builder", return_value=installed):
            for name in ("nav.json", "data/state.json"):
                self.assertEqual(self.get(self.early(attempt, name))[0], 404)
        self.put_final(self.where / self.ref)
        for name in ("nav.json", "data/state.json"):
            self.assertEqual(self.get(self.early(attempt, name))[0], 404)
        status, headers, _, _ = self.get(self.early(attempt))
        self.assertEqual((status, headers["Location"]), (307, self.prefix + "?__vt_default=1"))
        self.assertEqual(self.get(self.get(headers["Location"])[1]["Location"])[2], self.dashboard)
        self.assertEqual(self.get(self.prefix)[2], self.landing)

    def test_completed_implicit_open_promotes_exactly_and_custom_paths_remain_canonical(self):
        attempt = self.create_attempt()
        payload = self.stage(attempt, completed=True)
        implicit = self.prefix + "?__vt_default=1"
        report = self.prefix + "reports/proof/"
        self.assertIn(b'data-box-building', self.get(implicit)[2])  # With completed publication disabled.
        with mock.patch.dict(os.environ):
            os.environ.pop(stage.COMPLETED_FLAG)
            status, headers, _, _ = self.get(implicit)
            self.assertEqual((status, headers["Location"]), (307, self.early(attempt)))
            status, headers, body, _ = self.get(self.early(attempt))
            self.assertEqual(status, 200)
            self.assertIn(b'data-vt-early-pending="canonical_site"', body)
            self.assertNotIn(b'vt-token', body)
            for name, expected in payload.items():
                self.assertEqual(self.get(self.early(attempt, name))[2], expected)
            self.assertIn(b'data-box-building', self.get(self.prefix)[2])  # Explicit Landing.
            self.assertEqual(self.get(report)[0], 404)
            self.assertEqual(self.get(self.early(attempt, "reports/proof/"))[0], 404)

            final = self.where / self.ref
            self.put_final(final)
            (final / "data").mkdir()
            (final / "data/state.json").write_bytes(payload["data/state.json"])
            proof = final / "reports/proof"
            proof.mkdir(parents=True)
            (proof / "index.html").write_bytes(b"Authored report")
            self.assertEqual(self.get(self.early(attempt, "data/state.json"))[0], 404)
            self.assertEqual(self.get(self.get(implicit)[1]["Location"])[2], self.dashboard)
            self.assertEqual(self.get(self.prefix)[2], self.landing)
            self.assertEqual(self.get(report)[2], b"Authored report")
            self.assertEqual(self.get(self.prefix + "data/state.json")[2], payload["data/state.json"])

            git(self.folder, "commit", "--allow-empty", "-qm", "Local update")
            newer = stage.begin(self.where, box_sites.head(self.folder), self.version)
            self.addCleanup(stage.retire, newer)
            self.stage(newer, completed=True)
            self.assertEqual(self.get(self.early(newer, "data/state.json"))[0], 404)
            self.assertEqual(self.get(self.prefix)[2], self.landing)

    def test_completed_read_refuses_changed_mode_fingerprint_ref_and_generation(self):
        with mock.patch.dict(os.environ, {stage.COMPLETED_FLAG: "1"}):
            attempt = self.create_attempt()
            payload = self.stage(attempt, completed=True)
            current = box_sites.opening_overview(self.folder, self.cache, token=attempt.token)
            self.assertTrue(current.completed)
            self.assertEqual(stage.content(current, "data/state.json"), payload["data/state.json"])
            self.assertIsNone(stage.content(attempt, "data/state.json"))
            manifest = attempt.stage / "overview.json"
            receipt = json.loads(manifest.read_bytes())
            for change in ({"ref": "f" * 40}, {"generation": ".tmp-overview-other"},
                           {"package": "0.0.0"}, {"schema": stage.SCHEMA},
                           {"pending": ["ablation_study", "canonical_site"]},
                           {"files": {**receipt["files"], "nav.json": "invalid-digest"}}):
                with self.subTest(change=change):
                    manifest.write_text(json.dumps({**receipt, **change}))
                    self.assertIsNone(box_sites.opening_overview(self.folder, self.cache, token=attempt.token))
                    self.assertIsNone(stage.content(current, "data/state.json"))
            manifest.write_text(json.dumps({**receipt, "schema": stage.SCHEMA, "pending": ["ablation_study"]}))
            self.assertIsNone(stage.content(current, "data/state.json"))
            state = attempt.stage / "data/state.json"
            other_state = json.dumps({"schema": "bb-state/1", "source": {"ref": "f" * 40}}).encode()
            state.write_bytes(other_state)
            manifest.write_text(json.dumps({**receipt, "files": {
                **receipt["files"], "data/state.json": sha256(other_state).hexdigest(),
            }}))
            self.assertIsNone(stage.content(current, "data/state.json"))
            state.write_bytes(payload["data/state.json"])
            manifest.write_text(json.dumps(receipt))
            with mock.patch.object(box_sites, "head", side_effect=[self.ref, "f" * 40]):
                self.assertIsNone(box_sites.opening_overview(self.folder, self.cache, token=attempt.token))
            with mock.patch.object(box_sites, "site_builder", return_value={**self.builder, "where": "vendored @ other"}):
                self.assertIsNone(box_sites.opening_overview(self.folder, self.cache, token=attempt.token))
            stage.retire(current)
            self.assertIsNone(stage.ready(self.where, self.ref, self.version))
            self.assertFalse(current.stage.exists())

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

    def test_same_ref_package_upgrade_keeps_canonical_until_replacement(self):
        previous = self.where / self.ref
        self.put_final(previous)
        receipt = previous / "blackbox-build.json"
        receipt.write_text(json.dumps({"package": "blackbox-agent 0.1.27.15", "ref": self.ref}))
        implicit = self.prefix + "?__vt_default=1"

        def rebuild_canonical(argv, out):
            self.assertNotIn("--early-overview", argv)
            self.assertIsNone(stage._active(self.where))
            self.assertIsNone(box_sites.opening_overview(self.folder, self.cache))
            self.assertEqual(box_sites.served_dir(self.folder, self.cache), previous)
            self.assertEqual(self.get(self.get(implicit)[1]["Location"])[2], self.dashboard)
            self.assertEqual(self.get(self.prefix)[2], self.landing)
            self.put_final(out)
            return True, ""

        with mock.patch.dict(os.environ):
            os.environ.pop(stage.COMPLETED_FLAG)
            with mock.patch.object(box_sites, "_run_build", side_effect=rebuild_canonical) as rebuild:
                result = box_sites.build(self.folder, self.cache, builder=self.builder)
        rebuild.assert_called_once()
        self.assertTrue(result["ok"], result)
        fresh = self.where / f"{self.ref}+{self.version}"
        self.assertEqual(result["cache_key"], fresh.name)
        self.assertEqual(box_sites.served_dir(self.folder, self.cache), fresh)
        self.assertEqual(box_sites.build_ref(fresh), self.ref)
        self.assertFalse(previous.exists())
        self.assertEqual(self.get(self.get(implicit)[1]["Location"])[2], self.dashboard)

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

    def test_transcript_inputs_keep_the_canonical_build(self):
        self.assertTrue(stage.supports(self.builder, self.folder, self.ref))
        inputs = ("sources/transcripts.json", "sources/local/fixture.md", "site/data/local/transcripts",
                  "site/data/local/transcripts/index.json")
        for index, name in enumerate(inputs):
            with self.subTest(path=name):
                folder = test_box_sites.make_package_box(self.home, f"transcript_input_{index}", "Transcript inputs")
                path = folder / name
                path.parent.mkdir(exist_ok=True, parents=True)
                path.write_text("{}", encoding="utf-8")
                git(folder, "add", name)
                git(folder, "commit", "-qm", "Add a transcript input")
                ref = box_sites.head(folder)
                self.assertFalse(stage.supports(self.builder, folder, ref))

                def full_build(argv, out):
                    self.assertNotIn("--early-overview", argv)
                    self.assertIn("--handoff-local", argv)
                    self.assertIsNone(stage._active(out.parent))
                    self.put_final(out, ref)
                    return True, ""

                with mock.patch.object(box_sites, "_run_build", side_effect=full_build) as called:
                    built = box_sites.build(folder, self.cache, builder=self.builder)
                self.assertTrue(built["ok"], built)
                self.assertEqual(called.call_count, 1)
                self.assertEqual(box_sites.build_ref(box_sites.served_dir(folder, self.cache)), ref)

    @unittest.skipUnless(shutil.which("node"), "node is needed to drive the Overview entry")
    def test_overview_bootstrap_hands_the_stock_entry_the_one_early_state_response(self):
        runtime = self.home / "stock-runtime"
        module = runtime / "src/components/bb-site-nav.js"
        module.parent.mkdir(parents=True)
        module.write_text("globalThis.navDefined = true;", encoding="utf-8")
        entry = runtime / "site/dashboard.js"
        entry.parent.mkdir()
        entry.write_text("""
const unrelated = fetch(location.origin + '/box/early_agent/data/state.json', {cache: 'no-store'});
if (globalThis.scenario === 'module-error') throw new Error('stock module unavailable');
if (globalThis.scenario !== 'state-unused') {
  const state = fetch(new URL(document.body.dataset.state, location.href).href);
  globalThis.openDashboard({unrelated, state, bar: document.mounted, fetchAfter: fetch});
}
""", encoding="utf-8")
        bootstrap = test_box_dashboard_first.STATIC / "early-overview.js"
        attempt = self.create_attempt()
        script = """
import assert from 'node:assert/strict';
import {pathToFileURL} from 'node:url';
const [bootstrap, runtime, pagePath, navPath, statePath, scenario] = process.argv.slice(1);
globalThis.scenario = scenario;
const navDoc = {schema: 'bb-site-nav/1', site: {name: 'Early Agent'}};
const stateDoc = {schema: 'bb-state/1', source: {ref: 'held ref'}};
const origin = 'http://localhost:8000';
const stateUrl = origin + statePath;
const canonicalUrl = origin + '/box/early_agent/data/state.json';
const events = [], errors = [];
let retired = false, stateRequest, stateSignal, jsonReads = 0;
const outcome = new Promise(resolve => { globalThis.openDashboard = resolve; });
globalThis.location = {hash: '', href: origin + pagePath, origin};
globalThis.window = {__dash: {errors: {push(error) { errors.push(error); openDashboard(null); }}}};
const nativeFetch = globalThis.fetch = (url, options) => {
  events.push({url, options});
  if (url === navPath) return Promise.resolve({
    ok: scenario !== 'nav-error', status: 404, json: async () => navDoc,
  });
  if (url === canonicalUrl) return Promise.resolve('canonical');
  assert.equal(url, stateUrl);
  stateSignal = options?.signal;
  if (['module-error', 'nav-error', 'state-unused'].includes(scenario)) {
    return stateRequest = new Promise((_, reject) => {
      stateSignal.addEventListener('abort', () => reject(stateSignal.reason), {once: true});
    });
  }
  if (scenario === 'network-error') return stateRequest = Promise.reject(new Error('offline response'));
  const ok = !retired && scenario !== 'state-404';
  return stateRequest = Promise.resolve({
    ok, status: ok ? 200 : 404,
    json: async () => { ++jsonReads; return stateDoc; },
  });
};
globalThis.document = {
  body: {dataset: {vtEarlyRuntime: runtime, vtEarlyNav: navPath, state: statePath}},
  head: {append(link) {
    assert.equal(link.rel, 'modulepreload');
    assert.equal(link.href, runtime + 'site/dashboard.js');
    events.push('stock module preload');
    retired = true;
  }},
  addEventListener() {},
  createElement(tag) {
    if (tag === 'link') return {};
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
const received = await outcome;
const expected = [navPath, stateUrl, 'stock module preload'];
if (scenario !== 'nav-error') expected.push(canonicalUrl);
assert.deepEqual(events.map(event => event.url || event), expected);
assert.equal(globalThis.fetch, nativeFetch);
const startupErrors = {
  'nav-error': /HTTP 404/,
  'module-error': /stock module unavailable/,
  'state-unused': /stock Overview did not read its early state/,
};
if (startupErrors[scenario]) {
  assert.equal(received, null);
  assert.equal(errors.length, 1);
  assert.match(errors[0], startupErrors[scenario]);
  assert.equal(stateSignal.aborted, true);
  await assert.rejects(stateRequest, {name: 'AbortError'});
} else {
  assert.deepEqual(received.bar.nav, {doc: navDoc, url: navPath});
  assert.deepEqual([received.bar.current, received.bar.href, received.bar.inert], ['blackbox', '#{page}', true]);
  assert.equal(received.fetchAfter, nativeFetch);
  assert.equal(received.state, stateRequest);
  assert.deepEqual(events.at(-1).options, {cache: 'no-store'});
  assert.equal(await received.unrelated, 'canonical');
  if (scenario === 'network-error') {
    await assert.rejects(received.state, /offline response/);
  } else {
    const response = await received.state;
    if (scenario === 'state-404') {
      assert.deepEqual([response.ok, response.status, jsonReads], [false, 404, 0]);
    } else {
      assert.deepEqual([response.ok, response.status], [true, 200]);
      assert.deepEqual(await response.json(), stateDoc);
      assert.equal(jsonReads, 1);
    }
  }
  assert.deepEqual(errors, []);
}
"""
        for scenario in ("handoff", "state-404", "network-error", "nav-error", "module-error", "state-unused"):
            with self.subTest(scenario=scenario):
                result = subprocess.run(["node", "--unhandled-rejections=strict", "--input-type=module", "-e", script,
                                         str(bootstrap), runtime.as_uri() + "/", self.early(attempt),
                                         self.early(attempt, "nav.json"), self.early(attempt, "data/state.json"), scenario],
                                        capture_output=True, text=True, timeout=5)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    @unittest.skipUnless(shutil.which("node"), "node is needed to drive the Overview entry")
    def test_completed_bootstrap_escapes_hidden_routes_before_stock_can_render_them(self):
        bootstrap = test_box_dashboard_first.STATIC / "early-overview.js"
        script = """
const {readFileSync} = require('node:fs');
const {runInNewContext} = require('node:vm');
const assert = require('node:assert/strict');
const source = readFileSync(process.argv[1], 'utf8');
const results = [];
const listeners = {};
const origin = 'http://127.0.0.1:1234/box/early_agent/dashboard/?mode=wide';
const location = {hash: '#analysis', href: origin + '&__vt_early=token#analysis',
                  replace: (url) => results.push(url)};
const scope = {URL, AbortController, location, window: {
  addEventListener(type, callback, capture) { assert.equal(capture, true); listeners[type] = callback; },
}, document: {
  body: {dataset: {vtEarlyPending: 'canonical_site', state: 'data/state.json', vtEarlyRuntime: '/runtime/'}},
  head: {append() {}},
  createElement() { return {}; },
}, fetch() { assert.fail('a hidden route must not start Overview'); }};
runInNewContext(source, {...scope});
assert.deepEqual(results, [origin + '#analysis']);
location.hash = '';
location.href = origin + '&__vt_early=token';
scope.document.addEventListener = () => {};
let started = 0;
scope.fetch = () => { ++started; return new Promise(() => {}); };
scope.window.__dash = {errors: []};
runInNewContext(source, {...scope});
assert.equal(started, 2);
location.hash = '#iterations';
location.href = origin + '&__vt_early=token#iterations';
let stopped = false;
listeners.hashchange({stopImmediatePropagation() { stopped = true; }});
assert.equal(stopped, true);
assert.deepEqual(results, [origin + '#analysis', origin + '#iterations']);
"""
        result = subprocess.run(["node", "-e", script, str(bootstrap)], capture_output=True, text=True, timeout=5)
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
