"""Regression checks for community contribution guidance."""

from pathlib import Path
import unittest


SKILL_ROOT = Path(__file__).resolve().parents[2]


class SkillStructureTests(unittest.TestCase):
    def test_candidate_preflight_and_collision_guidance(self):
        content = (
            SKILL_ROOT / "references" / "candidate-collision-check.md"
        ).read_text(encoding="utf-8")
        for phrase in (
            "has_pull_requests, has_issues, pull_request_creation_policy",
            "has_pull_requests",
            "collaborators_only",
            "gh auth refresh -s read:project",
            "GOTOOLCHAIN=local",
            "issues(first: 30)",
            "timelineItems(first: 20)",
            "repository { nameWithOwner }",
            "先开 PR 后开 Issue",
            "ASSIGNED_EVENT",
            "agentscan-action",
            "不自动重试或代为申诉",
            "24–72 小时",
            "首个 PR 合入前默认单发（`WIP=1`）",
            "轻量实编或实跑复现",
            "评论者名下是否存在同名 fork",
            "3–5 个近期 `closed-unmerged` PR",
            "需先按上游规则留言请求改派",
        ):
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, content)

    def test_noninteractive_fork_guidance(self):
        content = (
            SKILL_ROOT / "subskills" / "github-collaboration" / "SKILL.md"
        ).read_text(encoding="utf-8")
        self.assertIn(
            "gh repo fork <owner>/<repo> --default-branch-only --clone=false",
            content,
        )

    def test_external_pr_delivery_guidance(self):
        content = (
            SKILL_ROOT / "subskills" / "github-collaboration" / "SKILL.md"
        ).read_text(encoding="utf-8")
        for phrase in (
            "首个 PR 合入前默认单发（`WIP=1`）",
            "15–30 秒",
            "state、labels 与新评论",
        ):
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, content)
