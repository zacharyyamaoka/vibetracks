"""One concept, a track (PEP 0011 §14, 2026-10-25). Zach, verbatim: "Right now we have this concept of Projects. Let the
BAM robotics page looks different from the other tracks. Please get rid of that. for me lets just have one concept.
that of a track. tracks can have children tracks. that is all that is needed to know."

    python3 -m pytest -q tests/test_tracks_only.py          (from the repo root)

- **No project wording in the app.** The page's own files (``vibetracks/home/static``, what ``vt serve`` serves) and
  ``vt --help`` with every ``vt <command> --help`` never say "project", in any case or inside a longer word. Code
  comments are allowed (a deprecation note, the history behind a WHY): the files are read with their comments blanked.
  The vendored libraries (``static/vendor/``) are third-party code shipped as published, not this app's words.
- **vt state writes no project.** Memory flows down the tree: a track's file holds the memory of every track above it,
  top-level first, each entry naming the track it is filed on (``scope: ancestor``), then its own (``scope: track``).
  The deprecated ``scope: project`` is never written.
- **Old files still read.** A note's deprecated ``vibe-project`` is read as its parent (by id or title), with a
  problem line, never a refusal; an old bundle's ``scope: project`` still renders in ``vt brief``.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from vibetracks import cli
from vibetracks.core import brief, records, rules, schema, state

REPO = Path(__file__).resolve().parents[1]
STATIC = REPO / "vibetracks" / "home" / "static"
FIXTURES = REPO / "fixtures"
CONTEXT = json.loads((FIXTURES / "expected" / "context.json").read_text(encoding="utf-8"))
#: "project" in any case, alone or inside a longer name (newproject, projectOf, data-project-id, is_project); never
#: the other words that start with it (a roadmap projector, a projection, data projected), which name other things
WORD = re.compile(r"project(?!or|ion|ed\b|ing)", re.I)
#: The one line of the page's code that may name the old word: the constant old links are read with (core.js rewrites
#: a "#/project/<id>" link written before Oct 25 to "#/track/<id>", and Review's old one-tree key to "top"). Deprecated,
#: never written or shown; pinned by its exact text, so a second use anywhere fails.
OLD_LINKS = {"vibetracks/home/static/core.js": ["const OLD_WORD = 'project';"]}
#: what a regex literal may follow (anything else before a "/" is a division)
REGEX_AFTER = set("(,=:[!&|?{};+-*%<>~^")
REGEX_WORDS = {"return", "typeof", "case", "in", "of", "delete", "void", "throw", "new", "else", "do", "yield", "await"}


# ---------------------------------------------------------------- reading code with its comments blanked


def _skip_string(text: str, i: int) -> int:
    """The index after the quoted string that opens at ``i`` (an unterminated one ends at its line)."""

    quote, j, n = text[i], i + 1, len(text)
    while j < n and text[j] != quote and text[j] != "\n":
        j += 2 if text[j] == "\\" else 1
    return min(j + 1, n)


def _skip_template(text: str, i: int) -> int:
    """The index after the template literal that opens at ``i``, its ``${…}`` expressions included."""

    j, n = i + 1, len(text)
    while j < n:
        ch = text[j]
        if ch == "\\":
            j += 2
        elif ch == "`":
            return j + 1
        elif ch == "$" and text[j + 1:j + 2] == "{":
            depth, j = 1, j + 2
            while j < n and depth:
                ch = text[j]
                if ch in "'\"":
                    j = _skip_string(text, j)
                    continue
                if ch == "`":
                    j = _skip_template(text, j)
                    continue
                depth += 1 if ch == "{" else -1 if ch == "}" else 0
                j += 1
        else:
            j += 1
    return n


def _blank(text: str) -> str:
    """Spaces for every character but a newline: a blanked comment keeps every other line where it was."""

    return "".join("\n" if ch == "\n" else " " for ch in text)


def strip_js(text: str) -> str:
    """JavaScript with its // and /* */ comments blanked; strings, template and regex literals kept as they are."""

    out, i, n = [], 0, len(text)
    prev, word = "", ""
    while i < n:
        ch, nxt = text[i], text[i + 1:i + 2]
        if ch == "/" and nxt == "/":
            j = text.find("\n", i)
            j = n if j < 0 else j
            out.append(_blank(text[i:j]))
            i = j
            continue
        if ch == "/" and nxt == "*":
            j = text.find("*/", i + 2)
            j = n if j < 0 else j + 2
            out.append(_blank(text[i:j]))
            i = j
            continue
        if ch in "'\"`":
            j = _skip_template(text, i) if ch == "`" else _skip_string(text, i)
            out.append(text[i:j])
            prev, word, i = ch, "", j
            continue
        if ch == "/" and (prev in REGEX_AFTER or prev == "" or word in REGEX_WORDS):
            j, in_class = i + 1, False
            while j < n and text[j] != "\n" and (in_class or text[j] != "/"):
                if text[j] == "\\":
                    j += 1
                elif text[j] == "[":
                    in_class = True
                elif text[j] == "]":
                    in_class = False
                j += 1
            j += 1
            while j < n and text[j].isalpha():
                j += 1
            out.append(text[i:j])
            prev, word, i = "/", "", j
            continue
        out.append(ch)
        if ch.isalnum() or ch in "_$":
            word = word + ch if (prev.isalnum() or prev in "_$") else ch
        elif not ch.isspace():
            word = ""
        if not ch.isspace():
            prev = ch
        i += 1
    return "".join(out)


