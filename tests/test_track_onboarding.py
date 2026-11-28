"""The local creation receipt gates the committed Analysis handoff, no app server needed."""

import base64
import json
import subprocess
from datetime import datetime, timezone
from pathlib import Path

import pytest

from vibetracks.core import boxes, check, onboarding, rules, schema


CREATED = "2026-11-25T06:00:00Z"
DUE = "2026-11-26T06:00:00Z"
GOOD_PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+/r8sAAAAASUVORK5CYII=")
REVIEW = {
    "success-proposals": ("Success proposals", "Reduce the waiting time and keep the same displayed checks."),
    "prior-art": ("Prior art", "The stock viewer already reuses prepared data across switches."),
    "idea-queue": ("Idea queue", "Measure the real first open before changing how pages are prepared."),
    "sprint-goals": ("Sprint goals", "Establish a local baseline with the current track."),
}
ENTRIES = {
    "success-proposals": ("proposal", [
        "Reduce cold opens below one second while preserving all required checks.",
        "Reduce warm switches below one hundred milliseconds while following live updates.",
        "Keep every representative dashboard reachable without an internet connection.",
    ]),
    "prior-art": ("source", [
        "The local track history shows which state survives a sidebar switch.",
        "The package inventory identifies which code is shared among dashboards.",
        "Browser navigation guidance explains when a document can be reused.",
        "Maintainer benchmarks suggest measuring both first visits and revisits.",
        "The offline reference app confirms local media can be loaded on demand.",
    ]),
    "idea-queue": ("idea", [
        "Profile the first dashboard request in an empty browser cache.",
        "Move custom views out of the initial dashboard load.",
        "Reuse the same stock renderer across neighboring tracks.",
        "Serve all local image requests from bundled media.",
        "Check what gets repeated when the sidebar is clicked twice.",
        "Delay costly charts until the visible summary is ready.",
        "Preserve the selected tab when a live state update arrives.",
        "Measure consumption of memory retained by each dashboard.",
        "Track local data freshness across reloads after a commit.",
        "Try cache partitioning for authored and stock assets.",
    ]),
    "sprint-goals": ("goal", [
        "Finish a matched baseline measurement across three representative tracks today.",
        "Bring offline stock switching under one second by tomorrow.",
        "Confirm authored navigation preserves history by the end of this week.",
    ]),
}


def git(folder, *argv):
    return subprocess.check_output(["git", "-C", str(folder), *argv], text=True).strip()


def commit(folder, title):
    git(folder, "add", "--all")
    git(folder, "commit", "-q", "-m", title)
    return git(folder, "rev-parse", "HEAD")


def put(folder, relative, body):
    path = folder / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(body if isinstance(body, bytes) else body.encode())


def make_fixture(root, name):
    folder = root / name
    folder.mkdir()
    git(folder, "init", "-q", "-b", "main")
    for path in boxes.REQUIRED:
        body = "# A track\n" if path == "README.md" else "{}\n" if path == "status.json" else ""
        put(folder, path, body)
    return folder, commit(folder, "Initial track")


def lint(*paths, time=DUE):
    code, report, _ = check.run(["--onboarding", "--now", time, *(str(path) for path in paths)])
    return code, report.as_dict()


@pytest.fixture
def fixture(tmp_path, monkeypatch):
    home, vt = tmp_path / "home", tmp_path / "vt"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("VT_HOME", str(vt))
    monkeypatch.setenv("GIT_AUTHOR_NAME", "Fixture")
    monkeypatch.setenv("GIT_AUTHOR_EMAIL", "fixture@example.invalid")
    monkeypatch.setenv("GIT_COMMITTER_NAME", "Fixture")
    monkeypatch.setenv("GIT_COMMITTER_EMAIL", "fixture@example.invalid")
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    folder, revision = make_fixture(home, "fresh")
    tree = boxes.empty()
    tree["tracks"].append({"id": "fresh", "path": str(folder),
                           "onboarding": {"created_at": CREATED, "initial_ref": revision}})
    boxes.write(boxes.tree_path(vt), tree)
    return home, vt, folder, revision


def index_for(media="![Baseline chart](../site/analysis/hero.png)"):
    sections = "\n".join(f"## {title}\n\n{content}\n" for title, content in REVIEW.values())
    return f"# New Track Report\n\n{media}\n\n{sections}"


