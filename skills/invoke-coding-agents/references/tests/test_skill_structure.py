"""Regression checks for CLI invocation guidance."""

from pathlib import Path
import unittest


REFERENCES = Path(__file__).resolve().parents[1]


class SkillStructureTests(unittest.TestCase):
    def test_codex_effort_and_project_document_budget(self):
        content = (REFERENCES / "codex.md").read_text(encoding="utf-8")
        self.assertIn("--effort <LEVEL>", content)
        self.assertIn("-c project_doc_max_bytes=65536", content)

    def test_codex_writable_worker_guidance(self):
        content = (REFERENCES / "codex.md").read_text(encoding="utf-8")
        for phrase in (
            "文件白名单与验收命令",
            "请直接读取并修改 <file-allowlist> 内的文件",
            "--reasoning-summary auto",
            "-o <last.txt>",
            "reasoning_output_tokens=0",
            "工作树零 diff",
            "暂停派单",
            "不得静默切换",
            "go mod download",
            "GOCACHE=/tmp/<task>-gocache",
            "MSB1025",
            "Operator 在宿主机跑测试",
        ):
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, content)

    def test_codex_resume_working_directory(self):
        content = (REFERENCES / "codex.md").read_text(encoding="utf-8")
        for phrase in (
            "`codex exec resume` 不接受 `--cd` 参数",
            "cd '<worktree-dir>'",
            "Not inside a trusted directory",
        ):
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, content)

    def test_omp_port_binding_validation(self):
        content = (REFERENCES / "omp.md").read_text(encoding="utf-8")
        self.assertIn("进程内 transport", content)
        self.assertIn("由 Operator 在宿主机补跑集成验证", content)

    def test_agy_headless_review_and_resume_guidance(self):
        content = (REFERENCES / "agy.md").read_text(encoding="utf-8")
        for phrase in (
            "`-p` / `--print` 必须放在命令末尾紧跟 prompt",
            "--mode plan",
            "--sandbox",
            "--add-dir",
            "--disable-slash-commands",
            "warning: --mode plan has no effect while slash command expansion is disabled.",
            "严禁调用终端 / Bash",
            "覆盖目标仓库 `AGENTS.md`",
            "invoke_subagent",
            "schedule",
            "`response` 非空且 `denied_actions` 为空",
            "read_file",
            "--output-format stream-json",
            "--output-format json",
            "顶层 `conversation_id`",
            "step_update",
            "--print-timeout 300s",
            "DEADLINE_EXCEEDED",
            "--resume",
        ):
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, content)

    def test_skill_requires_reporting_cli_contract_drift(self):
        skill_md = (REFERENCES.parent / "SKILL.md").read_text(encoding="utf-8")
        for phrase in (
            "禁止静默吞掉 CLI 契约漂移",
            "CLI 契约偏差",
            "获用户授权",
            "https://github.com/baisiqi6/EXharness/issues",
        ):
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, skill_md)

    def test_refreshed_provider_cli_contracts(self):
        zcode = (REFERENCES / "zcode.md").read_text(encoding="utf-8")
        self.assertIn("--disallowed-tools 'Bash Edit Write'", zcode)
        self.assertIn("`guarded`", zcode)
        self.assertNotIn("--allowed-tools 'Read", zcode)
        self.assertNotIn("--max-turns 20", zcode)
        self.assertNotIn("--max-turns 40", zcode)

        omp = (REFERENCES / "omp.md").read_text(encoding="utf-8")
        self.assertIn("--tools=read,bash,grep,glob,find", omp)
        self.assertNotIn("--tools=read,bash,search,find", omp)
        self.assertIn("--no-context-files", omp)
        self.assertIn("--restore=", omp)

        grok = (REFERENCES / "grok.md").read_text(encoding="utf-8")
        self.assertIn("--permission-mode plan", grok)
        self.assertIn("--sandbox <PROFILE>", grok)
        self.assertIn("stream-json", grok)
        self.assertNotIn("`--always-approve`、`--yolo`", grok)

        codex = (REFERENCES / "codex.md").read_text(encoding="utf-8")
        self.assertIn("which -a codex", codex)
        self.assertIn("--no-subagents", codex)

        qoder = (REFERENCES / "qoder.md").read_text(encoding="utf-8")
        self.assertIn("可变长参数", qoder)
