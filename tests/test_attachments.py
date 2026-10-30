"""Attachments and the page's writes (PEP 0020): one file in one place, served through the safe ref, and every act route.

Zach, 2026-10-30: "very oftena picture is worth 100% words right." and "deifntily not desireable to have like duplicates
copies of verything...".
"""

from __future__ import annotations

import hashlib
import io
import json
import shutil
import tempfile
import unittest
from pathlib import Path

from vibetracks.core import attachments, schema
from vibetracks.views import refs

from .test_core_records import TwoMachines
from .test_feedback import BUNDLE, FIX
from .test_vt_serve import TOKEN_HEADER, Server

PNG = b"\x89PNG\r\n\x1a\n" + b"one picture"
OTHER = b"\xff\xd8\xff\xe0" + b"another picture"
WEBM = b"\x1a\x45\xdf\xa3" + b"a video"
SVG = b'<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>'
NAME = hashlib.sha256(PNG).hexdigest()[:32] + ".png"


class StoreTest(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path(tempfile.mkdtemp(prefix="vt-att-"))
        self.addCleanup(shutil.rmtree, self.root, True)

    def test_the_same_bytes_are_one_file(self) -> None:
        first = attachments.store(self.root, io.BytesIO(PNG))
        second = attachments.store(self.root, io.BytesIO(PNG))
        self.assertEqual(first, (NAME, len(PNG)))
        self.assertEqual(second, first)
        self.assertEqual([p.name for p in (self.root / "attachments").iterdir()], [NAME], "and no temp file left behind")

    def test_the_type_is_the_bytes_never_a_claimed_name(self) -> None:
        cases = {PNG: "png", OTHER: "jpg", b"GIF89a" + b"x": "gif", b"RIFF\0\0\0\0WEBPVP8 ": "webp",
                 b"\0\0\0\x18ftypmp42": "mp4", WEBM: "webm"}
        for data, ext in cases.items():
            with self.subTest(ext):
                self.assertTrue(attachments.store(self.root, io.BytesIO(data))[0].endswith(f".{ext}"))

    def test_anything_else_is_refused_and_nothing_stays(self) -> None:
        for data in (SVG, b"<html>", b"#!/bin/sh\n", b""):
            with self.subTest(data):
                with self.assertRaises(attachments.Refused):
                    attachments.store(self.root, io.BytesIO(data))
        self.assertEqual(list((self.root / "attachments").iterdir()), [])

    def test_too_large(self) -> None:
        with self.assertRaises(attachments.Refused):
            attachments.store(self.root, io.BytesIO(PNG), limit=4)

    def test_located_here_then_in_a_peers_copy_then_missing(self) -> None:
        peer = "b55e9683-7854-4121-a56a-9bae7c3ab1da"
        self.assertEqual(attachments.view("s", self.root, NAME), {"name": NAME, "kind": "image", "missing": True})
        copy = self.root / "hosts" / peer / "attachments"
        copy.mkdir(parents=True)
        (copy / NAME).write_bytes(PNG)
        self.assertEqual(attachments.view("s", self.root, NAME)["ref"], f"f/s/{peer}/attachments/{NAME}")
        attachments.store(self.root, io.BytesIO(PNG))
        self.assertEqual(attachments.view("s", self.root, NAME)["ref"], f"f/s/self/attachments/{NAME}")


class Routes(unittest.TestCase):
    """vt serve over the feedback fixture's bundle, on a copy of its space."""

    def setUp(self) -> None:
        self.base = Path(tempfile.mkdtemp(prefix="vt-attach-")).resolve()
        self.addCleanup(shutil.rmtree, self.base, True)
        self.space = self.base / "demo"
        shutil.copytree(FIX / "spaces" / "demo", self.space)
        self.server = Server(self.base, capabilities={"edit": True, "open_links": True}, spaces=[f"demo={self.space}"])
        self.addCleanup(self.server.close)
        for name in ("state.json", "bundle.json"):
            data = (BUNDLE / name).read_text(encoding="utf-8")
            if name == "bundle.json":
                doc = json.loads(data)
                doc["capabilities"] = {"edit": True, "open_links": True}
                data = json.dumps(doc)
            (self.server.bundle / name).write_text(data, encoding="utf-8")
        shutil.rmtree(self.server.bundle / "tracks")
        shutil.copytree(BUNDLE / "tracks", self.server.bundle / "tracks")

    def attach(self, body: bytes, track: str = "t-shop", token: str = "ok", origin: str = "ok"):
        headers = {"Content-Type": "image/png"}
        if token == "ok":
            headers[TOKEN_HEADER] = self.server.served.token
        if origin == "ok":
            headers["Origin"] = f"http://127.0.0.1:{self.server.port}"
        status, _, raw = self.server.request("POST", f"/act/attach?track={track}", body, headers)
        return status, json.loads(raw or b"{}")

    def test_a_file_is_stored_once_and_served_by_its_ref(self) -> None:
        status, body = self.attach(PNG)
        self.assertEqual((status, body["name"], body["kind"]), (201, NAME, "image"))
        self.assertEqual(self.attach(PNG)[1]["name"], NAME)
        self.assertEqual(len(list((self.space / "attachments").glob(NAME))), 1)
        status, headers, raw = self.server.request("GET", "/" + body["ref"])
        self.assertEqual((status, headers["content-type"], raw), (200, "image/png", PNG))
        self.assertEqual(headers["x-content-type-options"], "nosniff")

    def test_refused(self) -> None:
        self.assertEqual(self.attach(SVG)[0], 415)
        self.assertEqual(self.attach(b"")[0], 415)
        self.assertEqual(self.attach(PNG, track="nope")[0], 404)
        self.assertEqual(self.attach(PNG, token="no")[0], 403)
        self.assertEqual(self.attach(PNG, origin="no")[0], 403)
        self.assertFalse(list((self.space / "attachments").glob("*.svg")))

    def test_the_ref_is_the_safe_one_a_path_never_leaves_the_folder(self) -> None:
        config = self.server.config
        with self.assertRaises(refs.Refused):
            refs.space_file(config, "demo/self/attachments/..%2F..%2Fspace.yaml")

    def test_act_feedback_takes_boxes_of_names(self) -> None:
        status, body = self.server.act("feedback", {"track": "t-shop", "observed_media": [NAME]})
        self.assertEqual(status, 202, body)
        line = self.server.spooled()[-1]
        self.assertEqual((line["observed_media"], "polarity" in line), ([NAME], False), "no polarity: absent is negative")
        self.assertEqual(schema.validator("vt-record-1").errors(line), [])
        status, _ = self.server.act("feedback", {"track": "t-shop", "observed_media": ["../../etc/passwd"]})
        self.assertEqual(status, 400)
        status, said = self.server.act("feedback", {"track": "t-shop", "observed": " ", "desired": ""})
        self.assertEqual((status, "both boxes empty" in said["error"]), (400, True))
        status, _ = self.server.act("feedback", {"track": "t-shop", "id": "fb-0000a007", "observed_media": []})
        self.assertEqual(status, 400, "that would leave the row saying nothing")

    def test_a_withdrawn_row_comes_back(self) -> None:
        status, body = self.server.act("feedback", {"track": "t-shop", "id": "fb-0000a004", "withdrawn": False})
        self.assertEqual(status, 202, body)
        self.assertIs(self.server.spooled()[-1]["withdrawn"], False)

    def test_act_relation(self) -> None:
        status, body = self.server.act("relation", {"track": "t-shop", "kind": "repeat", "a": "fb-0000a003", "b": "fb-0000a001"})
        self.assertEqual(status, 202, body)
        line = self.server.spooled()[-1]
        self.assertEqual((line["type"], line["kind"], line["a"], line["b"]), ("relation", "repeat", "fb-0000a003", "fb-0000a001"))
        self.assertEqual(schema.validator("vt-record-1").errors(line), [])
        self.assertEqual(self.server.act("relation", {"track": "t-shop", "kind": "repeat", "a": "fb-0000a003", "b": "nope"})[0], 404)
        self.assertEqual(self.server.act("relation", {"track": "t-shop", "kind": "same", "a": "fb-0000a003", "b": "fb-0000a001"})[0], 400)
        self.assertEqual(self.server.act("relation", {"track": "t-shop", "kind": "repeat", "a": "fb-0000a001", "b": "fb-0000a001"})[0], 400)

    def test_a_row_moves_to_another_track_with_its_words_and_its_date(self) -> None:
        state = json.loads((self.server.bundle / "state.json").read_text(encoding="utf-8"))
        state["tracks"].append({**state["tracks"][0], "id": "t-other"})
        (self.server.bundle / "state.json").write_text(json.dumps(state), encoding="utf-8")
        status, body = self.server.act("feedback", {"track": "t-shop", "id": "fb-0000a002", "to": "t-other"})
        self.assertEqual(status, 202, body)
        lines = {line["track"]: line for line in self.server.spooled()}
        self.assertEqual((lines["t-other"]["observed"], lines["t-other"]["moved_from"], lines["t-other"]["said_at"]),
                         ("The receipt email arrives within seconds.", "t-shop", "2026-10-09T13:00:00Z"))
        self.assertEqual((lines["t-shop"]["withdrawn"], lines["t-shop"]["moved_to"]), (True, "t-other"))
        for line in lines.values():
            self.assertEqual(schema.validator("vt-record-1").errors(line), [])
        self.assertEqual(self.server.act("feedback", {"track": "t-shop", "id": "fb-0000a002", "to": "t-shop"})[0], 400)
        self.assertEqual(self.server.act("feedback", {"track": "t-shop", "id": "fb-0000a002", "to": "nope"})[0], 404)
        self.assertEqual(self.server.act("feedback", {"track": "t-shop", "id": "checkout:one-click-pay", "to": "t-other"})[0], 404)

    def test_the_sign_of_a_producers_row_with_a_title_alone(self) -> None:
        status, body = self.server.act("feedback", {"track": "t-shop", "id": "cart:total-rounds-down", "polarity": "positive"})
        self.assertEqual(status, 202, body)
        self.assertEqual(self.server.spooled()[-1]["kind"], "override")

    def test_act_feedback_a_producers_row_can_hold_media(self) -> None:
        status, body = self.server.act("feedback", {"track": "t-shop", "id": "onboarding:too-many-steps", "desired_media": [NAME]})
        self.assertEqual(status, 202, body)
        line = self.server.spooled()[-1]
        self.assertEqual(line["kind"], "override")
        self.assertEqual(schema.validator("vt-record-1").errors(line), [])


class EndToEnd(TwoMachines):
    def test_the_cli_attaches_and_the_same_file_in_two_rows_is_one(self) -> None:
        image = self.base / "shot.png"
        image.write_bytes(PNG)
        first = self.ws.json("feedback", "arm", "add", "--observed-media", str(image))
        second = self.ws.json("feedback", "arm", "add", "--observed", "Words too.", "--desired-media", str(image))
        self.assertEqual((first["observed_media"], second["desired_media"]), ([NAME], [NAME]))
        self.assertEqual([p.name for p in (self.work / "attachments").iterdir()], [NAME])
        cleared = self.ws.json("feedback", "arm", "edit", second["target"]["id"], "--desired-media", "")
        self.assertEqual(cleared["desired_media"], [])
        self.assertEqual(self.ws.vt("feedback", "arm", "add", "--observed-media", str(self.base / "nope.png")).returncode, 1)
        self.ws.ok("tick")
        check = self.ws.vt("check", "--strict", str(self.work))
        self.assertEqual(check.returncode, 0, check.stdout)
        doc = json.loads((self.ws.home / ".vibetracks" / "bundle" / "state.json").read_text(encoding="utf-8"))
        rows = {x["id"]: x for x in doc["issues"]["items"]}
        self.assertEqual(rows[first["target"]["id"]]["observed_media"][0]["ref"], f"f/work/self/attachments/{NAME}")
        self.assertEqual(rows[first["target"]["id"]]["title"], "An attachment")

    def test_a_peers_row_shows_its_picture_when_its_file_arrives(self) -> None:
        image = self.base / "shot.png"
        image.write_bytes(PNG)
        self.ws.ok("feedback", "arm", "add", "--observed-media", str(image))
        self.ws.ok("tick")
        self.sync()
        self.laptop.ok("tick")
        doc = json.loads((self.laptop.home / ".vibetracks" / "bundle" / "state.json").read_text(encoding="utf-8"))
        media = doc["issues"]["items"][0]["observed_media"][0]
        self.assertTrue(media.get("missing"), "the row arrived, its file not yet: said, never a broken image")
        copy = self.lap_work / "hosts" / self.ws.host / "attachments"
        copy.mkdir(parents=True)
        shutil.copy2(self.work / "attachments" / NAME, copy / NAME)
        self.laptop.ok("tick")
        doc = json.loads((self.laptop.home / ".vibetracks" / "bundle" / "state.json").read_text(encoding="utf-8"))
        self.assertEqual(doc["issues"]["items"][0]["observed_media"][0]["ref"], f"f/work/{self.ws.host}/attachments/{NAME}")


if __name__ == "__main__":
    unittest.main()
