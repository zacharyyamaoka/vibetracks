"""The vt-*/1 JSON Schemas, loaded and checked with the stdlib (docs/peps/0011 §2).

- **Strict** schemas are the files in ``schemas/``: ``vt check`` applies them to the files this host wrote, so an
  unknown field, type or ``vibe-*`` key is an error and a typo never silently does nothing.
- **Read** schemas are generated from the strict ones by :func:`relax`, every ``additionalProperties: false`` turned
  into ``true``, so a newer peer's extra field is ignored, never fatal. They are never hand-kept (PEP 0011 §2,
  "Versioning"). Unknown event and record *types* are filtered by the reader before validation (:func:`known_types`).

WHY a validator of our own: the core is stdlib plus PyYAML (PEP 0010, "Layers"). This one implements exactly the draft
2020-12 keywords the schemas use and refuses any other keyword when a schema loads, so a schema change that needs one
more keyword fails loudly instead of skipping a rule. ``tests/test_schemas.py`` runs every case through the
``jsonschema`` package as well, as an independent oracle, and asserts the two agree.
"""

from __future__ import annotations

import copy
import json
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any, Iterator

#: The ``schema`` value a document or line carries -> the schema file that checks it. A note is the exception: it
#: carries ``vibe-track: 1`` in its front matter and is checked by ``vt-track-1``.
CONTRACTS = {
    "vt-space/1": "vt-space-1",
    "vt-kpi-catalog/1": "vt-kpi-catalog-1",
    "vt-kpi-point/1": "vt-kpi-point-1",
    "vt-run/1": "vt-run-1",
    "vt-need/1": "vt-need-1",
    "vt-event/1": "vt-event-1",
    "vt-live/1": "vt-live-1",
    "vt-record/1": "vt-record-1",
    "vt-share/1": "vt-share-1",
    "vt-state/1": "vt-state-1",
    "vt-state-track/1": "vt-state-track-1",
    "vt-bundle/1": "vt-bundle-1",
    "vt-adapter/1": "vt-adapter-1",
    "vt-spec-history-grid/1": "vt-spec-history-grid-1",
    # PEP 0019: a candidate a producer evaluated and what it measured there
    "vt-iteration/1": "vt-iteration-1",
}
TRACK = "vt-track-1"
#: Contract families this vt knows, by name, at the major version it reads.
MAJORS = {value.split("/")[0]: int(value.split("/")[1]) for value in CONTRACTS} | {"vt-track": 1}
#: Kept as they are (PEP 0011 §2, "Versioning"): checked by their own code, not by these schemas.
KEPT = frozenset({"vt-spec-tree/1", "vt-process/1", "vt-facet-catalog/1"})


def kept(schema_value: Any) -> bool:
    return schema_value in KEPT


def family(schema_value: Any) -> str | None:
    """``vt-event`` for ``vt-event/2``; None when the value names no contract family this vt knows."""

    if not isinstance(schema_value, str):
        return None
    name = schema_value.split("/", 1)[0]
    return name if name in MAJORS else None

_ANNOTATIONS = {"$schema", "$id", "$comment", "title", "description", "default", "examples", "deprecated"}
_SCHEMA_MAPS = {"properties", "patternProperties", "$defs"}
_SCHEMA_ONE = {"additionalProperties", "items", "propertyNames", "not", "if", "then", "else"}
_SCHEMA_LISTS = {"allOf", "anyOf", "oneOf"}
_VALUES = {"type", "const", "enum", "required", "minimum", "maximum", "exclusiveMinimum", "exclusiveMaximum",
           "minLength", "maxLength", "pattern", "minItems", "maxItems", "uniqueItems", "minProperties",
           "maxProperties", "$ref"}
KEYWORDS = _ANNOTATIONS | _SCHEMA_MAPS | _SCHEMA_ONE | _SCHEMA_LISTS | _VALUES


class SchemaError(Exception):
    """A schema this validator cannot apply faithfully (an unsupported keyword, a bad $ref or regex)."""


@dataclass(frozen=True)
class Invalid:
    """One reason an instance fails: where (``vibe-sessions.repos[0]``, "" for the whole value) and why."""

    path: str
    message: str
    keyword: str

    def __str__(self) -> str:
        return f"{self.path}: {self.message}" if self.path else self.message


def _json_type(value: Any) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, int):
        return "integer"
    if isinstance(value, float):
        return "number"
    if isinstance(value, str):
        return "string"
    if isinstance(value, list):
        return "array"
    if isinstance(value, dict):
        return "object"
    return type(value).__name__


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _type_ok(value: Any, wanted: str) -> bool:
    if wanted == "integer":
        return (isinstance(value, int) and not isinstance(value, bool)) or (isinstance(value, float) and value.is_integer())
    if wanted == "number":
        return _is_number(value)
    return _json_type(value) == wanted


