"""An exact first publication can wake the background catalog between broad looks."""

from functools import partial
from hashlib import sha256
import json
import os
from threading import Event, Thread, current_thread
from types import SimpleNamespace
from unittest import mock

from vibetracks.core import box_overview_stage as stage, box_sites, boxes
from vibetracks.views import boxwatch, live, serve

from .test_box_sites import make_package_box
from .test_boxes import git, make_box
from .test_tree_watch import Root, until


class PublicationWakeTest(Root):
    def setUp(self):
        super().setUp()
        self.enterContext(mock.patch.dict(os.environ, {"VT_EXPERIMENT_EARLY_OVERVIEW": "1", stage.COMPLETED_FLAG: "1"}))
        self.folder = make_package_box(self.root, "early_agent", "Early agent")
        self.other = make_box(self.root, "other_agent", "Other agent")
        self.cache = box_sites.root(self.root)
        self.where = box_sites.box_dir(self.cache, self.folder)
        self.where.mkdir(parents=True)
        self.ref = box_sites.head(self.folder)
        manifest, _digest = stage.runtime()
        self.version = manifest["version"]
        self.builder = {"version": self.version, "where": f"vendored @ {manifest['commit'][:7]}", "argv": ["unused"]}
        self.enterContext(mock.patch.object(box_sites, "site_builder", return_value=self.builder))
        self.enterContext(mock.patch.dict(box_sites._PENDING, {
            (str(self.folder), self.ref, self.version): self.cache,
        }))
        tree, _ = boxes.apply(boxes.empty(), "add", {"path": str(self.folder)})
        tree, _ = boxes.apply(tree, "add", {"path": str(self.other)})
        boxes.write(boxes.tree_path(self.root), tree)

    def create_attempt(self):
        attempt = stage.begin(self.where, self.ref, self.version)
        self.addCleanup(stage.retire, attempt)
        return attempt

    def publish(self, attempt, *, completed=False, overrides=None):
        files = {
            "data/state.json": json.dumps({"schema": "bb-state/1", "source": {"ref": attempt.ref}}).encode(),
            "nav.json": (self.folder / "site/nav.json").read_bytes(),
        }
        pending = self.where / f".fixture-{attempt.token}"
        (pending / "data").mkdir(parents=True)
        for name, body in files.items():
            (pending / name).write_bytes(body)
        receipt = {"schema": stage.COMPLETED_SCHEMA if completed else stage.SCHEMA,
                   "ref": attempt.ref, "package": attempt.package, "generation": attempt.output.name,
                   "pending": ["canonical_site" if completed else "ablation_study"],
                   "files": {name: sha256(body).hexdigest() for name, body in files.items()},
                   **(overrides or {})}
        (pending / "overview.json").write_text(json.dumps(receipt), encoding="utf-8")
        pending.rename(attempt.stage)

    def catalog(self, enabled=None, background=True, ready=None):
        flags = self.enterContext(mock.patch.dict(os.environ))
        flag = "VT_EXPERIMENT_OVERVIEW_WAKE"
        if enabled is None:
            flags.pop(flag, None)
        else:
            flags[flag] = str(int(enabled))
        # Let the initial broad look settle, then observe a stage before the next broad look is due.
        watcher = partial(boxwatch.BoxWatch, interval=3)
        with mock.patch.object(boxwatch, "BoxWatch", watcher):
            view = boxwatch.TreeView(self.root, ready=ready)
        if background:
            view.start()
        self.addCleanup(self.close_view, view)
        view.current()
        until(lambda: view.watch.looked == view.watch.gen > 0, timeout=7, what="first full BoxWatch look")
        view.refresh()
        return view

    @staticmethod
    def close_view(view):
        view.close()
        if view.thread.is_alive():
            view.thread.join(timeout=3)
        view.watch.proc.wait(timeout=3)
        view.watch.thread.join(timeout=3)
        view.watch.proc.stdout.close()

    def http_tree(self, view, etag=None):
        served = SimpleNamespace(config=SimpleNamespace(vt_home=self.root), owner=lambda: True,
                                 hosts=lambda: {"localhost:8000"}, tree=lambda: view)
        handler = object.__new__(serve.make_handler(served))
        handler.headers = {"If-None-Match": etag} if etag else {}
        responses = []
        handler._send = lambda code, body, headers, _head: responses.append((code, body, headers))
        try:
            handler._tree(head=False)
        finally:
            served.observations.close()
        return responses[0]

    def test_study_rename_wakes_only_its_folder_and_swaps_before_hint(self):
        self.prove_exact_stage_recomputes(completed=False)

    def test_completed_rename_wakes_only_its_folder_and_swaps_before_hint(self):
        self.prove_exact_stage_recomputes(completed=True)

    def prove_exact_stage_recomputes(self, *, completed):
        ordinary_signature = box_sites.signature(self.folder, self.cache)
        real_signature = box_sites.signature

        def signature(folder, sites):
            # A rename need not affect the stat fields stored by the ordinary facts cache.
            return ordinary_signature if folder == self.folder else real_signature(folder, sites)

        self.enterContext(mock.patch.object(box_sites, "signature", side_effect=signature))
        hub = live.Hub(self.root / "bundle")
        self.addCleanup(hub.close)
        view = self.catalog(ready=hub.tree_ready)
        ready_bodies = []

        def after_swap(rows):
            ready_bodies.append((rows, view.body, view.view["version"]))
            hub.tree_ready(rows)

        view.ready = after_swap
        begin, publish, release = Event(), Event(), Event()
        attempts = []
        finished = []

        def build(argv, _out):
            self.assertIn("--early-overview", argv)
            attempts.append(stage._active(self.where))
            begin.set()
            if publish.wait(timeout=8):
                self.publish(attempts[0], completed=completed)
                release.wait(4)
            return False, "fixture leaves the canonical build unfinished"

        worker = self.enterContext(mock.patch.object(box_sites, "_run_build", side_effect=build))
        builder = Thread(target=lambda: finished.append(box_sites.build(self.folder, self.cache)), daemon=True)
        builder.start()
        try:
            self.assertTrue(begin.wait(2))
            attempt = attempts[0]

            seen, release_read = Event(), Event()
            cached = self.http_tree(view)[2]["ETag"]
            real_facts = boxes.facts
            dirty = []

            def inspect(folder, sites=None, trust=False):
                if not trust:
                    dirty.append((folder, current_thread().name))
                if folder == self.folder and not trust and attempt.stage.is_dir():
                    seen.set()
                    release_read.wait(3)
                return real_facts(folder, sites, trust)

            with mock.patch.object(boxes, "facts", side_effect=inspect):
                publish.set()
                try:
                    self.assertTrue(seen.wait(1), "exact publication must refresh before the next broad look")
                    self.assertEqual(self.http_tree(view, cached)[0], 304, "cached HTTP read does not wait for refresh")
                    self.assertEqual(hub.tree_event(), {"serial": 0, "at": None, "ready": []})
                finally:
                    release_read.set()
                until(lambda: view.track("early_agent").get("site_overview") == attempt.token,
                      timeout=1, what="catalog row with active token")
                validated = box_sites.opening_overview(self.folder, self.cache, token=attempt.token)
                self.assertIsNotNone(validated)
                self.assertEqual(validated.completed, completed)
                self.assertEqual(validated.identity(), attempt)
                self.assertEqual(dirty, [(self.folder, "vt-serve-tree")])
                until(lambda: hub.tree_event()["serial"] == 1, timeout=1, what="first native readiness event")
                self.assertEqual(ready_bodies, [((("early_agent", self.ref, attempt.token),), view.body, view.view["version"])])
                code, served, headers = self.http_tree(view, cached)
                self.assertEqual((code, served), (200, ready_bodies[0][1]))
                self.assertEqual(headers["ETag"], f'"{ready_bodies[0][2]}"')
                track = next(row for row in json.loads(served)["tracks"] if row["id"] == "early_agent")
                self.assertEqual(hub.tree_event()["ready"], [
                    {"id": track["id"], "head": track["site_build"]["head"], "token": track["site_overview"]}])
                view.refresh()
                self.assertEqual(hub.tree_event()["serial"], 1)
                self.assertEqual(hub.event()["version"], 0)
            self.assertEqual(worker.call_count, 1)
        finally:
            publish.set()
            release.set()
            builder.join(timeout=4)
        self.assertEqual(len(finished), 1)

    def test_wrong_retired_replaced_and_invalid_records_do_not_invalidate_facts(self):
        hub = live.Hub(self.root / "bundle")
        self.addCleanup(hub.close)
        view = self.catalog(background=False, ready=hub.tree_ready)
        invalid = self.create_attempt()
        self.publish(invalid, completed=True, overrides={"package": "wrong package"})
        view.refresh()
        self.assertFalse(view.watch._note_overview(str(self.folder), "0" * 40))
        self.assertTrue(view.watch._note_overview(str(self.folder), invalid.token))
        kept = view.view
        self.assertIs(view.refresh()[0], kept)
        self.assertEqual(hub.tree_event()["serial"], 0)

        for replace in (False, True):
            with self.subTest(replace=replace):
                old = self.create_attempt()
                # Put a valid record in the candidate path and queue its notice before changing ownership.
                view.refresh()
                self.assertTrue(view.watch._note_overview(str(self.folder), old.token))
                self.publish(old, completed=True)
                if replace:
                    replacement = self.create_attempt()
                else:
                    stage.retire(old)
                self.assertIs(view.refresh()[0], kept)
                self.assertNotIn("site_overview", view.track("early_agent"))
                self.assertEqual(hub.tree_event(), {"serial": 0, "at": None, "ready": []})
        self.assertFalse(view.watch._note_overview(str(self.folder), old.token))
        self.publish(replacement, completed=True)
        self.assertTrue(view.watch._note_overview(str(self.folder), replacement.token))
        view.refresh()
        self.assertEqual(view.track("early_agent")["site_overview"], replacement.token)
        self.assertEqual(hub.tree_event()["serial"], 1)
        self.assertEqual(hub.tree_event()["ready"], [
            {"id": "early_agent", "head": self.ref, "token": replacement.token}])

    def test_valid_completed_notice_cannot_wake_for_stale_head_other_builder_or_existing_final(self):
        hub = live.Hub(self.root / "bundle")
        self.addCleanup(hub.close)
        view = self.catalog(background=False, ready=hub.tree_ready)
        attempt = self.create_attempt()
        view.refresh()
        self.publish(attempt, completed=True)
        self.assertEqual(stage.ready(self.where, self.ref, self.version).identity(), attempt)

        def reject():
            self.assertTrue(view.watch._note_overview(str(self.folder), attempt.token))
            with mock.patch.object(boxes, "invalidate_facts", wraps=boxes.invalidate_facts) as invalidated:
                view.refresh()
                invalidated.assert_not_called()
            self.assertFalse(view.track("early_agent").get("site_overview"))
            self.assertEqual(hub.tree_event()["serial"], 0)

        with mock.patch.object(box_sites, "head", return_value="a" * 40):
            reject()
        with mock.patch.object(box_sites, "site_builder", return_value={**self.builder, "where": "installed elsewhere"}):
            reject()
        with mock.patch.dict(os.environ, {stage.COMPLETED_FLAG: "0"}):
            reject()
        final = self.where / self.ref
        (final / "dashboard").mkdir(parents=True)
        (final / "index.html").write_text("Landing")
        (final / "dashboard/index.html").write_text("Canonical")
        (final / "blackbox-build.json").write_text(json.dumps({
            "package": f"blackbox-agent {self.version}", "ref": self.ref,
        }))
        reject()

    def test_authored_override_never_registers_an_owned_publication(self):
        override = self.folder / "site/overrides/bb-headliner.js"
        override.parent.mkdir()
        override.write_text("// Authored headliner")
        git(self.folder, "add", "--", str(override))
        git(self.folder, "commit", "-qm", "Authored component")
        ref = box_sites.head(self.folder)
        view = self.catalog(background=False)

        def build(argv, _out):
            self.assertNotIn("--early-overview", argv)
            self.assertIsNone(stage._active(self.where))
            self.assertFalse(view.watch.overviews)
            return False, "fixture uses the ordinary build"

        with mock.patch.object(box_sites, "_run_build", side_effect=build) as worker:
            box_sites.build(self.folder, self.cache, sha=ref)
        worker.assert_called_once()
        self.assertFalse(view.track("early_agent").get("site_overview"))

    def test_opt_out_does_not_arm_exact_records(self):
        view = self.catalog(enabled=False, background=False)
        attempt = self.create_attempt()
        view.refresh()
        self.assertFalse(view.watch._note_overview(str(self.folder), attempt.token))
        self.assertFalse(view.watch.overviews)

    def test_wake_and_browser_hint_can_be_disabled_independently(self):
        wake = "VT_EXPERIMENT_OVERVIEW_WAKE"
        hint = "VT_EXPERIMENT_TREE_READY_HINT"
        for own_wake in (None, "0", "1"):
            for browser_hint in (None, "0"):
                with self.subTest(wake=own_wake, hint=browser_hint), mock.patch.dict(os.environ):
                    for name, value in ((wake, own_wake), (hint, browser_hint)):
                        if value is None:
                            os.environ.pop(name, None)
                        else:
                            os.environ[name] = value
                    served = serve.Served(SimpleNamespace(vt_home=self.root), 0)
                    self.assertEqual(stage.wake_catalog(), own_wake != "0")
                    self.assertEqual(served.tree_ready_hints, browser_hint is None)
                    self.assertEqual(boxwatch.LOOK_S, 1.0)
