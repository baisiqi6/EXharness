"""Check that invoke-coding-agents ships as an independently copyable skill."""

from pathlib import Path, PureWindowsPath
import re
import shutil
import tempfile
import unittest
from urllib.parse import unquote


ROOT = Path(__file__).resolve().parents[2]
CODE_BLOCK_OR_SPAN = re.compile(
    r"(?ms)^ {0,3}(`{3,}|~{3,})[^\n]*\n.*?^ {0,3}\1[ \t]*$|`[^`\n]+`"
)
INLINE_LINK = re.compile(
    r"\[[^\]\n]*\]\(\s*(?:<([^>\n]+)>|((?:[^\s()]|\([^()\s]*\))+))"
    r"(?:[ \t]+[^\n)]*)?\)"
)
LINK_DEFINITION = re.compile(
    r"(?m)^ {0,3}\[[^\]\n]+\]:[ \t]*(?:\n[ \t]*)?(?:<([^>\n]+)>|(\S+))"
)
MACHINE_PATH = re.compile(r"/Users/|/home/|(?<![A-Za-z0-9_])[A-Za-z]:[\\/]")


def _extract_links(content: str) -> list[tuple[str, bool]]:
    """Return (raw_target, counts_for_reachability) pairs outside code blocks/spans.

    Reference link definitions are validated for containment and file existence,
    while reachability requires an explicit inline Markdown link so unused,
    quoted, or shadowed definitions cannot falsely mark a reference reachable.
    """
    prose = CODE_BLOCK_OR_SPAN.sub("", content)
    links: list[tuple[str, bool]] = []
    for bracketed, bare in INLINE_LINK.findall(prose):
        links.append((bracketed or bare, True))
    for bracketed, bare in LINK_DEFINITION.findall(prose):
        links.append((bracketed or bare, False))
    return links


def _collect_link_and_reachability_errors(copied: Path) -> list[str]:
    copied = copied.resolve()
    errors: list[str] = []
    pending = [copied / "SKILL.md"]
    visited: set[Path] = set()
    while pending:
        doc = pending.pop().resolve()
        if doc in visited:
            continue
        if not doc.is_relative_to(copied):
            errors.append(f"{doc}: escapes skill directory")
            continue
        if not doc.is_file():
            errors.append(f"{doc.relative_to(copied)}: missing document")
            continue
        visited.add(doc)
        rel_doc = doc.relative_to(copied)
        content = doc.read_text(encoding="utf-8")
        for raw, reachable in _extract_links(content):
            if raw.startswith(("https://", "http://", "mailto:")):
                continue
            path = unquote(re.split(r"[?#]", raw, maxsplit=1)[0]).replace("\\", "/")
            if not path:
                continue
            if PureWindowsPath(path).anchor:
                errors.append(f"{rel_doc} -> {raw}: absolute link target")
                continue
            if path.lower().startswith("file:"):
                errors.append(f"{rel_doc} -> {raw}: absolute file URL")
                continue
            resolved = (doc.parent / path).resolve()
            if not resolved.is_relative_to(copied):
                errors.append(f"{rel_doc} -> {raw}: link escapes skill directory")
                continue
            if not resolved.is_file():
                errors.append(f"{rel_doc} -> {raw}: target is not an existing file")
                continue
            if reachable and resolved.suffix.lower() == ".md":
                pending.append(resolved)
    bundled = {doc.resolve() for doc in (copied / "references").rglob("*.md")}
    if not bundled:
        errors.append("references/: bundled reference guidance is missing")
    for doc in sorted(bundled - visited):
        errors.append(f"{doc.relative_to(copied)}: unreachable bundled guidance")
    return errors


