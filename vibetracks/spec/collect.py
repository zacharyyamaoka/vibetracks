"""Read the ``proves`` links that live outside Python test methods, each with its check's purpose (docs/peps/0007).

- **Storybook**: the stock story ``parameters`` carry the link and its purpose, on the default export (every story in
  the file) or on one story; the stock ``tags`` may name the feature too, for Storybook's own filtering:

      export const Problems = {
        tags: ['proves:VT-024'],
        parameters: { proves: { 'VT-024': 'A refused vibe-parent is named in a banner with the note to fix' } },
      };

  A regression check (a story that guards a reported bug) gives the entry as an object beside the string form:

      parameters: { proves: { 'VT-012': { purpose: '...', bug: 'Renaming of project is glitching out',
                                          reported: '2026-10-16', source: 'chat' } } },

  ``bug`` requires ``reported`` (YYYY-MM-DD) and ``source``; a mark without them raises ValueError.

  A ``proves:VT-0xx`` tag with no ``parameters.proves`` entry links the story without a purpose (a gap the tree
  shows). Read from the story file's text: a story file imports the page's browser code, so it cannot be imported
  here, and both are plain literals by convention.
- **Browser harnesses** (``tests/browser/*.py``): a module-level ``PROVES`` literal, read with ``ast`` (never
  imported, so reading it runs nothing). A harness check's name is already a sentence about what it measured, so it
  is the purpose:

      PROVES = {"VT-018": ["keys 1-4", "Rows column"],    # checks whose name contains one of these
                "VT-009": []}                              # every check in this file
"""

from __future__ import annotations

import ast
import re
from pathlib import Path
from typing import Any

from .marks import FEATURE_ID, bug_record

TAG = re.compile(r"""['"]proves:([A-Z][A-Z0-9]*-\d+)['"]""")
TAGS = re.compile(r"\btags\s*:\s*\[([^\]]*)\]")
PROVES_PARAM = re.compile(r"\bproves\s*:\s*\{")
KEY = re.compile(r"""(['"])([A-Z][A-Z0-9]*-\d+)\1\s*:\s*""")
QUOTED = re.compile(r"""(['"`])((?:\\.|(?!\1)[^\\])*)\1""", re.S)
FIELD = re.compile(r"""\b(purpose|bug|reported|source)\s*:\s*(['"`])((?:\\.|(?!\2)[^\\])*)\2""", re.S)
EXPORT = re.compile(r"^export\s+const\s+([A-Za-z_$][\w$]*)\s*(?::[^=]+)?=", re.M)
DEFAULT = re.compile(r"^export\s+default\b", re.M)
NAME = re.compile(r"""\bname\s*:\s*(['"])((?:\\.|(?!\1).)*)\1""")


def story_name(export: str) -> str:
    """Storybook's ``storyNameFromExport`` (lodash startCase): ``NotMeasured`` -> ``Not Measured``."""

    words = re.findall(r"[A-Z]{2,}(?=[A-Z][a-z]|\d|\b)|[A-Z]?[a-z]+|[A-Z]+|\d+", export.replace("_", " "))
    return " ".join(word[:1].upper() + word[1:] for word in words)


def _unescape(text: str) -> str:
    return re.sub(r"\\(.)", r"\1", text)


def _close(text: str, opening: int) -> int:
    """The index of the ``}`` that closes the ``{`` at ``opening`` (skipping quoted strings); len(text) when unclosed."""

    depth, quote, index = 0, None, opening
    while index < len(text):
        char = text[index]
        if quote:
            if char == "\\":
                index += 1
            elif char == quote:
                quote = None
        elif char in "'\"`":
            quote = char
        elif char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                return index
        index += 1
    return len(text)


