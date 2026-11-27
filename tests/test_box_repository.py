"""The workspace file browser is owner-only and uses the visible dashboard's commit."""

import json
from unittest.mock import patch
from urllib.parse import urlencode

from vibetracks.core import box_sites, boxes

from .test_box_sites import make_package_box
from .test_boxes import git
from .test_vt_serve import Server


def test_repository_routes_pin_the_visible_commit_and_ignore_worktree_changes(tmp_path):
    folder = make_package_box(tmp_path, "context_agent", "Context Agent")
    guide = folder / "AGENT.md"
    guide.write_text("# Committed working instructions\n", encoding="utf-8")
    skill = folder / "skills" / "read results" / "SKILL.md"
    skill.parent.mkdir(parents=True)
    skill.write_text("# Read committed results\n", encoding="utf-8")
    git(folder, "add", "--", "AGENT.md", "skills")
    git(folder, "commit", "-qm", "Add context")
    ref = git(folder, "rev-parse", "HEAD")
    guide.write_text("# New Git head\n", encoding="utf-8")
    git(folder, "commit", "-qam", "New dashboard pending")
    new_ref = git(folder, "rev-parse", "HEAD")
    guide.write_text("# Uncommitted draft\n", encoding="utf-8")
    (folder / "draft.md").write_text("untracked draft", encoding="utf-8")

    with patch.object(box_sites, "_room", return_value=False):
        server = Server(tmp_path / "owner")
        try:
            path = boxes.tree_path(server.config.vt_home)
            tree, _ = boxes.apply(boxes.read(path), "add", {"path": str(folder)})
            boxes.write(path, tree)
            site = box_sites.box_dir(box_sites.root(server.config.vt_home), folder) / ref
            site.mkdir(parents=True)
            (site / "index.html").write_text("Visible revision", encoding="utf-8")
            base = "/box/context_agent/data/"
            status, headers, body = server.request("GET", base + "repo-files.json")
            assert status == 200
            assert headers["cache-control"] == "no-store"
            assert headers["cross-origin-resource-policy"] == "same-origin"
            listing = json.loads(body)
            assert listing["ref"] == ref
            assert listing["overview"] == "AGENT.md"
            assert "skills/read results/SKILL.md" in {row["path"] for row in listing["files"]}
            assert "draft.md" not in {row["path"] for row in listing["files"]}
            assert server.request("GET", base + "repo-files.json", headers={"Sec-Fetch-Site": "cross-site"})[0] == 403

            def preview(path, revision=ref):
                return server.request("GET", base + "repo-file.json?" + urlencode({"ref": revision, "path": path}))

            status, _, body = preview("AGENT.md")
            assert status == 200
            assert json.loads(body)["text"] == "# Committed working instructions\n"
            assert json.loads(preview("skills/read results/SKILL.md")[2])["text"] == "# Read committed results\n"
            assert preview("AGENT.md", new_ref)[0] == 409
            assert preview("draft.md")[0] == 404
            assert preview("../AGENT.md")[0] == 404
            assert preview(".git/config")[0] == 404
            assert server.request("GET", base + "repo-file.json?path=AGENT.md")[0] == 409
        finally:
            server.close()


def test_a_share_cannot_browse_an_owner_repository(tmp_path):
    server = Server(tmp_path, audience="share")
    try:
        for endpoint in ("repo-files.json", "repo-file.json"):
            status, _, _ = server.request("GET", f"/box/context_agent/data/{endpoint}")
            assert status == 404
    finally:
        server.close()