def report_for(track="fresh", source="hero.png", entries=None):
    entries = entries or {}
    sections = "".join(f'<section id="{name}"><h2>{title}</h2><p>{body}</p>{entries.get(name, "")}</section>'
                       for name, (title, body) in REVIEW.items())
    return (f'<!doctype html><html lang="en"><head><meta name="{onboarding.MARKER}" content="{track}"></head>'
            f'<body><h1>New Track Report</h1>{sections}'
            f'<img src="{source}" alt="Objective baseline chart"></body></html>\n')


def write_ready(folder):
    put(folder, onboarding.REPORT, report_for())
    put(folder, onboarding.INDEX, index_for())
    put(folder, "site/analysis/hero.png", GOOD_PNG)


def write_counted_report(vt, folder, change, *, version=2):
    tree = boxes.read(boxes.tree_path(vt))
    tree["tracks"][0]["onboarding"]["report_version"] = version
    boxes.write(boxes.tree_path(vt), tree)
    write_ready(folder)
    entries = {}
    for section, (kind, bodies) in ENTRIES.items():
        picked = " data-vt-chosen" if kind in ("proposal", "goal") else ""
        entries[section] = [f'<li data-vt-item="{kind}"{picked if index == 0 else ""}>{body}</li>'
                            for index, body in enumerate(bodies)]
    change(entries)
    put(folder, onboarding.REPORT, report_for(entries={section: f'<ol>{"".join(items)}</ol>'
                                                     for section, items in entries.items()}))


GOAL_FILE = "goals/G1-first-sprint.md"
GOAL_TEXT = ("---\nvibe-goal: Establish a baseline\nvibe-done-when:\n  - gate:all\n"
             "vibe-target: 2026-11-27T06:00:00Z\ntier: must\nset: 2026-11-26T06:00:00Z\n---\n")


def write_linked_report(vt, folder, *, version, source_links=()):
    def link_entries(entries):
        for index, link in enumerate(source_links):
            items = entries["prior-art"]
            items[index] = items[index].replace("</li>", f" {link}</li>")
        items = entries["idea-queue"]
        for index, item in enumerate(items, 1):
            items[index - 1] = item.replace("<li ", f'<li data-vt-ref="I-{index:03}" ')
        items = entries["sprint-goals"]
        items[0] = items[0].replace("<li ", f'<li data-vt-ref="{GOAL_FILE}" ')

    write_counted_report(vt, folder, link_entries, version=version)


def test_counted_report_passes_with_all_entries_and_chosen_options(fixture):
    _, vt, folder, _ = fixture
    write_counted_report(vt, folder, lambda entries: None)
    commit(folder, "Complete report")
    code, result = lint(time="2026-11-25T06:01:00Z")
    assert code == 0 and result["onboarding"][0]["status"] == "ready"


def test_unversioned_report_keeps_the_original_check(fixture):
    _, _, folder, _ = fixture
    write_ready(folder)
    commit(folder, "Unversioned report")
    assert lint()[1]["onboarding"][0]["status"] == "ready"


def test_new_onboarding_requires_the_committed_ideas_and_selected_sprint(fixture):
    _, vt, folder, _ = fixture
    write_linked_report(vt, folder, version=3)
    commit(folder, "A report with no working plan")
    code, early = lint(time="2026-11-26T05:59:59Z")
    assert code == 0 and early["onboarding"][0]["status"] == "pending"
    code, overdue = lint()
    assert code == 1 and "ideas.md" in overdue["onboarding"][0]["message"]

    ideas = "\n".join(f"- [ ] {title} ^I-{index:03}" for index, title in enumerate(ENTRIES["idea-queue"][1], 1))
    put(folder, "ideas.md", f"## I'll try\n\n```md\n{ideas}\n```\n")
    commit(folder, "A fenced queue example")
    assert lint()[0] == 1

    put(folder, "ideas.md", f"## I'll try\n\n{ideas}\n")
    put(folder, GOAL_FILE, GOAL_TEXT)
    git(folder, "add", "ideas.md")
    git(folder, "commit", "-qm", "Commit the working queue")
    code, overdue = lint()
    assert code == 1 and GOAL_FILE in overdue["onboarding"][0]["message"]
    commit(folder, "Commit the selected sprint")
    code, ready = lint()
    assert code == 0 and ready["onboarding"][0]["status"] == "ready"

    put(folder, GOAL_FILE, GOAL_TEXT.replace("2026-11-27T06:00:00Z", "2026-12-06T06:00:00Z"))
    commit(folder, "Keep the original contract on an existing registration")
    assert lint()[1]["onboarding"][0]["status"] == "ready"

    put(folder, GOAL_FILE, "# First sprint\n")
    commit(folder, "Replace the goal with a stub")
    code, overdue = lint()
    assert code == 1 and "done conditions" in overdue["onboarding"][0]["message"]

    put(folder, GOAL_FILE, GOAL_TEXT)
    put(folder, "ideas.md", f"## I'll try\n\n{ideas.replace('^I-010', '^I-009')}\n")
    commit(folder, "Change a working idea ID")
    assert lint()[0] == 1


