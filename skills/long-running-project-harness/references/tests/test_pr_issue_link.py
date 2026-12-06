import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "check_pr_issue_link.py"


class PrIssueLinkTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def run_cli(self, *args, event=None, output_format="json", script=None):
        env = os.environ.copy()
        env.pop("GITHUB_EVENT_PATH", None)
        if event is not None:
            env["GITHUB_EVENT_PATH"] = str(event)
        return subprocess.run(
            [sys.executable, str(script or SCRIPT), "--format", output_format, *map(str, args)],
            cwd=self.root, env=env, capture_output=True, encoding="utf-8", timeout=10,
        )

    def result(self, status, exit_code, *args, code=None, event=None, script=None):
        result = self.run_cli(*args, event=event, script=script)
        self.assertEqual(result.returncode, exit_code, result.stderr or result.stdout)
        self.assertEqual(result.stderr, "")
        payload = json.loads(result.stdout)
        self.assertEqual(set(payload), {
            "version", "status", "enabled", "mode", "matches", "exemption_reason",
            "code", "message", "exit_code",
        })
        self.assertEqual(list(payload), sorted(payload))
        self.assertEqual(payload["version"], 1)
        self.assertIsInstance(payload["enabled"], bool)
        self.assertEqual(payload["status"], status)
        self.assertEqual(payload["exit_code"], exit_code)
        self.assertEqual(payload["code"], code)
        self.assertTrue(payload["message"])
        return payload

    def write_json(self, name, value):
        path = self.root / name
        path.write_text(json.dumps(value), encoding="utf-8")
        return path

    def config(self, **policy):
        return self.write_json("harness-config.json", {"pr_checks": {"issue_link": policy}})

    def event(self, **fields):
        pr = {"title": "Change", "body": None, "draft": False,
              "user": {"login": "Maintainer"}, "labels": [{"name": "No-Issue"}]}
        return self.write_json("event.json", {"pull_request": pr | fields})

    def test_no_opt_in_ignores_environment_and_implicit_config(self):
        self.config(enabled=True)
        payload = self.result("disabled", 0, event=self.root / "absent event.json")
        self.assertFalse(payload["enabled"])
        self.assertEqual(payload["matches"], [])

    def test_config_without_section_or_disabled_needs_no_event(self):
        for data in ({}, {"deployment_profile": "github-first", "coverage": {}, "project": "custom"},
                     {"pr_checks": {}}, {"pr_checks": {"issue_link": {"enabled": False}}}):
            with self.subTest(data=data):
                path = self.write_json("config.json", data)
                self.result("disabled", 0, "--config", path, "--event-path", "absent.json")

    def test_missing_or_unreadable_config_fails_closed(self):
        for path in (self.root / "missing.json", self.root):
            with self.subTest(path=path):
                self.result("error", 2, "--config", path, code="CONFIG_MISSING")

    def test_invalid_json_and_config_schema_fail_closed(self):
        configs = [
            "{", '{"pr_checks": NaN}', "[]",
            '{"pr_checks": null}', '{"pr_checks": {"other": {}}}',
            '{"pr_checks": {"issue_link": []}}', '{"pr_checks": {"issue_link": {}}}',
        ]
        path = self.root / "config.json"
        for contents in configs:
            with self.subTest(contents=contents):
                path.write_text(contents, encoding="utf-8")
                self.result("error", 2, "--config", path, code="CONFIG_INVALID")
        path.write_bytes(b"\xff")
        self.result("error", 2, "--config", path, code="CONFIG_INVALID")

    def test_policy_fields_are_validated_even_when_disabled(self):
        policies = [
            {"enabled": 0}, {"enabled": 1}, {"enabled": "false"},
            {"mode": "off"}, {"mode": None}, {"mode": []}, {"typo": True},
            {"exempt_labels": "label"}, {"exempt_labels": [""]},
            {"exempt_authors": [12]}, {"exempt_authors": [" "]},
            {"allow_draft_skip": 0}, {"allow_title_ref": 1}, {"allow_plain_ref": "true"},
        ]
        for policy in policies:
            with self.subTest(policy=policy):
                path = self.config(**({"enabled": False} | policy))
                self.result("error", 2, "--config", path, code="CONFIG_INVALID")

    def test_config_conflicts_with_cli_enable_or_policy_overrides(self):
        path = self.config(enabled=False)
        overrides = [
            ("--enabled",), ("--mode", "block"), ("--mode", "invalid"), ("--exempt-label", "test"),
            ("--exempt-author", "test"), ("--no-draft-skip",),
            ("--allow-title-ref",), ("--allow-plain-ref",),
        ]
        for args in overrides:
            with self.subTest(args=args):
                self.result("error", 2, "--config", path, *args, code="ARGS_CONFLICT")
        for args in overrides[1:]:
            with self.subTest(disabled_override=args):
                self.result("error", 2, *args, code="ARGS_CONFLICT")
        for flag in ("--exempt-label", "--exempt-author"):
            with self.subTest(empty_flag=flag):
                self.result("error", 2, "--enabled", flag, " ", "--pr-body", "No issue", code="ARGS_INVALID")

    def test_config_policy_enables_and_applies_options(self):
        path = self.config(enabled=True, mode="warn", allow_draft_skip=False,
                           allow_title_ref=True, allow_plain_ref=True,
                           exempt_labels=["release"], exempt_authors=["bot"])
        self.result("warn", 0, "--config", path, "--pr-body", "", "--draft")
        self.result("passed", 0, "--config", path, "--pr-title", "Work #27", "--draft")
        for flag, value, reason in (("--label", "RELEASE", "exempt_label"),
                                    ("--author", "BoT", "exempt_author")):
            with self.subTest(flag=flag):
                payload = self.result("exempt", 0, "--config", path, "--pr-body", "", flag, value)
                self.assertEqual(payload["exemption_reason"], reason)

    def test_portable_standalone_script_with_explicit_enable(self):
        copy = self.root / SCRIPT.name
        shutil.copyfile(SCRIPT, copy)
        payload = self.result("passed", 0, "--enabled", "--pr-body", "Closes #123", script=copy)
        self.assertTrue(payload["enabled"])
        self.assertEqual(payload["mode"], "block")
        self.assertEqual(sorted(path.name for path in self.root.iterdir()), [copy.name])

    def test_reference_forms_and_lists(self):
        examples = [
            ("Closes #123", ["#123"]), ("Fixes owner/repo#45", ["owner/repo#45"]),
            ("rEfS: https://github.com/org/repo/issues/67", ["https://github.com/org/repo/issues/67"]),
            ("Related to https://github.com/my-org/my_repo.v2/issues/7/?a=1#top",
             ["https://github.com/my-org/my_repo.v2/issues/7/?a=1#top"]),
            ("Part of https://github.com/org/repo/issues/8/", ["https://github.com/org/repo/issues/8/"]),
            ("Closes #12, #34", ["#12", "#34"]),
            ("Fixes #12 and #34", ["#12", "#34"]),
            ("Closes #12, org/repo#34, and #56.\nTracking: #78",
             ["#12", "org/repo#34", "#56", "#78"]),
            ("Issue:\n#123", ["#123"]),
        ]
        for body, expected in examples:
            with self.subTest(body=body):
                payload = self.result("passed", 0, "--enabled", "--pr-body", body)
                self.assertEqual(payload["matches"], expected)

    def test_all_relation_keywords(self):
        words = ("close", "closes", "closed", "fix", "fixes", "fixed", "resolve", "resolves",
                 "resolved", "ref", "refs", "references", "relates to", "related to", "part of",
                 "issue", "tracking")
        body = "\n".join(f"{word.upper()}: #{n}" for n, word in enumerate(words, 1))
        payload = self.result("passed", 0, "--enabled", "--pr-body", body)
        self.assertEqual(payload["matches"], [f"#{n}" for n in range(1, len(words) + 1)])

    def test_comments_and_code_are_ignored_in_both_modes(self):
        body = (
            "<!-- Closes #1\n```\nFixes #2\n-->\n"
            "````markdown\nRefs #3\n```\nCloses #4\n``````\n"
            "  ~~~~ text\r\nCloses #5\r\n~~~\r\nCloses #6\r\n  ~~~~\r\n"
            "`Closes #7` and ``literal ` Closes #8``\n"
            "`Closes\n#9`\n"
            "- ~~~text\n  Refs #11\n  ~~~\n"
            "- Example:\n    ```text\n    Closes #12\n    ```\n"
            "> ```text\n> Fixes #13\n> ```\n"
        )
        for flags in ((), ("--allow-plain-ref",)):
            with self.subTest(flags=flags):
                self.result("failed", 1, "--enabled", "--pr-body", body, *flags)
                payload = self.result("passed", 0, "--enabled", "--pr-body", body + "Closes #10", *flags)
                self.assertEqual(payload["matches"], ["#10"])

    def test_unclosed_markup_and_inline_comment_marker(self):
        for body in ("<!--\nCloses #1", "```text\nCloses #1", "~~~\nCloses #1"):
            with self.subTest(body=body):
                self.result("failed", 1, "--enabled", "--pr-body", body)
        for body in ("`<!-- code`\nCloses #1", "```text\n<!--\n```\nCloses #1", "`\nCloses #1"):
            with self.subTest(body=body):
                self.result("passed", 0, "--enabled", "--pr-body", body)

    def test_zero_embedded_and_non_issue_urls_do_not_match(self):
        body = (
            "Closes #0\nFixes #012\nCloses #12abc\nCloses word#12\nRefs #12_foo\n"
            "Fixes org/repo#0\nCloses https://github.com/org/repo/issues/0\n"
            "Refs https://github.com/org/repo/issues/12suffix\n"
            "Refs https://github.com/org/repo/issues/12/comments\n"
            "Refs https://github.com/org/repo/issues/12/%63omments\n"
            "Refs https://github.com/org/repo/pull/12\n"
            "Refs https://github.com.invalid/org/repo/issues/12\n"
            "Refs prefixhttps://github.com/org/repo/issues/12\n"
            "Refs /org/repo#12\nRefs placeholder/remainder/repo#12"
        )
        for flags in ((), ("--allow-plain-ref",)):
            with self.subTest(flags=flags):
                self.result("failed", 1, "--enabled", "--pr-body", body, *flags)
        self.result("failed", 1, "--enabled", "--pr-body", "discloses #12 and prefixrefs #13")

    def test_block_and_warn_modes(self):
        block = self.result("failed", 1, "--enabled", "--pr-body", "A change")
        warn = self.result("warn", 0, "--enabled", "--mode", "warn", "--pr-body", "A change")
        self.assertEqual((block["mode"], warn["mode"]), ("block", "warn"))
        self.assertEqual(block["matches"], [])
        self.assertEqual(warn["matches"], [])
        self.result("error", 2, "--enabled", "--mode", "invalid", code="ARGS_INVALID")

    def test_exemptions_are_case_insensitive_and_ordered(self):
        event = self.event(draft=True, body="Closes #12")
        flags = ("--enabled", "--event-path", event, "--exempt-author", "other",
                 "--exempt-author", "MAINTAINER", "--exempt-label", "other",
                 "--exempt-label", "no-issue")
        cases = [("draft_pr", ()), ("exempt_author", ("--no-draft-skip",)),
                 ("exempt_label", ("--no-draft-skip", "--author", "other-person"))]
        for reason, extra in cases:
            with self.subTest(reason=reason):
                payload = self.result("exempt", 0, *flags, *extra)
                self.assertEqual(payload["exemption_reason"], reason)
                self.assertEqual(payload["matches"], [])
        self.result("failed", 1, "--enabled", "--pr-body", "", "--draft", "--no-draft-skip")

    def test_title_and_plain_references_are_independent_opt_ins(self):
        self.result("failed", 1, "--enabled", "--pr-title", "Closes #12")
        self.result("passed", 0, "--enabled", "--allow-title-ref", "--pr-title", "Closes #12")
        self.result("failed", 1, "--enabled", "--allow-title-ref", "--pr-title", "`Closes #12`")
        self.result("failed", 1, "--enabled", "--allow-title-ref", "--pr-title", "Work #12")
        self.result("failed", 1, "--enabled", "--allow-plain-ref", "--pr-title", "Work #12")
        self.result("passed", 0, "--enabled", "--allow-title-ref", "--allow-plain-ref",
                    "--pr-title", "Work #12")
        body = "See (#12), org/repo#13, or <https://github.com/org/repo/issues/14#note>."
        self.result("failed", 1, "--enabled", "--pr-body", body)
        payload = self.result("passed", 0, "--enabled", "--allow-plain-ref", "--pr-body", body)
        self.assertEqual(payload["matches"], ["#12", "org/repo#13", "https://github.com/org/repo/issues/14#note"])

    def test_event_environment_explicit_path_and_overrides(self):
        event = self.event(title="Refs #12", body="Closes #13")
        payload = self.result("passed", 0, "--enabled", event=event)
        self.assertEqual(payload["matches"], ["#13"])
        payload = self.result("passed", 0, "--enabled", "--event-path", event,
                              "--pr-body", "Fixes #14", "--pr-title", "Refs #15", "--allow-title-ref",
                              event=self.root / "missing.json")
        self.assertEqual(payload["matches"], ["#14", "#15"])
        self.result("failed", 1, "--enabled", "--pr-body", "", event=event)
        self.result("failed", 1, "--enabled", "--pr-title", "Fixes #16", event=event)
        self.result("failed", 1, "--enabled", "--event-path", self.event(body=None))

    def test_corrupt_missing_or_non_pr_event_fails_closed(self):
        path = self.root / "broken-event.json"
        self.result("error", 2, "--enabled", event=path, code="EVENT_INVALID")
        for contents in (b"{", b"\xff", b"[]", b"{}", b'{"pull_request": []}', b'{"pull_request": {}}'):
            with self.subTest(contents=contents):
                path.write_bytes(contents)
                self.result("error", 2, "--enabled", "--event-path", path, code="EVENT_INVALID")
        for fields in ({"draft": 1}, {"title": []}, {"body": 1}, {"user": []},
                       {"user": {"login": 12}}, {"labels": {}}, {"labels": [{"name": 12}]}):
            with self.subTest(fields=fields):
                self.result("error", 2, "--enabled", event=self.event(**fields), code="EVENT_INVALID")

    def test_body_file_and_input_errors(self):
        path = self.root / "body with spaces.txt"
        path.write_text("需求\nCloses #123", encoding="utf-8")
        self.result("passed", 0, "--enabled", "--pr-body-file", path, event=self.root / "missing.json")
        self.result("error", 2, "--enabled", "--pr-body-file", path, "--pr-body", "",
                    code="ARGS_CONFLICT")
        self.result("error", 2, "--enabled", code="INPUT_MISSING")
        self.result("error", 2, "--enabled", "--pr-body-file", self.root / "missing.txt",
                    code="INPUT_INVALID")

    def test_text_output_is_default_and_json_is_ascii_safe(self):
        result = subprocess.run([sys.executable, str(SCRIPT)], cwd=self.root,
                                capture_output=True, encoding="utf-8", timeout=10)
        self.assertEqual(result.returncode, 0)
        self.assertIn("disabled", result.stdout)
        self.assertNotIn("passed", result.stdout)
        body = "Refs https://github.com/org/repo/issues/7#说明"
        result = self.run_cli("--enabled", "--pr-body", body, output_format="text")
        self.assertEqual(result.returncode, 0)
        self.assertIn("passed", result.stdout)
        result = self.run_cli("--enabled", "--pr-body", body)
        self.assertTrue(result.stdout.isascii())
        self.assertEqual(json.loads(result.stdout)["matches"], [body.split()[1]])
