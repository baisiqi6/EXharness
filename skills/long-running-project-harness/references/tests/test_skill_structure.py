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
