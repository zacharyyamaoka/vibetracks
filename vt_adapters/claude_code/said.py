"""What the person said, for ``vt feedback mine`` (PEP 0020): the one mode of this adapter that reads words.

    vt-adapter-claude-code said --since <RFC 3339> [--until <RFC 3339>] [--limit N]    one JSON line per message
    vt-adapter-claude-code classify [--model sonnet]            stdin: {messages: [{n, text}], tracks: [{id, title, purpose}]}

Zach, 2026-10-30: "in rpactice it will be much faster for the AI to kinda like mine the feedback from my conversation...
And so yes the feedback should almost link back to the conversatino transcript right".

**The adapter's rule stands for everything it sends to ``vt ingest``** (PEP 0011 §2.3): ``poll`` and ``hook`` carry metadata
only, and their canary tests hold them to it. This mode writes nothing and sends nothing anywhere: it prints to the
process that asked, ``vt feedback mine``, which a person or an agent runs on purpose, and only the sentences that verb
files as feedback are kept.

**Whose words.** Only what a person typed: a top-level transcript (never a subagent's, whose "user" is its parent), not
``isMeta``, not ``isSidechain``, not a session an SDK started (``entrypoint: sdk-*``, an agent's prompt), and with what the
harness puts in a user message taken out (:data:`HARNESS`, :data:`INJECTED`). A forked or moved session copies its
transcript with the same message ids, so a message is printed once.

**Why ``classify`` is here and not in the core:** the core names no agent and uses no network (PEP 0011, Layers); this is
the one place that may call ``claude``. Sonnet, never Haiku (Zach, 2026-10-04), through the logged-in CLI with no tools,
no settings and no session saved, so a classification is not itself a transcript.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import tempfile
from pathlib import Path
from typing import Any, Iterable, Iterator

from . import reader
from .fold import parse_ts

MODEL = "sonnet"
TIMEOUT_S = 240
#: A message opening with one of these is the harness or another session talking, not the person.
HARNESS = ("<task-notification", "<command-", "<local-command", "<scheduled-task", "<cross-session", "<system-reminder",
           "<bash-", "<user-prompt-submit-hook", "Another Claude session sent", "Base directory for this skill",
           "This session is being continued", "Caveat: The messages below", "[Usage limit reach", "[Request interrupted",
           "Your previous", "You are a relay", "# Workflow authori")
#: Blocks the harness or a paste puts inside a message: taken out, the person's own words stay.
INJECTED = (re.compile(r"<system-reminder>.*?</system-reminder>", re.S), re.compile(r"<pasted_content\b.*?</pasted_content>", re.S),
            re.compile(r"\[Image[: #][^\]]*\]"), re.compile(r"\[Pasted text[^\]]*\]"))
MIN_CHARS = 12


MODEL_OF = re.compile(r'"model":\s*"([^"]+)"')


def _text_of(content: Any) -> tuple[str, list[dict]]:
    """(the message's text, its images): a tool result in a user line is the harness's, never the person's."""

    if isinstance(content, str):
        return content, []
    texts: list[str] = []
    images: list[dict] = []
    for block in content if isinstance(content, list) else []:
        if not isinstance(block, dict):
            continue
        if block.get("type") == "text" and isinstance(block.get("text"), str):
            texts.append(block["text"])
        elif block.get("type") == "image" and isinstance(block.get("source"), dict) and block["source"].get("type") == "base64":
            images.append({"media_type": block["source"].get("media_type"), "data": block["source"].get("data")})
        elif block.get("type") == "tool_result":
            return "", []
    return "\n\n".join(texts), images


def person_words(text: str) -> str:
    """The person's own words in a user message, or '' when it holds none."""

    for pattern in INJECTED:
        text = pattern.sub("", text)
    text = text.strip()
    return "" if text.startswith(HARNESS) else text


def messages(path: str, since: float, until: float) -> Iterator[dict]:
    """One transcript's messages by the person in the window, in the order said."""

    model = None
    title = None
    try:
        handle = open(path, "r", encoding="utf-8", errors="replace")
    except OSError:
        return
    found: list[dict] = []
    with handle:
        for line in handle:
            if '"ai-title"' in line:
                try:
                    title = json.loads(line).get("aiTitle") or title
                except ValueError:
                    pass
                continue
            if '"type":"assistant"' in line or '"type": "assistant"' in line:
                # PEP 0023: the model a person is reacting to: the session's latest answer before what they said
                hit = MODEL_OF.search(line)
                model = hit.group(1) if hit else model
                continue
            if '"type":"user"' not in line and '"type": "user"' not in line:
                continue
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if not isinstance(row, dict) or row.get("type") != "user" or row.get("isMeta") or row.get("isSidechain"):
                continue
            if str(row.get("entrypoint") or "").startswith("sdk"):
                continue
            when = parse_ts(row.get("timestamp")) if isinstance(row.get("timestamp"), str) else None
            if when is None or not since <= when <= until or not isinstance(row.get("uuid"), str):
                continue
            message = row.get("message")
            text, images = _text_of(message.get("content") if isinstance(message, dict) else None)
            words = person_words(text)
            if len(words) < MIN_CHARS:
                continue
            found.append({"uuid": row["uuid"], "at": row["timestamp"], "cwd": row.get("cwd"), "branch": row.get("gitBranch"),
                          "native": row.get("sessionId"), "text": words, "images": images, "model": model})
    for item in found:
        yield {**item, "title": title}


def said(homes: Iterable[Any], since: float, until: float, limit: int | None = None) -> list[dict]:
    """Every person's message in the window across these homes, newest ``limit`` when given, oldest first, each once."""

    listing, _failed = reader.walk_transcripts(homes)
    out: list[dict] = []
    seen: set[str] = set()
    for transcript in listing:
        if transcript.kind != "top" or transcript.stat.st_mtime < since:
            continue
        for item in messages(transcript.path, since, until):
            if item["uuid"] in seen:
                continue
            seen.add(item["uuid"])
            native = item.pop("native") or transcript.native
            out.append({"session": f"claude-code:{native}", "message": item["uuid"], "account": transcript.account, **item})
    out.sort(key=lambda m: (parse_ts(m["at"]) or 0, m["message"]))
    return out[-limit:] if limit else out


SYSTEM = """You read messages one person wrote to his software agents, and find his FEEDBACK in them.

Feedback is his reaction to something he SAW: a page, an output, a behaviour of an app or an agent. It has an OBSERVED part
(what he saw, liked or disliked) and a DESIRED part (how it should be instead, or what to keep); either may be missing.

NOT feedback, so leave it out: a request for new work with no reaction to anything seen; a question; a plan or a thought
about the future; status; thanks or a bare "ok", "yes", "continue"; pasted logs or text; instructions about how to run a
task; anything said about a person or a thing that is not the work.

Rules:
- Quote him EXACTLY: `observed` and `desired` are each a verbatim substring of the message, typos included, or "". Never
  fix, shorten with an ellipsis, join two passages or paraphrase.
- A message may hold no feedback (usually), or several separate items (one entry each).
- polarity is "positive" when he likes it, "negative" when he wants it changed.
- track is the id, copied exactly from <tracks>, of the track the feedback is ABOUT: the product or tool he is reacting to,
  judged from what he says and not from where he said it (he often reacts to one product while talking to an agent about
  another). "" when no track fits or you are not sure. Never invent an id.
- Be strict: when unsure, leave it out. A wrong row costs him more than a missed one."""

SCHEMA = {"type": "object", "additionalProperties": False, "required": ["items"], "properties": {"items": {
    "type": "array", "items": {"type": "object", "additionalProperties": False,
                               "required": ["n", "polarity", "observed", "desired", "track"], "properties": {
                                   "n": {"type": "integer"}, "polarity": {"enum": ["positive", "negative"]},
                                   "observed": {"type": "string"}, "desired": {"type": "string"},
                                   "track": {"type": "string"}}}}}}


#: An answer that says this account cannot classify now, so the next account is asked: its usage limit ("You've hit
#: your weekly limit"), a signed-out login ("Failed to authenticate: this login reached its time limit").
REFUSED = re.compile(r"hit your [a-z ]*limit|usage limit|reached its time limit|failed to authenticate|claude auth login",
                     re.IGNORECASE)


def accounts() -> list[str | None]:
    """The Claude accounts a classification may ask, in order: this one (``$CLAUDE_CONFIG_DIR``, else the default), then
    ``$VT_CLAUDE_ACCOUNTS`` (folders, os.pathsep-separated) or, without it, every ``~/.claude-*`` folder with a login.
    WHY (2026-11-25): the hourly miner ran on one account and failed every hour from the moment that account hit its
    weekly limit; the person runs several accounts side by side, so the next one classifies instead."""

    listed = os.environ.get("VT_CLAUDE_ACCOUNTS")
    if listed is not None:
        others = [p for p in listed.split(os.pathsep) if p]
    else:
        others = sorted(str(p) for p in Path.home().glob(".claude-*") if (p / ".credentials.json").is_file())
    order, seen = [], set()
    for folder in [os.environ.get("CLAUDE_CONFIG_DIR")] + others:
        key = os.path.realpath(folder) if folder else None
        if key in seen:
            continue
        seen.add(key)
        order.append(folder)
    return order


def classify(batch: list[dict], model: str = MODEL, run: Any = subprocess.run, tracks: list[dict] | None = None) -> list[dict]:
    """``[{n, polarity, observed, desired, track}]`` for a batch of ``{n, text}``, by Sonnet through the logged-in CLI.
    ``tracks`` is ``[{id, title, purpose}]``: what it may name as the track a piece of feedback is about."""

    listed = "\n".join(f"- {t['id']}: {t.get('title', '')}. {t.get('purpose', '')}".rstrip() for t in tracks or [])
    prompt = "\n\n".join(([f"<tracks>\n{listed}\n</tracks>"] if listed else [])
                          + [f"<message n={m['n']}>\n{m['text']}\n</message>" for m in batch])
    # WHY a throwaway cwd, no tools, no settings and no saved session: a classification reads words and does nothing else,
    # runs no hook, and leaves no transcript for the next mine to read
    command = ["claude", "-p", "--model", model, "--no-session-persistence", "--tools", "", "--strict-mcp-config",
               "--setting-sources", "", "--disable-slash-commands", "--system-prompt", SYSTEM, "--output-format", "json",
               "--json-schema", json.dumps(SCHEMA)]
    refused: list[tuple[str, str]] = []
    for account in accounts():
        env = {k: v for k, v in os.environ.items() if k != "CLAUDE_CODE_SESSION_ID"}
        if account:
            env["CLAUDE_CONFIG_DIR"] = account
        with tempfile.TemporaryDirectory(prefix="vt-mine-") as cwd:
            done = run(command, input=prompt, capture_output=True, text=True, timeout=TIMEOUT_S, cwd=cwd, env=env)
        try:
            answer = json.loads(done.stdout or "")
        except ValueError:
            answer = None
        if done.returncode != 0 or (isinstance(answer, dict) and answer.get("is_error")):
            why = _claude_error(done, answer)
            if REFUSED.search(why):
                refused.append((account or "the default account", why))
                continue
            raise RuntimeError(f"claude -p exit {done.returncode}: {why}")
        break
    else:
        first = refused[0][1] if refused else "no account to ask"
        rest = "; ".join(f"{who}: {why}" for who, why in refused[1:])
        raise RuntimeError(f"claude -p exit {done.returncode if refused else 1}: {first}"
                           + (f" (every account refused: {rest})" if rest else ""))
    if answer is None:
        raise RuntimeError(f"claude -p answered no JSON: {(done.stdout or '').strip()[:300]!r}")
    body = answer.get("structured_output") if isinstance(answer, dict) else None
    if body is None and isinstance(answer, dict) and isinstance(answer.get("result"), str):
        text = answer["result"].strip()
        text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text)
        body = json.loads(text)
    items = body.get("items") if isinstance(body, dict) else None
    if not isinstance(items, list):
        raise RuntimeError("claude -p answered no items")
    return [i for i in items if isinstance(i, dict)]


def _claude_error(done: subprocess.CompletedProcess, answer: Any) -> str:
    """Why ``claude -p`` failed, in its own words. WHY the JSON's ``result`` first: with ``--output-format json`` claude
    prints its error there, after some 300 characters of usage counters, and leaves stderr empty, so the first 300
    characters of stdout (until 2026-11-25) never held it ("Failed to authenticate: this login reached its time
    limit ...", the hourly miner's account had signed out)."""

    result = answer.get("result") if isinstance(answer, dict) else None
    if isinstance(result, str) and result.strip():
        return result.strip()[:1000]
    text = (done.stderr or done.stdout or "").strip()
    return text if len(text) <= 1000 else "…" + text[-1000:]


__all__ = ["HARNESS", "INJECTED", "MODEL", "SCHEMA", "SYSTEM", "classify", "messages", "person_words", "said"]