@pytest.mark.parametrize(("old", "new", "problem"), [
    ("2026-11-27T06:00:00Z", "tomorrow", "ISO date-time"),
    ("tier: must", "tier: maybe", "must nor stretch"),
    ("gate:all", "I will know it when I see it", "done-when grammar"),
    ("gate:all", "gate:all in holdout", "holdout"),
    ("2026-11-27T06:00:00Z", "2026-12-03T06:00:01Z", "seven days"),
    ("2026-11-27T06:00:00Z", "2026-11-26T06:00:00Z", "after its set time"),
    ("set: 2026-11-26T06:00:00Z\n", "", "after its set time"),
])
def test_new_report_requires_a_parseable_sprint_within_seven_days(fixture, old, new, problem):
    _, vt, folder, _ = fixture
    write_linked_report(vt, folder, version=4)
    ideas = "\n".join(f"- [ ] {title} ^I-{index:03}" for index, title in enumerate(ENTRIES["idea-queue"][1], 1))
    put(folder, "ideas.md", f"## I'll try\n\n{ideas}\n")
    put(folder, GOAL_FILE, GOAL_TEXT.replace(old, new))
    commit(folder, "Report with a bad sprint")
    early_code, early = lint(time="2026-11-26T05:59:59Z")
    code, overdue = lint()
    for finding in (early["onboarding"][0], overdue["onboarding"][0]):
        assert GOAL_FILE in finding["message"] and problem in finding["message"]
    assert early_code == 0 and early["onboarding"][0]["status"] == "pending"
    assert code == 1 and overdue["onboarding"][0]["status"] == "invalid"

    fixed = GOAL_TEXT.replace("2026-11-27T06:00:00Z", "2026-12-02T22:00:00-08:00")
    put(folder, GOAL_FILE, fixed.replace("gate:all", "gate:all\n  - kpi:open_ms <= 100\n  - feature:O1.1"))
    assert lint()[0] == 1  # A valid sprint in the working tree cannot replace the committed one.
    commit(folder, "Commit a valid sprint exactly seven days long")
    code, ready = lint(time="2026-11-25T06:01:00Z")
    assert code == 0 and ready["onboarding"][0]["status"] == "ready"


def test_new_report_sprint_criteria_must_resolve_in_the_track(fixture):
    _, vt, folder, _ = fixture
    write_linked_report(vt, folder, version=5)
    ideas = "\n".join(f"- [ ] {title} ^I-{index:03}" for index, title in enumerate(ENTRIES["idea-queue"][1], 1))
    put(folder, "ideas.md", f"## I'll try\n\n{ideas}\n")
    put(folder, "OBJECTIVES.md", "# Offline switching — ruler v1, frozen 2026-11-25\n\n"
        "**Objective (one number, lower is better): `open_ms`**\n")
    put(folder, GOAL_FILE, GOAL_TEXT.replace("gate:all", "kpi:open_ms <= 100\n  - kpi:cold_ms <= 100\n  - feature:O1.1"))
    ledger = {"ruler": "v1", "solution": "baseline", "split": "holdout", "objective": 124,
              "diagnostics": {"cold_ms": 400}, "t": "2026-11-25T10:00:00Z"}
    put(folder, "ledger.jsonl", json.dumps(ledger) + "\n")
    commit(folder, "A report whose first sprint is hidden in Goals")

    code, early = lint(time="2026-11-26T05:59:59Z")
    assert code == 0 and early["onboarding"][0]["status"] == "pending"
    code, overdue = lint()
    assert code == 1 and "this box measures no cold_ms" in overdue["onboarding"][0]["message"]
    put(folder, "ledger.jsonl", json.dumps({**ledger, "split": "dev"}) + "\n")
    assert lint()[0] == 1  # The dashboard and lint both read the committed ref.
    commit(folder, "Record the diagnostic on dev")
    code, overdue = lint()
    assert code == 1 and "no requirement O1.1 in specs/" in overdue["onboarding"][0]["message"]

    put(folder, "specs/switching.md", "---\nid: O1.1\n---\n# Offline switching\n")
    commit(folder, "Record the selected requirement")
    assert lint()[1]["onboarding"][0]["status"] == "ready"