def strip_css(text: str) -> str:
    return re.sub(r"/\*.*?\*/", lambda m: _blank(m.group(0)), text, flags=re.S)


def strip_html(text: str) -> str:
    return re.sub(r"<!--.*?-->", lambda m: _blank(m.group(0)), text, flags=re.S)


def code_of(path: Path) -> str:
    text = path.read_text(encoding="utf-8")
    return {".js": strip_js, ".mjs": strip_js, ".css": strip_css, ".html": strip_html}.get(path.suffix, lambda t: t)(text)


def hits(text: str) -> list[tuple[int, str]]:
    """(line number, the line) for every "project" left in ``text``."""

    return [(text.count("\n", 0, m.start()) + 1, text.splitlines()[text.count("\n", 0, m.start())].strip()[:140])
            for m in WORD.finditer(text)]


class CommentStripperTest(unittest.TestCase):
    """The ruler can fail: a project in code is found, the same word in a comment is not, and a URL or a regex literal
    is never taken for a comment."""

    def test_code_is_kept_and_comments_are_blanked(self) -> None:
        js = ("const a = 'https://x.dev/project'; // a project in a comment\n"
              "/* a project\n   in a block */ const b = /[\"']project/g.test(s) ? `${x ? 'y' : `z${'project'}`}` : 1;\n"
              "const c = n / 2 / project;\n")
        # line 1: a URL in a string; line 3: a regex literal and a nested template (the block comment ends on line 3);
        # line 4: a name after a division
        self.assertEqual([line for line, _ in hits(strip_js(js))], [1, 3, 3, 4])
        self.assertEqual(strip_js(js).count("\n"), js.count("\n"))
        self.assertEqual(hits(strip_css("/* a project */ .a { color: red; }\n.project { }")), [(2, ".project { }")])
        self.assertEqual(hits(strip_html("<!-- project -->\n<b>project</b>")), [(2, "<b>project</b>")])
        # the word inside any name is found; the other words that start with it are not
        self.assertEqual(len(hits("vt-side-newproject projectOf is_project Projects project's")), 5)
        self.assertEqual(hits("a roadmap projector, a projection, data projected"), [])


# ---------------------------------------------------------------- 1. the wording