def _links(block: str) -> list[list[Any]]:
    """``[[feature, purpose or None], ...]`` named by a block's ``parameters.proves`` and ``tags``; a regression check's
    entry is ``[feature, purpose, {bug, reported, source}]``."""

    out: dict[str, list[Any]] = {}
    for opening in PROVES_PARAM.finditer(block):
        end = _close(block, opening.end() - 1)
        body = block[opening.end():end]
        at = 0
        while True:
            key = KEY.search(body, at)
            if key is None:
                break
            feature, rest = key.group(2), key.end()
            purpose, bug = None, None
            if body[rest:rest + 1] == "{":
                stop = _close(body, rest)
                fields = {m.group(1): " ".join(_unescape(m.group(3)).split()) for m in FIELD.finditer(body[rest + 1:stop])}
                purpose = fields.get("purpose") or None
                bug = bug_record(fields.get("bug"), fields.get("reported"), fields.get("source"), f"proves {feature}")
                at = stop + 1
            else:
                quoted = QUOTED.match(body, rest)
                if quoted is None:
                    at = rest
                    continue
                purpose = " ".join(_unescape(quoted.group(2)).split()) or None
                at = quoted.end()
            held = out.get(feature)
            out[feature] = [feature, purpose or (held[1] if held else None)] + ([bug] if bug else held[2:] if held else [])
    for found in TAGS.finditer(block):
        for feature in TAG.findall(found.group(1)):
            out.setdefault(feature, [feature, None])
    return list(out.values())


def story_marks(text: str) -> dict[str, Any]:
    """``{"file": [[feature, purpose]], "stories": {export: {"name", "line", "features"}}}`` of a story file's text."""

    exports = list(EXPORT.finditer(text))
    default = DEFAULT.search(text)
    stories: dict[str, dict[str, Any]] = {}
    file_links: list[list[Any]] = []
    if default:
        nxt = min([m.start() for m in exports if m.start() > default.start()] + [len(text)])
        file_links = _links(text[default.start():nxt])
    for index, match in enumerate(exports):
        end = exports[index + 1].start() if index + 1 < len(exports) else len(text)
        if default and match.start() < default.start() < end:
            end = default.start()
        block = text[match.start():end]
        named = NAME.search(block)
        # WHY only a name before the first nested brace: `name:` inside args (a fixture's name) is not the story's
        head = block.split("{", 2)
        story_level = "{".join(head[:2]) if len(head) > 2 else block
        mine = _links(block)
        merged = {link[0]: link for link in file_links}
        for link in mine:
            held = merged.get(link[0])
            merged[link[0]] = [link[0], link[1] or (held[1] if held else None)] + (link[2:] or (held[2:] if held else []))
        stories[match.group(1)] = {
            "name": named.group(2) if named and named.start() < len(story_level) else story_name(match.group(1)),
            "line": text.count("\n", 0, match.start()) + 1,
            "features": list(merged.values()),
        }
    return {"file": file_links, "stories": stories}


def harness_marks(path: Path) -> list[tuple[str, tuple[str, ...]]]:
    """``[(feature, name substrings or ())]`` from a harness's module-level ``PROVES`` ([] when absent)."""

    try:
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    except (OSError, SyntaxError, UnicodeDecodeError):
        return []
    value = None
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "PROVES" for t in node.targets):
            value = node.value
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name) and node.target.id == "PROVES":
            value = node.value
    if value is None:
        return []
    try:
        raw = ast.literal_eval(value)
    except ValueError as error:
        raise ValueError(f"{path}: PROVES must be a literal ({error})") from error
    out: list[tuple[str, tuple[str, ...]]] = []
    entries = raw.items() if isinstance(raw, dict) else ((feature, ()) for feature in raw or [])
    for feature, match in entries:
        if not isinstance(feature, str) or not FEATURE_ID.match(feature):
            raise ValueError(f"{path}: PROVES names {feature!r}, not a feature id like 'VT-024'")
        parts = (match,) if isinstance(match, str) else tuple(str(part) for part in match or ())
        out.append((feature, parts))
    return out


def harness_features(marks: list[tuple[str, tuple[str, ...]]], name: str) -> list[list[Any]]:
    """The ``[feature, purpose]`` pairs a harness check named ``name`` proves; its name is its purpose."""

    return [[feature, name] for feature, match in marks if not match or any(part in name for part in match)]


__all__ = ["harness_features", "harness_marks", "story_marks", "story_name"]