def test_new_report_requires_traceable_prior_art(fixture):
    _, vt, folder, _ = fixture
    ideas = "\n".join(f"- [ ] {title} ^I-{index:03}" for index, title in enumerate(ENTRIES["idea-queue"][1], 1))
    put(folder, "ideas.md", f"## I'll try\n\n{ideas}\n")
    put(folder, GOAL_FILE, GOAL_TEXT)
    write_linked_report(vt, folder, version=5)
    commit(folder, "Complete the old report without citations")
    assert lint()[1]["onboarding"][0]["status"] == "ready"

    def check_links(links, problem):
        write_linked_report(vt, folder, version=6, source_links=links)
        commit(folder, "Update prior art citations")
        early_code, early = lint(time="2026-11-26T05:59:59Z")
        code, overdue = lint()
        assert early_code == 0 and early["onboarding"][0]["status"] == "pending"
        assert code == 1 and overdue["onboarding"][0]["status"] == "invalid"
        assert problem in overdue["onboarding"][0]["message"]

    links = [f'<a href="https://example.invalid/reference/{index}">Original source</a>' for index in range(4)]
    check_links(links, "source link in every entry")
    check_links([*links, '<a href="https://example.invalid/reference/0#appendix">Same source</a>'],
                "five distinct sources")
    check_links([*links, '<a hidden href="https://example.invalid/reference/4">Hidden source</a>'],
                "source link in every entry")
    check_links([*links, '<a href="https://example.invalid/reference/4"><span hidden>Source</span></a>'],
                "source link in every entry")
    check_links([*links, '<a href="https://example.invalid:bad/reference/4">Malformed link</a>'],
                "source link in every entry")
    local_links = [*links, '<a href="sources/local%20source.html">Local reference</a>']
    check_links(local_links, "source link in every entry")
    put(folder, "site/analysis/sources/local source.html", "<p>Authorized excerpt from a vault source.</p>\n")
    assert lint()[0] == 1
    commit(folder, "Commit the local research source")
    code, complete = lint()
    assert code == 0 and complete["onboarding"][0]["status"] == "ready"
    check_links([*links, '<a href="sources%2Flocal%20source.html">Escaped directory separator</a>'],
                "source link in every entry")
    check_links([*links, '<a href="../../site/analysis/sources/local%20source.html">Outside the track route</a>'],
                "source link in every entry")
    put(folder, "site/dashboard/source.html", "<p>This file would be dropped at build time.</p>\n")
    check_links([*links, '<a href="../dashboard/source.html">Replaced by the stock viewer</a>'],
                "source link in every entry")


def test_new_report_accepts_a_committed_analysis_link_or_legacy_workspace(fixture):
    _, vt, folder, _ = fixture
    ideas = "\n".join(f"- [ ] {title} ^I-{index:03}" for index, title in enumerate(ENTRIES["idea-queue"][1], 1))
    put(folder, "ideas.md", f"## I'll try\n\n{ideas}\n")
    put(folder, GOAL_FILE, GOAL_TEXT)
    links = [f'<a href="https://example.invalid/reference/{index}">Original source</a>' for index in range(5)]
    write_linked_report(vt, folder, version=boxes.ONBOARDING_REPORT_VERSION, source_links=links)
    commit(folder, "Complete the review without adding it to the switcher")
    code, early = lint(time="2026-11-26T05:59:59Z")
    assert code == 0 and early["onboarding"][0]["status"] == "pending"
    code, overdue = lint()
    assert code == 1 and overdue["onboarding"][0]["status"] == "invalid"
    assert "html: ../site/analysis/new-track-report.html" in overdue["onboarding"][0]["message"]
    put(folder, onboarding.INDEX, '---\nhtml: ../site/analysis/wrong.html\n---\n' + index_for())
    commit(folder, "Link the wrong HTML file")
    assert lint()[1]["onboarding"][0]["status"] == "invalid"
    put(folder, onboarding.INDEX, '---\nhtml: "../site/analysis/new-track-report.html"\n---\n' + index_for())
    assert lint()[1]["onboarding"][0]["status"] == "invalid"
    commit(folder, "Link the rich report from Analysis")
    assert lint()[1]["onboarding"][0]["status"] == "ready"

    put(folder, onboarding.INDEX, index_for())

    nav = json.loads((Path(boxes.__file__).resolve().parents[1]
                      / "vendor/blackbox_agent/template/site/nav.json").read_text())
    nav["dashboards"].append({"id": "new-track-report", "label": "New Track Report",
                              "group": "box", "href": "analysis/new-track-report.html"})
    put(folder, "site/nav.json", json.dumps(nav))
    commit(folder, "Add the report but omit it from dashboard order")
    assert lint()[1]["onboarding"][0]["status"] == "invalid"
    nav["order"].append("new-track-report")
    put(folder, "site/nav.json", json.dumps(nav))
    assert lint()[1]["onboarding"][0]["status"] == "invalid"
    commit(folder, "Expose the full review in the switcher")
    assert lint()[1]["onboarding"][0]["status"] == "ready"
    nav["order"].remove("blackbox")
    put(folder, "site/nav.json", json.dumps(nav))
    commit(folder, "Leave the switcher with an incomplete dashboard order")
    assert "every dashboard in order once" in lint()[1]["onboarding"][0]["message"]


