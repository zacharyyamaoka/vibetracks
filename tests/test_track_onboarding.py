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


def report_for(track="fresh", source="hero.png"):
    sections = "".join(f'<section id="{name}"><h2>{title}</h2><p>{body}</p></section>'
                       for name, (title, body) in REVIEW.items())
    return (f'<!doctype html><html lang="en"><head><meta name="{onboarding.MARKER}" content="{track}"></head>'
            f'<body><h1>New Track Report</h1>{sections}'
            f'<img src="{source}" alt="Objective baseline chart"></body></html>\n')


def write_ready(folder):
    put(folder, onboarding.REPORT, report_for())
    put(folder, onboarding.INDEX, index_for())
    put(folder, "site/analysis/hero.png", GOOD_PNG)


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
