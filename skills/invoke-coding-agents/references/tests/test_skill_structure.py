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

    def test_omp_port_binding_validation(self):
        content = (REFERENCES / "omp.md").read_text(encoding="utf-8")
        self.assertIn("进程内 transport", content)
        self.assertIn("由 Operator 在宿主机补跑集成验证", content)