@pytest.mark.parametrize(("section", "case", "message"), [
    ("success-proposals", "all missing", "exactly 3"),
    ("success-proposals", "extra proposal", "exactly 3"),
    ("prior-art", "one missing", "at least 5"),
    ("idea-queue", "one missing", "at least 10"),
    ("sprint-goals", "one missing", "exactly 3"),
    ("success-proposals", "no choice", "data-vt-chosen"),
    ("sprint-goals", "two choices", "data-vt-chosen"),
    ("prior-art", "inert", "at least 5"),
    ("idea-queue", "hidden", "at least 10"),
    ("idea-queue", "duplicate", "at least 10"),
    ("prior-art", "attribute only", "at least 5"),
    ("idea-queue", "placeholder", "at least 10"),
    ("idea-queue", "wrong marker", "at least 10"),
    ("idea-queue", "nested marker", "at least 10"),
])
def test_counted_report_enforces_real_entries_and_selected_options(fixture, section, case, message):
    _, vt, folder, _ = fixture

    def change(entries):
        items = entries[section]
        if case == "all missing":
            items.clear()
        elif case == "extra proposal":
            items.append('<li data-vt-item="proposal">Use disk rather than memory.</li>')
        elif case == "one missing":
            items.pop()
        elif case == "no choice":
            items[0] = items[0].replace(" data-vt-chosen", "")
        elif case == "two choices":
            items[1] = items[1].replace("data-vt-item", "data-vt-chosen data-vt-item")
        elif case == "inert":
            items[-1] = f"<template>{items[-1]}</template>"
        elif case == "hidden":
            items[-1] = items[-1].replace("<li ", "<li hidden ")
        elif case == "duplicate":
            body = ENTRIES[section][1][0]
            items[-1] = items[0].replace(body, body.upper())
        elif case == "attribute only":
            items[-1] = '<li data-vt-item="source" title="Findings"></li>'
        elif case == "placeholder":
            items[-1] = '<li data-vt-item="idea">TODO</li>'
        elif case == "wrong marker":
            items[-1] = items[-1].replace('="idea"', '="source"')
        elif case == "nested marker":
            nested_item = items.pop().replace("<li ", "<span ").replace("</li>", "</span>")
            items[0] = items[0].replace("</li>", f"{nested_item}</li>")

    write_counted_report(vt, folder, change)
    commit(folder, "Incomplete report")

    early_code, early = lint(time="2026-11-26T05:59:59Z")
    due_code, due = lint()
    assert early_code == 0 and early["onboarding"][0]["status"] == "pending"
    assert due_code == 1 and due["onboarding"][0]["status"] == "invalid"
    assert message in due["onboarding"][0]["message"]
    assert section in due["onboarding"][0]["message"]


def test_default_grace_ends_exactly_at_24_hours(fixture):
    code, early = lint(time="2026-11-26T05:59:59Z")
    assert code == 0 and early["onboarding"][0]["status"] == "pending"
    assert early["onboarding"][0]["due_at"] == "2026-11-26T06:00:00+00:00"
    assert onboarding.INDEX in early["onboarding"][0]["message"]
    assert early["problems"] == []
    code, due = lint()
    assert code == 1 and due["onboarding"][0]["status"] == "missing"
    assert onboarding.INDEX in due["problems"][0]["what"] and onboarding.REPORT in due["problems"][0]["what"]


def test_config_and_path_scope(fixture):
    home, vt, folder, _ = fixture
    put(vt, "config.toml", "[onboarding]\nreport_after_hours = 2.5\n")
    imported, _ = make_fixture(home, "imported")
    boxes.update(boxes.tree_path(vt), "add", {"path": str(imported)})
    code, scoped = lint(imported,time="2026-12-26T00:00:00Z")
    assert code == 0 and scoped["onboarding"] == []
    code, original = lint(folder, time="2026-11-25T08:30:00Z")
    assert code == 1 and original["onboarding"][0]["status"] == "missing"
    code, unregistered = lint(home / "wrong")
    assert code == 1 and "not a locally registered track" in unregistered["problems"][0]["what"]
    put(vt, "config.toml", "[onboarding]\nreport_after_hours = nan\n")
    code, malformed = lint()
    assert code == 1 and "finite non-negative" in malformed["problems"][0]["what"]