class AppWordingTest(unittest.TestCase):
    def test_the_page_never_says_project_outside_a_comment(self) -> None:
        """Every file vt serve serves from the page's folder (the vendored libraries aside: third-party code)."""

        files = [p for p in sorted(STATIC.rglob("*")) if p.is_file() and "vendor" not in p.relative_to(STATIC).parts
                 and p.suffix in (".js", ".css", ".html", ".json", ".svg", ".md", ".txt")]
        self.assertGreater(len(files), 25)
        found = {str(p.relative_to(REPO)): hits(code_of(p)) for p in files}
        pinned = {k: [h for h in v if h[1] in OLD_LINKS.get(k, [])] for k, v in found.items()}
        self.assertEqual({k: [h for h in v if h not in pinned[k]] for k, v in found.items() if v and v != pinned[k]}, {})
        # the pinned line is there exactly once: old links are still read, by that one constant
        self.assertEqual({k: [h[1] for h in v] for k, v in pinned.items() if v}, OLD_LINKS)
        self.assertFalse((STATIC / "project.js").exists(), "the project page's file is gone")

    def test_the_cli_help_never_says_project(self) -> None:
        """`vt --help` and every `vt <command> --help` (and `vt spec <sub> --help`), run as a person would."""

        verbs = sorted({*cli.CORE_VERBS, "serve", "init", "new", "spec"})
        self.assertIn("remember", verbs)
        with tempfile.TemporaryDirectory() as raw:
            env = {k: v for k, v in os.environ.items() if not k.startswith(("VT_", "VIBETRACKS_"))}
            env.update({"HOME": raw, "VT_HOME": str(Path(raw) / ".vibetracks"), "PYTHONPATH": str(REPO),
                        "PYTHONDONTWRITEBYTECODE": "1", "USERPROFILE": raw})

            def helps(*argv: str) -> str:
                done = subprocess.run([sys.executable, "-c", "import sys; from vibetracks.cli import vt_main; "
                                       "sys.argv[0] = 'vt'; vt_main()", *argv], env=env, cwd=raw, capture_output=True,
                                      text=True, timeout=60)
                self.assertEqual(done.returncode, 0, f"vt {' '.join(argv)}: {done.stderr[-400:]}")
                self.assertTrue(done.stdout.strip(), f"vt {' '.join(argv)} printed no help")
                return done.stdout

            texts = {"vt --help": helps("--help")}
            for verb in verbs:
                texts[f"vt {verb} --help"] = helps(verb, "--help")
            for sub in re.findall(r"\{([a-z,-]+)\}", texts["vt spec --help"])[:1]:
                for name in sub.split(","):
                    texts[f"vt spec {name} --help"] = helps("spec", name, "--help")
        self.assertGreaterEqual(len(texts), len(verbs) + 1)
        self.assertEqual({k: hits(v) for k, v in texts.items() if hits(v)}, {})


# ---------------------------------------------------------------- 2. vt state writes no project


def context(root: Path) -> state.Context:
    spaces = [state.Space(name, root / value["path"], value["writer"]) for name, value in sorted(CONTEXT["spaces"].items())]
    return state.Context(now=rules.parse_ts(CONTEXT["now"]), host=CONTEXT["host"], host_name=CONTEXT["host_name"],
                         person=CONTEXT["person"], vt=CONTEXT["vt"], home=CONTEXT["home_space"], spaces=spaces,
                         hosts=CONTEXT["hosts"])


def keys_of(value) -> set[str]:
    if isinstance(value, dict):
        return set(value) | {k for v in value.values() for k in keys_of(v)}
    if isinstance(value, list):
        return {k for v in value for k in keys_of(v)}
    return set()