def json_equal(a: Any, b: Any) -> bool:
    """JSON equality: ``true`` is not ``1`` (Python's ``True == 1`` is), and ``1`` is ``1.0``."""

    if isinstance(a, bool) or isinstance(b, bool):
        return isinstance(a, bool) and isinstance(b, bool) and a == b
    if _is_number(a) and _is_number(b):
        return a == b
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(json_equal(a[k], b[k]) for k in a)
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(json_equal(x, y) for x, y in zip(a, b))
    return type(a) is type(b) and a == b


def _join(path: str, key: Any) -> str:
    if isinstance(key, int):
        return f"{path}[{key}]"
    return f"{path}.{key}" if path else str(key)


class Validator:
    """Checks instances against one schema document (draft 2020-12, the keyword subset in :data:`KEYWORDS`)."""

    def __init__(self, schema: dict) -> None:
        self.root = schema
        self._patterns: dict[str, re.Pattern] = {}
        self._audit(schema, "#")

    # -- loading
    def _pattern(self, text: str) -> re.Pattern:
        compiled = self._patterns.get(text)
        if compiled is None:
            try:
                compiled = self._patterns[text] = re.compile(text)
            except re.error as exc:
                raise SchemaError(f"bad pattern {text!r}: {exc}") from exc
        return compiled

    def _audit(self, node: Any, where: str) -> None:
        if isinstance(node, bool):
            return
        if not isinstance(node, dict):
            raise SchemaError(f"{where}: a schema must be an object or a boolean")
        for key, value in node.items():
            if key not in KEYWORDS:
                raise SchemaError(f"{where}: keyword {key!r} is not supported by vibetracks.core.schema")
            if key in _SCHEMA_MAPS:
                for name, sub in value.items():
                    if key == "patternProperties":
                        self._pattern(name)
                    self._audit(sub, f"{where}/{key}/{name}")
            elif key in _SCHEMA_ONE:
                self._audit(value, f"{where}/{key}")
            elif key in _SCHEMA_LISTS:
                for index, sub in enumerate(value):
                    self._audit(sub, f"{where}/{key}/{index}")
            elif key == "pattern":
                self._pattern(value)
            elif key == "$ref":
                self._resolve(value)

    def _resolve(self, ref: str) -> Any:
        if not ref.startswith("#"):
            raise SchemaError(f"$ref {ref!r}: only references inside the same file are supported")
        node: Any = self.root
        for part in [p for p in ref[1:].split("/") if p]:
            part = part.replace("~1", "/").replace("~0", "~")
            if not isinstance(node, dict) or part not in node:
                raise SchemaError(f"$ref {ref!r} does not resolve")
            node = node[part]
        return node

    # -- checking
    def errors(self, instance: Any) -> list[Invalid]:
        out: list[Invalid] = []
        self._check(self.root, instance, "", out)
        return out

    def is_valid(self, instance: Any) -> bool:
        return not self.errors(instance)

    def deprecations(self, instance: Any) -> list[Invalid]:
        """Where ``instance`` uses a form its schema marks ``deprecated: true``: a property whose schema says so, or a
        value that only an ``anyOf`` / ``oneOf`` branch saying so accepts. The value stays valid in both modes (an old
        file still reads); ``vt check`` warns about each one and never refuses it (PEP 0011 §14, 2026-10-25). Walks
        ``$ref``, ``allOf``, ``properties`` and ``items``, the keywords the schemas put deprecated forms under."""

        out: list[Invalid] = []
        self._deprecated(self.root, instance, "", out)
        return out

    def _deprecated(self, schema: Any, value: Any, path: str, out: list[Invalid]) -> None:
        if not isinstance(schema, dict):
            return
        if "$ref" in schema:
            self._deprecated(self._resolve(schema["$ref"]), value, path, out)
        if schema.get("deprecated") is True:
            # the schema's own description says what replaces it ("Deprecated <date> …"), so the message is its words
            why = str(schema.get("description") or "").strip()
            out.append(Invalid(path, f"{json.dumps(value)[:60]}: {why}" if why else f"{json.dumps(value)[:60]} is deprecated",
                               "deprecated"))
            return
        for key in ("anyOf", "oneOf"):
            matching = [b for b in schema.get(key, []) if not self._branches([b], value, path)[0]]
            current = [b for b in matching if not (isinstance(b, dict) and b.get("deprecated") is True)]
            for branch in current or matching[:1]:
                self._deprecated(branch, value, path, out)
        for sub in schema.get("allOf", []):
            self._deprecated(sub, value, path, out)
        if isinstance(value, dict):
            properties = schema.get("properties", {})
            for key, item in value.items():
                if key in properties:
                    self._deprecated(properties[key], item, _join(path, key), out)
        elif isinstance(value, list) and "items" in schema:
            for index, item in enumerate(value):
                self._deprecated(schema["items"], item, _join(path, index), out)

    def iter_errors(self, instance: Any) -> Iterator[Invalid]:
        yield from self.errors(instance)

    def _branches(self, branches: list, value: Any, path: str) -> list[list[Invalid]]:
        results = []
        for branch in branches:
            found: list[Invalid] = []
            self._check(branch, value, path, found)
            results.append(found)
        return results

    def _check(self, schema: Any, value: Any, path: str, out: list[Invalid]) -> None:  # noqa: C901 (one keyword each)
        if schema is True:
            return
        if schema is False:
            out.append(Invalid(path, "no value is allowed here", "false"))
            return
        if "$ref" in schema:
            self._check(self._resolve(schema["$ref"]), value, path, out)
        wanted = schema.get("type")
        if wanted is not None:
            kinds = wanted if isinstance(wanted, list) else [wanted]
            if not any(_type_ok(value, kind) for kind in kinds):
                out.append(Invalid(path, f"expected {' or '.join(kinds)}, got {_json_type(value)}", "type"))
                return
        if "const" in schema and not json_equal(value, schema["const"]):
            out.append(Invalid(path, f"must be {json.dumps(schema['const'])}", "const"))
        if "enum" in schema and not any(json_equal(value, option) for option in schema["enum"]):
            options = ", ".join(json.dumps(option) for option in schema["enum"])
            out.append(Invalid(path, f"{json.dumps(value)[:60]} is not one of {options}", "enum"))

        if _is_number(value):
            if "minimum" in schema and value < schema["minimum"]:
                out.append(Invalid(path, f"{value} is below the minimum {schema['minimum']}", "minimum"))
            if "maximum" in schema and value > schema["maximum"]:
                out.append(Invalid(path, f"{value} is above the maximum {schema['maximum']}", "maximum"))
            if "exclusiveMinimum" in schema and value <= schema["exclusiveMinimum"]:
                out.append(Invalid(path, f"{value} must be more than {schema['exclusiveMinimum']}", "exclusiveMinimum"))
            if "exclusiveMaximum" in schema and value >= schema["exclusiveMaximum"]:
                out.append(Invalid(path, f"{value} must be less than {schema['exclusiveMaximum']}", "exclusiveMaximum"))
        elif isinstance(value, str):
            if "minLength" in schema and len(value) < schema["minLength"]:
                out.append(Invalid(path, f"shorter than {schema['minLength']} characters", "minLength"))
            if "maxLength" in schema and len(value) > schema["maxLength"]:
                out.append(Invalid(path, f"longer than {schema['maxLength']} characters ({len(value)})", "maxLength"))
            if "pattern" in schema and not self._pattern(schema["pattern"]).search(value):
                out.append(Invalid(path, f"{value[:80]!r} does not match the allowed form", "pattern"))
        elif isinstance(value, list):
            if "minItems" in schema and len(value) < schema["minItems"]:
                out.append(Invalid(path, f"needs at least {schema['minItems']} item(s)", "minItems"))
            if "maxItems" in schema and len(value) > schema["maxItems"]:
                out.append(Invalid(path, f"holds more than {schema['maxItems']} items ({len(value)})", "maxItems"))
            if schema.get("uniqueItems") and any(json_equal(value[i], value[j])
                                                 for i in range(len(value)) for j in range(i + 1, len(value))):
                out.append(Invalid(path, "items must be unique", "uniqueItems"))
            if "items" in schema:
                for index, item in enumerate(value):
                    self._check(schema["items"], item, _join(path, index), out)
        elif isinstance(value, dict):
            for key in schema.get("required", []):
                if key not in value:
                    out.append(Invalid(path, f"missing required field '{key}'", "required"))
            if "minProperties" in schema and len(value) < schema["minProperties"]:
                out.append(Invalid(path, f"needs at least {schema['minProperties']} field(s)", "minProperties"))
            if "maxProperties" in schema and len(value) > schema["maxProperties"]:
                out.append(Invalid(path, f"allows at most {schema['maxProperties']} field(s)", "maxProperties"))
            if "propertyNames" in schema:
                for key in value:
                    self._check(schema["propertyNames"], key, _join(path, key), out)
            properties = schema.get("properties", {})
            patterns = schema.get("patternProperties", {})
            for key, item in value.items():
                matched = False
                if key in properties:
                    matched = True
                    self._check(properties[key], item, _join(path, key), out)
                for pattern, sub in patterns.items():
                    if self._pattern(pattern).search(key):
                        matched = True
                        self._check(sub, item, _join(path, key), out)
                if not matched and "additionalProperties" in schema:
                    extra = schema["additionalProperties"]
                    if extra is False:   # reported at the key itself, so a caller can tell which one
                        out.append(Invalid(_join(path, key), "unknown field", "additionalProperties"))
                    else:
                        self._check(extra, item, _join(path, key), out)

        for sub in schema.get("allOf", []):
            self._check(sub, value, path, out)
        if "anyOf" in schema:
            results = self._branches(schema["anyOf"], value, path)
            if all(results):
                best = min(results, key=len)
                out.append(Invalid(path, f"matches none of the allowed forms ({best[0]})", "anyOf"))
        if "oneOf" in schema:
            results = self._branches(schema["oneOf"], value, path)
            passing = sum(1 for found in results if not found)
            if passing == 0:
                best = min(results, key=len)
                out.append(Invalid(path, f"matches none of the allowed forms ({best[0]})", "oneOf"))
            elif passing > 1:
                out.append(Invalid(path, "matches more than one allowed form", "oneOf"))
        if "not" in schema and not self._branches([schema["not"]], value, path)[0]:
            out.append(Invalid(path, "matches a form that is not allowed", "not"))
        if "if" in schema:
            if not self._branches([schema["if"]], value, path)[0]:
                if "then" in schema:
                    self._check(schema["then"], value, path, out)
            elif "else" in schema:
                self._check(schema["else"], value, path, out)