def test_scoped_check_reads_committed_canonical_files_and_reports_both_formats(fixture, capsys):
    _, _, folder, _ = fixture
    write_ready(folder)
    git(folder,"add","--all")
    code, staged = lint()
    assert code == 1 and staged["onboarding"][0]["status"] == "missing"
    commit(folder, "Report and Analysis index")
    code, immediate = lint(time="2026-11-25T06:01:00Z")
    assert code == 0 and immediate["onboarding"][0]["status"] == "ready"
    ready = check.main(["--onboarding", "--now", DUE, "--json", str(folder)])
    decoded = json.loads(capsys.readouterr().out)
    assert ready == 0 and decoded["onboarding"][0]["status"] == "ready"
    assert decoded["onboarding"][0]["href"] == "/box/fresh/analysis/new-track-report.html"
    assert check.main(["--onboarding", "--now", DUE, str(folder)]) == 0
    assert "ready   fresh" in capsys.readouterr().out
    before = git(folder,"rev-parse","HEAD")
    put(folder, onboarding.REPORT, "dirty working copy")
    assert lint()[1]["onboarding"][0]["status"] == "ready"
    assert git(folder,"rev-parse","HEAD") == before


@pytest.mark.parametrize("case", ["copied identity", "pointer only", "markdown decoy", "missing media",
                                  "external media", "fake image", "title-only", "inert template", "placeholder",
                                  "wrong section"])
def test_overdue_rejects_wrong_or_fake_reports(fixture, case):
    _, _, folder, _ = fixture
    write_ready(folder)
    if case == "copied identity":
        put(folder, onboarding.REPORT, report_for(track="source_box"))
    elif case == "pointer only":
        put(folder, onboarding.INDEX, "# New Track Report\n\n[Open the review](/box/fresh/analysis/new-track-report.html)\n")
    elif case == "markdown decoy":
        put(folder, onboarding.INDEX, f'```markdown\n{index_for()}```\n')
    elif case == "missing media":
        put(folder, onboarding.REPORT, report_for(source="missing.png"))
    elif case == "external media":
        put(folder, onboarding.REPORT, report_for(source="https://example.invalid/hero.png"))
    elif case == "fake image":
        put(folder, "site/analysis/hero.png", b"fake PNG")
    elif case == "title-only":
        put(folder, onboarding.REPORT, report_for().replace("h1", "title"))
    elif case == "inert template":
        put(folder, onboarding.REPORT, report_for().replace("<img", "<template><img").replace("</body>", "</template></body>"))
    elif case == "placeholder":
        put(folder, onboarding.INDEX, index_for().replace(REVIEW["prior-art"][1], "TODO"))
    elif case == "wrong section":
        put(folder, onboarding.REPORT, report_for().replace('id="idea-queue"', 'id="other"'))
    commit(folder, case)
    code, result = lint()
    assert code == 1 and result["onboarding"][0]["status"] == "invalid"
    if case == "fake image":
        code, early = lint(time="2026-11-25T06:01:00Z")
        assert code == 0 and early["onboarding"][0]["status"] == "pending"
        assert early["onboarding"][0]["message"] == result["onboarding"][0]["message"]


def test_replaced_track_does_not_accept_different_git_history(fixture):
    _, vt, folder, _ = fixture
    tree = boxes.read(boxes.tree_path(vt))
    tree["tracks"][0]["onboarding"]["initial_ref"] = "1" * 40
    boxes.write(boxes.tree_path(vt), tree)
    write_ready(folder)
    commit(folder, "Report")
    for time in ("2026-11-25T06:01:00Z", DUE):
        code, response = lint(time=time)
        result = response["onboarding"][0]
        assert code == 1 and result["status"] == "invalid" and "current Git history" in result["message"]


def test_inline_diagram_is_real_report_media(fixture):
    _, _, folder, _ = fixture
    write_ready(folder)
    media = '<svg viewBox="0 0 10 10" role="img" aria-label="Workflow"><path d="M0 0 L10 10"/></svg>'
    put(folder, onboarding.REPORT, report_for().replace("</body>", f"{media}</body>").replace("hero.png", "not-used.png"))
    commit(folder, "Inline diagram")
    assert lint()[1]["onboarding"][0]["status"] == "ready"