class Scratch(unittest.TestCase):
    """A writable copy of fixtures/spaces (the golden is never touched)."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        shutil.copytree(FIXTURES / "spaces", self.root / "spaces")
        self.records = self.root / "spaces" / "work" / "records" / CONTEXT["host"] / "2026-10-09.jsonl"

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def remember(self, track: str, text: str, ts: str) -> None:
        line = {"schema": "vt-record/1", "id": f"rec-{abs(hash(text)) % 10**8:08d}-x", "ts": ts, "host": CONTEXT["host"],
                "type": "memory", "track": track, "by": {"person": CONTEXT["person"], "via": "cli"}, "kind": "convention",
                "text": text}
        self.assertFalse(schema.validator("vt-record-1").errors(line))
        with self.records.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(line) + "\n")

    def compute(self) -> dict:
        return state.compute(context(self.root))


class StateTest(Scratch):
    def test_no_project_scope_or_key_is_written(self) -> None:
        result = self.compute()
        for tid, doc in result["tracks"].items():
            self.assertNotIn("project", {m["scope"] for m in doc["memory"]}, tid)
            for m in doc["memory"]:
                self.assertEqual(m["scope"], "track" if m["track"] == tid else "ancestor", (tid, m))
        every = keys_of(result["bundle"]) | keys_of(result["state"]) | {k for d in result["tracks"].values() for k in keys_of(d)}
        self.assertFalse({k for k in every if WORD.search(k)}, "no field is named after a project")

    def test_memory_flows_down_from_every_track_above(self) -> None:
        """t-waiting sits under t-subagent under t-busy under fixture-robotics: a rule on t-busy (not top-level) reaches
        t-subagent and t-waiting, after the top-level track's, before their own; it never reaches t-busy's parent."""

        self.remember("t-busy", "Busy rules apply to every sub-track", "2026-10-09T18:30:00Z")
        self.remember("t-waiting", "A rule of its own", "2026-10-09T18:31:00Z")
        tracks = self.compute()["tracks"]
        waiting = [(m["scope"], m["track"], m["text"]) for m in tracks["t-waiting"]["memory"]]
        self.assertEqual(waiting, [("ancestor", "fixture-robotics", "Fixture tracks never point at real loop data"),
                                   ("ancestor", "t-busy", "Busy rules apply to every sub-track"),
                                   ("track", "t-waiting", "A rule of its own")])
        self.assertIn(("ancestor", "t-busy"), {(m["scope"], m["track"]) for m in tracks["t-subagent"]["memory"]})
        self.assertNotIn("t-busy", {m["track"] for m in tracks["fixture-robotics"]["memory"]})
        self.assertNotIn("t-busy", {m["track"] for m in tracks["t-claim"]["memory"]}, "a sibling never inherits it")

    def test_an_old_notes_vibe_project_reads_as_its_parent(self) -> None:
        """A note written before PEP 0011 named its project by title: it loads as a sub-track of the track with that
        title, and says so in its problems; a vibe-parent beside it wins."""

        note = self.root / "spaces" / "work" / "tracks" / "t-stale.md"
        text = note.read_text(encoding="utf-8")
        self.assertIn("vibe-parent: fixture-robotics", text)
        note.write_text(text.replace("vibe-parent: fixture-robotics", "vibe-project: Fixture Robotics"), encoding="utf-8")
        result = self.compute()
        summary = next(t for t in result["state"]["tracks"] if t["id"] == "t-stale")
        self.assertEqual(summary["parent"], "fixture-robotics")
        self.assertIn("t-stale", next(t for t in result["state"]["tracks"] if t["id"] == "fixture-robotics")["children"])
        said = [p["what"] for p in result["tracks"]["t-stale"]["problems"]]
        self.assertTrue(any("read as vibe-parent: fixture-robotics" in w for w in said), said)
        # beside a vibe-parent, the deprecated key is ignored and said so
        note.write_text(text.replace("vibe-parent: fixture-robotics", "vibe-parent: fixture-robotics\nvibe-project: t-busy"),
                        encoding="utf-8")
        result = self.compute()
        self.assertEqual(next(t for t in result["state"]["tracks"] if t["id"] == "t-stale")["parent"], "fixture-robotics")
        self.assertTrue(any("deprecated and ignored" in p["what"] for p in result["tracks"]["t-stale"]["problems"]))


class OldBundleTest(unittest.TestCase):
    def test_an_old_bundles_project_scope_still_renders_in_the_brief(self) -> None:
        doc = json.loads((FIXTURES / "expected" / "bundle" / "tracks" / "t-claim.json").read_text(encoding="utf-8"))
        for m in doc["memory"]:
            m["scope"] = "project" if m["scope"] == "ancestor" else m["scope"]
            m.pop("track", None)
        self.assertFalse(schema.validator("vt-state-track-1", "read").errors(doc), "an old file still reads")
        self.assertTrue(schema.validator("vt-state-track-1", "read").deprecations(doc), "and its old form is named")
        text, _ = brief.render(doc, computed={"at": CONTEXT["now"], "on": "ws", "source": "read"}, note={}, owner="o")
        road = text.split("## 4.")[1].split("## 5.")[0]
        self.assertIn("[from the top-level track · convention] Fixture tracks never point", road)
        self.assertIn("[track · decision] The success floor reads success_rate at 55 %", road)

    def test_a_new_note_never_carries_vibe_project(self) -> None:
        text = records.note_text("arm", "Arm", parent="robot")
        self.assertNotIn("vibe-project", text)
        with_old = text.replace("vibe-parent: robot", "vibe-project: Robot")
        problems = records.check_note(with_old, "arm", _NoSpace(), {}, None)
        self.assertTrue(any("vibe-project is deprecated" in p for p in problems), problems)


class _NoSpace:
    """What check_note reads of a space: its name and where its notes would be (nowhere here)."""

    name = "work"

    @staticmethod
    def writer_root(_host):
        return Path(tempfile.gettempdir()) / "vt-tracks-only-no-such-space"


if __name__ == "__main__":
    unittest.main()