def relax(node: Any) -> Any:
    """Read mode: the strict schema with every ``additionalProperties: false`` turned into ``true`` (PEP 0011 §2)."""

    if isinstance(node, dict):
        return {k: (True if k == "additionalProperties" and v is False else relax(v)) for k, v in node.items()}
    if isinstance(node, list):
        return [relax(v) for v in node]
    return node


def schema_dir() -> Path:
    """``schemas/`` beside the package in a checkout, or ``vibetracks/core/schemas`` when a wheel ships them there."""

    here = Path(__file__).resolve()
    for candidate in (here.parent / "schemas", here.parents[2] / "schemas"):
        if (candidate / f"{TRACK}.schema.json").is_file():
            return candidate
    raise SchemaError("the vt-*/1 schemas are missing: expected schemas/ beside the vibetracks package")


def names() -> list[str]:
    return sorted(p.name.removesuffix(".schema.json") for p in schema_dir().glob("*.schema.json"))


@lru_cache(maxsize=None)
def load(name: str) -> dict:
    """One strict schema by file name (``vt-event-1``)."""

    path = schema_dir() / f"{name}.schema.json"
    if not path.is_file():
        raise SchemaError(f"no schema {name!r} in {schema_dir().name}/")
    return json.loads(path.read_text(encoding="utf-8"))