@pytest.mark.parametrize("prefix", ["# Working notes\n\n", "<!--\n# Working notes\n-->\n\n"])
def test_the_analysis_row_must_actually_be_titled_new_track_report(fixture, prefix):
    _, _, folder, _ = fixture
    write_ready(folder)
    put(folder, onboarding.INDEX, prefix + index_for())
    commit(folder, "Report with a different Analysis row title")

    code, result = lint()
    finding = result["onboarding"][0]
    assert code == 1 and finding["status"] == "invalid"
    assert "Analysis title" in finding["message"] and "Working notes" in finding["message"]


def test_analysis_title_ignores_front_matter_and_fenced_examples(fixture):
    _, _, folder, _ = fixture
    write_ready(folder)
    prefix = "---\ntitle: Draft review\n# A front matter comment\n...\n\n```md\n# Example\n```\n\n"
    put(folder, onboarding.INDEX, (prefix + index_for().replace("# New Track Report\n", "# New Track Report ##\n"))
        .replace("\n", "\r\n"))
    commit(folder, "Report title below front matter and an example")
    assert lint()[1]["onboarding"][0]["status"] == "ready"


@pytest.mark.parametrize(("opener", "reason"), [
    ("---\ntitle: New Track Report\n---\n", "the file name as its Analysis title"),
    ("<!--\n# New Track Report\n-->\n# Working notes\n", "needs readable content for a New Track Report H1"),
])
def test_analysis_requires_a_visible_report_heading(fixture, opener, reason):
    _, _, folder, _ = fixture
    write_ready(folder)
    body = index_for().split("\n", 1)[1]
    put(folder, onboarding.INDEX, opener + body)
    commit(folder, "Report without a visible title")

    code, result = lint()
    finding = result["onboarding"][0]
    assert code == 1 and finding["status"] == "invalid"
    assert reason in finding["message"]


@pytest.mark.parametrize(("original", "replacement", "expected"), [
    ('<h1>New Track Report</h1>', '<h1 hidden>New Track Report</h1>', "heading"),
    ('<img src=', '<img hidden src=', "image, video or diagram"),
    ('<img src="hero.png" alt="Objective baseline chart">',
     '<div inert><img src="hero.png" alt="Objective baseline chart"></div>', "image, video or diagram"),
    ('<img src="hero.png" alt="Objective baseline chart">',
     '<noscript><img src="hero.png" alt="Objective baseline chart"></noscript>', "image, video or diagram"),
    ('<section id="prior-art">', '<section hidden id="prior-art">', "prior-art"),
])
def test_hidden_html_does_not_satisfy_the_report(fixture, original, replacement, expected):
    _, _, folder, _ = fixture
    write_ready(folder)
    put(folder, onboarding.REPORT, report_for().replace(original, replacement))
    commit(folder, "Report with hidden required content")

    code, result = lint()
    finding = result["onboarding"][0]
    assert code == 1 and finding["status"] == "invalid"
    assert expected in finding["message"]


@pytest.mark.parametrize(("base", "status"), [("media/", "ready"), ("https://example.invalid/", "invalid")])
def test_report_media_uses_its_document_base(fixture, base, status):
    _, _, folder, _ = fixture
    write_ready(folder)
    put(folder, "site/analysis/media/report-chart.png", GOOD_PNG)
    source = "report-chart.png" if status == "ready" else "hero.png"
    put(folder, onboarding.REPORT, report_for(source=source).replace("<head>", f'<head><base href="{base}">'))
    commit(folder, "Report with an explicit base URL")

    code, result = lint()
    assert result["onboarding"][0]["status"] == status
    assert code == (1 if status == "invalid" else 0)


@pytest.mark.parametrize("media", [
    "",
    "![Missing chart](../site/analysis/missing.png)",
    "![Remote chart](https://example.invalid/hero.png)",
    "`![Inline example](../site/analysis/hero.png)`",
    "```md\n![Fenced example](../site/analysis/hero.png)\n```",
    "<!-- ![Hidden example](../site/analysis/hero.png) -->",
])
def test_rich_html_alone_does_not_pass_without_analysis_media(fixture, media):
    _, _, folder, _ = fixture
    write_ready(folder)
    put(folder, onboarding.INDEX, index_for(media))
    commit(folder, "Analysis note without a visible local chart")

    code, result = lint()
    assert code == 1
    finding = result["onboarding"][0]
    assert finding["status"] == "invalid"
    assert onboarding.INDEX in finding["message"] and "image" in finding["message"]


