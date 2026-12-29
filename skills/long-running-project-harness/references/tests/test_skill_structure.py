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
            "`agentscan:*`",
            "GitHub App 自动审核/关单",
            "`pull_request_target`",
            "`pull-requests: write`",
            "近期跨仓 PR 数量或未合入关闭率",
            "`shortlist` 与 `pre-implementation` 均须读完候选 Issue 的完整正文与评论",
            "每作者 1-PR 限额",
            "`--- a/`",
            "`can open a PR after #<n>`",
            "`tested patch`",
            "临时关闭待重开的让位 PR",
            "triaged",
            "`issues(labels: [...])` 为 OR 语义",
            "不能仅靠 `label:bug` 过滤",
            "`author_association` 可能显示为 `CONTRIBUTOR`",
            "20 条已合并 PR 的 `merged_by`",
            "$GOMODCACHE/golang.org/toolchain*",
            "进入隔离 worktree 预热依赖后再执行首步复现测试",
        ):
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, content)

    def test_tiered_reviewer_strategy(self):
        content = (
            SKILL_ROOT / "references" / "reviewer-strategy.md"
        ).read_text(encoding="utf-8")
        for phrase in (
            "Design Gate",
            ">100 行",
            "≥4 个文件",
            "<100 行且无上述风险的直白单点修复直接跳过",
            "Post-Code Review",
            "Anti-Bloat Brake",
            "生产代码 diff 较修订前膨胀 >50%",
            "新增锁或隐式状态字段",
            "外部开源仓改动面红线",
            "未经维护者对齐，严禁把小修复擅自扩成大重构",
            "最小根因修复",
            "最终裁决权始终在 Operator 与用户",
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
            "`statusCheckRollup: []`",
            "`state: OPEN`",
            "无异常标签或自动关单评论属正常等待态",
        ):
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, content)