class SkillPackagingTests(unittest.TestCase):
    def test_discovery_metadata(self):
        content = (ROOT / "SKILL.md").read_text(encoding="utf-8")
        self.assertTrue(content.startswith("---\n"))
        block, closing, body = content[4:].partition("\n---\n")
        self.assertTrue(closing, "Missing frontmatter closing delimiter")
        fields = dict(
            line.split(": ", 1)
            for line in block.splitlines()
            if ": " in line and not line.startswith(" ")
        )
        self.assertEqual(fields.get("name"), "invoke-coding-agents")
        description = fields.get("description", "")
        self.assertTrue(description.startswith("Use when "), description)
        self.assertLessEqual(len(description), 500)
        self.assertRegex(body, r"(?m)^## 可选集成（非依赖）$")
        self.assertIn("不要求、不检查、也不调用任何其他 skill", body)

    def test_single_directory_copy_has_reachable_guidance(self):
        with tempfile.TemporaryDirectory() as directory:
            copied = Path(directory).resolve() / ROOT.name
            shutil.copytree(ROOT, copied, symlinks=True)
            self.assertEqual(_collect_link_and_reachability_errors(copied), [])

    def test_link_checks_handle_directory_multiline_and_reference_links(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory).resolve()
            cases = [
                (
                    "directory-link",
                    lambda text: text + "\n[dir](references/)\n",
                    "not an existing file",
                ),
                (
                    "multiline-escape",
                    lambda text: text
                    + "\n[review][strategy]\n\n[strategy]:\n  ../other-skill/doc.md\n",
                    "escapes skill directory",
                ),
                (
                    "unused-ref-definition",
                    lambda text: text.replace(
                        "[codex.md](references/codex.md)", "`codex.md`"
                    )
                    + "\n[unused]: references/codex.md\n",
                    "unreachable bundled guidance",
                ),
                (
                    "backtick-inline-link",
                    lambda text: text.replace(
                        "[codex.md](references/codex.md)",
                        "`[codex.md](references/codex.md)`",
                    ),
                    "unreachable bundled guidance",
                ),
                (
                    "shadowed-or-quoted-ref-definition",
                    lambda text: text.replace(
                        "[codex.md](references/codex.md)", "`[guide]`"
                    )
                    + "\n[guide]: references/omp.md\n[guide]: references/codex.md\n",
                    "unreachable bundled guidance",
                ),
            ]
            for name, mutate, expected_fragment in cases:
                with self.subTest(case=name):
                    copied = base / name / ROOT.name
                    shutil.copytree(ROOT, copied, symlinks=True)
                    skill_md = copied / "SKILL.md"
                    skill_md.write_text(
                        mutate(skill_md.read_text(encoding="utf-8")), encoding="utf-8"
                    )
                    errors = _collect_link_and_reachability_errors(copied)
                    self.assertTrue(
                        any(expected_fragment in err for err in errors),
                        f"Expected {expected_fragment!r} in {errors!r}",
                    )

    def test_published_docs_do_not_contain_machine_paths(self):
        docs = [ROOT / "SKILL.md", *sorted((ROOT / "references").rglob("*.md"))]
        for doc in docs:
            with self.subTest(document=doc.relative_to(ROOT)):
                self.assertNotRegex(doc.read_text(encoding="utf-8"), MACHINE_PATH)

    def test_codex_writable_worker_recovery_guidance(self):
        content = (ROOT / "references" / "codex.md").read_text(encoding="utf-8")
        worker, _, session = content.partition("## Session 与输出\n")
        recovery = worker.partition("宿主机重启或断连后防双写")[2]
        self.assertRegex(recovery, r"`(?:pgrep|ps)`")
        self.assertIn("worker-attempt2.jsonl", recovery)
        self.assertIn("codex exec resume", session)
        self.assertIn('-c sandbox_mode="workspace-write" -c approval_policy="never"', session)

    def test_agent_metadata_is_packaged(self):
        metadata = ROOT / "agents" / "openai.yaml"
        self.assertTrue(metadata.is_file())
        content = metadata.read_text(encoding="utf-8")
        for field in ("display_name", "short_description"):
            with self.subTest(field=field):
                self.assertRegex(content, rf"(?m)^[ \t]*{field}:")


if __name__ == "__main__":
    unittest.main()