@pytest.mark.parametrize("media", [
    '![Report chart](<charts/baseline chart.png> "Baseline")',
    "![[charts/baseline chart.png|Baseline]]",
    "![Report chart](/analysis/charts/baseline%20chart.png)",
])
def test_analysis_media_resolves_like_a_blackbox_note(fixture, media):
    _, _, folder, _ = fixture
    write_ready(folder)
    put(folder, onboarding.INDEX, index_for(media))
    put(folder, "analysis/charts/baseline chart.png", GOOD_PNG)
    commit(folder, "Local chart alongside the Analysis note")
    assert lint()[1]["onboarding"][0]["status"] == "ready"


def test_new_entry_records_creation_without_retroactive_registration(fixture):
    home, vt, folder, _ = fixture
    imported, _ = make_fixture(home, "imported")
    boxes.update(boxes.tree_path(vt), "add", {"path": str(imported)})
    created = boxes.make("Sibling", dest=str(home / "sibling"), vt_home=vt)
    gui = boxes.act(vt, {"op": "new", "title": "Copied", "dir": str(home / "copied"), "from": "fresh"})
    tree = boxes.read(boxes.tree_path(vt))
    assert schema.validator("vt-tree-1").errors(tree) == []
    rows = {entry["id"]: entry for entry in tree["tracks"]}
    assert not rows["imported"].get("onboarding")
    for entry in (created, gui):
        stamp = rows[entry["id"]]["onboarding"]
        assert stamp["initial_ref"] == git(Path(entry["folder"]), "rev-parse", "HEAD")
        assert stamp["report_version"] == boxes.ONBOARDING_REPORT_VERSION
        since = datetime.now(timezone.utc) - rules.parse_ts(stamp["created_at"])
        assert 0 <= since.total_seconds() < 60
    before = rows["fresh"]["onboarding"]
    boxes.update(boxes.tree_path(vt), "rename", {"id": "fresh", "label": "A new label"})
    assert boxes.read(boxes.tree_path(vt))["tracks"][0]["onboarding"] == before
    assert git(folder, "status", "--porcelain") == ""


def test_normal_check_enforces_onboarding_in_the_created_track(fixture, monkeypatch, capsys):
    _, _, folder, _ = fixture
    monkeypatch.chdir(folder)

    code, report, _ = check.run(["--now", "2026-11-26T05:59:59Z"])
    assert code == 0 and report.onboarding[0]["status"] == "pending"
    assert check.main([str(folder), "--now", DUE, "--json"]) == 1
    overdue = json.loads(capsys.readouterr().out)
    assert overdue["onboarding"][0]["status"] == "missing"
    assert overdue["errors"] == 1 and overdue["problems"][0]["where"] == "fresh"

    write_ready(folder)
    commit(folder, "Report and Analysis index")
    assert check.main(["--now", DUE]) == 0
    printed = capsys.readouterr().out
    assert "ready   fresh" in printed and "0 errors · 0 warnings" in printed


def test_normal_check_of_other_paths_does_not_scan_box_reports(fixture, monkeypatch):
    home, vt, folder, _ = fixture
    imported, _ = make_fixture(home, "imported")
    boxes.update(boxes.tree_path(vt), "add", {"path": str(imported)})
    subfolder = folder / "ruler"
    subfolder.mkdir()

    def unexpected_git(*args):
        pytest.fail(f"unrelated check scanned a box: {args}")

    monkeypatch.setattr(onboarding, "_git", unexpected_git)
    for args in ([str(imported)], [str(folder / "README.md")], [str(subfolder)], [str(folder), "--publishable"]):
        _, report, _ = check.run([*args, "--now", DUE])
        assert "onboarding" not in report.as_dict()


def test_a_discovery_race_still_records_local_creation(fixture, monkeypatch):
    home, vt, _, _ = fixture
    plain_git = boxes._git

    def discover_before_write(folder, *args, **kwargs):
        result = plain_git(folder, *args, **kwargs)
        if folder.name == "discovered_first" and args == ("rev-parse", "--verify", "-q", "HEAD"):
            boxes.update(boxes.tree_path(vt), "add", {"path": str(folder)})
        return result

    monkeypatch.setattr(boxes, "_git", discover_before_write)
    folder = home / "discovered_first"
    boxes.make("Raced creation", dest=str(folder), vt_home=vt)
    matches = [row for row in boxes.read(boxes.tree_path(vt))["tracks"] if row["id"] == folder.name]
    assert len(matches) == 1 and matches[0]["onboarding"]["initial_ref"] == git(folder, "rev-parse", "HEAD")
    assert matches[0]["onboarding"]["report_version"] == boxes.ONBOARDING_REPORT_VERSION
