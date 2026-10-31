"""The PEP 0018 fixture: the issues fixture's space plus the Feedback table's rows, filed by a person and by an agent.

    python3 fixtures/feedback/make_feedback.py          (from anywhere; rewrites fixtures/feedback/spaces/)

Everything here is synthetic. It is ``fixtures/issues`` (PEP 0016, written by its own ``make_issues.py``; its track ``t-app`` is ``t-shop``
here) with:

| row | filed as | polarity | what it exercises |
|---|---|---|---|
| checkout:one-click-pay | vt-issue/1 (producer, kind feedback) | positive | a producer's positive line with observed and desired |
| onboarding:too-many-steps | vt-issue/1, then a person's override | negative | an override's desired over a producer's line |
| fb-0000a001 | person | negative | no desired: both boxes are optional |
| fb-0000a002 | person | positive | a positive row of a person's own |
| fb-0000a003 | person, edited | negative | an edit wins (its desired) and keeps the creation time |
| fb-0000a004 | agent, then withdrawn by the person | negative | a withdrawn row is off the list, its records stay |
| fb-0000a005 | agent (claude-code) | negative | an agent files one by the CLI; PEP 0020: an image in Observed and a video-free Desired |
| fb-0000a002 | person | positive | PEP 0020: an image in Desired, the same file as a005's (one file, two rows) |
| fb-0000a006 | mined | negative | PEP 0020: a row found in a transcript, its link to that point; a repeat of fb-0000a001 |
| fb-0000a007 | person | negative | PEP 0020: pictures alone, no words; in conflict with spec-free rows (fb-0000a002) |

``tests/test_feedback.py`` holds ``vt state``'s rows to this table by hand; the Storybook story ``Pages/Feedback`` reads
``storybook/fixtures/bundle-feedback`` (``storybook/scripts/make_bundle.py``). The clock and machine are the issues
fixture's (``context.json``).
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import sys
import shutil
from pathlib import Path

HERE = Path(__file__).resolve().parent
SPACE = HERE / "spaces" / "demo"
ISSUES = HERE.parent / "issues" / "make_issues.py"
HOST = "b55e9683-7854-4121-a56a-9bae7c3ab1da"
#: WHY a name of its own: ``vt check fixtures`` holds track ids unique across every space under fixtures/, so the
#: issues fixture's track ``t-app`` is written here as ``t-shop`` (in every file and every path)
TRACK = "t-shop"
PERSON = {"person": "owner@example.com", "via": "page"}
AGENT = {"person": "owner@example.com", "agent": "claude-code", "model": "claude-opus-5-5",
         "sid": "claude-code:aaaa1111-0000-4000-8000-000000000001", "account": "work", "via": "cli"}

PRODUCER = {"schema": "vt-issue/1", "kind": "feedback", "id": "checkout:one-click-pay", "t": "2026-10-08T15:00:00Z",
            "kpi": None, "title": "One-click pay feels instant", "reported": "2026-10-08T15:00:00Z",
            "source": "feedback/2026-10-08.md", "feature": "APP-040", "severity": "cosmetic", "test": None,
            "polarity": "positive", "observed": "Paying with a saved card took one tap and under a second.",
            "desired": "Keep it at one tap and under a second."}


def rec(n: int, when: str, by: dict, kind: str, target: str, **fields) -> dict:
    return {"schema": "vt-record/1", "id": f"rec-feedback-{n:04d}", "ts": when, "host": HOST, "type": "feedback",
            "track": TRACK, "by": by, "kind": kind, "target": {"kind": "issue", "id": target}, **fields}


RECORDS = [
    rec(1, "2026-10-09T11:30:00Z", PERSON, "override", "onboarding:too-many-steps",
        observed="Onboarding asks for seven steps before the first screen.",
        desired="Three steps at most: email, password, done."),
    rec(2, "2026-10-09T12:00:00Z", PERSON, "filed", "fb-0000a001", polarity="negative",
        observed="The checkout button sits below the fold on a phone.", desired=""),
    rec(3, "2026-10-09T13:00:00Z", PERSON, "filed", "fb-0000a002", polarity="positive",
        observed="The receipt email arrives within seconds.", desired="Keep it that fast."),
    rec(4, "2026-10-09T14:00:00Z", PERSON, "filed", "fb-0000a003", polarity="negative",
        observed="Error messages say “Something went wrong”.", desired="Say what failed and what to do next."),
    rec(5, "2026-10-09T15:30:00Z", PERSON, "filed", "fb-0000a003",
        desired="Name what failed, and the one thing to try next."),
    rec(6, "2026-10-09T16:00:00Z", AGENT, "filed", "fb-0000a004", polarity="negative",
        observed="The coupon field accepts spaces.", desired="Refuse a code with spaces and say why."),
    rec(7, "2026-10-09T16:45:00Z", PERSON, "filed", "fb-0000a004", withdrawn=True),
    rec(8, "2026-10-09T17:10:00Z", AGENT, "filed", "fb-0000a005", polarity="negative",
        observed="Search results jump when their images load.", desired="Reserve each image's box so nothing moves."),
]


#: A 1x1 PNG, by hand: the one attachment, named as the store names it (the sha256's first 32 hex digits).
PNG = bytes.fromhex("89504e470d0a1a0a0000000d4948445200000001000000010806000000" "1f15c4890000000d49444154789c6360f8cf00000301010018dd8db00000000049454e44ae426082")
ATTACHMENT = hashlib.sha256(PNG).hexdigest()[:32] + ".png"
RECORDS += [
    rec(9, "2026-10-09T17:20:00Z", PERSON, "filed", "fb-0000a002", desired_media=[ATTACHMENT]),
    rec(10, "2026-10-09T17:25:00Z", AGENT, "filed", "fb-0000a005", observed_media=[ATTACHMENT]),
    rec(11, "2026-10-09T17:30:00Z", {"person": "owner@example.com", "via": "mine"}, "filed", "fb-0000a006", polarity="negative",
        observed="The checkout button is below the fold on my phone again", desired="", said_at="2026-10-09T17:05:00Z",
        link={"kind": "transcript", "ref": "[[2026-10-09 — aaaa1111 (CHAT)#^vt-0a1b2c3d]]",
              "url": "obsidian://open?vault=demo&file=Chats%2F2026-10-09%20%E2%80%94%20aaaa1111%20%28CHAT%29%23%5Evt-0a1b2c3d",
              "session": "claude-code:aaaa1111-0000-4000-8000-000000000001", "message": "bbbb2222-0000-4000-8000-000000000001",
              "at": "2026-10-09T17:05:00Z", "join": "branch:vt/shop-*"}),
    rec(12, "2026-10-09T17:35:00Z", PERSON, "filed", "fb-0000a007", observed_media=[ATTACHMENT]),
    {"schema": "vt-record/1", "id": "rec-feedback-0013", "ts": "2026-10-09T17:40:00Z", "host": HOST, "type": "relation",
     "track": TRACK, "by": PERSON, "kind": "repeat", "a": "fb-0000a006", "b": "fb-0000a001"},
    {"schema": "vt-record/1", "id": "rec-feedback-0014", "ts": "2026-10-09T17:41:00Z", "host": HOST, "type": "relation",
     "track": TRACK, "by": PERSON, "kind": "conflict", "a": "fb-0000a007", "b": "fb-0000a002", "why": "fast or thorough"},
]


def main() -> None:
    spec = importlib.util.spec_from_file_location("make_issues", ISSUES)
    issues = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(issues)
    if SPACE.exists():
        shutil.rmtree(SPACE)
    issues.SPACE = SPACE           # the issues fixture's space, written here, then its track renamed
    issues.main()
    for path in sorted(SPACE.rglob("*"), reverse=True):
        if path.is_file():
            path.write_text(path.read_text(encoding="utf-8").replace("t-app", TRACK), encoding="utf-8", newline="\n")
        if "t-app" in path.name:
            path.rename(path.with_name(path.name.replace("t-app", TRACK)))
    with (SPACE / "producers" / "app" / "issues.jsonl").open("a", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(PRODUCER, ensure_ascii=False) + "\n")
    # PEP 0023: a person's and a mined row is a note; an override of a producer's row and a mark stay records
    sys.path.insert(0, str(HERE.parent))
    from feedback_notes_fixture import write_notes  # noqa: PLC0415

    with (SPACE / "records" / HOST / "2026-10-09.jsonl").open("a", encoding="utf-8", newline="\n") as handle:
        for line in write_notes(RECORDS, SPACE / "feedback"):
            handle.write(json.dumps(line, ensure_ascii=False) + "\n")
    (SPACE / "attachments").mkdir()
    (SPACE / "attachments" / ATTACHMENT).write_bytes(PNG)
    print(f"wrote {SPACE.relative_to(HERE.parents[1])}")


if __name__ == "__main__":
    main()
