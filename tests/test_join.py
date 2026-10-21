"""The join order of PEP 0011 §2.4 on synthetic rules: binds, branch, parent, cwd, title, repo, hint; and the tie-break.

    python3 -m pytest -q tests/test_join.py          (from the repo root)
"""

from __future__ import annotations

import unittest

from vibetracks.activity.join import ORDER, Bind, match, parse_rules

RULES = [
    parse_rules("robot", {"repos": ["github.com/example/robot"], "cwds": ["/home/fix"]}, depth=0),
    parse_rules("arm", {"branches": ["claude/arm-*", "vt/arm-*"], "cwds": ["/home/fix/arm"],
                        "titles": ["arm tracking"]}, depth=1),
    parse_rules("arm-twin", {"branches": ["claude/arm-twin-*"], "titles": ["twin"]}, depth=2),
    parse_rules("side", {"branches": ["claude/*"], "titles": ["tracking"]}, depth=0),
]


def join(**fields):
    return match(RULES, **fields)


class OrderTest(unittest.TestCase):
    def test_the_order_is_the_peps(self) -> None:
        self.assertEqual(ORDER, ("bind:human", "bind:env", "bind:agent", "branch", "parent", "cwd", "title", "repo",
                                 "hint"))

    def test_a_human_bind_beats_every_rule_and_the_latest_wins(self) -> None:
        binds = [Bind("side", "human", "2026-10-09T10:00:00Z"), Bind("arm", "env", "2026-10-09T11:00:00Z"),
                 Bind("arm-twin", "agent", "2026-10-09T12:00:00Z")]
        self.assertEqual(join(branch="claude/arm-twin-1", binds=binds), ("arm", {"by": "bind:env",
                                                                               "value": "2026-10-09T11:00:00Z"}))

    def test_an_agent_bind_is_below_a_human_one_and_above_the_rules(self) -> None:
        binds = [Bind("side", "agent", "2026-10-09T12:00:00Z")]
        self.assertEqual(join(branch="claude/arm-1", binds=binds)[0], "side")
        self.assertEqual(join(branch="claude/arm-1", binds=binds + [Bind("arm-twin", "human", "2026-10-09T09:00:00Z")])[0],
                         "arm-twin")

    def test_a_null_bind_unbinds_its_tier_and_a_vanished_track_falls_through(self) -> None:
        binds = [Bind("side", "human", "2026-10-09T10:00:00Z"), Bind(None, "human", "2026-10-09T11:00:00Z")]
        self.assertEqual(join(branch="claude/arm-1", binds=binds)[1]["by"], "branch")
        self.assertEqual(join(branch="claude/arm-1", binds=[Bind("gone", "human", "2026-10-09T11:00:00Z")])[1]["by"],
                         "branch")

    def test_branch_beats_parent(self) -> None:
        # WHY: a lane subagent of a dispatcher bound to its own track joins the track its branch names.
        self.assertEqual(join(branch="claude/arm-twin-x", parent=("a:p", "side")),
                         ("arm-twin", {"by": "branch", "value": "claude/arm-twin-*"}))

    def test_parent_beats_cwd_title_and_repo(self) -> None:
        self.assertEqual(join(branch="main", parent=("a:p", "side"), cwd="/home/fix/arm", title="twin",
                              repo="github.com/example/robot"), ("side", {"by": "parent", "value": "a:p"}))

    def test_a_parent_with_no_track_falls_through(self) -> None:
        self.assertEqual(join(branch="main", parent=("a:p", None), cwd="/home/fix/arm/sub")[1]["by"], "cwd")

    def test_cwd_longest_prefix_first(self) -> None:
        self.assertEqual(join(cwd="/home/fix/arm/sub"), ("arm", {"by": "cwd", "value": "/home/fix/arm"}))
        self.assertEqual(join(cwd="/home/fix/other"), ("robot", {"by": "cwd", "value": "/home/fix"}))
        self.assertEqual(join(cwd="/home/fix/armory"), ("robot", {"by": "cwd", "value": "/home/fix"}),
                         "a prefix matches whole path segments only: /home/fix/arm is not a prefix of /home/fix/armory")

    def test_title_then_repo_then_hint(self) -> None:
        self.assertEqual(join(title="The Twin model"), ("arm-twin", {"by": "title", "value": "twin"}))
        self.assertEqual(join(repo="github.com/example/robot"), ("robot", {"by": "repo", "value": "github.com/example/robot"}))
        self.assertEqual(join(hint="side"), ("side", {"by": "hint", "value": "side"}))
        self.assertEqual(join(hint="nope"), (None, {"by": None, "value": None}))
        self.assertEqual(join(), (None, {"by": None, "value": None}))


class TieTest(unittest.TestCase):
    def test_the_deepest_track_wins_a_branch_tie(self) -> None:
        # claude/arm-twin-1 matches side's claude/*, arm's claude/arm-* and arm-twin's claude/arm-twin-*
        self.assertEqual(join(branch="claude/arm-twin-1")[0], "arm-twin")
        self.assertEqual(join(branch="claude/arm-1")[0], "arm")

    def test_then_the_longest_pattern_then_the_id(self) -> None:
        rules = [parse_rules("b", {"branches": ["x/*"]}), parse_rules("a", {"branches": ["x/*"]}),
                 parse_rules("c", {"branches": ["x/y*"]})]
        self.assertEqual(match(rules, branch="x/yz")[0], "c")
        self.assertEqual(match(rules, branch="x/q")[0], "a")

    def test_a_title_tie_takes_the_deepest_track(self) -> None:
        self.assertEqual(join(title="arm tracking")[0], "arm", "arm (depth 1) over side (depth 0)")


class ParseTest(unittest.TestCase):
    def test_a_repo_rule_with_a_path_is_retired(self) -> None:
        rules = parse_rules("t", {"repos": ["github.com/example/robot:src/arm", "local/robot"]})
        self.assertEqual(rules.repos, ["local/robot"])
        self.assertTrue(any("retired" in p for p in rules.problems))

    def test_unknown_keys_are_named(self) -> None:
        self.assertTrue(parse_rules("t", {"paths": ["x"]}).problems)
        self.assertTrue(parse_rules("t", ["x"]).problems)


if __name__ == "__main__":
    unittest.main()