@lru_cache(maxsize=None)
def validator(name: str, mode: str = "strict") -> Validator:
    """The strict validator, or the read one generated from it (``mode="read"``)."""

    if mode not in ("strict", "read"):
        raise ValueError(f"mode must be strict or read, not {mode!r}")
    schema = load(name)
    return Validator(copy.deepcopy(schema) if mode == "strict" else relax(schema))


@lru_cache(maxsize=None)
def known_types(name: str) -> frozenset[str]:
    """The event or record types this vt knows (the strict schema's ``type`` enum)."""

    return frozenset(load(name)["properties"]["type"]["enum"])


def contract_for(schema_value: Any) -> tuple[str | None, str | None]:
    """``("vt-event-1", None)`` for a known ``schema`` value, else ``(None, why)`` in plain words.

    A known family at another major version is refused with a plain message (PEP 0011 §2: "A file with an unknown
    major version is refused with a plain message")."""

    if not isinstance(schema_value, str) or "/" not in schema_value:
        return None, f"no contract named: 'schema' is {json.dumps(schema_value)}"
    if schema_value in CONTRACTS:
        return CONTRACTS[schema_value], None
    family, _, major = schema_value.partition("/")
    if family in MAJORS:
        return None, (f"{schema_value} is a version this vt does not read (it reads {family}/{MAJORS[family]}); "
                      "upgrade vt on this machine")
    return None, f"{schema_value} is not a Vibe Tracks contract"
