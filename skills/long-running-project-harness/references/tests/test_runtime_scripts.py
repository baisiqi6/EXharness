from __future__ import annotations

import argparse
import errno
import hashlib
import importlib.util
import json
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path, PureWindowsPath
from unittest import mock


REFERENCES_DIR = Path(__file__).resolve().parents[1]
SKILL_DIR = REFERENCES_DIR.parent
SCRIPTS_DIR = REFERENCES_DIR / "scripts"


def replace_placeholders(text: str) -> str:
    return (
        text.replace("{{PROJECT_ROOT_DEPTH}}", "2")
        .replace("{{HARNESS_ROOT}}", "docs/project-harness")
        .replace("{{SCRIPTS_DIR}}", "scripts/harness")
        .replace("{{PROJECT_NAME}}", "fixture-project")
    )


def base_item(item_id: str, status: str = "todo", **overrides: object) -> dict:
    item = {
        "id": item_id,
        "title": f"Item {item_id}",
        "status": status,
        "priority": "p0",
        "owner": None,
        "selected_in_session": None,
        "updated_at": "2026-05-12",
        "dependencies": [],
        "blocked_by": [],
        "blocked_reason": None,
        "acceptance": "Acceptance is objective.",
        "verification": "Run configured tests.",
        "handoff": "Continue from the current plan.",
    }
    item.update(overrides)
    return item


def write_json(path: Path, data: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


class HarnessRuntimeTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tempdir = tempfile.TemporaryDirectory()
        self.project = Path(self.tempdir.name)
        self.script_dir = self.project / "scripts" / "harness"
        self.harness = self.project / "docs" / "project-harness"
        self.script_dir.mkdir(parents=True)
        self.harness.mkdir(parents=True)
        (self.harness / "current").mkdir()
        (self.harness / "tasks").mkdir()

        for source in SCRIPTS_DIR.iterdir():
            if not source.is_file() or source.suffix == ".pyc":
                continue
            target = self.script_dir / source.name
            body = replace_placeholders(source.read_text(encoding="utf-8"))
            target.write_text(body, encoding="utf-8")
            if source.name == "harnessctl":
                target.chmod(target.stat().st_mode | 0o111)

        (self.harness / "progress.md").write_text(
            "# Progress\n\n## Current Status\n\nFixture ready.\n\n## Blockers\n\n- None.\n",
            encoding="utf-8",
        )
        write_json(
            self.harness / "harness-config.json",
            {
                "commands": {},
                "runtime": {
                    "session_init_commands": ["typecheck", "test"],
                    "lease_ttl_minutes": 120,
                },
                "git": {
                    "base_branch": "main",
                    "branch_namespace": "agent/{owner}/{item_id}",
                },
                "message_bus": {
                    "event_log": "docs/project-harness/events.jsonl",
                    "visible_bus": "discord-or-kook",
                },
            },
        )

    def tearDown(self) -> None:
        self.tempdir.cleanup()

    def run_harness(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [str(self.script_dir / "harnessctl"), *args],
            cwd=self.project,
            text=True,
            capture_output=True,
        )

    def write_checklist(self, items: list[dict]) -> None:
        self.write_checklist_file("mvp-checklist.json", items)

    def write_checklist_file(self, filename: str, items: list[dict]) -> None:
        write_json(
            self.harness / filename,
            {
                "project": "fixture-project",
                "harness_root": "docs/project-harness",
                "updated_at": "2026-05-12",
                "items": items,
            },
        )

    def write_plan(self, relative_path: str, body: str) -> Path:
        plan = self.harness / relative_path
        plan.parent.mkdir(parents=True, exist_ok=True)
        plan.write_text(body, encoding="utf-8")
        return plan

    def read_checklist(self) -> dict:
        return json.loads((self.harness / "mvp-checklist.json").read_text(encoding="utf-8"))

    def read_checklist_file(self, filename: str) -> dict:
        return json.loads((self.harness / filename).read_text(encoding="utf-8"))

    def load_harness_common(self):
        """Load the instantiated harness_common module in-process (for
        failpoint tests); the script directory is on sys.path only during load."""
        sys.path.insert(0, str(self.script_dir))
        try:
            spec = importlib.util.spec_from_file_location(
                "hc_under_test", self.script_dir / "harness_common.py"
            )
            module = importlib.util.module_from_spec(spec)
            sys.modules[spec.name] = module
            spec.loader.exec_module(module)
            return module
        finally:
            sys.path.remove(str(self.script_dir))

    def load_checklist_items(self):
        """Load the instantiated checklist_items module in-process."""
        common = self.load_harness_common()
        sys.path.insert(0, str(self.script_dir))
        try:
            spec = importlib.util.spec_from_file_location(
                "checklist_items_under_test", self.script_dir / "checklist_items.py"
            )
            module = importlib.util.module_from_spec(spec)
            sys.modules[spec.name] = module
            # Other suites can import the undistributed source template.
            # Bind this fixture's rendered runtime explicitly, never a cached
            # module belonging to another project or temporary worktree.
            with mock.patch.dict(sys.modules, {"harness_common": common}):
                spec.loader.exec_module(module)
            return module
        finally:
            sys.path.remove(str(self.script_dir))

    def test_repo_relative_locator_is_portable_on_windows(self) -> None:
        hc = self.load_harness_common()
        root = PureWindowsPath("C:/work/project")
        plan = root / "docs/project-harness/tasks/portable/plan.md"
        with mock.patch.object(hc, "project_root", return_value=root):
            self.assertEqual(hc.rel(plan), "docs/project-harness/tasks/portable/plan.md")

    def test_write_text_preserves_utf8_artifact_bytes(self) -> None:
        hc = self.load_harness_common()
        packet = self.harness / "current" / "portable-packet.md"
        for body in ("# 审查\n\nCanonical artifact.\n", "LF\nExplicit CRLF\r\nEnd\n"):
            with self.subTest(body=body):
                hc.write_text(packet, body)
                self.assertEqual(packet.read_bytes(), body.encode("utf-8"))

    def read_events(self) -> list[dict]:
        path = self.harness / "events.jsonl"
        return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]

    def test_legacy_checklist_still_validates(self) -> None:
        checklist = {
            "project": "legacy",
            "harness_root": "docs/project-harness",
            "updated_at": "2026-05-12",
            "items": [base_item("mvp-001")],
        }
        path = self.project / "legacy.json"
        write_json(path, checklist)

        result = subprocess.run(
            [sys.executable, str(SKILL_DIR / "scripts" / "validate-checklist.py"), str(path)],
            text=True,
            capture_output=True,
        )

        self.assertEqual(result.returncode, 0, result.stderr)

    def test_extended_checklist_validates(self) -> None:
        checklist = {
            "project": "extended",
            "harness_root": "docs/project-harness",
            "updated_at": "2026-05-12",
            "items": [
                base_item(
                    "mvp-001",
                    "doing",
                    owner="codex",
                    selected_in_session="codex-1",
                    workflow={"status": "running", "updated_at": "2026-05-12"},
                    lease={
                        "owner": "codex",
                        "session": "codex-1",
                        "acquired_at": "2026-05-12T00:00:00Z",
                        "expires_at": "2099-01-01T00:00:00Z",
                        "ttl_minutes": 120,
                    },
                    artifacts={"plan": "docs/project-harness/tasks/mvp-001/plan.md"},
                    review={"decision": None},
                )
            ],
        }
        path = self.project / "extended.json"
        write_json(path, checklist)

        result = subprocess.run(
            [sys.executable, str(SKILL_DIR / "scripts" / "validate-checklist.py"), str(path)],
            text=True,
            capture_output=True,
        )

        self.assertEqual(result.returncode, 0, result.stderr)

    def test_start_rejects_unfinished_dependency(self) -> None:
        self.write_checklist(
            [
                base_item("mvp-001", "todo"),
                base_item("mvp-002", dependencies=["mvp-001"]),
            ]
        )

        result = self.run_harness("start", "mvp-002", "codex", "codex-1")

        self.assertNotEqual(result.returncode, 0)
        self.assertIn("unfinished dependencies", result.stderr)

    def test_start_rejects_blocked_item(self) -> None:
        self.write_checklist(
            [
                base_item(
                    "mvp-001",
                    "blocked",
                    blocked_reason="Needs human decision.",
                    handoff="Ask human.",
                )
            ]
        )

        result = self.run_harness("start", "mvp-001", "codex", "codex-1")

        self.assertNotEqual(result.returncode, 0)
        self.assertIn("is blocked", result.stderr)

    def test_start_rejects_active_foreign_lease(self) -> None:
        expires = (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat().replace("+00:00", "Z")
        self.write_checklist(
            [
                base_item(
                    "mvp-001",
                    "doing",
                    owner="claude",
                    selected_in_session="claude-1",
                    lease={
                        "owner": "claude",
                        "session": "claude-1",
                        "acquired_at": "2026-05-12T00:00:00Z",
                        "expires_at": expires,
                        "ttl_minutes": 120,
                    },
                )
            ]
        )

        result = self.run_harness("start", "mvp-001", "codex", "codex-1")

        self.assertNotEqual(result.returncode, 0)
        self.assertIn("active lease", result.stderr)

    def test_expired_lease_can_be_taken_over_and_writes_event(self) -> None:
        expired = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat().replace("+00:00", "Z")
        self.write_checklist(
            [
                base_item(
                    "mvp-001",
                    "doing",
                    owner="claude",
                    selected_in_session="claude-1",
                    lease={
                        "owner": "claude",
                        "session": "claude-1",
                        "acquired_at": "2026-05-12T00:00:00Z",
                        "expires_at": expired,
                        "ttl_minutes": 120,
                    },
                )
            ]
        )

        result = self.run_harness("start", "mvp-001", "codex", "codex-1")

        self.assertEqual(result.returncode, 0, result.stderr)
        item = self.read_checklist()["items"][0]
        self.assertEqual(item["owner"], "codex")
        self.assertEqual(item["lease"]["owner"], "codex")
        events = self.read_events()
        self.assertEqual(events[-1]["type"], "ACCEPT")
        self.assertEqual(events[-1]["task"], "mvp-001")
        self.assertEqual(events[-1]["schema_version"], 1)
        self.assertEqual(events[-1]["publish_status"], "local_only")
        self.assertIn("[ACCEPT]", events[-1]["visible_header"])

    def test_same_owner_can_renew_lease_and_branch_artifact_is_set(self) -> None:
        self.write_checklist([base_item("mvp-001")])
        start = self.run_harness("start", "mvp-001", "codex", "codex-1")
        self.assertEqual(start.returncode, 0, start.stderr)
        first_item = self.read_checklist()["items"][0]
        first_expiry = first_item["lease"]["expires_at"]
        self.assertEqual(first_item["workflow"]["branch"], "agent/codex/mvp-001")
        self.assertEqual(first_item["artifacts"]["branch"], "agent/codex/mvp-001")

        renew = self.run_harness("renew-lease", "mvp-001", "codex", "codex-1", "--lease-minutes", "240")
        self.assertEqual(renew.returncode, 0, renew.stderr)
        item = self.read_checklist()["items"][0]
        self.assertEqual(item["lease"]["owner"], "codex")
        self.assertEqual(item["lease"]["ttl_minutes"], 240)
        self.assertNotEqual(item["lease"]["expires_at"], first_expiry)
        events = self.read_events()
        self.assertEqual(events[-1]["type"], "LEASE")
        self.assertEqual(events[-1]["status"], "renewed")

    def test_session_init_uses_configured_commands_without_pnpm(self) -> None:
        self.write_checklist([base_item("mvp-001")])
        write_json(
            self.harness / "harness-config.json",
            {
                "commands": {
                    "typecheck": f"{sys.executable} -c \"print('TYPECHECK_OK')\"",
                    "test": f"{sys.executable} -c \"print('TEST_OK')\"",
                },
                "runtime": {"session_init_commands": ["typecheck", "test"]},
                "message_bus": {"event_log": "docs/project-harness/events.jsonl"},
            },
        )

        result = self.run_harness("session-init")

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("TYPECHECK_OK", result.stdout)
        self.assertIn("TEST_OK", result.stdout)
        self.assertNotIn("pnpm", result.stdout)

    def test_github_first_session_init_runs_commands_without_checklist_or_state(self) -> None:
        self.init_git_repo(self.project)
        write_json(
            self.harness / "harness-config.json",
            {
                "deployment_profile": "github-first",
                "commands": {
                    "test": f'"{sys.executable}" -c "print(\'TEST_OK\')"',
                    "typecheck": f'"{sys.executable}" -c "print(\'TYPECHECK_OK\')"',
                    "build": f'"{sys.executable}" -c "raise SystemExit(5)"',
                },
                "runtime": {
                    "session_init_commands": ["test", "typecheck", "build", "validate_checklist"],
                },
            },
        )

        result = self.run_harness("session-init", "--skip-command", "build")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Deployment profile: github-first", result.stdout)
        self.assertIn("GitHub Issues/PRs", result.stdout)
        self.assertIn("Worktree Discovery (read-only)", result.stdout)
        self.assertIn("branch=main", result.stdout)
        self.assertLess(result.stdout.index("--- test ---"), result.stdout.index("--- typecheck ---"))
        self.assertIn("\nTEST_OK\n", result.stdout)
        self.assertIn("\nTYPECHECK_OK\n", result.stdout)
        self.assertNotIn("Checklist Validation", result.stdout)

        failed = self.run_harness("session-init", "--skip-tests", "--skip-typecheck")
        self.assertEqual(failed.returncode, 1, failed.stdout + failed.stderr)
        self.assertIn("Session init finished with failures:\n- build failed", failed.stdout)
        self.assertNotIn("\nTEST_OK\n", failed.stdout)
        self.assertNotIn("\nTYPECHECK_OK\n", failed.stdout)
        for name in ("harness-checklist.json", "mvp-checklist.json", "harness-state.json", "events.jsonl"):
            self.assertFalse((self.harness / name).exists(), name)

    def test_workflow_contract_is_readonly_without_checklist(self) -> None:
        before = sorted(p.relative_to(self.project).as_posix() for p in self.project.rglob("*"))
        result = self.run_harness("workflow-contract")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout), {
            "version": 1, "reviewed_packet_sha256": True, "self_test_evidence": True,
        })
        self.assertEqual(before, sorted(p.relative_to(self.project).as_posix() for p in self.project.rglob("*")))

    def test_closeout_preserves_explicit_self_test_evidence_in_packet(self) -> None:
        self.write_checklist([base_item("mvp-001")])
        started = self.run_harness("start", "mvp-001", "worker", "session")
        self.assertEqual(started.returncode, 0, started.stderr)
        evidence = "pytest: 3 passed\n构建通过; latest run #42"
        requested = self.run_harness("closeout", "mvp-001", "reviewer", "--self-test-evidence", evidence)
        self.assertEqual(requested.returncode, 0, requested.stderr)
        packet = (self.harness / "current/closeout-packet.md").read_text()
        self.assertIn("## Self-test Evidence\n\n" + evidence, packet)
        self.assertEqual(self.read_checklist()["items"][0]["verification"], "Run configured tests.")

    def test_closeout_evidence_option_without_reviewer_and_unknown_option_rejected(self) -> None:
        self.write_checklist([base_item("mvp-001")])
        self.run_harness("start", "mvp-001", "worker", "session")
        requested = self.run_harness("closeout", "mvp-001", "--self-test-evidence", "fresh results")
        self.assertEqual(requested.returncode, 0, requested.stderr)
        packet_path = self.harness / "current/closeout-packet.md"
        before_packet = packet_path.read_bytes()
        before_checklist = (self.harness / "mvp-checklist.json").read_bytes()
        self.assertIn(b"Reviewer: `TBD`", before_packet)
        denied = self.run_harness("closeout", "mvp-001", "reviewer", "--unknown-evidence", "lost")
        self.assertNotEqual(denied.returncode, 0)
        self.assertEqual(packet_path.read_bytes(), before_packet)
        self.assertEqual((self.harness / "mvp-checklist.json").read_bytes(), before_checklist)

    def test_closeout_requires_approved_review_before_mark_done(self) -> None:
        self.write_checklist([base_item("mvp-001")])
        start = self.run_harness("start", "mvp-001", "codex", "codex-1")
        self.assertEqual(start.returncode, 0, start.stderr)

        closeout = self.run_harness("closeout", "mvp-001", "reviewer")
        self.assertEqual(closeout.returncode, 0, closeout.stderr)

        packet = (self.harness / "current" / "closeout-packet.md").read_bytes()
        self.assertTrue(packet.endswith(b"\n"))
        self.assertFalse(packet.endswith(b"\n\n"))
        for question in range(1, 5):
            self.assertIn(f"{question}. ".encode(), packet)
        packet_hash = hashlib.sha256(packet).hexdigest()

        denied = self.run_harness("mark-done", "mvp-001", "operator")
        self.assertNotEqual(denied.returncode, 0)
        self.assertIn("requires review.decision == approved", denied.stderr)

        approved = self.run_harness(
            "review-result",
            "mvp-001",
            "reviewer",
            "approved",
            "--reviewed-packet-sha256",
            packet_hash,
            "--summary",
            "Acceptance and verification pass.",
        )
        self.assertEqual(approved.returncode, 0, approved.stderr)

        done = self.run_harness("mark-done", "mvp-001", "operator")
        self.assertEqual(done.returncode, 0, done.stderr)
        item = self.read_checklist()["items"][0]
        self.assertEqual(item["status"], "done")
        self.assertEqual(item["workflow"]["status"], "closed")

    def test_handoff_target_can_accept_without_force(self) -> None:
        self.write_checklist([base_item("mvp-001")])
        start = self.run_harness("start", "mvp-001", "codex", "codex-1")
        self.assertEqual(start.returncode, 0, start.stderr)

        handoff = self.run_harness(
            "handoff",
            "mvp-001",
            "claude",
            "--actor",
            "codex",
            "--reason",
            "Claude should finish the implementation.",
        )
        self.assertEqual(handoff.returncode, 0, handoff.stderr)
        handed_off = self.read_checklist()["items"][0]
        self.assertIsNone(handed_off["owner"])
        self.assertIsNotNone(handed_off["lease"].get("released_at"))
        self.assertEqual(handed_off["workflow"]["handoff_target"], "claude")

        accepted = self.run_harness("accept", "mvp-001", "claude", "claude-1")
        self.assertEqual(accepted.returncode, 0, accepted.stderr)
        item = self.read_checklist()["items"][0]
        self.assertEqual(item["owner"], "claude")
        self.assertEqual(item["lease"]["owner"], "claude")
        self.assertEqual(item["workflow"]["status"], "running")

    def test_handoff_target_can_decline_without_force(self) -> None:
        self.write_checklist([base_item("mvp-001")])
        start = self.run_harness("start", "mvp-001", "codex", "codex-1")
        self.assertEqual(start.returncode, 0, start.stderr)
        handoff = self.run_harness("handoff", "mvp-001", "claude", "--actor", "codex")
        self.assertEqual(handoff.returncode, 0, handoff.stderr)

        declined = self.run_harness("decline", "mvp-001", "claude", "--summary", "Not available.")
        self.assertEqual(declined.returncode, 0, declined.stderr)
        item = self.read_checklist()["items"][0]
        # U1 contract: declined items return to unowned todo with a released
        # workflow (validator rejects the old 'declined' status); the DECLINE
        # evidence is preserved in events and workflow fields.
        self.assertEqual(item["workflow"]["status"], "released")
        self.assertEqual(item["workflow"]["declined_by"], "claude")
        self.assertIsNotNone(item["workflow"].get("decline_reason"))
        self.assertEqual(item["status"], "todo")
        self.assertIsNone(item["owner"])
        events = self.read_events()
        self.assertEqual(events[-1]["type"], "DECLINE")
        self.assertEqual(events[-1]["status"], "declined")

    def test_mark_done_requires_closeout_review_not_plan_review(self) -> None:
        self.write_checklist([base_item("mvp-001")])
        start = self.run_harness("start", "mvp-001", "codex", "codex-1")
        self.assertEqual(start.returncode, 0, start.stderr)

        requested = self.run_harness("review", "mvp-001", "reviewer")
        self.assertEqual(requested.returncode, 0, requested.stderr)
        packet_hash = hashlib.sha256(
            (self.harness / "current" / "review-packet.md").read_bytes()
        ).hexdigest()

        approved = self.run_harness(
            "review-result",
            "mvp-001",
            "reviewer",
            "approved",
            "--reviewed-packet-sha256",
            packet_hash,
            "--summary",
            "Plan looks fine, but this is not a closeout review.",
        )
        self.assertEqual(approved.returncode, 0, approved.stderr)

        denied = self.run_harness("mark-done", "mvp-001", "operator")
        self.assertNotEqual(denied.returncode, 0)
        self.assertIn("approved review of a closeout request", denied.stderr)

    def test_mark_done_clears_stale_current_item_in_state(self) -> None:
        self.write_checklist([base_item("mvp-001")])
        start = self.run_harness("start", "mvp-001", "codex", "codex-1")
        self.assertEqual(start.returncode, 0, start.stderr)
        closeout = self.run_harness("closeout", "mvp-001", "reviewer")
        self.assertEqual(closeout.returncode, 0, closeout.stderr)
        packet_hash = hashlib.sha256(
            (self.harness / "current" / "closeout-packet.md").read_bytes()
        ).hexdigest()
        approved = self.run_harness(
            "review-result",
            "mvp-001",
            "reviewer",
            "approved",
            "--reviewed-packet-sha256",
            packet_hash,
        )
        self.assertEqual(approved.returncode, 0, approved.stderr)
        done = self.run_harness("mark-done", "mvp-001", "operator")
        self.assertEqual(done.returncode, 0, done.stderr)

        state = self.run_harness("state")
        self.assertEqual(state.returncode, 0, state.stderr)
        data = json.loads((self.harness / "harness-state.json").read_text(encoding="utf-8"))
        self.assertIsNone(data["current_item"])
        item = self.read_checklist()["items"][0]
        self.assertIsNone(item["owner"])
        self.assertIsNone(item["selected_in_session"])

    def test_blocker_event_targets_named_unblock_owner(self) -> None:
        self.write_checklist([base_item("mvp-001")])
        started = self.run_harness("start", "mvp-001", "worker-a", "session-a")
        self.assertEqual(started.returncode, 0, started.stderr)
        blocked = self.run_harness(
            "blocker", "mvp-001", "--actor", "worker-a",
            "--unblock-owner", "maintainer-b", "--reason", "Interface review",
        )
        self.assertEqual(blocked.returncode, 0, blocked.stderr)
        events = [json.loads(line) for line in
                  (self.harness / "events.jsonl").read_text().splitlines()]
        event = next(event for event in reversed(events) if event["type"] == "BLOCKER")
        self.assertEqual(event["target"], "maintainer-b")
        item = self.read_checklist()["items"][0]
        self.assertIsNone(item["owner"])
        self.assertIsNotNone(item["lease"].get("released_at"))

    def test_blocker_releases_lease_and_unblock_restores_claimable_item(self) -> None:
        self.write_checklist([base_item("mvp-001")])
        start = self.run_harness("start", "mvp-001", "codex", "codex-1")
        self.assertEqual(start.returncode, 0, start.stderr)
        (self.harness / "current" / "blocker.md").write_text(
            "# Blocker\n\n## Problem\n\nNeed human decision.\n",
            encoding="utf-8",
        )

        blocked = self.run_harness(
            "blocker",
            "mvp-001",
            "--actor",
            "codex",
            "--unblock-owner",
            "human",
            "--reason",
            "Need human decision.",
        )
        self.assertEqual(blocked.returncode, 0, blocked.stderr)
        blocked_item = self.read_checklist()["items"][0]
        self.assertEqual(blocked_item["status"], "blocked")
        self.assertIsNone(blocked_item["owner"])
        self.assertIsNotNone(blocked_item["lease"].get("released_at"))
        self.assertEqual(blocked_item["workflow"]["unblock_owner"], "human")

        packet_bytes = (self.harness / "current" / "blocker-packet.md").read_bytes()
        self.assertTrue(packet_bytes.endswith(b"\n"))
        self.assertFalse(packet_bytes.endswith(b"\n\n"))

        still_blocked = self.run_harness("accept", "mvp-001", "claude", "claude-1")
        self.assertNotEqual(still_blocked.returncode, 0)
        self.assertIn("is blocked", still_blocked.stderr)

        unblocked = self.run_harness(
            "unblock",
            "mvp-001",
            "human",
            "--decision",
            "Proceed with Claude after narrowing scope.",
        )
        self.assertEqual(unblocked.returncode, 0, unblocked.stderr)
        accepted = self.run_harness("accept", "mvp-001", "claude", "claude-1")
        self.assertEqual(accepted.returncode, 0, accepted.stderr)
        item = self.read_checklist()["items"][0]
        self.assertEqual(item["owner"], "claude")
        self.assertEqual(item["status"], "doing")

    def test_harness_state_is_repeatably_derived(self) -> None:
        self.write_checklist([base_item("mvp-001")])

        first = self.run_harness("state")
        self.assertEqual(first.returncode, 0, first.stderr)
        state_one = json.loads((self.harness / "harness-state.json").read_text(encoding="utf-8"))

        second = self.run_harness("state")
        self.assertEqual(second.returncode, 0, second.stderr)
        state_two = json.loads((self.harness / "harness-state.json").read_text(encoding="utf-8"))

        state_one["generated_at"] = "<generated>"
        state_two["generated_at"] = "<generated>"
        self.assertEqual(state_one, state_two)

    def test_recovery_summary_distinguishes_lease_states(self) -> None:
        lease = {
            "owner": "worker-a",
            "session": "session-a",
            "acquired_at": "2026-05-12T00:00:00Z",
            "expires_at": "2099-01-01T00:00:00Z",
            "ttl_minutes": 120,
        }
        cases = [
            ("active", "doing", lease, "worker-a", "worker-a", "lease.owner"),
            ("released", "blocked", {**lease, "released_at": "2026-05-12T01:00:00Z"},
             None, "worker-a", "lease.owner"),
            ("expired", "doing", {**lease, "expires_at": "2026-05-12T01:00:00Z"},
             None, "worker-a", "lease.owner"),
            ("absent", "blocked", None, None, "unknown", "unknown"),
        ]
        for lease_state, status, stored_lease, current, last, last_source in cases:
            with self.subTest(lease_state=lease_state):
                self.write_checklist([
                    base_item(
                        "mvp-001", status,
                        owner="worker-a" if status == "doing" else None,
                        selected_in_session="session-a" if status == "doing" else None,
                        lease=stored_lease,
                    )
                ])
                result = self.run_harness("session-init", "--skip-typecheck", "--skip-tests")
                self.assertEqual(result.returncode, 0, result.stderr)
                state = json.loads((self.harness / "harness-state.json").read_text())
                execution = state["current_item"].get("execution", {})
                self.assertEqual(execution.get("lease_state"), lease_state)
                self.assertEqual(execution["current_executor"], current)
                self.assertEqual(execution["last_executor"], last)
                self.assertEqual(execution["last_executor_source"], last_source)
                self.assertIn(f"Lease: state={lease_state}", result.stdout)
                displayed_current = current if current is not None else "none (no active lease)"
                self.assertIn(f"Current executor: {displayed_current}", result.stdout)
                self.assertIn(f"Last executor: {last} (source={last_source})", result.stdout)

    def test_blocked_recovery_summary_preserves_responsibility_locators(self) -> None:
        self.write_checklist([base_item("mvp-001")])
        started = self.run_harness("start", "mvp-001", "worker-a", "session-a")
        self.assertEqual(started.returncode, 0, started.stderr)
        blocked = self.run_harness(
            "blocker", "mvp-001", "--actor", "worker-a",
            "--unblock-owner", "maintainer-b", "--reason", "Need interface decision.",
        )
        self.assertEqual(blocked.returncode, 0, blocked.stderr)
        before = (self.harness / "mvp-checklist.json").read_bytes()

        result = self.run_harness("session-init", "--skip-typecheck", "--skip-tests")
        self.assertEqual(result.returncode, 0, result.stderr)
        state = json.loads((self.harness / "harness-state.json").read_text())
        item = state["current_item"]
        coordination = item.get("coordination", {})
        self.assertEqual(coordination.get("responsible_operator"), "unknown")
        self.assertEqual(coordination["responsible_operator_source"], "unknown")
        self.assertEqual(coordination["unblock_owner"], "maintainer-b")
        self.assertEqual(coordination["unblock_owner_source"], "workflow.unblock_owner")
        self.assertIn("Responsible Operator: unknown", result.stdout)
        self.assertIn("Unblock owner: maintainer-b (source=workflow.unblock_owner)", result.stdout)
        self.assertIn("Canonical plan: docs/project-harness/tasks/mvp-001/plan.md", result.stdout)
        self.assertIn("blocker_packet: docs/project-harness/current/blocker-packet.md", result.stdout)
        self.assertIn("Check canonical plan/packets before assigning", result.stdout)
        self.assertEqual((self.harness / "mvp-checklist.json").read_bytes(), before)
        stored = self.read_checklist()["items"][0]
        self.assertIsNone(stored["owner"])
        self.assertIsNone(stored["selected_in_session"])
        self.assertIsNotNone(stored["lease"]["released_at"])

    def test_recovery_summary_does_not_reuse_resolved_unblock_owner(self) -> None:
        self.write_checklist([base_item("mvp-001")])
        for args in (
            ("start", "mvp-001", "worker-a", "session-a"),
            ("blocker", "mvp-001", "--unblock-owner", "maintainer-b", "--reason", "Decision."),
            ("unblock", "mvp-001", "maintainer-b", "--decision", "Proceed."),
            ("accept", "mvp-001", "worker-c", "session-c"),
            ("sync", "mvp-001"),
        ):
            transition = self.run_harness(*args)
            self.assertEqual(transition.returncode, 0, transition.stderr)
        self.assertEqual(self.read_checklist()["items"][0]["workflow"]["unblock_owner"], "maintainer-b")

        result = self.run_harness("session-init", "--skip-typecheck", "--skip-tests")
        self.assertEqual(result.returncode, 0, result.stderr)
        state = json.loads((self.harness / "harness-state.json").read_text())
        item = state["current_item"]
        self.assertEqual(item["execution"]["current_executor"], "worker-c")
        self.assertIsNone(item["coordination"]["unblock_owner"])
        self.assertIn("Unblock owner: none (not blocked)", result.stdout)
        self.assertNotIn("Unblock owner: maintainer-b", result.stdout)

    def test_recovery_summary_marks_coordinate_ledger_as_unread(self) -> None:
        self.write_checklist([base_item("mvp-001")])
        result = self.run_harness("session-init", "--skip-typecheck", "--skip-tests")
        self.assertEqual(result.returncode, 0, result.stderr)
        state = json.loads((self.harness / "harness-state.json").read_text())
        self.assertIs(state["source"].get("coordinate_ledger_included"), False)
        self.assertIn("Coordinate ledger not included", result.stdout)
        self.assertIn("latest ledger feedback: unknown", result.stdout)

    # ------------------------------------------------------------------
    # U1: resolver / migration matrix
    # ------------------------------------------------------------------

    def test_new_only_checklist_is_active(self) -> None:
        self.write_checklist_file("harness-checklist.json", [base_item("mvp-001")])

        result = self.run_harness("add-item", "mvp-002", "--title", "Two", "--acceptance", "Two works.")
        self.assertEqual(result.returncode, 0, result.stderr)
        data = self.read_checklist_file("harness-checklist.json")
        self.assertIn("mvp-002", [entry["id"] for entry in data["items"]])
        self.assertFalse((self.harness / "mvp-checklist.json").exists())

        validate = self.run_harness("validate")
        self.assertEqual(validate.returncode, 0, validate.stderr)
        self.assertIn("harness-checklist.json", validate.stdout)

    def test_new_only_checklist_full_lifecycle(self) -> None:
        self.write_checklist_file("harness-checklist.json", [base_item("mvp-001")])

        start = self.run_harness("start", "mvp-001", "codex", "codex-1")
        self.assertEqual(start.returncode, 0, start.stderr)
        data = self.read_checklist_file("harness-checklist.json")
        self.assertEqual(data["items"][0]["status"], "doing")

        state = self.run_harness("state")
        self.assertEqual(state.returncode, 0, state.stderr)
        state_data = json.loads((self.harness / "harness-state.json").read_text(encoding="utf-8"))
        self.assertEqual(state_data["source"]["checklist_path"], "docs/project-harness/harness-checklist.json")

    def test_none_checklist_mutation_fails_closed(self) -> None:
        result = self.run_harness("add-item", "mvp-001", "--title", "One", "--acceptance", "One.")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("no checklist found", result.stderr)
        self.assertFalse((self.harness / "harness-checklist.json").exists())

        state = self.run_harness("state")
        self.assertNotEqual(state.returncode, 0)
        self.assertIn("no checklist found", state.stderr)

    def test_both_checklists_fail_closed(self) -> None:
        self.write_checklist([base_item("mvp-001")])
        self.write_checklist_file("harness-checklist.json", [base_item("mvp-001")])

        add = self.run_harness("add-item", "mvp-002", "--title", "Two", "--acceptance", "Two.")
        self.assertNotEqual(add.returncode, 0)
        self.assertIn("dual checklist authority", add.stderr)

        state = self.run_harness("state")
        self.assertNotEqual(state.returncode, 0)
        self.assertIn("dual checklist authority", state.stderr)

        validate = self.run_harness("validate")
        self.assertNotEqual(validate.returncode, 0)

        doctor = self.run_harness("doctor")
        self.assertEqual(doctor.returncode, 0, doctor.stderr)
        self.assertIn("dual authority", doctor.stdout)
        self.assertIn("Skipped: no single active checklist", doctor.stdout)

    def _write_current_pointer(self, item_id: str) -> None:
        (self.harness / "current" / "task_plan.md").write_text(
            f"# Current Task Pointer\n\n- Checklist item: `{item_id}`\n",
            encoding="utf-8",
        )

    def test_doctor_doing_item_relative_custom_locator_not_false_positive(self) -> None:
        self.write_plan("custom/rel/plan.md", "# Plan\n")
        self.write_checklist(
            [
                base_item(
                    "mvp-001",
                    status="doing",
                    plan_path="docs/project-harness/custom/rel/plan.md",
                )
            ]
        )
        self._write_current_pointer("mvp-001")

        doctor = self.run_harness("doctor")
        self.assertEqual(doctor.returncode, 0, doctor.stderr)
        self.assertIn("Current item: mvp-001", doctor.stdout)
        self.assertIn("custom/rel/plan.md", doctor.stdout)
        self.assertNotIn("has no canonical plan", doctor.stdout)

    def test_doctor_doing_item_absolute_custom_locator_not_false_positive(self) -> None:
        external = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: shutil.rmtree(external, ignore_errors=True))
        plan = external / "plan.md"
        plan.write_text("# Plan\n", encoding="utf-8")
        self.write_checklist([base_item("mvp-001", status="doing", plan_path=str(plan))])
        self._write_current_pointer("mvp-001")

        doctor = self.run_harness("doctor")
        self.assertEqual(doctor.returncode, 0, doctor.stderr)
        self.assertIn("Current item: mvp-001", doctor.stdout)
        self.assertNotIn("has no canonical plan", doctor.stdout)

    def test_doctor_doing_item_missing_locator_warns_without_silent_default(self) -> None:
        self.write_checklist(
            [
                base_item(
                    "mvp-001",
                    status="doing",
                    plan_path="docs/project-harness/custom/missing/plan.md",
                )
            ]
        )
        self._write_current_pointer("mvp-001")

        doctor = self.run_harness("doctor")
        self.assertEqual(doctor.returncode, 0, doctor.stderr)
        self.assertIn("has no canonical plan", doctor.stdout)
        self.assertIn("custom/missing/plan.md", doctor.stdout)
        # the hardcoded default path must not be silently substituted
        self.assertNotIn("tasks/mvp-001/plan.md", doctor.stdout)

    def test_doctor_doing_item_locator_conflict_fails_loud(self) -> None:
        self.write_checklist(
            [
                base_item(
                    "mvp-001",
                    status="doing",
                    plan_path="docs/project-harness/a/plan.md",
                    artifacts={"plan": "docs/project-harness/b/plan.md"},
                )
            ]
        )
        self._write_current_pointer("mvp-001")

        doctor = self.run_harness("doctor")
        self.assertEqual(doctor.returncode, 0, doctor.stderr)
        self.assertIn("conflicting plan locators", doctor.stderr)
        self.assertIn("ERROR: could not resolve doing item plan", doctor.stdout)
        self.assertNotIn("Current item:", doctor.stdout)

    def test_migrate_keeps_bytes_and_removes_old(self) -> None:
        self.write_checklist([base_item("mvp-001")])
        old_bytes = (self.harness / "mvp-checklist.json").read_bytes()

        result = self.run_harness("migrate-checklist")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue((self.harness / "harness-checklist.json").exists())
        self.assertFalse((self.harness / "mvp-checklist.json").exists())
        self.assertEqual((self.harness / "harness-checklist.json").read_bytes(), old_bytes)

        again = self.run_harness("migrate-checklist")
        self.assertNotEqual(again.returncode, 0)
        self.assertIn("already exists", again.stderr)

    def test_migrate_refuses_existing_destination(self) -> None:
        self.write_checklist([base_item("mvp-001")])
        self.write_checklist_file("harness-checklist.json", [])

        result = self.run_harness("migrate-checklist")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("dual checklist authority", result.stderr)
        self.assertTrue((self.harness / "mvp-checklist.json").exists())

    def test_migrate_refuses_invalid_old(self) -> None:
        (self.harness / "mvp-checklist.json").write_text("{invalid json", encoding="utf-8")

        result = self.run_harness("migrate-checklist")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("not be read as JSON", result.stderr)
        self.assertTrue((self.harness / "mvp-checklist.json").exists())
        self.assertFalse((self.harness / "harness-checklist.json").exists())

    def test_coordinate_managed_blocks_bare_add_update(self) -> None:
        self.write_checklist([base_item("mvp-001")])
        write_json(self.harness / "harness-config.json", {"deployment_profile": "coordinate-managed"})

        add = self.run_harness("add-item", "mvp-002", "--title", "Two", "--acceptance", "Two.")
        self.assertNotEqual(add.returncode, 0)
        self.assertIn("coordinate-managed", add.stderr)

        update = self.run_harness("update-item", "mvp-001", "--title", "Renamed")
        self.assertNotEqual(update.returncode, 0)
        self.assertIn("coordinate-managed", update.stderr)

        # lifecycle commands stay callable (HarnessAdapter controlled path)
        state = self.run_harness("state")
        self.assertEqual(state.returncode, 0, state.stderr)

    def test_migrate_requires_ack_under_managed_profile(self) -> None:
        self.write_checklist([base_item("mvp-001")])
        write_json(self.harness / "harness-config.json", {"deployment_profile": "coordinate-managed"})

        denied = self.run_harness("migrate-checklist")
        self.assertNotEqual(denied.returncode, 0)
        self.assertIn("--ack-managed-profile", denied.stderr)
        self.assertTrue((self.harness / "mvp-checklist.json").exists())

        acked = self.run_harness("migrate-checklist", "--ack-managed-profile")
        self.assertEqual(acked.returncode, 0, acked.stderr)
        self.assertTrue((self.harness / "harness-checklist.json").exists())
        self.assertFalse((self.harness / "mvp-checklist.json").exists())

    def test_github_first_blocks_checklist_mutations(self) -> None:
        self.write_checklist([base_item("mvp-001")])
        path = self.harness / "mvp-checklist.json"
        original = path.read_bytes()
        write_json(self.harness / "harness-config.json", {"deployment_profile": "github-first"})

        for args, message in (
            (("add-item", "mvp-002", "--title", "Two", "--acceptance", "Two."), "add-item/update-item are disabled"),
            (("update-item", "mvp-001", "--title", "Renamed"), "add-item/update-item are disabled"),
            (("migrate-checklist",), "migrate-checklist is disabled"),
            (("migrate-checklist", "--ack-managed-profile"), "migrate-checklist is disabled"),
            (("assign", "mvp-001", "worker", "sess-1"), "local checklist mutation is disabled"),
            (("accept", "mvp-001", "worker", "sess-1"), "local checklist mutation is disabled"),
            (("start", "mvp-001", "worker", "sess-1"), "local checklist workflow is disabled"),
            (("review", "mvp-001", "reviewer"), "local checklist workflow is disabled"),
            (("blocker", "mvp-001", "--reason", "blocked"), "local checklist workflow is disabled"),
            (("closeout", "mvp-001", "reviewer"), "local checklist workflow is disabled"),
            (("sync", "mvp-001"), "local checklist workflow is disabled"),
        ):
            with self.subTest(args=args):
                result = self.run_harness(*args)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(message, result.stderr)
                self.assertIn("deployment_profile=github-first", result.stderr)
                self.assertIn("GitHub Issues/PRs", result.stderr)
                self.assertEqual(path.read_bytes(), original)
                self.assertFalse((self.harness / "harness-checklist.json").exists())
                self.assertFalse((self.harness / "events.jsonl").exists())
                self.assertFalse((self.harness / "tasks" / "mvp-001" / "plan.md").exists())
                self.assertEqual(list(self.harness.rglob("*packet*.md")), [])

    def test_invalid_deployment_profile_fails_closed(self) -> None:
        self.write_checklist([base_item("mvp-001")])
        write_json(self.harness / "harness-config.json", {"deployment_profile": "bogus"})

        for args in (("add-item", "mvp-002", "--title", "Two", "--acceptance", "Two."), ("session-init",)):
            with self.subTest(args=args):
                result = self.run_harness(*args)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("invalid deployment_profile", result.stderr)
        self.assertFalse((self.harness / "harness-state.json").exists())

    # ------------------------------------------------------------------
    # U1: add-item / update-item schema and plan locators
    # ------------------------------------------------------------------

    def test_add_item_rejects_duplicate_id(self) -> None:
        self.write_checklist([base_item("mvp-001")])

        result = self.run_harness("add-item", "mvp-001", "--title", "Dup", "--acceptance", "A.")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("already exists", result.stderr)
        self.assertEqual(len(self.read_checklist()["items"]), 1)

    def test_github_issue_id_uses_existing_item_lifecycle(self) -> None:
        """GitHub-backed projects reuse issue-N as the item identity; no
        second schema or lifecycle is needed."""
        self.write_checklist([])

        added = self.run_harness(
            "add-item",
            "issue-123",
            "--title",
            "Resolve GitHub Issue #123",
            "--acceptance",
            "Tests pass and the associated PR closes #123.",
        )
        self.assertEqual(added.returncode, 0, added.stderr)

        started = self.run_harness("start", "issue-123", "codex", "session-123")
        self.assertEqual(started.returncode, 0, started.stderr)
        item = self.read_checklist()["items"][0]
        self.assertEqual(item["id"], "issue-123")
        self.assertEqual(item["workflow"]["branch"], "agent/codex/issue-123")
        self.assertEqual(item["artifacts"]["branch"], "agent/codex/issue-123")

        duplicate = self.run_harness(
            "add-item",
            "issue-123",
            "--title",
            "Conflicting meaning",
            "--acceptance",
            "Must not replace the claimed Issue identity.",
        )
        self.assertNotEqual(duplicate.returncode, 0)
        self.assertIn("already exists", duplicate.stderr)

        # A textual Git merge may still produce duplicate JSON objects.
        # The merge candidate must therefore pass the checklist validator.
        self.write_checklist([base_item("issue-123"), base_item("issue-123")])
        merged = self.run_harness("validate")
        self.assertNotEqual(merged.returncode, 0)
        self.assertIn("duplicate id", merged.stderr)

    def test_add_item_rejects_unknown_and_self_dependency(self) -> None:
        self.write_checklist([base_item("mvp-001")])

        unknown = self.run_harness("add-item", "mvp-002", "--title", "T", "--acceptance", "A.", "--dependency", "ghost")
        self.assertNotEqual(unknown.returncode, 0)
        self.assertIn("dependency item not found", unknown.stderr)

        self_dep = self.run_harness("add-item", "mvp-002", "--title", "T", "--acceptance", "A.", "--dependency", "mvp-002")
        self.assertNotEqual(self_dep.returncode, 0)
        self.assertIn("cannot depend on itself", self_dep.stderr)

        self.assertEqual(len(self.read_checklist()["items"]), 1)

    def test_add_item_rejects_invalid_priority_and_missing_args(self) -> None:
        self.write_checklist([base_item("mvp-001")])

        bad_priority = self.run_harness("add-item", "mvp-002", "--title", "T", "--acceptance", "A.", "--priority", "p9")
        self.assertNotEqual(bad_priority.returncode, 0)

        no_title = self.run_harness("add-item", "mvp-002", "--acceptance", "A.")
        self.assertNotEqual(no_title.returncode, 0)
        self.assertEqual(len(self.read_checklist()["items"]), 1)

    def test_add_item_requires_existing_plan_file(self) -> None:
        self.write_checklist([base_item("mvp-001")])

        result = self.run_harness(
            "add-item", "mvp-002", "--title", "T", "--acceptance", "A.",
            "--plan", "docs/project-harness/tasks/mvp-002/plan.md",
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("not found", result.stderr)
        self.assertEqual(len(self.read_checklist()["items"]), 1)

    def test_add_item_rejects_plan_locator_with_dotdot(self) -> None:
        self.write_checklist([base_item("mvp-001")])

        result = self.run_harness(
            "add-item", "mvp-002", "--title", "T", "--acceptance", "A.",
            "--plan", "../outside/plan.md",
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("must not contain '..'", result.stderr)

    def test_add_item_writes_plan_path_locator_only(self) -> None:
        self.write_checklist([base_item("mvp-001")])
        self.write_plan("tasks/mvp-002/plan.md", "# Plan\n")

        result = self.run_harness(
            "add-item", "mvp-002", "--title", "T", "--acceptance", "A.",
            "--plan", "docs/project-harness/tasks/mvp-002/plan.md",
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        item = next(entry for entry in self.read_checklist()["items"] if entry["id"] == "mvp-002")
        self.assertEqual(item["plan_path"], "docs/project-harness/tasks/mvp-002/plan.md")
        self.assertNotIn("plan", item.get("artifacts") or {})
        self.assertEqual(item["status"], "todo")
        self.assertEqual(item["priority"], "p1")

    def test_external_absolute_plan_locator_supported(self) -> None:
        external_dir = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: shutil.rmtree(external_dir, ignore_errors=True))
        external_plan = external_dir / "plan.md"
        external_plan.write_text("# External plan\n", encoding="utf-8")
        self.write_checklist([base_item("mvp-001")])

        result = self.run_harness(
            "add-item", "mvp-002", "--title", "T", "--acceptance", "A.",
            "--plan", str(external_plan),
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        item = next(entry for entry in self.read_checklist()["items"] if entry["id"] == "mvp-002")
        self.assertEqual(item["plan_path"], str(external_plan))

    def test_update_item_requires_change_and_rejects_forbidden(self) -> None:
        self.write_checklist([base_item("mvp-001")])

        noop = self.run_harness("update-item", "mvp-001")
        self.assertNotEqual(noop.returncode, 0)
        self.assertIn("at least one modification", noop.stderr)

        missing = self.run_harness("update-item", "ghost", "--title", "X")
        self.assertNotEqual(missing.returncode, 0)
        self.assertIn("not found", missing.stderr)

        forbidden = self.run_harness("update-item", "mvp-001", "--status", "done")
        self.assertNotEqual(forbidden.returncode, 0)

    def test_update_item_preserves_unknown_compatible_fields(self) -> None:
        self.write_checklist([base_item("mvp-001", future_extension={"a": 1})])

        result = self.run_harness("update-item", "mvp-001", "--title", "Renamed")
        self.assertEqual(result.returncode, 0, result.stderr)
        item = self.read_checklist()["items"][0]
        self.assertEqual(item["title"], "Renamed")
        self.assertEqual(item["future_extension"], {"a": 1})

    def test_update_item_dependency_management(self) -> None:
        self.write_checklist([base_item("mvp-001"), base_item("mvp-002")])

        add = self.run_harness("update-item", "mvp-002", "--add-dependency", "mvp-001")
        self.assertEqual(add.returncode, 0, add.stderr)
        self.assertEqual(self.read_checklist()["items"][1]["dependencies"], ["mvp-001"])

        dup = self.run_harness("update-item", "mvp-002", "--add-dependency", "mvp-001")
        self.assertNotEqual(dup.returncode, 0)
        self.assertIn("already present", dup.stderr)

        remove = self.run_harness("update-item", "mvp-002", "--remove-dependency", "mvp-001")
        self.assertEqual(remove.returncode, 0, remove.stderr)
        self.assertEqual(self.read_checklist()["items"][1]["dependencies"], [])

    def test_plan_locator_conflict_fails_closed(self) -> None:
        self.write_checklist(
            [
                base_item(
                    "mvp-001",
                    plan_path="docs/project-harness/tasks/mvp-001/plan.md",
                    artifacts={"plan": "docs/project-harness/other.md"},
                )
            ]
        )
        self.write_plan("tasks/mvp-001/plan.md", "# P\n")
        (self.harness / "other.md").write_text("# P2\n", encoding="utf-8")

        result = self.run_harness("start", "mvp-001", "codex", "codex-1")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("conflicting plan locators", result.stderr)

    def test_legacy_relative_windows_plan_locators_remain_readable(self) -> None:
        hc = self.load_harness_common()
        plan = self.write_plan("tasks/mvp-001/plan.md", "# Existing Windows plan\n")
        for locator in (
            r"docs\project-harness\tasks\mvp-001\plan.md",
            r"docs\\project-harness\\tasks\\mvp-001\\plan.md",
        ):
            with self.subTest(locator=locator):
                item = base_item(
                    "mvp-001", plan_path=locator,
                    artifacts={"plan": "docs/project-harness/tasks/mvp-001/plan.md"},
                )
                self.write_checklist([item])
                before = (self.harness / "mvp-checklist.json").read_bytes()
                self.assertEqual(hc.checklist_runtime_problems(self.read_checklist()), [])
                self.assertEqual(hc.resolve_item_plan(item, require_exists=True), plan.resolve())
                self.assertEqual((self.harness / "mvp-checklist.json").read_bytes(), before)

    def test_relative_windows_plan_parent_traversal_is_rejected(self) -> None:
        hc = self.load_harness_common()
        item = base_item("mvp-001", plan_path=r"docs\project-harness\..\escape\plan.md")
        problems = hc.checklist_runtime_problems({"items": [item]})
        self.assertTrue(any("contains '..'" in problem for problem in problems))
        with mock.patch("sys.stderr"), self.assertRaises(SystemExit):
            hc.resolve_item_plan(item, require_exists=False)

    def test_plan_locator_both_equal_is_accepted(self) -> None:
        self.write_checklist(
            [
                base_item(
                    "mvp-001",
                    plan_path="docs/project-harness/tasks/mvp-001/plan.md",
                    artifacts={"plan": "docs/project-harness/tasks/mvp-001/plan.md"},
                )
            ]
        )
        self.write_plan("tasks/mvp-001/plan.md", "# P\n")

        result = self.run_harness("start", "mvp-001", "codex", "codex-1")
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_plan_path_only_used_without_scaffold(self) -> None:
        self.write_checklist(
            [base_item("mvp-001", plan_path="docs/project-harness/tasks/mvp-001/plan.md")]
        )
        plan = self.write_plan("tasks/mvp-001/plan.md", "# Custom plan\n")
        before = plan.read_text(encoding="utf-8")

        result = self.run_harness("start", "mvp-001", "codex", "codex-1")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(plan.read_text(encoding="utf-8"), before)

    def test_artifacts_plan_only_used(self) -> None:
        self.write_checklist(
            [
                base_item(
                    "mvp-001",
                    artifacts={"plan": "docs/project-harness/tasks/mvp-001/plan.md"},
                )
            ]
        )
        self.write_plan("tasks/mvp-001/plan.md", "# P\n")

        result = self.run_harness("start", "mvp-001", "codex", "codex-1")
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_start_with_missing_locator_fails_closed_without_scaffold(self) -> None:
        self.write_checklist(
            [base_item("mvp-001", plan_path="docs/project-harness/tasks/mvp-001/plan.md")]
        )

        result = self.run_harness("start", "mvp-001", "codex", "codex-1")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("plan file not found", result.stderr)
        item = self.read_checklist()["items"][0]
        self.assertEqual(item["status"], "todo")
        self.assertFalse((self.harness / "tasks" / "mvp-001" / "plan.md").exists())

    def test_start_scaffolds_default_plan_when_no_locator(self) -> None:
        self.write_checklist([base_item("mvp-001")])

        result = self.run_harness("start", "mvp-001", "codex", "codex-1")
        self.assertEqual(result.returncode, 0, result.stderr)
        plan = self.harness / "tasks" / "mvp-001" / "plan.md"
        self.assertTrue(plan.exists())
        item = self.read_checklist()["items"][0]
        self.assertEqual(item["artifacts"]["plan"], "docs/project-harness/tasks/mvp-001/plan.md")

    def test_update_item_plan_syncs_both_fields(self) -> None:
        self.write_checklist(
            [
                base_item(
                    "mvp-001",
                    plan_path="docs/project-harness/tasks/mvp-001/plan.md",
                    artifacts={"plan": "docs/project-harness/other.md"},
                )
            ]
        )
        self.write_plan("tasks/mvp-001/plan.md", "# P\n")

        result = self.run_harness(
            "update-item", "mvp-001", "--plan", "docs/project-harness/tasks/mvp-001/plan.md"
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        item = self.read_checklist()["items"][0]
        self.assertEqual(item["plan_path"], "docs/project-harness/tasks/mvp-001/plan.md")
        self.assertEqual(item["artifacts"]["plan"], "docs/project-harness/tasks/mvp-001/plan.md")

    # ------------------------------------------------------------------
    # U1: lifecycle verification contract
    # ------------------------------------------------------------------

    def test_mark_done_requires_verification(self) -> None:
        self.write_checklist([base_item("mvp-001", verification="")])

        result = self.run_harness("mark-done", "mvp-001", "operator", "--force", "--reason", "human override")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("verification", result.stderr)
        item = self.read_checklist()["items"][0]
        self.assertNotEqual(item["status"], "done")

    def test_mark_done_with_explicit_verification_writes_it(self) -> None:
        self.write_checklist([base_item("mvp-001", verification="")])

        result = self.run_harness(
            "mark-done", "mvp-001", "operator", "--force", "--reason", "human override",
            "--verification", "Manual check passed.",
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        item = self.read_checklist()["items"][0]
        self.assertEqual(item["status"], "done")
        self.assertEqual(item["verification"], "Manual check passed.")

    def test_mark_done_with_existing_verification_passes(self) -> None:
        self.write_checklist([base_item("mvp-001", verification="Run the configured tests.")])

        result = self.run_harness("mark-done", "mvp-001", "operator", "--force", "--reason", "human override")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.read_checklist()["items"][0]["status"], "done")

    def test_help_usage_shows_mark_done_verification_flag(self) -> None:
        # External usage assertion: the top-level help must surface the
        # same-mutation --verification TEXT capability next to --force --reason.
        result = self.run_harness("--help")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(
            "mark-done <item-id> [actor] [--verification TEXT] [--force --reason TEXT]",
            result.stdout,
        )

    # ------------------------------------------------------------------
    # U1: validator parity
    # ------------------------------------------------------------------

    def test_validator_wrapper_parity(self) -> None:
        valid = {
            "project": "p",
            "harness_root": "docs/project-harness",
            "updated_at": "2026-05-12",
            "items": [base_item("mvp-001")],
        }
        cases = [
            ("valid.json", valid),
            ("invalid.json", {"project": 1, "items": []}),
            ("dup.json", {"project": "p", "harness_root": "h", "updated_at": "d", "items": [base_item("a"), base_item("a")]}),
        ]
        for filename, content in cases:
            path = self.project / filename
            write_json(path, content)
            wrapper = subprocess.run(
                [sys.executable, str(SKILL_DIR / "scripts" / "validate-checklist.py"), str(path)],
                text=True,
                capture_output=True,
            )
            canonical = subprocess.run(
                [sys.executable, str(self.script_dir / "validate_checklist.py"), str(path)],
                text=True,
                capture_output=True,
            )
            self.assertEqual(wrapper.returncode, canonical.returncode, filename)
            self.assertEqual(wrapper.stdout, canonical.stdout, filename)
            self.assertEqual(wrapper.stderr, canonical.stderr, filename)

    # ------------------------------------------------------------------
    # U1: atomicity / freshness
    # ------------------------------------------------------------------

    def test_atomic_replace_failure_preserves_original_bytes(self) -> None:
        self.write_checklist([base_item("mvp-001")])
        original = (self.harness / "mvp-checklist.json").read_bytes()
        hc = self.load_harness_common()

        with mock.patch.object(hc.os, "replace", side_effect=OSError("injected replace failure")):
            with self.assertRaises(OSError):
                hc.mutate_checklist(lambda cand: cand.__setitem__("project", "changed"))

        self.assertEqual((self.harness / "mvp-checklist.json").read_bytes(), original)
        leftovers = [p for p in self.harness.iterdir() if p.name.endswith(".tmp")]
        self.assertEqual(leftovers, [])

    def test_atomic_fsync_failure_preserves_original_bytes(self) -> None:
        path = self.harness / "probe.json"
        path.write_text("old", encoding="utf-8")
        hc = self.load_harness_common()

        with mock.patch.object(hc.os, "fsync", side_effect=OSError("injected fsync failure")):
            with self.assertRaises(OSError):
                hc.atomic_write_bytes(path, b"new content")

        self.assertEqual(path.read_text(encoding="utf-8"), "old")
        leftovers = [p for p in self.harness.iterdir() if p.name.endswith(".tmp")]
        self.assertEqual(leftovers, [])

    def test_atomic_parent_fsync_failure_propagates_after_commit(self) -> None:
        path = self.harness / "probe2.json"
        hc = self.load_harness_common()

        with mock.patch.object(hc, "_fsync_dir", side_effect=OSError("injected parent fsync failure")):
            with self.assertRaises(OSError):
                hc.atomic_write_bytes(path, b"new content")

        # commit point (os.replace) already passed; the error is not swallowed
        self.assertEqual(path.read_text(encoding="utf-8"), "new content")
        leftovers = [p for p in self.harness.iterdir() if p.name.endswith(".tmp")]
        self.assertEqual(leftovers, [])

    def test_mutation_preserves_checklist_mode(self) -> None:
        self.write_checklist([base_item("mvp-001")])
        (self.harness / "mvp-checklist.json").chmod(0o600)

        result = self.run_harness("add-item", "mvp-002", "--title", "T", "--acceptance", "A.")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(
            stat.S_IMODE((self.harness / "mvp-checklist.json").stat().st_mode), 0o600
        )

    def test_state_source_digest_matches_actual_bytes(self) -> None:
        self.write_checklist([base_item("mvp-001")])
        expected = hashlib.sha256((self.harness / "mvp-checklist.json").read_bytes()).hexdigest()

        result = self.run_harness("state")
        self.assertEqual(result.returncode, 0, result.stderr)
        data = json.loads((self.harness / "harness-state.json").read_text(encoding="utf-8"))
        self.assertEqual(data["source"]["checklist_sha256"], expected)
        self.assertEqual(data["source"]["checklist_path"], "docs/project-harness/mvp-checklist.json")
        self.assertEqual(data["paths"]["checklist"], "docs/project-harness/mvp-checklist.json")

    def test_state_digest_changes_when_checklist_changes(self) -> None:
        self.write_checklist([base_item("mvp-001")])
        self.run_harness("state")
        first = json.loads((self.harness / "harness-state.json").read_text(encoding="utf-8"))["source"]["checklist_sha256"]

        data = self.read_checklist()
        data["project"] = "changed"
        write_json(self.harness / "mvp-checklist.json", data)
        self.run_harness("state")
        second = json.loads((self.harness / "harness-state.json").read_text(encoding="utf-8"))["source"]["checklist_sha256"]

        self.assertNotEqual(first, second)

    def test_state_write_failure_keeps_old_state(self) -> None:
        self.write_checklist([base_item("mvp-001")])
        self.run_harness("state")
        old = (self.harness / "harness-state.json").read_bytes()
        hc = self.load_harness_common()

        with mock.patch.object(hc.os, "replace", side_effect=OSError("injected")):
            with self.assertRaises(OSError):
                hc.atomic_write_json(self.harness / "harness-state.json", {"x": 1})

        self.assertEqual((self.harness / "harness-state.json").read_bytes(), old)
        leftovers = [p for p in self.harness.iterdir() if p.name.endswith(".tmp")]
        self.assertEqual(leftovers, [])

    def test_done_item_never_reported_as_current(self) -> None:
        self.write_checklist([base_item("mvp-001", "done", verification="Verified.")])
        (self.harness / "current").mkdir(exist_ok=True)
        (self.harness / "current" / "task_plan.md").write_text(
            "# Current Task Pointer\n\n- Checklist item: `mvp-001`\n",
            encoding="utf-8",
        )

        result = self.run_harness("state")
        self.assertEqual(result.returncode, 0, result.stderr)
        data = json.loads((self.harness / "harness-state.json").read_text(encoding="utf-8"))
        self.assertIsNone(data["current_item"])

    # ------------------------------------------------------------------
    # U1 Round 3: reviewer-finding regressions
    # ------------------------------------------------------------------

    def test_fsync_dir_unsupported_errno_falls_back(self) -> None:
        hc = self.load_harness_common()
        with mock.patch.object(
            hc.os, "open", side_effect=OSError(errno.ENOTSUP, "unsupported")
        ):
            hc._fsync_dir(self.harness)  # must not raise

    def test_fsync_dir_ordinary_error_propagates(self) -> None:
        hc = self.load_harness_common()
        with mock.patch.object(
            hc.os, "open", side_effect=OSError(errno.EACCES, "permission denied")
        ):
            with self.assertRaises(OSError) as ctx:
                hc._fsync_dir(self.harness)
        self.assertEqual(ctx.exception.errno, errno.EACCES)

    def test_fsync_dir_windows_eacces_falls_back(self) -> None:
        hc = self.load_harness_common()
        with mock.patch.object(hc.os, "name", "nt"):
            with mock.patch.object(
                hc.os, "open", side_effect=OSError(errno.EACCES, "unsupported")
            ):
                hc._fsync_dir(self.harness)  # Windows cannot open directory fds

    def test_add_item_rejects_internal_dotdot_locator(self) -> None:
        self.write_checklist([base_item("mvp-001")])

        result = self.run_harness(
            "add-item", "mvp-002", "--title", "T", "--acceptance", "A.",
            "--plan", "docs/project-harness/../other/plan.md",
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("must not contain '..'", result.stderr)
        self.assertEqual(len(self.read_checklist()["items"]), 1)

    def test_assign_preserves_existing_plan_path_locator(self) -> None:
        self.write_checklist(
            [base_item("mvp-001", plan_path="docs/project-harness/tasks/mvp-001/plan.md")]
        )

        assigned = self.run_harness("assign", "mvp-001", "codex", "codex-1")
        self.assertEqual(assigned.returncode, 0, assigned.stderr)
        item = self.read_checklist()["items"][0]
        self.assertEqual(item["plan_path"], "docs/project-harness/tasks/mvp-001/plan.md")
        self.assertNotIn("plan", item.get("artifacts") or {})

        self.write_plan("tasks/mvp-001/plan.md", "# P\n")
        sync = self.run_harness("sync", "mvp-001")
        self.assertEqual(sync.returncode, 0, sync.stderr)
        state = self.run_harness("state")
        self.assertEqual(state.returncode, 0, state.stderr)

    def test_state_fails_closed_on_invalid_checklist(self) -> None:
        (self.harness / "mvp-checklist.json").write_text(
            json.dumps({"project": "incomplete"}), encoding="utf-8"
        )

        result = self.run_harness("state")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("checklist is invalid", result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        self.assertFalse((self.harness / "harness-state.json").exists())

    def test_session_init_fails_closed_on_invalid_checklist(self) -> None:
        (self.harness / "mvp-checklist.json").write_text(
            json.dumps({"project": "incomplete"}), encoding="utf-8"
        )

        result = self.run_harness("session-init")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("checklist is invalid", result.stderr)
        self.assertNotIn("Traceback", result.stderr)

    def test_state_fails_closed_on_plan_locator_conflict(self) -> None:
        self.write_checklist(
            [
                base_item(
                    "mvp-001", "doing", owner="codex", selected_in_session="codex-1",
                    plan_path="docs/project-harness/a.md",
                    artifacts={"plan": "docs/project-harness/b.md"},
                )
            ]
        )
        (self.harness / "current").mkdir(exist_ok=True)
        (self.harness / "current" / "task_plan.md").write_text(
            "# P\n\n- Checklist item: `mvp-001`\n", encoding="utf-8"
        )

        result = self.run_harness("state")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("conflicting plan locators", result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        self.assertFalse((self.harness / "harness-state.json").exists())

    def test_state_current_item_plan_path_comes_from_resolver(self) -> None:
        self.write_checklist(
            [
                base_item(
                    "mvp-001", "doing", owner="codex", selected_in_session="codex-1",
                    plan_path="docs/project-harness/tasks/mvp-001/plan.md",
                )
            ]
        )
        (self.harness / "current").mkdir(exist_ok=True)
        (self.harness / "current" / "task_plan.md").write_text(
            "# Active Task Plan Pointer\n\n"
            "- Checklist item: `mvp-001`\n"
            "- Active plan path: `docs/project-harness/STALE.md`\n",
            encoding="utf-8",
        )

        result = self.run_harness("state")
        self.assertEqual(result.returncode, 0, result.stderr)
        data = json.loads((self.harness / "harness-state.json").read_text(encoding="utf-8"))
        self.assertEqual(
            data["current_item"]["plan_path"], "docs/project-harness/tasks/mvp-001/plan.md"
        )

    def test_malformed_config_root_fails_closed(self) -> None:
        self.write_checklist([base_item("mvp-001")])
        (self.harness / "harness-config.json").write_text(
            '"just a string"', encoding="utf-8"
        )
        before = (self.harness / "mvp-checklist.json").read_bytes()

        result = self.run_harness("add-item", "mvp-002", "--title", "T", "--acceptance", "A.")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("harness-config.json", result.stderr)
        self.assertEqual((self.harness / "mvp-checklist.json").read_bytes(), before)

    def test_invalid_config_json_fails_closed(self) -> None:
        self.write_checklist([base_item("mvp-001")])
        (self.harness / "harness-config.json").write_text("{broken", encoding="utf-8")

        result = self.run_harness("state")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("harness-config.json", result.stderr)

    def test_mutation_rejects_conflicting_locators(self) -> None:
        self.write_checklist(
            [
                base_item(
                    "mvp-001",
                    plan_path="docs/project-harness/a.md",
                    artifacts={"plan": "docs/project-harness/b.md"},
                )
            ]
        )
        before = (self.harness / "mvp-checklist.json").read_bytes()

        result = self.run_harness("update-item", "mvp-001", "--title", "Renamed")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("conflicting plan locators", result.stderr)
        self.assertEqual((self.harness / "mvp-checklist.json").read_bytes(), before)

    def test_update_plan_repairs_existing_conflict(self) -> None:
        self.write_checklist(
            [
                base_item(
                    "mvp-001",
                    plan_path="docs/project-harness/a.md",
                    artifacts={"plan": "docs/project-harness/b.md"},
                )
            ]
        )
        (self.harness / "a.md").write_text("# A\n", encoding="utf-8")

        result = self.run_harness(
            "update-item", "mvp-001", "--plan", "docs/project-harness/a.md"
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        item = self.read_checklist()["items"][0]
        self.assertEqual(item["plan_path"], "docs/project-harness/a.md")
        self.assertEqual(item["artifacts"]["plan"], "docs/project-harness/a.md")

    def test_migrate_replace_failure_keeps_old_usable(self) -> None:
        self.write_checklist([base_item("mvp-001")])
        old_bytes = (self.harness / "mvp-checklist.json").read_bytes()
        ci = self.load_checklist_items()
        args = argparse.Namespace(ack_managed_profile=False)

        with mock.patch.object(
            ci.os, "replace", side_effect=OSError(errno.EIO, "injected rename failure")
        ):
            with self.assertRaises(SystemExit):
                ci.do_migrate(args)

        self.assertTrue((self.harness / "mvp-checklist.json").exists())
        self.assertFalse((self.harness / "harness-checklist.json").exists())
        self.assertEqual((self.harness / "mvp-checklist.json").read_bytes(), old_bytes)

    def test_migrate_fsync_failure_leaves_single_authority(self) -> None:
        self.write_checklist([base_item("mvp-001")])
        old_bytes = (self.harness / "mvp-checklist.json").read_bytes()
        ci = self.load_checklist_items()
        args = argparse.Namespace(ack_managed_profile=False)

        with mock.patch.object(
            ci, "_fsync_dir", side_effect=OSError(errno.EIO, "injected fsync failure")
        ):
            with self.assertRaises(SystemExit):
                ci.do_migrate(args)

        self.assertTrue((self.harness / "harness-checklist.json").exists())
        self.assertFalse((self.harness / "mvp-checklist.json").exists())
        self.assertEqual((self.harness / "harness-checklist.json").read_bytes(), old_bytes)

    def test_main_skill_description_recognizes_exharness(self) -> None:
        text = (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")
        metadata = text.split("---", 2)[1].splitlines()
        name = next(line.removeprefix("name: ") for line in metadata if line.startswith("name: "))
        description = next(line.removeprefix("description: ") for line in metadata if line.startswith("description: "))
        self.assertEqual(name, "long-running-project-harness")
        self.assertTrue(description.startswith("Use when "))
        self.assertIn("EXharness", description)
        self.assertLessEqual(len(description), 500)

    def test_oss_candidate_and_collaboration_guidance(self) -> None:
        expectations = {
            "references/candidate-collision-check.md": (
                "timelineItems(first: 100, itemTypes: [CROSS_REFERENCED_EVENT])",
                "rust-toolchain.toml",
            ),
            "subskills/github-collaboration/SKILL.md": (
                "自维护多宿主机共享仓",
                "第三方外部开源社区仓",
                "不主动发认领评论",
                "分支命名",
                "AI 披露",
                "优先于 EXharness 默认约定",
            ),
        }
        for path, phrases in expectations.items():
            with self.subTest(document=path):
                content = (SKILL_DIR / path).read_text(encoding="utf-8")
                for phrase in phrases:
                    self.assertIn(phrase, content)
                self.assertNotRegex(content, r"/(?:Users|home)/|(?<![A-Za-z0-9_])[A-Za-z]:[\\/]")

    def test_templates_default_to_harness_checklist(self) -> None:
        """New-project docs default to harness-checklist.json; the legacy name
        only appears as a compatibility note."""
        config_template = (
            SKILL_DIR / "references" / "harness-config-template.json"
        ).read_text(encoding="utf-8")
        self.assertIn('"deployment_profile": "standalone"', config_template)

        planning_template = (
            SKILL_DIR / "references" / "planning-files-template.md"
        ).read_text(encoding="utf-8")
        self.assertIn("harness-checklist.json", planning_template)
        self.assertIn("mvp-checklist.json", planning_template)  # legacy as compatibility only
        self.assertIn("migrate-checklist", planning_template)

    def test_dual_authority_message_keeps_exactly_one(self) -> None:
        self.write_checklist([base_item("mvp-001")])
        self.write_checklist_file("harness-checklist.json", [base_item("mvp-001")])

        result = self.run_harness("add-item", "mvp-002", "--title", "T", "--acceptance", "A.")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("dual checklist authority", result.stderr)
        self.assertIn("keep exactly one authority", result.stderr)

    # ------------------------------------------------------------------
    # U1 Round 4: reviewer-finding regressions
    # ------------------------------------------------------------------

    def test_single_locator_dotdot_rejected_then_repairable(self) -> None:
        self.write_checklist(
            [base_item("mvp-001", plan_path="docs/project-harness/../escape/plan.md")]
        )
        before = (self.harness / "mvp-checklist.json").read_bytes()

        # a single locator containing '..' must block any unrelated mutation
        result = self.run_harness("update-item", "mvp-001", "--title", "Renamed")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("contains '..'", result.stderr)
        self.assertEqual((self.harness / "mvp-checklist.json").read_bytes(), before)

        # update-item --plan repairs the locator inside the callback
        self.write_plan("clean/plan.md", "# P\n")
        repaired = self.run_harness(
            "update-item", "mvp-001", "--plan", "docs/project-harness/clean/plan.md"
        )
        self.assertEqual(repaired.returncode, 0, repaired.stderr)
        item = self.read_checklist()["items"][0]
        self.assertEqual(item["plan_path"], "docs/project-harness/clean/plan.md")

    def test_non_current_locator_conflict_blocks_state_and_validate(self) -> None:
        self.write_checklist(
            [
                base_item("mvp-001"),
                base_item(
                    "mvp-002",
                    plan_path="docs/project-harness/a.md",
                    artifacts={"plan": "docs/project-harness/b.md"},
                ),
            ]
        )
        (self.harness / "a.md").write_text("# A\n", encoding="utf-8")
        (self.harness / "b.md").write_text("# B\n", encoding="utf-8")

        state = self.run_harness("state")
        self.assertNotEqual(state.returncode, 0)
        self.assertIn("conflicting plan locators", state.stderr)
        self.assertFalse((self.harness / "harness-state.json").exists())

        validate = self.run_harness("validate")
        self.assertNotEqual(validate.returncode, 0)
        self.assertIn("conflicting plan locators", validate.stderr)

        repair = self.run_harness("update-item", "mvp-002", "--plan", "docs/project-harness/a.md")
        self.assertEqual(repair.returncode, 0, repair.stderr)

        state_ok = self.run_harness("state")
        self.assertEqual(state_ok.returncode, 0, state_ok.stderr)
        validate_ok = self.run_harness("validate")
        self.assertEqual(validate_ok.returncode, 0, validate_ok.stderr)

    def test_fsync_dir_fsync_unsupported_errno_falls_back(self) -> None:
        hc = self.load_harness_common()
        with mock.patch.object(
            hc.os, "fsync", side_effect=OSError(errno.EINVAL, "unsupported")
        ):
            hc._fsync_dir(self.harness)  # must not raise

    def test_fsync_dir_fsync_ordinary_error_propagates_and_closes_fd(self) -> None:
        hc = self.load_harness_common()
        closed: list[int] = []
        original_close = hc.os.close

        def tracking_close(fd: int) -> None:
            closed.append(fd)
            return original_close(fd)

        with mock.patch.object(hc.os, "close", side_effect=tracking_close):
            with mock.patch.object(
                hc.os, "fsync", side_effect=OSError(errno.EIO, "io error")
            ):
                with self.assertRaises(OSError) as ctx:
                    hc._fsync_dir(self.harness)
                self.assertEqual(ctx.exception.errno, errno.EIO)
        self.assertEqual(len(closed), 1)  # directory fd is always closed

    # ------------------------------------------------------------------
    # U1 Round 5: safe item ids, locator types, EBADF
    # ------------------------------------------------------------------

    def test_add_item_rejects_traversal_id(self) -> None:
        self.write_checklist([base_item("mvp-001")])
        before = (self.harness / "mvp-checklist.json").read_bytes()
        project_entries_before = sorted(path.name for path in self.project.iterdir())

        result = self.run_harness(
            "add-item", "../../escape", "--title", "T", "--acceptance", "A."
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("path separator", result.stderr)
        self.assertEqual((self.harness / "mvp-checklist.json").read_bytes(), before)
        self.assertEqual(sorted(path.name for path in self.project.iterdir()), project_entries_before)

    def test_hand_edited_traversal_id_blocked_everywhere(self) -> None:
        self.write_checklist(
            [base_item("mvp-001"), base_item("sub/evil")]
        )

        validate = self.run_harness("validate")
        self.assertNotEqual(validate.returncode, 0)
        self.assertIn("path separator", validate.stderr)

        state = self.run_harness("state")
        self.assertNotEqual(state.returncode, 0)
        self.assertIn("path separator", state.stderr)
        self.assertFalse((self.harness / "harness-state.json").exists())

        before = (self.harness / "mvp-checklist.json").read_bytes()
        mutation = self.run_harness("update-item", "sub/evil", "--title", "X")
        self.assertNotEqual(mutation.returncode, 0)
        self.assertEqual((self.harness / "mvp-checklist.json").read_bytes(), before)

        start = self.run_harness("start", "sub/evil", "codex", "codex-1")
        self.assertNotEqual(start.returncode, 0)
        self.assertFalse((self.harness / "tasks" / "sub").exists())
        self.assertFalse((self.harness / "tasks" / "evil").exists())

        # safe existing ids keep working on a clean checklist
        self.write_checklist([base_item("mvp-001")])
        ok = self.run_harness("update-item", "mvp-001", "--title", "Fine")
        self.assertEqual(ok.returncode, 0, ok.stderr)

    def test_locator_type_problems_blocked_and_repairable(self) -> None:
        self.write_plan("clean/plan.md", "# P\n")
        clean_plan = "docs/project-harness/clean/plan.md"

        # bad plan_path type
        self.write_checklist([base_item("mvp-001", plan_path=123)])
        validate = self.run_harness("validate")
        self.assertNotEqual(validate.returncode, 0)
        self.assertIn("plan_path must be a string or null", validate.stderr)
        state = self.run_harness("state")
        self.assertNotEqual(state.returncode, 0)
        self.assertIn("plan_path must be a string or null", state.stderr)
        before = (self.harness / "mvp-checklist.json").read_bytes()
        mutation = self.run_harness("update-item", "mvp-001", "--title", "X")
        self.assertNotEqual(mutation.returncode, 0)
        self.assertIn("plan_path must be a string or null", mutation.stderr)
        self.assertEqual((self.harness / "mvp-checklist.json").read_bytes(), before)
        repaired = self.run_harness("update-item", "mvp-001", "--plan", clean_plan)
        self.assertEqual(repaired.returncode, 0, repaired.stderr)
        self.assertEqual(self.read_checklist()["items"][0]["plan_path"], clean_plan)
        self.assertEqual(self.run_harness("validate").returncode, 0)

        # bad artifacts.plan type
        self.write_checklist([base_item("mvp-002", artifacts={"plan": ["list"]})])
        validate = self.run_harness("validate")
        self.assertNotEqual(validate.returncode, 0)
        self.assertIn("artifacts.plan must be a string or null", validate.stderr)
        state = self.run_harness("state")
        self.assertNotEqual(state.returncode, 0)
        self.assertIn("artifacts.plan must be a string or null", state.stderr)
        before = (self.harness / "mvp-checklist.json").read_bytes()
        mutation = self.run_harness("update-item", "mvp-002", "--title", "X")
        self.assertNotEqual(mutation.returncode, 0)
        self.assertIn("artifacts.plan must be a string or null", mutation.stderr)
        self.assertEqual((self.harness / "mvp-checklist.json").read_bytes(), before)
        repaired = self.run_harness("update-item", "mvp-002", "--plan", clean_plan)
        self.assertEqual(repaired.returncode, 0, repaired.stderr)
        self.assertEqual(self.read_checklist()["items"][0]["artifacts"]["plan"], clean_plan)
        self.assertEqual(self.run_harness("validate").returncode, 0)
        self.assertEqual(self.run_harness("state").returncode, 0)

    def test_fsync_dir_ebadf_propagates_and_closes_fd(self) -> None:
        hc = self.load_harness_common()
        closed: list[int] = []
        original_close = hc.os.close

        def tracking_close(fd: int) -> None:
            closed.append(fd)
            return original_close(fd)

        with mock.patch.object(hc.os, "close", side_effect=tracking_close):
            with mock.patch.object(
                hc.os, "fsync", side_effect=OSError(errno.EBADF, "bad fd")
            ):
                with self.assertRaises(OSError) as ctx:
                    hc._fsync_dir(self.harness)
                self.assertEqual(ctx.exception.errno, errno.EBADF)
        self.assertEqual(len(closed), 1)

        with mock.patch.object(
            hc.os, "open", side_effect=OSError(errno.EBADF, "bad fd")
        ):
            with self.assertRaises(OSError) as ctx:
                hc._fsync_dir(self.harness)
            self.assertEqual(ctx.exception.errno, errno.EBADF)

    # ------------------------------------------------------------------
    # U1 Round 6: visible Unicode ids, presence-keyed locator repair
    # ------------------------------------------------------------------

    def test_unicode_safe_ids_accepted_and_control_ids_rejected(self) -> None:
        self.write_checklist([base_item("mvp-001")])

        # visible Unicode (CJK) is a safe id and works end to end
        add = self.run_harness("add-item", "任务-001", "--title", "任务", "--acceptance", "可验证。")
        self.assertEqual(add.returncode, 0, add.stderr)
        update = self.run_harness("update-item", "任务-001", "--title", "更新后")
        self.assertEqual(update.returncode, 0, update.stderr)

        # control/format ids are rejected with bytes unchanged (NUL cannot
        # cross a subprocess boundary, so it is covered in-process below)
        for bad_id in ("bad\nid", "bad\u202eid"):
            with self.subTest(bad_id=bad_id):
                self.write_checklist([base_item("mvp-001")])
                before = (self.harness / "mvp-checklist.json").read_bytes()
                result = self.run_harness(
                    "add-item", bad_id, "--title", "T", "--acceptance", "A."
                )
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("control/format/surrogate", result.stderr)
                self.assertEqual((self.harness / "mvp-checklist.json").read_bytes(), before)

        hc = self.load_harness_common()
        self.assertIsNotNone(hc.safe_item_id_problem("bad\x00id"))
        self.assertIsNone(hc.safe_item_id_problem("任务-001"))

    def test_update_plan_repairs_all_locator_fields(self) -> None:
        self.write_plan("clean/plan.md", "# P\n")
        clean_plan = "docs/project-harness/clean/plan.md"

        cases = [
            ("neither", {}),
            ("both-bad", {"plan_path": 123, "artifacts": {"plan": ["list"]}}),
            ("plan-good-artifacts-bad", {"plan_path": "docs/project-harness/old.md", "artifacts": {"plan": ["list"]}}),
            ("plan-bad-artifacts-good", {"plan_path": 123, "artifacts": {"plan": "docs/project-harness/old.md"}}),
            ("artifacts-only", {"artifacts": {"plan": ["list"]}}),
        ]
        for label, overrides in cases:
            with self.subTest(label=label):
                self.write_checklist([base_item("mvp-001", **overrides)])
                result = self.run_harness("update-item", "mvp-001", "--plan", clean_plan)
                self.assertEqual(result.returncode, 0, result.stderr)
                item = self.read_checklist()["items"][0]
                artifacts = item.get("artifacts") or {}
                if not overrides or "plan_path" in overrides:
                    self.assertEqual(item.get("plan_path"), clean_plan)
                if isinstance(overrides.get("artifacts"), dict) and "plan" in overrides["artifacts"]:
                    self.assertEqual(artifacts.get("plan"), clean_plan)
                validate = self.run_harness("validate")
                self.assertEqual(validate.returncode, 0, validate.stderr)
                state = self.run_harness("state")
                self.assertEqual(state.returncode, 0, state.stderr)

    # ------------------------------------------------------------------
    # U1 Round 7: raw id validated before normalization; start validates
    # the current checklist before scaffolding
    # ------------------------------------------------------------------

    def test_raw_control_ids_rejected_before_normalization(self) -> None:
        for bad_id in ("item\n", "\titem", "item\u202e", "  "):
            with self.subTest(bad_id=bad_id):
                self.write_checklist([base_item("mvp-001")])
                before = (self.harness / "mvp-checklist.json").read_bytes()
                result = self.run_harness(
                    "add-item", bad_id, "--title", "T", "--acceptance", "A."
                )
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("ERROR", result.stderr)
                self.assertEqual((self.harness / "mvp-checklist.json").read_bytes(), before)

        # ordinary surrounding spaces still follow legacy normalization
        self.write_checklist([base_item("mvp-001")])
        spaced = self.run_harness("add-item", "  mvp-002  ", "--title", "T", "--acceptance", "A.")
        self.assertEqual(spaced.returncode, 0, spaced.stderr)
        self.assertIn("mvp-002", [entry["id"] for entry in self.read_checklist()["items"]])

    def test_start_fails_before_scaffold_on_invalid_checklist(self) -> None:
        # schema-invalid current checklist: item with empty acceptance
        self.write_checklist([base_item("mvp-001", acceptance="")])
        before = (self.harness / "mvp-checklist.json").read_bytes()
        result = self.run_harness("start", "mvp-001", "codex", "codex-1")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("checklist is invalid", result.stderr)
        self.assertEqual((self.harness / "mvp-checklist.json").read_bytes(), before)
        self.assertFalse((self.harness / "tasks" / "mvp-001").exists())

        # runtime-invalid current checklist: unsafe id item without locator
        self.write_checklist([base_item("sub/evil")])
        result = self.run_harness("start", "sub/evil", "codex", "codex-1")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("runtime authority problems", result.stderr)
        self.assertFalse((self.harness / "tasks" / "sub").exists())
        self.assertFalse((self.harness / "tasks" / "evil").exists())



    PLAN_BODY = (
        "# Plan\n\n"
        "## Goal\n\nShip the feature.\n\n"
        "## In Scope\n\n- core\n\n- tests\n\n"
        "## Out Of Scope\n\n- polish\n\n"
        "## Steps\n\n1. implement\n\n2. verify\n\n"
        "## Verification\n\nRun the suite.\n\n"
        "## Exit Criteria\n\nAll green.\n\n"
        "## Handoff\n\nNext session continues.\n"
    )

    def sha(self, relpath: str) -> str:
        return hashlib.sha256((self.harness / relpath).read_bytes()).hexdigest()

    def start_review(self, item_id: str = "mvp-001", reviewer: str = "reviewer") -> str:
        start = self.run_harness("start", item_id, "codex", "codex-1")
        self.assertEqual(start.returncode, 0, start.stderr)
        requested = self.run_harness("review", item_id, reviewer)
        self.assertEqual(requested.returncode, 0, requested.stderr)
        return "current/review-packet.md"

    def start_closeout(self, item_id: str = "mvp-001", reviewer: str = "reviewer") -> str:
        start = self.run_harness("start", item_id, "codex", "codex-1")
        self.assertEqual(start.returncode, 0, start.stderr)
        requested = self.run_harness("closeout", item_id, reviewer)
        self.assertEqual(requested.returncode, 0, requested.stderr)
        return "current/closeout-packet.md"

    INNER_FENCE_PLAN = (
        "# Plan\n\n"
        "## Goal\n\nRun a script.\n\n"
        "## In Scope\n\n- script\n\n"
        "## Out Of Scope\n\n- none\n\n"
        "## Steps\n\n1. write\n\n"
        "## Verification\n\nRun:\n\n"
        "```bash\n"
        "echo ok\n"
        "```\n\n"
        "## Exit Criteria\n\nGreen.\n\n"
        "## Handoff\n\nNext.\n"
    )

    def seed_item(self, item_id: str = "mvp-001", plan_body: str = PLAN_BODY) -> None:
        self.write_checklist([base_item(item_id)])
        self.write_plan(f"tasks/{item_id}/plan.md", plan_body)

    def strip_freshness_section(self, packet_path: Path) -> None:
        """Rewrite a packet without its top ## Freshness Metadata section."""
        text = packet_path.read_text(encoding="utf-8")
        lines = text.splitlines()
        stripped: list[str] = []
        skipping = False
        for line in lines:
            if line.strip() == "## Freshness Metadata":
                skipping = True
                continue
            if skipping and line.strip().startswith("## "):
                skipping = False
            if not skipping:
                stripped.append(line)
        packet_path.write_text("\n".join(stripped).rstrip() + "\n", encoding="utf-8")

    def test_packets_and_pointer_write_bounded_freshness_metadata(self) -> None:
        self.seed_item()
        plan_hash = self.sha("tasks/mvp-001/plan.md")

        review_rel = self.start_review()
        review = (self.harness / review_rel).read_text(encoding="utf-8")
        self.assertLess(review.index("## Freshness Metadata"), review.index("```"))
        prefix = review.split("```", 1)[0]
        for field in ("generated_at", "source_plan_sha256", "canonical_plan_path", "checklist_item"):
            self.assertRegex(prefix, rf"- {field}: `[^`]+`")
        self.assertIn(f"- source_plan_sha256: `{plan_hash}`", prefix)
        self.assertIn(
            "- canonical_plan_path: `docs/project-harness/tasks/mvp-001/plan.md`", prefix
        )
        self.assertIn("- checklist_item: `mvp-001`", prefix)

        closeout_rel = self.start_closeout()
        closeout = (self.harness / closeout_rel).read_text(encoding="utf-8")
        prefix = closeout.split("```", 1)[0]
        self.assertIn("## Freshness Metadata", prefix)
        self.assertIn(f"- source_plan_sha256: `{plan_hash}`", prefix)

        synced = self.run_harness("sync", "mvp-001")
        self.assertEqual(synced.returncode, 0, synced.stderr)
        pointer = (self.harness / "current" / "task_plan.md").read_text(encoding="utf-8")
        pointer_prefix = pointer.split("## Current Item", 1)[0]
        self.assertIn("## Freshness Metadata", pointer_prefix)
        self.assertIn(f"- source_plan_sha256: `{plan_hash}`", pointer_prefix)
        self.assertIn("- checklist_item: `mvp-001`", pointer_prefix)

    def test_verdict_requires_reviewer_hash_of_exact_packet_bytes(self) -> None:
        self.seed_item()
        self.start_review()
        packet_hash = self.sha("current/review-packet.md")

        missing = self.run_harness("review-result", "mvp-001", "reviewer", "approved")
        self.assertNotEqual(missing.returncode, 0)
        self.assertIn("--reviewed-packet-sha256", missing.stderr)

        before = (self.harness / "mvp-checklist.json").read_bytes()
        wrong = self.run_harness(
            "review-result", "mvp-001", "reviewer", "approved",
            "--reviewed-packet-sha256", "0" * 64,
        )
        self.assertNotEqual(wrong.returncode, 0)
        self.assertIn("does not match the current packet", wrong.stderr)
        self.assertEqual((self.harness / "mvp-checklist.json").read_bytes(), before)

        malformed = self.run_harness(
            "review-result", "mvp-001", "reviewer", "approved",
            "--reviewed-packet-sha256", "not-a-hash",
        )
        self.assertNotEqual(malformed.returncode, 0)
        self.assertIn("64 hex", malformed.stderr)

        ok = self.run_harness(
            "review-result", "mvp-001", "reviewer", "approved",
            "--reviewed-packet-sha256", packet_hash,
            "--summary", "Looks good.",
        )
        self.assertEqual(ok.returncode, 0, ok.stderr)
        review = self.read_checklist()["items"][0]["review"]
        self.assertEqual(review["decision"], "approved")
        self.assertEqual(review["reviewed_packet_sha256"], packet_hash)
        self.assertEqual(review["source_plan_sha256"], self.sha("tasks/mvp-001/plan.md"))
        self.assertEqual(
            review["reviewed_packet_locator"],
            "docs/project-harness/current/review-packet.md",
        )
        events = self.read_events()
        self.assertEqual(events[-1]["metadata"]["reviewed_packet_sha256"], packet_hash)

    def test_stale_plan_fails_closeout_verdict_and_validate_warns(self) -> None:
        self.seed_item()
        self.start_closeout()
        packet_hash = self.sha("current/closeout-packet.md")
        plan = self.harness / "tasks" / "mvp-001" / "plan.md"
        plan.write_text(
            plan.read_text(encoding="utf-8") + "\nNew requirement.\n", encoding="utf-8"
        )

        validated = self.run_harness("validate")
        self.assertEqual(validated.returncode, 0, validated.stderr)
        self.assertIn("WARN", validated.stdout)

        before = (self.harness / "mvp-checklist.json").read_bytes()
        denied = self.run_harness(
            "review-result", "mvp-001", "reviewer", "approved",
            "--reviewed-packet-sha256", packet_hash,
        )
        self.assertNotEqual(denied.returncode, 0)
        self.assertIn("source_plan_sha256", denied.stderr)
        self.assertEqual((self.harness / "mvp-checklist.json").read_bytes(), before)
        self.assertIsNone(self.read_checklist()["items"][0].get("review", {}).get("decision"))

    def test_packet_byte_change_invalidates_old_reviewer_hash(self) -> None:
        self.seed_item()
        self.start_closeout()
        packet_path = self.harness / "current" / "closeout-packet.md"
        packet_hash = hashlib.sha256(packet_path.read_bytes()).hexdigest()
        with packet_path.open("a", encoding="utf-8") as handle:
            handle.write("\n# trailing edit\n")

        before = (self.harness / "mvp-checklist.json").read_bytes()
        denied = self.run_harness(
            "review-result", "mvp-001", "reviewer", "approved",
            "--reviewed-packet-sha256", packet_hash,
        )
        self.assertNotEqual(denied.returncode, 0)
        self.assertIn("does not match the current packet", denied.stderr)
        self.assertEqual((self.harness / "mvp-checklist.json").read_bytes(), before)

    def test_regenerated_packet_invalidates_old_reviewer_hash(self) -> None:
        self.seed_item()
        self.start_closeout()
        first_hash = self.sha("current/closeout-packet.md")
        first = self.run_harness(
            "review-result", "mvp-001", "reviewer", "approved",
            "--reviewed-packet-sha256", first_hash,
        )
        self.assertEqual(first.returncode, 0, first.stderr)

        plan = self.harness / "tasks" / "mvp-001" / "plan.md"
        plan.write_text(
            plan.read_text(encoding="utf-8") + "# revised\n", encoding="utf-8"
        )
        rerun = self.run_harness("closeout", "mvp-001", "reviewer")
        self.assertEqual(rerun.returncode, 0, rerun.stderr)
        self.assertIsNone(self.read_checklist()["items"][0]["review"]["decision"])
        second_hash = self.sha("current/closeout-packet.md")
        self.assertNotEqual(first_hash, second_hash)

        before = (self.harness / "mvp-checklist.json").read_bytes()
        denied = self.run_harness(
            "review-result", "mvp-001", "reviewer", "approved",
            "--reviewed-packet-sha256", first_hash,
        )
        self.assertNotEqual(denied.returncode, 0)
        self.assertIn("does not match the current packet", denied.stderr)
        self.assertEqual((self.harness / "mvp-checklist.json").read_bytes(), before)

        ok = self.run_harness(
            "review-result", "mvp-001", "reviewer", "approved",
            "--reviewed-packet-sha256", second_hash,
        )
        self.assertEqual(ok.returncode, 0, ok.stderr)

    def test_header_hash_edit_with_stale_snapshot_fails(self) -> None:
        self.seed_item()
        self.start_closeout()
        packet_path = self.harness / "current" / "closeout-packet.md"
        old_hash = self.sha("tasks/mvp-001/plan.md")

        plan = self.harness / "tasks" / "mvp-001" / "plan.md"
        plan.write_text(
            plan.read_text(encoding="utf-8") + "\nScope creep.\n", encoding="utf-8"
        )
        text = packet_path.read_text(encoding="utf-8")
        tampered = text.replace(
            f"- source_plan_sha256: `{old_hash}`",
            f"- source_plan_sha256: `{self.sha('tasks/mvp-001/plan.md')}`",
        )
        self.assertNotEqual(tampered, text)
        packet_path.write_text(tampered, encoding="utf-8")
        reviewer_hash = hashlib.sha256(packet_path.read_bytes()).hexdigest()

        before = (self.harness / "mvp-checklist.json").read_bytes()
        denied = self.run_harness(
            "review-result", "mvp-001", "reviewer", "approved",
            "--reviewed-packet-sha256", reviewer_hash,
        )
        self.assertNotEqual(denied.returncode, 0)
        self.assertIn("snapshot", denied.stderr)
        self.assertEqual((self.harness / "mvp-checklist.json").read_bytes(), before)

    def test_packet_item_mismatch_fails_closed(self) -> None:
        self.seed_item()
        self.start_review()
        packet_path = self.harness / "current" / "review-packet.md"
        text = packet_path.read_text(encoding="utf-8")
        packet_path.write_text(
            text.replace("- checklist_item: `mvp-001`", "- checklist_item: `mvp-002`"),
            encoding="utf-8",
        )
        reviewer_hash = hashlib.sha256(packet_path.read_bytes()).hexdigest()

        before = (self.harness / "mvp-checklist.json").read_bytes()
        denied = self.run_harness(
            "review-result", "mvp-001", "reviewer", "approved",
            "--reviewed-packet-sha256", reviewer_hash,
        )
        self.assertNotEqual(denied.returncode, 0)
        self.assertIn("checklist_item", denied.stderr)
        self.assertEqual((self.harness / "mvp-checklist.json").read_bytes(), before)

    def test_packet_plan_locator_mismatch_fails_closed(self) -> None:
        self.seed_item()
        self.write_plan("tasks/mvp-002/plan.md", self.PLAN_BODY)
        self.start_review()
        packet_path = self.harness / "current" / "review-packet.md"
        text = packet_path.read_text(encoding="utf-8")
        packet_path.write_text(
            text.replace(
                "- canonical_plan_path: `docs/project-harness/tasks/mvp-001/plan.md`",
                "- canonical_plan_path: `docs/project-harness/tasks/mvp-002/plan.md`",
            ),
            encoding="utf-8",
        )
        reviewer_hash = hashlib.sha256(packet_path.read_bytes()).hexdigest()

        before = (self.harness / "mvp-checklist.json").read_bytes()
        denied = self.run_harness(
            "review-result", "mvp-001", "reviewer", "approved",
            "--reviewed-packet-sha256", reviewer_hash,
        )
        self.assertNotEqual(denied.returncode, 0)
        self.assertIn("canonical_plan_path", denied.stderr)
        self.assertEqual((self.harness / "mvp-checklist.json").read_bytes(), before)

    def test_legacy_packet_validate_warns_and_verdict_fails_closed(self) -> None:
        self.seed_item()
        self.start_review()
        packet_path = self.harness / "current" / "review-packet.md"
        self.strip_freshness_section(packet_path)
        self.assertNotIn(
            "## Freshness Metadata", packet_path.read_text(encoding="utf-8")
        )
        reviewer_hash = hashlib.sha256(packet_path.read_bytes()).hexdigest()

        validated = self.run_harness("validate")
        self.assertEqual(validated.returncode, 0, validated.stderr)
        self.assertIn("legacy", validated.stdout)

        before = (self.harness / "mvp-checklist.json").read_bytes()
        denied = self.run_harness(
            "review-result", "mvp-001", "reviewer", "approved",
            "--reviewed-packet-sha256", reviewer_hash,
        )
        self.assertNotEqual(denied.returncode, 0)
        self.assertIn("legacy", denied.stderr)
        self.assertEqual((self.harness / "mvp-checklist.json").read_bytes(), before)

    def test_changes_requested_and_blocked_verdicts_require_freshness(self) -> None:
        self.write_checklist([base_item("mvp-001"), base_item("mvp-002")])
        self.write_plan("tasks/mvp-001/plan.md", self.PLAN_BODY)
        self.write_plan("tasks/mvp-002/plan.md", self.PLAN_BODY)

        # changes_requested binds the same freshness gate as approved
        self.start_review()
        first_hash = self.sha("current/review-packet.md")
        requested = self.run_harness(
            "review-result", "mvp-001", "reviewer", "changes_requested",
            "--reviewed-packet-sha256", first_hash,
            "--summary", "Narrow the scope.",
        )
        self.assertEqual(requested.returncode, 0, requested.stderr)
        self.assertEqual(
            self.read_checklist()["items"][0]["workflow"]["status"], "changes_requested"
        )

        # stale packet fails changes_requested too (item 2)
        self.start_review("mvp-002")
        second_hash = self.sha("current/review-packet.md")
        plan = self.harness / "tasks" / "mvp-002" / "plan.md"
        plan.write_text(
            plan.read_text(encoding="utf-8") + "\nPlan changed.\n", encoding="utf-8"
        )
        before = (self.harness / "mvp-checklist.json").read_bytes()
        stale = self.run_harness(
            "review-result", "mvp-002", "reviewer", "changes_requested",
            "--reviewed-packet-sha256", second_hash,
            "--summary", "Narrow the scope.",
        )
        self.assertNotEqual(stale.returncode, 0)
        self.assertIn("source_plan_sha256", stale.stderr)
        self.assertEqual((self.harness / "mvp-checklist.json").read_bytes(), before)
        self.assertIsNone(self.read_checklist()["items"][1]["review"]["decision"])

        # fresh packet + blocked verdict works
        regenerated = self.run_harness("review", "mvp-002", "reviewer")
        self.assertEqual(regenerated.returncode, 0, regenerated.stderr)
        third_hash = self.sha("current/review-packet.md")
        blocked = self.run_harness(
            "review-result", "mvp-002", "reviewer", "blocked",
            "--reviewed-packet-sha256", third_hash,
            "--summary", "Blocked.",
        )
        self.assertEqual(blocked.returncode, 0, blocked.stderr)
        item = self.read_checklist()["items"][1]
        self.assertEqual(item["status"], "blocked")
        self.assertEqual(item["review"]["decision"], "blocked")

    def test_mark_done_rejects_plan_drift_after_approval(self) -> None:
        self.seed_item()
        self.start_closeout()
        packet_hash = self.sha("current/closeout-packet.md")
        approved = self.run_harness(
            "review-result", "mvp-001", "reviewer", "approved",
            "--reviewed-packet-sha256", packet_hash,
        )
        self.assertEqual(approved.returncode, 0, approved.stderr)

        plan = self.harness / "tasks" / "mvp-001" / "plan.md"
        plan.write_text(
            plan.read_text(encoding="utf-8") + "\nPost-approval change.\n", encoding="utf-8"
        )
        denied = self.run_harness("mark-done", "mvp-001", "operator")
        self.assertNotEqual(denied.returncode, 0)
        self.assertIn("source_plan_sha256", denied.stderr)
        self.assertNotEqual(self.read_checklist()["items"][0]["status"], "done")

        forced = self.run_harness(
            "mark-done", "mvp-001", "operator", "--force",
            "--reason", "human override after plan edit",
        )
        self.assertEqual(forced.returncode, 0, forced.stderr)
        self.assertEqual(self.read_checklist()["items"][0]["status"], "done")
        events = self.read_events()
        self.assertEqual(
            events[-1]["metadata"]["force_reason"], "human override after plan edit"
        )

    def test_mark_done_rejects_packet_drift_after_approval(self) -> None:
        self.seed_item()
        self.start_closeout()
        packet_hash = self.sha("current/closeout-packet.md")
        approved = self.run_harness(
            "review-result", "mvp-001", "reviewer", "approved",
            "--reviewed-packet-sha256", packet_hash,
        )
        self.assertEqual(approved.returncode, 0, approved.stderr)

        packet_path = self.harness / "current" / "closeout-packet.md"
        with packet_path.open("a", encoding="utf-8") as handle:
            handle.write("\n# drift\n")
        denied = self.run_harness("mark-done", "mvp-001", "operator")
        self.assertNotEqual(denied.returncode, 0)
        self.assertIn("does not match the current packet", denied.stderr)
        self.assertNotEqual(self.read_checklist()["items"][0]["status"], "done")

    def test_fake_freshness_header_in_plan_does_not_fool_verifier(self) -> None:
        fake_plan = (
            self.PLAN_BODY
            + "\n## Freshness Metadata\n\n"
            + "- checklist_item: `evil-other`\n"
            + "- source_plan_sha256: `" + "0" * 64 + "`\n"
        )
        self.write_checklist([base_item("mvp-001")])
        self.write_plan("tasks/mvp-001/plan.md", fake_plan)
        self.start_review()
        packet_path = self.harness / "current" / "review-packet.md"
        packet_hash = hashlib.sha256(packet_path.read_bytes()).hexdigest()

        ok = self.run_harness(
            "review-result", "mvp-001", "reviewer", "approved",
            "--reviewed-packet-sha256", packet_hash,
        )
        self.assertEqual(ok.returncode, 0, ok.stderr)

        # Re-enter review_requested so a second verdict can be attempted;
        # the regenerated packet is byte-identical apart from generated_at.
        re_requested = self.run_harness("review", "mvp-001", "reviewer")
        self.assertEqual(re_requested.returncode, 0, re_requested.stderr)

        self.strip_freshness_section(packet_path)
        legacy_hash = hashlib.sha256(packet_path.read_bytes()).hexdigest()
        denied = self.run_harness(
            "review-result", "mvp-001", "reviewer", "approved",
            "--reviewed-packet-sha256", legacy_hash,
        )
        self.assertNotEqual(denied.returncode, 0)
        self.assertIn("legacy", denied.stderr)

    def test_pointer_freshness_validate_warns_but_sync_fixes(self) -> None:
        self.seed_item()
        start = self.run_harness("start", "mvp-001", "codex", "codex-1")
        self.assertEqual(start.returncode, 0, start.stderr)

        fresh = self.run_harness("validate")
        self.assertEqual(fresh.returncode, 0, fresh.stderr)
        self.assertNotIn("WARN", fresh.stdout)

        plan = self.harness / "tasks" / "mvp-001" / "plan.md"
        plan.write_text(
            plan.read_text(encoding="utf-8") + "\nPointer drift.\n", encoding="utf-8"
        )
        stale = self.run_harness("validate")
        self.assertEqual(stale.returncode, 0, stale.stderr)
        self.assertIn("source_plan_sha256", stale.stdout)

        synced = self.run_harness("sync", "mvp-001")
        self.assertEqual(synced.returncode, 0, synced.stderr)
        fixed = self.run_harness("validate")
        self.assertEqual(fixed.returncode, 0, fixed.stderr)
        self.assertNotIn("WARN", fixed.stdout)

        # legacy pointer without metadata is readable but warns
        (self.harness / "current" / "task_plan.md").write_text(
            "# Current Task Pointer\n\n- Checklist item: `mvp-001`\n",
            encoding="utf-8",
        )
        legacy = self.run_harness("validate")
        self.assertEqual(legacy.returncode, 0, legacy.stderr)
        self.assertIn("legacy", legacy.stdout)

    def test_validate_warns_on_packet_drift_after_approval(self) -> None:
        self.seed_item()
        self.start_closeout()
        packet_hash = self.sha("current/closeout-packet.md")
        approved = self.run_harness(
            "review-result", "mvp-001", "reviewer", "approved",
            "--reviewed-packet-sha256", packet_hash,
        )
        self.assertEqual(approved.returncode, 0, approved.stderr)

        fresh = self.run_harness("validate")
        self.assertEqual(fresh.returncode, 0, fresh.stderr)
        self.assertNotIn("WARN", fresh.stdout)

        plan = self.harness / "tasks" / "mvp-001" / "plan.md"
        plan.write_text(
            plan.read_text(encoding="utf-8") + "\nDrift after approval.\n", encoding="utf-8"
        )
        stale = self.run_harness("validate")
        self.assertEqual(stale.returncode, 0, stale.stderr)
        self.assertIn("source_plan_sha256", stale.stdout)

    def test_validate_succeeds_when_derived_files_missing(self) -> None:
        self.write_checklist([base_item("mvp-001")])
        validated = self.run_harness("validate")
        self.assertEqual(validated.returncode, 0, validated.stderr)
        self.assertNotIn("WARN", validated.stdout)

    def active_item(self, **overrides: object) -> dict:
        fields: dict[str, object] = {
            "owner": "codex",
            "selected_in_session": "codex-1",
            "workflow": {"status": "running", "updated_at": "2026-05-12"},
        }
        fields.update(overrides)
        return base_item("mvp-001", "doing", **fields)

    def test_validate_warns_when_doing_item_default_plan_is_missing(self) -> None:
        self.write_checklist([self.active_item()])
        validated = self.run_harness("validate")
        self.assertEqual(validated.returncode, 0, validated.stderr)
        self.assertIn("has no readable canonical plan", validated.stdout)
        self.assertIn("tasks/mvp-001/plan.md", validated.stdout)

    def test_validate_handles_external_absolute_plan_availability(self) -> None:
        for exists in (True, False):
            with self.subTest(exists=exists):
                external = self.project / f"external-{exists}" / "plan.md"
                if exists:
                    external.parent.mkdir(parents=True)
                    external.write_text("# External plan\n", encoding="utf-8")
                self.write_checklist([self.active_item(plan_path=str(external))])
                validated = self.run_harness("validate")
                self.assertEqual(validated.returncode, 0, validated.stderr)
                assertion = self.assertNotIn if exists else self.assertIn
                assertion("has no readable canonical plan", validated.stdout)

    def test_validate_warns_when_active_phase_packet_is_missing(self) -> None:
        plan = self.write_plan("tasks/mvp-001/plan.md", "# Plan\n")
        for phase, key in (
            ("review_requested", "review_packet"),
            ("closeout_requested", "closeout_packet"),
            ("review_approved", "closeout_packet"),
        ):
            with self.subTest(phase=phase):
                self.write_checklist([self.active_item(
                    plan_path=str(plan),
                    workflow={"status": phase, "updated_at": "2026-05-12"},
                    artifacts={key: f"docs/project-harness/current/{key}.md"},
                )])
                validated = self.run_harness("validate")
                self.assertEqual(validated.returncode, 0, validated.stderr)
                self.assertIn("has no readable packet bound", validated.stdout)
                self.assertIn(phase, validated.stdout)

    def test_validate_ignores_closed_cache_and_historical_events(self) -> None:
        self.write_checklist([base_item(
            "mvp-001", "done",
            workflow={"status": "closed", "updated_at": "2026-05-12"},
            artifacts={"closeout_packet": "docs/project-harness/current/missing.md"},
            verification="Verified.",
        )])
        (self.harness / "events.jsonl").write_text(
            '{"event":"RESULT","item":"mvp-001",'
            '"artifact":"docs/project-harness/current/missing.md"}\n',
            encoding="utf-8",
        )
        validated = self.run_harness("validate")
        self.assertEqual(validated.returncode, 0, validated.stderr)
        self.assertNotIn("WARN", validated.stdout)

    def test_freshness_subcheck_converts_conflicting_plan_locators_to_warning(self) -> None:
        self.write_checklist([self.active_item(
            plan_path="docs/project-harness/tasks/a/plan.md",
            artifacts={"plan": "docs/project-harness/tasks/b/plan.md"},
        )])
        checked = subprocess.run(
            [
                sys.executable,
                str(self.script_dir / "harness_common.py"),
                "--check-derived-freshness",
                str(self.harness / "mvp-checklist.json"),
            ],
            cwd=self.project,
            text=True,
            capture_output=True,
        )

        self.assertEqual(checked.returncode, 0, checked.stderr)
        self.assertIn("conflicting plan locators", checked.stdout)

    # ------------------------------------------------------------------
    # Issue #10: explicit checklist item reference lint (warning-only)
    # ------------------------------------------------------------------

    def test_item_ref_known_references_silent(self) -> None:
        # inline code span, bare token, and canonical task path forms all
        # resolve against the checklist id set; known refs never warn.
        self.write_checklist([base_item("mvp-001")])
        self.write_plan(
            "tasks/mvp-001/plan.md",
            "# Plan\n\n"
            "- Depends on `item:mvp-001` and item:mvp-001.\n"
            "- Plan: tasks/mvp-001/plan.md and docs/project-harness/tasks/mvp-001/plan.md\n",
        )
        validated = self.run_harness("validate")
        self.assertEqual(validated.returncode, 0, validated.stderr)
        self.assertNotIn("WARN", validated.stdout)

    def test_item_ref_unknown_bare_warns_but_exits_zero(self) -> None:
        self.write_checklist([base_item("mvp-001")])
        self.write_plan(
            "tasks/mvp-001/plan.md",
            "# Plan\n\nDepends on item:mvp-999.\n",
        )
        validated = self.run_harness("validate")
        self.assertEqual(validated.returncode, 0, validated.stderr)
        self.assertIn("WARN:", validated.stdout)
        self.assertIn("mvp-999", validated.stdout)
        self.assertIn("tasks/mvp-001/plan.md", validated.stdout)

    def test_item_ref_unknown_path_warns_once(self) -> None:
        # bare and harness-prefixed task paths are the same reference kind;
        # the same unknown candidate in the same file is deduped.
        self.write_checklist([base_item("mvp-001")])
        self.write_plan(
            "tasks/mvp-001/plan.md",
            "# Plan\n\n"
            "- tasks/missing/plan.md\n"
            "- docs/project-harness/tasks/missing/plan.md\n",
        )
        validated = self.run_harness("validate")
        self.assertEqual(validated.returncode, 0, validated.stderr)
        self.assertEqual(validated.stdout.count("WARN:"), 1)
        self.assertIn("missing", validated.stdout)

    def test_item_ref_bare_prose_id_not_reported(self) -> None:
        # V1 design cost: bare prose ids without the explicit item:/path
        # syntax are never guessed.
        self.write_checklist([base_item("mvp-001")])
        self.write_plan(
            "tasks/mvp-001/plan.md",
            "# Plan\n\nDepends on mvp-999 and issue-123.\n",
        )
        validated = self.run_harness("validate")
        self.assertEqual(validated.returncode, 0, validated.stderr)
        self.assertNotIn("WARN", validated.stdout)

    def test_item_ref_space_id_inline_and_path_silent(self) -> None:
        # ids may contain spaces when quoted with backticks or written as a
        # tasks/<id>/plan.md segment.
        self.write_checklist([base_item("ui polish")])
        self.write_plan(
            "tasks/ui polish/plan.md",
            "# Plan\n\n- `item:ui polish`\n- tasks/ui polish/plan.md\n",
        )
        validated = self.run_harness("validate")
        self.assertEqual(validated.returncode, 0, validated.stderr)
        self.assertNotIn("WARN", validated.stdout)

    def test_item_ref_space_id_bare_form_warns_truncated(self) -> None:
        # the bare token form cannot represent a space id; the truncated
        # candidate is reported as unknown (V1 design cost).
        self.write_checklist([base_item("ui polish")])
        self.write_plan(
            "tasks/ui polish/plan.md",
            "# Plan\n\nDepends on item:ui polish.\n",
        )
        validated = self.run_harness("validate")
        self.assertEqual(validated.returncode, 0, validated.stderr)
        self.assertIn("WARN:", validated.stdout)
        self.assertIn("'ui'", validated.stdout)
        self.assertNotIn("'ui polish'", validated.stdout)

    def test_item_ref_star_emphasis_bare_ref_strips_marker(self) -> None:
        # * / ** emphasis markers are stripped from bare candidates: the
        # unknown id inside emphasis warns on the id alone, proving the
        # marker never becomes part of the candidate; the known id inside
        # bold emphasis stays silent.
        self.write_checklist([base_item("mvp-001")])
        self.write_plan(
            "tasks/mvp-001/plan.md",
            "# Plan\n\nDepends on *item:mvp-999* and **item:mvp-001**.\n",
        )
        validated = self.run_harness("validate")
        self.assertEqual(validated.returncode, 0, validated.stderr)
        self.assertEqual(validated.stdout.count("WARN:"), 1)
        self.assertIn("'mvp-999'", validated.stdout)
        self.assertNotIn("mvp-999*", validated.stdout)

    def test_item_ref_bare_trailing_underscore_id_recognized(self) -> None:
        # '_' is never stripped from bare candidates, so a real id ending
        # in '_' (mvp_001_) resolves via the bare form and the canonical
        # task path without warnings.
        self.write_checklist([base_item("mvp_001_")])
        self.write_plan(
            "tasks/mvp_001_/plan.md",
            "# Plan\n\nDepends on item:mvp_001_ and tasks/mvp_001_/plan.md\n",
        )
        validated = self.run_harness("validate")
        self.assertEqual(validated.returncode, 0, validated.stderr)
        self.assertNotIn("WARN", validated.stdout)

    def test_item_ref_underscore_emphasis_not_covered(self) -> None:
        # underscore emphasis is deliberately outside the V1 grammar: the
        # leading '_' fails the bare token boundary, so _item:x_ is ignored
        # entirely, and a bare trailing '_' stays part of the candidate.
        self.write_checklist([base_item("mvp-001")])
        self.write_plan(
            "tasks/mvp-001/plan.md",
            "# Plan\n\n"
            "- _item:mvp-999_ and _item:mvp-001_ are not grammar\n"
            "- item:mvp-999_ keeps the underscore\n",
        )
        validated = self.run_harness("validate")
        self.assertEqual(validated.returncode, 0, validated.stderr)
        self.assertEqual(validated.stdout.count("WARN:"), 1)
        self.assertIn("'mvp-999_'", validated.stdout)

    def test_item_ref_hyphenated_tasks_dir_not_matched(self) -> None:
        # my-tasks/<id>/plan.md is not a canonical task path; the path
        # token boundary excludes '-'.
        self.write_checklist([base_item("mvp-001")])
        self.write_plan(
            "tasks/mvp-001/plan.md",
            "# Plan\n\nSee my-tasks/missing/plan.md\n",
        )
        validated = self.run_harness("validate")
        self.assertEqual(validated.returncode, 0, validated.stderr)
        self.assertNotIn("WARN", validated.stdout)

    def test_item_ref_fenced_blocks_skipped(self) -> None:
        # fenced code examples are not project facts: unknown refs inside
        # backtick and tilde fences never warn.
        self.write_checklist([base_item("mvp-001")])
        self.write_plan(
            "tasks/mvp-001/plan.md",
            "# Plan\n\n```\nitem:mvp-999\n```\n\n~~~\ntasks/mvp-999/plan.md\n~~~\n",
        )
        validated = self.run_harness("validate")
        self.assertEqual(validated.returncode, 0, validated.stderr)
        self.assertNotIn("WARN", validated.stdout)

    def test_item_ref_placeholders_ignored(self) -> None:
        self.write_checklist([base_item("mvp-001")])
        self.write_plan(
            "tasks/mvp-001/plan.md",
            "# Plan\n\n- item:<id>\n- `item:<id>`\n- tasks/<id>/plan.md\n",
        )
        validated = self.run_harness("validate")
        self.assertEqual(validated.returncode, 0, validated.stderr)
        self.assertNotIn("WARN", validated.stdout)

    def test_item_ref_urls_commands_and_empty_not_reported(self) -> None:
        # URLs without explicit item grammar, kebab-case prose, commands
        # without item: tokens, and empty item: values never warn; command
        # examples containing item: must be fenced or inline-coded.
        self.write_checklist([base_item("mvp-001")])
        self.write_plan(
            "tasks/mvp-001/plan.md",
            "# Plan\n\n"
            "- See https://example.com/issues/10 and https://example.com/item:not-an-id\n"
            "- Run: python3 -m unittest and `npm run item:lint`\n"
            "- item: (empty) and missing-id\n",
        )
        validated = self.run_harness("validate")
        self.assertEqual(validated.returncode, 0, validated.stderr)
        self.assertNotIn("WARN", validated.stdout)

    def test_item_ref_url_with_explicit_path_grammar_warns(self) -> None:
        # a URL that genuinely contains the explicit tasks/<id>/plan.md
        # grammar is still linted; only URLs without explicit grammar are
        # ignored (no URL scheme parser is involved).
        self.write_checklist([base_item("mvp-001")])
        self.write_plan(
            "tasks/mvp-001/plan.md",
            "# Plan\n\nSee https://example.com/tasks/missing/plan.md\n",
        )
        validated = self.run_harness("validate")
        self.assertEqual(validated.returncode, 0, validated.stderr)
        self.assertEqual(validated.stdout.count("WARN:"), 1)
        self.assertIn("missing", validated.stdout)

    def test_item_ref_dedupe_and_stable_sort(self) -> None:
        self.write_checklist([base_item("mvp-001")])
        self.write_plan(
            "tasks/mvp-001/plan.md",
            "# Plan\n\nitem:zzz and item:zzz and item:aaa\n",
        )
        self.write_plan("tasks/other.md", "# Plan\n\nitem:mmm\n")
        validated = self.run_harness("validate")
        self.assertEqual(validated.returncode, 0, validated.stderr)
        lines = [line for line in validated.stdout.splitlines() if line.startswith("WARN:")]
        # repeated item:zzz dedupes; order follows (relative_path, candidate, kind)
        self.assertEqual(len(lines), 3)
        self.assertIn("tasks/mvp-001/plan.md", lines[0])
        self.assertIn("'aaa'", lines[0])
        self.assertIn("'zzz'", lines[1])
        self.assertIn("tasks/other.md", lines[2])
        self.assertIn("'mmm'", lines[2])

    def test_item_ref_code_span_and_bare_are_distinct_kinds(self) -> None:
        # the same candidate written as `item:x` and item:x is one warning
        # per reference kind, not one combined.
        self.write_checklist([base_item("mvp-001")])
        self.write_plan(
            "tasks/mvp-001/plan.md", "# Plan\n\n`item:zzz` and item:zzz\n"
        )
        validated = self.run_harness("validate")
        self.assertEqual(validated.returncode, 0, validated.stderr)
        self.assertEqual(validated.stdout.count("WARN:"), 2)

    def test_item_ref_symlinks_skipped_and_unreadable_warns_once(self) -> None:
        # symlinked markdown is never followed; a non-UTF-8 file produces
        # exactly one bounded warning and no candidate guessing.
        self.write_checklist([base_item("mvp-001")])
        outside = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: shutil.rmtree(outside, ignore_errors=True))
        target = outside / "refs.md"
        target.write_text("# Outside\n\nitem:mvp-999\n", encoding="utf-8")
        (self.harness / "tasks" / "link.md").symlink_to(target)
        (self.harness / "tasks" / "linkdir").symlink_to(outside, target_is_directory=True)
        (self.harness / "tasks" / "bad.md").write_bytes(
            b"# Plan\n\nitem:mvp-999 \xff\xfe\n"
        )
        validated = self.run_harness("validate")
        self.assertEqual(validated.returncode, 0, validated.stderr)
        self.assertEqual(validated.stdout.count("WARN:"), 1)
        self.assertIn("bad.md", validated.stdout)
        self.assertNotIn("mvp-999", validated.stdout)

    def test_item_ref_checklist_outside_harness_root_skips(self) -> None:
        # a checklist that is not directly inside the canonical harness root
        # yields exactly one warning and skips the markdown scan entirely.
        self.write_checklist([base_item("mvp-001")])
        self.write_plan("tasks/mvp-001/plan.md", "# Plan\n\nitem:mvp-999\n")
        external = self.project / "external-checklist.json"
        write_json(
            external,
            {
                "project": "fixture-project",
                "harness_root": "docs/project-harness",
                "updated_at": "2026-05-12",
                "items": [base_item("mvp-001")],
            },
        )
        validated = self.run_harness("validate", str(external))
        self.assertEqual(validated.returncode, 0, validated.stderr)
        self.assertEqual(validated.stdout.count("WARN:"), 1)
        self.assertIn("skipping", validated.stdout)
        self.assertNotIn("mvp-999", validated.stdout)

    def test_item_ref_scanner_unexpected_failure_not_swallowed(self) -> None:
        # non-I/O scanner failures must propagate (nonzero exit), never be
        # downgraded to warnings.
        hc = self.load_harness_common()
        self.write_checklist([base_item("mvp-001")])
        with mock.patch.object(hc.os, "walk", side_effect=RuntimeError("boom")):
            with self.assertRaises(RuntimeError):
                hc.explicit_item_reference_warnings(
                    json.loads(
                        (self.harness / "mvp-checklist.json").read_text(encoding="utf-8")
                    ),
                    self.harness,
                )

    def test_review_result_fails_closed_outside_review_phases(self) -> None:
        self.seed_item()
        start = self.run_harness("start", "mvp-001", "codex", "codex-1")
        self.assertEqual(start.returncode, 0, start.stderr)

        before = (self.harness / "mvp-checklist.json").read_bytes()
        denied = self.run_harness(
            "review-result", "mvp-001", "reviewer", "approved",
            "--reviewed-packet-sha256", "0" * 64,
        )
        self.assertNotEqual(denied.returncode, 0)
        self.assertIn("review_requested or closeout_requested", denied.stderr)
        self.assertEqual((self.harness / "mvp-checklist.json").read_bytes(), before)

    def test_review_result_usage_documents_hash_flag(self) -> None:
        result = self.run_harness("--help")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("--reviewed-packet-sha256", result.stdout)

    def test_plan_with_inner_fence_snapshot_framing_verdict_succeeds(self) -> None:
        # addendum 1/2: a plan containing its own ```bash fence must be
        # framed by a longer fence so a fresh packet verdict still passes.
        self.seed_item(plan_body=self.INNER_FENCE_PLAN)
        self.start_review()
        packet = (self.harness / "current" / "review-packet.md").read_text(encoding="utf-8")
        self.assertIn("````md\n", packet)
        self.assertIn("\n````\n", packet)
        packet_hash = self.sha("current/review-packet.md")
        ok = self.run_harness(
            "review-result", "mvp-001", "reviewer", "approved",
            "--reviewed-packet-sha256", packet_hash,
        )
        self.assertEqual(ok.returncode, 0, ok.stderr)
        self.assertEqual(
            self.read_checklist()["items"][0]["review"]["decision"], "approved"
        )

    def test_inner_fence_plan_header_edit_with_stale_snapshot_fails(self) -> None:
        # addendum 1/2: with inner fences, editing only the header hash to the
        # current value must still fail on the stale embedded snapshot.
        self.seed_item(plan_body=self.INNER_FENCE_PLAN)
        self.start_closeout()
        packet_path = self.harness / "current" / "closeout-packet.md"
        old_hash = self.sha("tasks/mvp-001/plan.md")
        plan = self.harness / "tasks" / "mvp-001" / "plan.md"
        plan.write_text(
            plan.read_text(encoding="utf-8") + "\nNew step.\n", encoding="utf-8"
        )
        text = packet_path.read_text(encoding="utf-8")
        tampered = text.replace(
            f"- source_plan_sha256: `{old_hash}`",
            f"- source_plan_sha256: `{self.sha('tasks/mvp-001/plan.md')}`",
        )
        self.assertNotEqual(tampered, text)
        packet_path.write_text(tampered, encoding="utf-8")
        reviewer_hash = hashlib.sha256(packet_path.read_bytes()).hexdigest()

        before = (self.harness / "mvp-checklist.json").read_bytes()
        denied = self.run_harness(
            "review-result", "mvp-001", "reviewer", "approved",
            "--reviewed-packet-sha256", reviewer_hash,
        )
        self.assertNotEqual(denied.returncode, 0)
        self.assertIn("snapshot", denied.stderr)
        self.assertEqual((self.harness / "mvp-checklist.json").read_bytes(), before)

    def test_duplicate_metadata_key_fails_closed_and_warns(self) -> None:
        # addendum: a duplicate freshness key must not silently last-win; the
        # packet verdict fails closed and validate warns (packet and pointer).
        self.seed_item()
        self.start_review()
        packet_path = self.harness / "current" / "review-packet.md"
        text = packet_path.read_text(encoding="utf-8")
        packet_path.write_text(
            text.replace(
                "- checklist_item: `mvp-001`",
                "- checklist_item: `mvp-002`\n- checklist_item: `mvp-001`",
                1,
            ),
            encoding="utf-8",
        )

        validated = self.run_harness("validate")
        self.assertEqual(validated.returncode, 0, validated.stderr)
        self.assertIn("duplicate", validated.stdout)

        reviewer_hash = hashlib.sha256(packet_path.read_bytes()).hexdigest()
        before = (self.harness / "mvp-checklist.json").read_bytes()
        denied = self.run_harness(
            "review-result", "mvp-001", "reviewer", "approved",
            "--reviewed-packet-sha256", reviewer_hash,
        )
        self.assertNotEqual(denied.returncode, 0)
        self.assertIn("duplicate", denied.stderr)
        self.assertEqual((self.harness / "mvp-checklist.json").read_bytes(), before)

        synced = self.run_harness("sync", "mvp-001")
        self.assertEqual(synced.returncode, 0, synced.stderr)
        pointer_path = self.harness / "current" / "task_plan.md"
        pointer_text = pointer_path.read_text(encoding="utf-8")
        pointer_path.write_text(
            pointer_text.replace(
                "- checklist_item: `mvp-001`",
                "- checklist_item: `mvp-002`\n- checklist_item: `mvp-001`",
                1,
            ),
            encoding="utf-8",
        )
        dup_pointer = self.run_harness("validate")
        self.assertEqual(dup_pointer.returncode, 0, dup_pointer.stderr)
        self.assertIn("duplicate", dup_pointer.stdout)

    def test_pointer_body_metadata_item_mismatch_warns(self) -> None:
        # addendum: validate compares the pointer body item with the top
        # freshness metadata checklist_item and warns on mismatch.
        self.seed_item()
        start = self.run_harness("start", "mvp-001", "codex", "codex-1")
        self.assertEqual(start.returncode, 0, start.stderr)
        pointer_path = self.harness / "current" / "task_plan.md"
        text = pointer_path.read_text(encoding="utf-8")
        pointer_path.write_text(
            text.replace(
                "- Checklist item: `mvp-001`", "- Checklist item: `mvp-002`", 1
            ),
            encoding="utf-8",
        )
        validated = self.run_harness("validate")
        self.assertEqual(validated.returncode, 0, validated.stderr)
        self.assertIn("differs", validated.stdout)

    def test_acceptance_fence_before_plan_section_verdict_succeeds(self) -> None:
        # operator correction: a fenced block inside Acceptance (which is
        # emitted before the ## Canonical Plan Content heading) must not be
        # mistaken for the plan snapshot opening fence.
        self.write_checklist(
            [base_item("mvp-001", acceptance="Acceptance:\n\n```\ncode\n```\n")]
        )
        self.write_plan("tasks/mvp-001/plan.md", self.PLAN_BODY)
        self.start_review()
        packet = (self.harness / "current" / "review-packet.md").read_text(encoding="utf-8")
        self.assertLess(
            packet.index("## Acceptance"), packet.index("## Canonical Plan Content")
        )
        packet_hash = self.sha("current/review-packet.md")
        ok = self.run_harness(
            "review-result", "mvp-001", "reviewer", "approved",
            "--reviewed-packet-sha256", packet_hash,
        )
        self.assertEqual(ok.returncode, 0, ok.stderr)
        self.assertEqual(
            self.read_checklist()["items"][0]["review"]["decision"], "approved"
        )

    def test_pointer_unparseable_body_warns(self) -> None:
        # operator correction: a pointer whose Current Item body line cannot
        # be parsed must warn on validate, not silently return.
        self.seed_item()
        start = self.run_harness("start", "mvp-001", "codex", "codex-1")
        self.assertEqual(start.returncode, 0, start.stderr)
        pointer_path = self.harness / "current" / "task_plan.md"
        text = pointer_path.read_text(encoding="utf-8")
        pointer_path.write_text(
            text.replace(
                "- Checklist item: `mvp-001`", "- Checklist item: mvp-001", 1
            ),
            encoding="utf-8",
        )
        validated = self.run_harness("validate")
        self.assertEqual(validated.returncode, 0, validated.stderr)
        self.assertIn("parseable", validated.stdout)

    def test_validate_clean_after_mark_done_cleared_pointer(self) -> None:
        # final correction: clear_current_pointer writes `- Checklist item:
        # null` without backticks; validate must not warn on the cleared
        # pointer after a normal closeout/review-result/mark-done.
        self.seed_item()
        self.start_closeout()
        packet_hash = self.sha("current/closeout-packet.md")
        approved = self.run_harness(
            "review-result", "mvp-001", "reviewer", "approved",
            "--reviewed-packet-sha256", packet_hash,
        )
        self.assertEqual(approved.returncode, 0, approved.stderr)
        done = self.run_harness("mark-done", "mvp-001", "operator")
        self.assertEqual(done.returncode, 0, done.stderr)
        pointer = (self.harness / "current" / "task_plan.md").read_text(encoding="utf-8")
        self.assertIn("- Checklist item: null", pointer)
        validated = self.run_harness("validate")
        self.assertEqual(validated.returncode, 0, validated.stderr)
        self.assertNotIn("WARN", validated.stdout)


    UTC_TIMESTAMP = r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$"

    def assert_utc_timestamp(self, value: object) -> None:
        self.assertIsInstance(value, str)
        self.assertRegex(value, self.UTC_TIMESTAMP)

    def test_validator_accepts_full_utc_timestamps(self) -> None:
        checklist = {
            "project": "utc",
            "harness_root": "docs/project-harness",
            "updated_at": "2026-05-12T09:30:00Z",
            "items": [
                base_item(
                    "mvp-001",
                    "doing",
                    owner="codex",
                    selected_in_session="codex-1",
                    updated_at="2026-05-12T09:30:00Z",
                    workflow={"status": "running", "updated_at": "2026-05-12T09:30:00Z"},
                )
            ],
        }
        path = self.project / "utc.json"
        write_json(path, checklist)

        result = subprocess.run(
            [sys.executable, str(SKILL_DIR / "scripts" / "validate-checklist.py"), str(path)],
            text=True,
            capture_output=True,
        )

        self.assertEqual(result.returncode, 0, result.stderr)

    def test_add_item_writes_full_utc_timestamps(self) -> None:
        self.write_checklist([base_item("mvp-001")])

        result = self.run_harness("add-item", "mvp-002", "--title", "T", "--acceptance", "A.")
        self.assertEqual(result.returncode, 0, result.stderr)

        checklist = self.read_checklist()
        self.assert_utc_timestamp(checklist["updated_at"])
        added = next(entry for entry in checklist["items"] if entry["id"] == "mvp-002")
        self.assert_utc_timestamp(added["updated_at"])
        # Untouched legacy item is not rewritten by the mutation.
        self.assertEqual(checklist["items"][0]["updated_at"], "2026-05-12")

    def test_start_writes_full_utc_timestamps(self) -> None:
        self.seed_item()

        result = self.run_harness("start", "mvp-001", "codex", "codex-1")
        self.assertEqual(result.returncode, 0, result.stderr)

        item = self.read_checklist()["items"][0]
        self.assert_utc_timestamp(item["updated_at"])
        self.assert_utc_timestamp(item["workflow"]["updated_at"])
        self.assert_utc_timestamp(self.read_checklist()["updated_at"])

    def test_activate_scaffold_plan_uses_full_utc_timestamp(self) -> None:
        # No plan file and no locator: activation scaffolds the default plan.
        self.write_checklist([base_item("mvp-001")])

        result = self.run_harness("start", "mvp-001", "codex", "codex-1")
        self.assertEqual(result.returncode, 0, result.stderr)

        plan = (self.harness / "tasks" / "mvp-001" / "plan.md").read_text(encoding="utf-8")
        self.assertRegex(plan, r"- Updated at: `\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z`")

    def test_review_result_writes_full_utc_timestamps(self) -> None:
        self.seed_item()
        self.start_review()
        packet_hash = self.sha("current/review-packet.md")

        result = self.run_harness(
            "review-result", "mvp-001", "reviewer", "approved",
            "--reviewed-packet-sha256", packet_hash,
            "--summary", "OK.",
        )
        self.assertEqual(result.returncode, 0, result.stderr)

        item = self.read_checklist()["items"][0]
        self.assert_utc_timestamp(item["review"]["updated_at"])
        self.assert_utc_timestamp(item["updated_at"])
        self.assert_utc_timestamp(item["workflow"]["updated_at"])

    def test_packets_default_updated_at_to_full_utc_timestamp(self) -> None:
        self.seed_item()

        for command in ("review", "closeout", "handoff", "blocker"):
            if command == "handoff":
                result = self.run_harness(command, "mvp-001", "bob")
            elif command == "blocker":
                result = self.run_harness(command, "mvp-001")
            else:
                result = self.run_harness(command, "mvp-001", "reviewer")
            self.assertEqual(result.returncode, 0, result.stderr)
            packet = (self.harness / "current" / f"{command}-packet.md").read_text(encoding="utf-8")
            self.assertRegex(
                packet,
                r"- Updated at: `\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z`",
                f"{command} packet should default Updated at to a UTC timestamp",
            )

    def test_packet_date_override_still_honored(self) -> None:
        self.seed_item()

        result = self.run_harness("handoff", "mvp-001", "bob", "--date", "2026-01-02")
        self.assertEqual(result.returncode, 0, result.stderr)

        packet = (self.harness / "current" / "handoff-packet.md").read_text(encoding="utf-8")
        self.assertIn("- Updated at: `2026-01-02`", packet)

    def test_legacy_item_survives_unrelated_mutation(self) -> None:
        # A lifecycle mutation on one legacy item upgrades root + that item to
        # UTC; the untouched legacy item is not rewritten and the checklist
        # stays readable by the validator.
        self.write_checklist(
            [
                base_item("mvp-001"),
                base_item("mvp-002"),
            ]
        )
        self.write_plan("tasks/mvp-001/plan.md", "# Plan\n")

        result = self.run_harness("start", "mvp-001", "codex", "codex-1")
        self.assertEqual(result.returncode, 0, result.stderr)

        checklist = self.read_checklist()
        self.assert_utc_timestamp(checklist["updated_at"])
        self.assert_utc_timestamp(checklist["items"][0]["updated_at"])
        self.assertEqual(checklist["items"][1]["updated_at"], "2026-05-12")
        validated = self.run_harness("validate")
        self.assertEqual(validated.returncode, 0, validated.stderr)

    def test_update_item_writes_full_utc_timestamps(self) -> None:
        self.write_checklist(
            [
                base_item("mvp-001"),
                base_item("mvp-002"),
            ]
        )

        result = self.run_harness("update-item", "mvp-002", "--title", "Renamed")
        self.assertEqual(result.returncode, 0, result.stderr)

        checklist = self.read_checklist()
        self.assert_utc_timestamp(checklist["updated_at"])
        self.assert_utc_timestamp(checklist["items"][1]["updated_at"])
        # Untouched legacy item keeps its date-only value.
        self.assertEqual(checklist["items"][0]["updated_at"], "2026-05-12")
        validated = self.run_harness("validate")
        self.assertEqual(validated.returncode, 0, validated.stderr)

    # ------------------------------------------------------------------
    # I9: workflow.mode two-tier machine protocol
    # ------------------------------------------------------------------

    def validate_checklist_file(self, path: Path) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(self.script_dir / "validate_checklist.py"), str(path)],
            text=True,
            capture_output=True,
        )

    def write_mode_checklist(self, items: list[dict]) -> Path:
        path = self.project / "mode.json"
        write_json(
            path,
            {
                "project": "p",
                "harness_root": "docs/project-harness",
                "updated_at": "2026-05-12",
                "items": items,
            },
        )
        return path

    def start_packet_for_mode(self, mode: str, command: str) -> str:
        """Start an item with an explicit mode-only workflow and generate a
        review (command='review') or closeout (command='closeout') packet."""
        self.write_checklist([base_item("mvp-001", workflow={"mode": mode})])
        self.write_plan("tasks/mvp-001/plan.md", self.PLAN_BODY)
        start = self.run_harness("start", "mvp-001", "codex", "codex-1")
        self.assertEqual(start.returncode, 0, start.stderr)
        generated = self.run_harness(command, "mvp-001", "reviewer")
        self.assertEqual(generated.returncode, 0, generated.stderr)
        return f"current/{command}-packet.md"

    def strip_plan_section(self, packet_path: Path) -> str:
        """Rewrite a packet without its ## Canonical Plan Content section
        and return the new text."""
        text = packet_path.read_text(encoding="utf-8")
        lines = text.splitlines()
        out: list[str] = []
        skipping = False
        for line in lines:
            if line.strip() == "## Canonical Plan Content":
                skipping = True
                continue
            if skipping and line.strip().startswith("## "):
                skipping = False
            if not skipping:
                out.append(line)
        stripped = "\n".join(out).rstrip() + "\n"
        packet_path.write_text(stripped, encoding="utf-8")
        return stripped

    # matrix 1: validator mode schema
    def test_validator_accepts_mode_only_todo_workflow(self) -> None:
        for mode in ("ordinary", "high-risk"):
            with self.subTest(mode=mode):
                path = self.write_mode_checklist(
                    [base_item("mvp-001", workflow={"mode": mode})]
                )
                result = self.validate_checklist_file(path)
                self.assertEqual(result.returncode, 0, result.stderr)

    def test_validator_accepts_mode_with_valid_status(self) -> None:
        path = self.write_mode_checklist(
            [
                base_item(
                    "mvp-001",
                    workflow={"mode": "ordinary", "status": "todo", "updated_at": "2026-05-12"},
                )
            ]
        )
        result = self.validate_checklist_file(path)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_validator_rejects_invalid_workflow_mode(self) -> None:
        for mode in ("medium", "risk", ""):
            with self.subTest(mode=mode):
                path = self.write_mode_checklist(
                    [base_item("mvp-001", workflow={"mode": mode})]
                )
                result = self.validate_checklist_file(path)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("workflow.mode", result.stderr)

    def test_validator_rejects_null_workflow_mode(self) -> None:
        path = self.write_mode_checklist([base_item("mvp-001", workflow={"mode": None})])
        result = self.validate_checklist_file(path)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("workflow.mode", result.stderr)

    def test_validator_rejects_empty_workflow_object(self) -> None:
        path = self.write_mode_checklist([base_item("mvp-001", workflow={})])
        result = self.validate_checklist_file(path)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("workflow", result.stderr)

    def test_validator_rejects_mode_only_workflow_on_doing_item(self) -> None:
        path = self.write_mode_checklist(
            [
                base_item(
                    "mvp-001",
                    "doing",
                    owner="codex",
                    selected_in_session="codex-1",
                    workflow={"mode": "ordinary"},
                )
            ]
        )
        result = self.validate_checklist_file(path)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("mode-only", result.stderr)

    def test_validator_rejects_mode_with_lifecycle_fields_but_no_status(self) -> None:
        for workflow in (
            {"mode": "ordinary", "branch": "main"},
            {"mode": "ordinary", "updated_at": "2026-05-12"},
        ):
            with self.subTest(workflow=workflow):
                path = self.write_mode_checklist([base_item("mvp-001", workflow=workflow)])
                result = self.validate_checklist_file(path)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("workflow", result.stderr)

    def test_validator_wrapper_parity_for_mode_shapes(self) -> None:
        cases = [
            (
                "mode-ok.json",
                {
                    "project": "p",
                    "harness_root": "docs/project-harness",
                    "updated_at": "2026-05-12",
                    "items": [base_item("a", workflow={"mode": "ordinary"})],
                },
            ),
            (
                "mode-bad.json",
                {
                    "project": "p",
                    "harness_root": "docs/project-harness",
                    "updated_at": "2026-05-12",
                    "items": [base_item("a", workflow={"mode": "bogus", "status": "todo"})],
                },
            ),
            (
                "mode-shape.json",
                {
                    "project": "p",
                    "harness_root": "docs/project-harness",
                    "updated_at": "2026-05-12",
                    "items": [
                        base_item(
                            "a",
                            "doing",
                            owner="codex",
                            selected_in_session="codex-1",
                            workflow={"mode": "ordinary"},
                        )
                    ],
                },
            ),
        ]
        for filename, content in cases:
            path = self.project / filename
            write_json(path, content)
            wrapper = subprocess.run(
                [sys.executable, str(SKILL_DIR / "scripts" / "validate-checklist.py"), str(path)],
                text=True,
                capture_output=True,
            )
            canonical = subprocess.run(
                [sys.executable, str(self.script_dir / "validate_checklist.py"), str(path)],
                text=True,
                capture_output=True,
            )
            self.assertEqual(wrapper.returncode, canonical.returncode, filename)
            self.assertEqual(wrapper.stdout, canonical.stdout, filename)
            self.assertEqual(wrapper.stderr, canonical.stderr, filename)

    # matrix 2: add-item --mode
    def test_add_item_default_shape_has_no_workflow(self) -> None:
        self.write_checklist([base_item("mvp-001")])
        result = self.run_harness("add-item", "mvp-002", "--title", "T", "--acceptance", "A.")
        self.assertEqual(result.returncode, 0, result.stderr)
        item = self.read_checklist()["items"][1]
        self.assertNotIn("workflow", item)

    def test_add_item_mode_writes_mode_only_workflow(self) -> None:
        for mode in ("ordinary", "high-risk"):
            with self.subTest(mode=mode):
                self.write_checklist([base_item("mvp-001")])
                result = self.run_harness(
                    "add-item", "mvp-002", "--title", "T", "--acceptance", "A.", "--mode", mode
                )
                self.assertEqual(result.returncode, 0, result.stderr)
                item = self.read_checklist()["items"][1]
                self.assertEqual(item["workflow"], {"mode": mode})
                validated = self.run_harness("validate")
                self.assertEqual(validated.returncode, 0, validated.stderr)

    def test_add_item_rejects_invalid_mode_keeping_bytes(self) -> None:
        self.write_checklist([base_item("mvp-001")])
        before = (self.harness / "mvp-checklist.json").read_bytes()
        result = self.run_harness(
            "add-item", "mvp-002", "--title", "T", "--acceptance", "A.", "--mode", "bogus"
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual((self.harness / "mvp-checklist.json").read_bytes(), before)

    # matrix 3: mode transitions via update-item --mode
    def test_legacy_todo_can_be_classified_ordinary_before_start(self) -> None:
        self.write_checklist([base_item("mvp-001")])
        result = self.run_harness("update-item", "mvp-001", "--mode", "ordinary")
        self.assertEqual(result.returncode, 0, result.stderr)
        workflow = self.read_checklist()["items"][0]["workflow"]
        self.assertEqual(workflow, {"mode": "ordinary"})

    def test_legacy_workflow_status_todo_can_be_classified_ordinary(self) -> None:
        self.write_checklist(
            [base_item("mvp-001", workflow={"status": "todo", "updated_at": "2026-05-12"})]
        )
        result = self.run_harness("update-item", "mvp-001", "--mode", "ordinary")
        self.assertEqual(result.returncode, 0, result.stderr)
        workflow = self.read_checklist()["items"][0]["workflow"]
        self.assertEqual(workflow["mode"], "ordinary")
        self.assertEqual(workflow["status"], "todo")
        self.assert_utc_timestamp(workflow["updated_at"])

    def test_legacy_started_item_cannot_be_classified_ordinary(self) -> None:
        self.write_checklist(
            [
                base_item(
                    "mvp-001",
                    "doing",
                    owner="codex",
                    selected_in_session="codex-1",
                    workflow={"status": "running", "updated_at": "2026-05-12"},
                )
            ]
        )
        before = (self.harness / "mvp-checklist.json").read_bytes()
        result = self.run_harness("update-item", "mvp-001", "--mode", "ordinary")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("ordinary", result.stderr)
        self.assertEqual((self.harness / "mvp-checklist.json").read_bytes(), before)

    def test_explicit_high_risk_cannot_downgrade_to_ordinary(self) -> None:
        self.write_checklist([base_item("mvp-001", workflow={"mode": "high-risk"})])
        before = (self.harness / "mvp-checklist.json").read_bytes()
        result = self.run_harness("update-item", "mvp-001", "--mode", "ordinary")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("high-risk", result.stderr)
        self.assertEqual((self.harness / "mvp-checklist.json").read_bytes(), before)

    def test_ordinary_can_upgrade_to_high_risk(self) -> None:
        self.write_checklist([base_item("mvp-001", workflow={"mode": "ordinary"})])
        result = self.run_harness("update-item", "mvp-001", "--mode", "high-risk")
        self.assertEqual(result.returncode, 0, result.stderr)
        workflow = self.read_checklist()["items"][0]["workflow"]
        self.assertEqual(workflow, {"mode": "high-risk"})

    def test_same_explicit_mode_is_rejected(self) -> None:
        for mode in ("ordinary", "high-risk"):
            with self.subTest(mode=mode):
                self.write_checklist([base_item("mvp-001", workflow={"mode": mode})])
                before = (self.harness / "mvp-checklist.json").read_bytes()
                result = self.run_harness("update-item", "mvp-001", "--mode", mode)
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual((self.harness / "mvp-checklist.json").read_bytes(), before)

    def test_done_item_rejects_mode_transition(self) -> None:
        for mode in ("ordinary", "high-risk"):
            with self.subTest(mode=mode):
                self.write_checklist(
                    [
                        base_item(
                            "mvp-001",
                            "done",
                            verification="Verified.",
                            workflow={"status": "closed", "mode": "ordinary"},
                        )
                    ]
                )
                before = (self.harness / "mvp-checklist.json").read_bytes()
                result = self.run_harness("update-item", "mvp-001", "--mode", mode)
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual((self.harness / "mvp-checklist.json").read_bytes(), before)

    def test_legacy_started_item_can_be_classified_high_risk(self) -> None:
        # a legacy doing item without any workflow: explicit high-risk
        # initializes the lifecycle fields so the schema stays valid
        self.write_checklist(
            [
                base_item(
                    "mvp-001", "doing", owner="codex", selected_in_session="codex-1"
                )
            ]
        )
        result = self.run_harness("update-item", "mvp-001", "--mode", "high-risk")
        self.assertEqual(result.returncode, 0, result.stderr)
        workflow = self.read_checklist()["items"][0]["workflow"]
        self.assertEqual(workflow["mode"], "high-risk")
        self.assertEqual(workflow["status"], "running")

    # matrix 4: preservation and timestamp refresh rules
    def test_mode_transition_preserves_unknown_compatible_fields(self) -> None:
        self.write_checklist(
            [
                base_item(
                    "mvp-001",
                    title="Original title",
                    future_extension={"a": 1},
                    workflow={"status": "todo", "updated_at": "2026-05-12", "future": "keep"},
                )
            ]
        )
        result = self.run_harness("update-item", "mvp-001", "--mode", "ordinary")
        self.assertEqual(result.returncode, 0, result.stderr)
        item = self.read_checklist()["items"][0]
        self.assertEqual(item["title"], "Original title")
        self.assertEqual(item["future_extension"], {"a": 1})
        workflow = item["workflow"]
        self.assertEqual(workflow["future"], "keep")
        self.assertEqual(workflow["status"], "todo")
        self.assertEqual(workflow["mode"], "ordinary")

    def test_mode_mutation_refreshes_item_not_mode_only_workflow_timestamp(self) -> None:
        self.write_checklist([base_item("mvp-001", workflow={"mode": "ordinary"})])
        result = self.run_harness("update-item", "mvp-001", "--mode", "high-risk")
        self.assertEqual(result.returncode, 0, result.stderr)
        item = self.read_checklist()["items"][0]
        self.assert_utc_timestamp(item["updated_at"])
        workflow = item["workflow"]
        self.assertNotIn("updated_at", workflow)
        self.assertNotIn("status", workflow)

    def test_mode_mutation_refreshes_workflow_timestamp_when_status_exists(self) -> None:
        self.write_checklist(
            [
                base_item(
                    "mvp-001",
                    workflow={
                        "mode": "ordinary",
                        "status": "todo",
                        "updated_at": "2026-05-12",
                    },
                )
            ]
        )
        result = self.run_harness("update-item", "mvp-001", "--mode", "high-risk")
        self.assertEqual(result.returncode, 0, result.stderr)
        workflow = self.read_checklist()["items"][0]["workflow"]
        self.assertEqual(workflow["mode"], "high-risk")
        self.assertEqual(workflow["status"], "todo")
        self.assert_utc_timestamp(workflow["updated_at"])

    # matrix 5: packet shape by mode
    def test_high_risk_packets_embed_full_plan_snapshot(self) -> None:
        for command in ("review", "closeout"):
            with self.subTest(command=command):
                packet_rel = self.start_packet_for_mode("high-risk", command)
                text = (self.harness / packet_rel).read_text(encoding="utf-8")
                self.assertIn("- Workflow mode: `high-risk`", text)
                self.assertIn(
                    f"## Canonical Plan Content\n\n```md\n{self.PLAN_BODY.rstrip()}\n```",
                    text,
                )

    def test_ordinary_packets_omit_plan_body_and_state_mode(self) -> None:
        for command in ("review", "closeout"):
            with self.subTest(command=command):
                packet_rel = self.start_packet_for_mode("ordinary", command)
                text = (self.harness / packet_rel).read_text(encoding="utf-8")
                self.assertIn("- Workflow mode: `ordinary`", text)
                self.assertIn("plan body omitted", text)
                self.assertNotIn(
                    f"```md\n{self.PLAN_BODY.rstrip()}\n```", text
                )
                self.assertIn("## Freshness Metadata", text)
                for field in (
                    "generated_at",
                    "source_plan_sha256",
                    "canonical_plan_path",
                    "checklist_item",
                ):
                    self.assertRegex(text, rf"- {field}: `[^`]+`")
                for section in (
                    "## Item Snapshot",
                    "## Acceptance",
                    "## Verification",
                    "## Handoff",
                    "## Review Inputs",
                ):
                    self.assertIn(section, text)

    # matrix 6: ordinary verdict flow keeps freshness gates
    def test_ordinary_full_lifecycle_review_closeout_mark_done(self) -> None:
        self.write_checklist([base_item("mvp-001", workflow={"mode": "ordinary"})])
        self.write_plan("tasks/mvp-001/plan.md", self.PLAN_BODY)
        start = self.run_harness("start", "mvp-001", "codex", "codex-1")
        self.assertEqual(start.returncode, 0, start.stderr)

        reviewed = self.run_harness("review", "mvp-001", "reviewer")
        self.assertEqual(reviewed.returncode, 0, reviewed.stderr)
        review_hash = self.sha("current/review-packet.md")
        verdict = self.run_harness(
            "review-result", "mvp-001", "reviewer", "approved",
            "--reviewed-packet-sha256", review_hash,
        )
        self.assertEqual(verdict.returncode, 0, verdict.stderr)

        requested = self.run_harness("closeout", "mvp-001", "reviewer")
        self.assertEqual(requested.returncode, 0, requested.stderr)
        packet_hash = self.sha("current/closeout-packet.md")
        verdict = self.run_harness(
            "review-result", "mvp-001", "reviewer", "approved",
            "--reviewed-packet-sha256", packet_hash,
        )
        self.assertEqual(verdict.returncode, 0, verdict.stderr)
        done = self.run_harness("mark-done", "mvp-001", "operator")
        self.assertEqual(done.returncode, 0, done.stderr)
        item = self.read_checklist()["items"][0]
        self.assertEqual(item["status"], "done")
        self.assertEqual(item["workflow"]["status"], "closed")
        self.assertEqual(item["workflow"]["mode"], "ordinary")
        validated = self.run_harness("validate")
        self.assertEqual(validated.returncode, 0, validated.stderr)

    def test_ordinary_verdict_fails_closed_on_plan_drift(self) -> None:
        self.write_checklist([base_item("mvp-001", workflow={"mode": "ordinary"})])
        self.write_plan("tasks/mvp-001/plan.md", self.PLAN_BODY)
        start = self.run_harness("start", "mvp-001", "codex", "codex-1")
        self.assertEqual(start.returncode, 0, start.stderr)
        requested = self.run_harness("closeout", "mvp-001", "reviewer")
        self.assertEqual(requested.returncode, 0, requested.stderr)
        packet_hash = self.sha("current/closeout-packet.md")
        self.write_plan("tasks/mvp-001/plan.md", self.PLAN_BODY + "\n# Drift\n")
        verdict = self.run_harness(
            "review-result", "mvp-001", "reviewer", "approved",
            "--reviewed-packet-sha256", packet_hash,
        )
        self.assertNotEqual(verdict.returncode, 0)
        self.assertIn("source_plan_sha256", verdict.stderr)

    def test_ordinary_verdict_fails_closed_on_packet_bytes_drift(self) -> None:
        self.write_checklist([base_item("mvp-001", workflow={"mode": "ordinary"})])
        self.write_plan("tasks/mvp-001/plan.md", self.PLAN_BODY)
        start = self.run_harness("start", "mvp-001", "codex", "codex-1")
        self.assertEqual(start.returncode, 0, start.stderr)
        requested = self.run_harness("closeout", "mvp-001", "reviewer")
        self.assertEqual(requested.returncode, 0, requested.stderr)
        packet_hash = self.sha("current/closeout-packet.md")
        packet_path = self.harness / "current" / "closeout-packet.md"
        packet_path.write_text(
            packet_path.read_text(encoding="utf-8") + "\n# tamper\n", encoding="utf-8"
        )
        verdict = self.run_harness(
            "review-result", "mvp-001", "reviewer", "approved",
            "--reviewed-packet-sha256", packet_hash,
        )
        self.assertNotEqual(verdict.returncode, 0)
        self.assertIn("does not match", verdict.stderr)

    # matrix 7: upgrade gate invalidates lightweight packets
    def test_ordinary_to_high_risk_invalidates_lightweight_packet(self) -> None:
        self.write_checklist([base_item("mvp-001", workflow={"mode": "ordinary"})])
        self.write_plan("tasks/mvp-001/plan.md", self.PLAN_BODY)
        start = self.run_harness("start", "mvp-001", "codex", "codex-1")
        self.assertEqual(start.returncode, 0, start.stderr)
        requested = self.run_harness("closeout", "mvp-001", "reviewer")
        self.assertEqual(requested.returncode, 0, requested.stderr)
        packet_hash = self.sha("current/closeout-packet.md")

        upgraded = self.run_harness("update-item", "mvp-001", "--mode", "high-risk")
        self.assertEqual(upgraded.returncode, 0, upgraded.stderr)

        verdict = self.run_harness(
            "review-result", "mvp-001", "reviewer", "approved",
            "--reviewed-packet-sha256", packet_hash,
        )
        self.assertNotEqual(verdict.returncode, 0)
        self.assertIn("snapshot", verdict.stderr)

        # regenerate as high-risk: full snapshot -> verdict passes
        regenerated = self.run_harness("closeout", "mvp-001", "reviewer")
        self.assertEqual(regenerated.returncode, 0, regenerated.stderr)
        new_hash = self.sha("current/closeout-packet.md")
        verdict = self.run_harness(
            "review-result", "mvp-001", "reviewer", "approved",
            "--reviewed-packet-sha256", new_hash,
        )
        self.assertEqual(verdict.returncode, 0, verdict.stderr)

    # matrix 8: explicit high-risk snapshot requirements
    def test_explicit_high_risk_requires_snapshot_for_verdict(self) -> None:
        self.write_checklist([base_item("mvp-001", workflow={"mode": "high-risk"})])
        self.write_plan("tasks/mvp-001/plan.md", self.PLAN_BODY)
        start = self.run_harness("start", "mvp-001", "codex", "codex-1")
        self.assertEqual(start.returncode, 0, start.stderr)
        requested = self.run_harness("closeout", "mvp-001", "reviewer")
        self.assertEqual(requested.returncode, 0, requested.stderr)
        packet_path = self.harness / "current" / "closeout-packet.md"
        stripped = self.strip_plan_section(packet_path)
        verdict = self.run_harness(
            "review-result", "mvp-001", "reviewer", "approved",
            "--reviewed-packet-sha256", hashlib.sha256(stripped.encode()).hexdigest(),
        )
        self.assertNotEqual(verdict.returncode, 0)
        self.assertIn("snapshot", verdict.stderr)

    def test_ordinary_packet_with_wrong_snapshot_fails_closed(self) -> None:
        self.write_checklist([base_item("mvp-001", workflow={"mode": "ordinary"})])
        self.write_plan("tasks/mvp-001/plan.md", self.PLAN_BODY)
        start = self.run_harness("start", "mvp-001", "codex", "codex-1")
        self.assertEqual(start.returncode, 0, start.stderr)
        requested = self.run_harness("closeout", "mvp-001", "reviewer")
        self.assertEqual(requested.returncode, 0, requested.stderr)
        packet_path = self.harness / "current" / "closeout-packet.md"
        text = packet_path.read_text(encoding="utf-8")
        out: list[str] = []
        for line in text.splitlines():
            out.append(line)
            if line.strip() == "## Canonical Plan Content":
                out.extend(["", "```md", "STALE PLAN BODY", "```"])
        injected = "\n".join(out) + "\n"
        packet_path.write_text(injected, encoding="utf-8")
        verdict = self.run_harness(
            "review-result", "mvp-001", "reviewer", "approved",
            "--reviewed-packet-sha256", hashlib.sha256(injected.encode()).hexdigest(),
        )
        self.assertNotEqual(verdict.returncode, 0)
        self.assertIn("snapshot", verdict.stderr)

    def test_ordinary_packet_stale_fence_after_note_fails_closed(self) -> None:
        # P1 (operator finding round 1): a fenced snapshot appended after
        # the ordinary lightweight note, inside the same canonical-plan
        # section, must be parsed and validated - not silently treated as
        # "no snapshot" because the first non-blank line is prose.
        self.write_checklist([base_item("mvp-001", workflow={"mode": "ordinary"})])
        self.write_plan("tasks/mvp-001/plan.md", self.PLAN_BODY)
        start = self.run_harness("start", "mvp-001", "codex", "codex-1")
        self.assertEqual(start.returncode, 0, start.stderr)
        requested = self.run_harness("closeout", "mvp-001", "reviewer")
        self.assertEqual(requested.returncode, 0, requested.stderr)
        packet_path = self.harness / "current" / "closeout-packet.md"
        text = packet_path.read_text(encoding="utf-8")
        injected = text.replace(
            "at the locator above before reviewing.",
            "at the locator above before reviewing.\n\n```md\nSTALE PLAN BODY\n```",
        )
        self.assertNotEqual(injected, text)
        packet_path.write_text(injected, encoding="utf-8")
        verdict = self.run_harness(
            "review-result", "mvp-001", "reviewer", "approved",
            "--reviewed-packet-sha256", hashlib.sha256(injected.encode()).hexdigest(),
        )
        self.assertNotEqual(verdict.returncode, 0)
        self.assertIn("snapshot", verdict.stderr)

    def test_ordinary_packet_duplicate_heading_with_stale_fence_fails_closed(self) -> None:
        # P1 (operator finding round 1): a second ## Canonical Plan Content
        # heading plus a stale fenced snapshot is ambiguous and must fail
        # closed - never silently returned as "no snapshot".
        self.write_checklist([base_item("mvp-001", workflow={"mode": "ordinary"})])
        self.write_plan("tasks/mvp-001/plan.md", self.PLAN_BODY)
        start = self.run_harness("start", "mvp-001", "codex", "codex-1")
        self.assertEqual(start.returncode, 0, start.stderr)
        requested = self.run_harness("closeout", "mvp-001", "reviewer")
        self.assertEqual(requested.returncode, 0, requested.stderr)
        packet_path = self.harness / "current" / "closeout-packet.md"
        text = packet_path.read_text(encoding="utf-8")
        injected = text.replace(
            "at the locator above before reviewing.",
            "at the locator above before reviewing.\n\n"
            "## Canonical Plan Content\n\n```md\nSTALE PLAN BODY\n```",
        )
        self.assertNotEqual(injected, text)
        packet_path.write_text(injected, encoding="utf-8")
        verdict = self.run_harness(
            "review-result", "mvp-001", "reviewer", "approved",
            "--reviewed-packet-sha256", hashlib.sha256(injected.encode()).hexdigest(),
        )
        self.assertNotEqual(verdict.returncode, 0)
        self.assertIn("duplicate", verdict.stderr)

    def test_plan_snapshot_section_scope_and_duplicate_sentinel(self) -> None:
        # P1 unit-level contract: the scan stays inside the canonical-plan
        # section, parses a fence that follows the ordinary note, fails on
        # duplicate headings, and never crosses into the next H2 section.
        hc = self.load_harness_common()
        note = (
            "## Canonical Plan Content\n\n"
            "plan body omitted (workflow.mode=ordinary); read the canonical "
            "plan at the locator above before reviewing.\n\n"
            "## Review Focus\n"
        )
        # ordinary lightweight note without a fence -> None
        self.assertIsNone(hc.plan_snapshot(note))
        # stale fence after the note, before the next H2 -> parsed content
        with_fence = note.replace(
            "before reviewing.\n\n",
            "before reviewing.\n\n```md\nSTALE PLAN BODY\n```\n\n",
        )
        self.assertEqual(hc.plan_snapshot(with_fence), "STALE PLAN BODY")
        # duplicate heading before the stale fence -> sentinel
        duplicate_first = note.replace(
            "before reviewing.\n\n",
            "before reviewing.\n\n## Canonical Plan Content\n\n"
            "```md\nSTALE 2\n```\n\n",
        )
        self.assertIs(hc.plan_snapshot(duplicate_first), hc.PLAN_SECTION_DUPLICATE)
        # fence first, then a second heading -> still sentinel
        duplicate_second = with_fence.replace(
            "## Review Focus",
            "## Canonical Plan Content\n\n```md\nSTALE 2\n```\n\n## Review Focus",
        )
        self.assertIs(hc.plan_snapshot(duplicate_second), hc.PLAN_SECTION_DUPLICATE)
        # a fence in the FOLLOWING section is not this section's snapshot
        next_section_fence = note + "```md\nNOT MINE\n```\n"
        self.assertIsNone(hc.plan_snapshot(next_section_fence))

    # matrix 9: help and docs consistency
    def test_help_documents_mode_flags(self) -> None:
        result = self.run_harness("--help")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("--mode ordinary|high-risk", result.stdout)

    def test_mode_docs_consistent_with_cli(self) -> None:
        # CLI details live in the on-demand contract, not the parent router.
        contract_text = (REFERENCES_DIR / "checklist-contract.md").read_text(
            encoding="utf-8"
        )
        self.assertIn("--mode ordinary|high-risk", contract_text)
        for template in (
            REFERENCES_DIR / "task-plan-template.md",
            REFERENCES_DIR / "planning-files-template.md",
        ):
            self.assertIn(
                "--mode ordinary|high-risk", template.read_text(encoding="utf-8")
            )

    # --- Issue #12: worktree awareness ------------------------------------

    def load_session_init(self):
        """Load the instantiated session_init module in-process (parser and
        decision helpers are pure functions; the script directory is on
        sys.path only during load). The real module names the script imports
        are temporarily removed so the instantiated copies from THIS test's
        script_dir are used, then restored to avoid cross-test sys.modules
        pollution (each test gets its own tempdir)."""
        real_names = ("build_harness_state", "harness_common", "validate_checklist")
        saved = {name: sys.modules.pop(name, None) for name in real_names}
        sys.path.insert(0, str(self.script_dir))
        try:
            spec = importlib.util.spec_from_file_location(
                "session_init_under_test", self.script_dir / "session_init.py"
            )
            module = importlib.util.module_from_spec(spec)
            sys.modules[spec.name] = module
            spec.loader.exec_module(module)
            return module
        finally:
            sys.path.remove(str(self.script_dir))
            for name, previous in saved.items():
                if previous is None:
                    sys.modules.pop(name, None)
                else:
                    sys.modules[name] = previous

    def init_git_repo(self, directory: Path) -> None:
        """Test-local git fixture: explicit main, local identity, one commit.
        Never depends on global git config or the default branch name."""
        subprocess.run(
            ["git", "init", "-b", "main", str(directory)],
            check=True,
            capture_output=True,
        )
        for key, value in (
            ("user.name", "fixture"),
            ("user.email", "fixture@example.com"),
            ("commit.gpgsign", "false"),
        ):
            subprocess.run(
                ["git", "-C", str(directory), "config", key, value],
                check=True,
                capture_output=True,
            )
        (directory / "tracked.txt").write_text("fixture\n", encoding="utf-8")
        subprocess.run(
            ["git", "-C", str(directory), "add", "tracked.txt"],
            check=True,
            capture_output=True,
        )
        subprocess.run(
            ["git", "-C", str(directory), "commit", "-m", "fixture commit"],
            check=True,
            capture_output=True,
        )

    def test_parse_worktree_porcelain_stanzas_valueless_and_spaced_values(self) -> None:
        mod = self.load_session_init()
        raw = (
            "worktree /repo\x00HEAD abc123\x00branch refs/heads/main\x00\x00"
            "worktree /repo linked wt\x00HEAD def456\x00detached\x00"
            "prunable gitdir file points to non-existent location\x00\x00"
            "worktree C:\\worktrees\\wt 2\x00HEAD 000111\x00bare\x00"
            "locked held by another process\x00\x00"
        )
        entries = mod.parse_worktree_porcelain(raw)
        self.assertEqual(len(entries), 3)
        first, second, third = entries
        self.assertEqual(first.path, "/repo")
        self.assertEqual(first.head, "abc123")
        self.assertEqual(first.branch, "main")
        self.assertFalse(first.detached)
        self.assertFalse(first.bare)
        self.assertIsNone(first.prunable_reason)
        self.assertIsNone(first.locked_reason)
        self.assertEqual(second.path, "/repo linked wt")
        self.assertIsNone(second.branch)  # detached -> no branch field
        self.assertTrue(second.detached)
        self.assertTrue(second.prunable)
        self.assertEqual(
            second.prunable_reason, "gitdir file points to non-existent location"
        )
        self.assertEqual(third.path, "C:\\worktrees\\wt 2")
        self.assertTrue(third.bare)
        self.assertTrue(third.locked)
        self.assertEqual(third.locked_reason, "held by another process")

    def test_parse_worktree_porcelain_cjk_path_kept_whole(self) -> None:
        mod = self.load_session_init()
        raw = (
            "worktree /Users/测试/项目 目录\x00HEAD abc123\x00"
            "branch refs/heads/main\x00\x00"
        )
        entries = mod.parse_worktree_porcelain(raw)
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0].path, "/Users/测试/项目 目录")
        self.assertEqual(entries[0].branch, "main")

    def test_short_branch_name_strips_exact_prefix_only(self) -> None:
        mod = self.load_session_init()
        self.assertEqual(mod.short_branch_name("refs/heads/main"), "main")
        self.assertEqual(
            mod.short_branch_name("refs/heads/agent/codex/mvp-001"),
            "agent/codex/mvp-001",
        )
        # exact refs/heads/ prefix only: nothing else is mangled
        self.assertEqual(
            mod.short_branch_name("refs/remotes/origin/main"),
            "refs/remotes/origin/main",
        )
        self.assertEqual(
            mod.short_branch_name("refs/headsX/main"), "refs/headsX/main"
        )

    def test_canonical_path_normalizes_symlinks_and_consults_normcase(self) -> None:
        mod = self.load_session_init()
        var = Path("/var")
        private_var = Path("/private/var")
        if var.exists() and private_var.exists():
            self.assertEqual(
                mod.canonical_path("/var"), mod.canonical_path("/private/var")
            )
        # normcase is mocked so POSIX identity does not fake Windows evidence
        with mock.patch.object(mod, "_normcase", side_effect=lambda p: p.upper()):
            self.assertEqual(mod.canonical_path("/Repo/WT"), "/REPO/WT")

    def test_worktree_decision_unique_current_match_no_recommendation(self) -> None:
        mod = self.load_session_init()
        root = self.project / "repo"
        root.mkdir()
        entries = [mod.WorktreeEntry(path=str(root), branch="agent/codex/mvp-001")]
        lines = mod.worktree_report_lines(entries, "agent/codex/mvp-001", root, "main")
        self.assertTrue(
            any(
                l.startswith("Active item worktree:") and str(root) in l
                for l in lines
            )
        )
        self.assertTrue(any("base=main" in l for l in lines))
        self.assertFalse(any(l.startswith("Recommendation:") for l in lines))

    def test_worktree_decision_unique_other_match_recommends_switch(self) -> None:
        mod = self.load_session_init()
        root = self.project / "repo"
        other = self.project / "wt other"
        root.mkdir()
        other.mkdir()
        entries = [
            mod.WorktreeEntry(path=str(root), branch="main"),
            mod.WorktreeEntry(path=str(other), branch="agent/codex/mvp-001"),
        ]
        lines = mod.worktree_report_lines(entries, "agent/codex/mvp-001", root, "main")
        self.assertTrue(
            any(
                l.startswith("Active item worktree:") and str(other) in l
                for l in lines
            )
        )
        self.assertTrue(
            any(l.startswith("Recommendation:") and str(other) in l for l in lines)
        )

    def test_worktree_decision_no_match_warns_without_picking_path(self) -> None:
        mod = self.load_session_init()
        root = self.project / "repo"
        root.mkdir()
        entries = [mod.WorktreeEntry(path=str(root), branch="main")]
        lines = mod.worktree_report_lines(entries, "agent/codex/mvp-001", root, "main")
        self.assertTrue(any("WARNING" in l and "no worktree" in l for l in lines))
        self.assertFalse(any(l.startswith("Active item worktree:") for l in lines))

    def test_worktree_decision_multiple_matches_refuses_to_choose(self) -> None:
        mod = self.load_session_init()
        root = self.project / "repo"
        one = self.project / "wt-one"
        two = self.project / "wt-two"
        for directory in (root, one, two):
            directory.mkdir()
        entries = [
            mod.WorktreeEntry(path=str(root), branch="main"),
            mod.WorktreeEntry(path=str(one), branch="agent/codex/mvp-001"),
            mod.WorktreeEntry(path=str(two), branch="agent/codex/mvp-001"),
        ]
        lines = mod.worktree_report_lines(entries, "agent/codex/mvp-001", root, "main")
        self.assertTrue(any("multiple worktrees" in l for l in lines))
        self.assertTrue(any("Refusing to choose" in l for l in lines))
        self.assertFalse(any(l.startswith("Active item worktree:") for l in lines))

    def test_worktree_decision_prunable_match_never_active(self) -> None:
        mod = self.load_session_init()
        root = self.project / "repo"
        stale = self.project / "wt-stale"
        root.mkdir()
        stale.mkdir()
        entries = [
            mod.WorktreeEntry(
                path=str(stale),
                branch="agent/codex/mvp-001",
                prunable_reason="gitdir file points to non-existent location",
            )
        ]
        lines = mod.worktree_report_lines(entries, "agent/codex/mvp-001", root, "main")
        self.assertFalse(any(l.startswith("Active item worktree:") for l in lines))
        self.assertTrue(any("prunable" in l and "not active" in l for l in lines))

    def test_worktree_decision_missing_path_match_degrades_to_warning(self) -> None:
        mod = self.load_session_init()
        root = self.project / "repo"
        root.mkdir()
        missing = self.project / "wt-gone"  # deliberately never created
        entries = [mod.WorktreeEntry(path=str(missing), branch="agent/codex/mvp-001")]
        lines = mod.worktree_report_lines(entries, "agent/codex/mvp-001", root, "main")
        self.assertFalse(any(l.startswith("Active item worktree:") for l in lines))
        self.assertTrue(any("unavailable" in l for l in lines))

    def test_worktree_decision_locked_candidate_annotated_but_locatable(self) -> None:
        mod = self.load_session_init()
        root = self.project / "repo"
        other = self.project / "wt-locked"
        root.mkdir()
        other.mkdir()
        entries = [
            mod.WorktreeEntry(path=str(root), branch="main"),
            mod.WorktreeEntry(
                path=str(other),
                branch="agent/codex/mvp-001",
                locked_reason="held by another process",
            ),
        ]
        lines = mod.worktree_report_lines(entries, "agent/codex/mvp-001", root, "main")
        active = next(l for l in lines if l.startswith("Active item worktree:"))
        self.assertIn("locked", active)
        self.assertIn("held by another process", active)
        self.assertTrue(any(l.startswith("Recommendation:") for l in lines))

    def test_worktree_decision_no_item_branch_reports_context_only(self) -> None:
        mod = self.load_session_init()
        root = self.project / "repo"
        root.mkdir()
        entries = [mod.WorktreeEntry(path=str(root), branch="main")]
        lines = mod.worktree_report_lines(entries, None, root, "main")
        self.assertTrue(any(l.startswith("Worktree:") for l in lines))
        self.assertFalse(any("WARNING" in l for l in lines))
        self.assertFalse(any(l.startswith("Active item worktree:") for l in lines))

    def test_worktree_decision_detached_current_entry_reported(self) -> None:
        mod = self.load_session_init()
        root = self.project / "repo"
        root.mkdir()
        entries = [mod.WorktreeEntry(path=str(root), detached=True)]
        lines = mod.worktree_report_lines(entries, None, root, "main")
        self.assertTrue(any("detached" in l for l in lines))

    def test_discover_worktrees_missing_git_binary_is_non_gating(self) -> None:
        mod = self.load_session_init()
        with mock.patch.object(
            mod.subprocess, "run", side_effect=FileNotFoundError("git")
        ):
            entries, reason = mod.discover_worktrees(self.project)
        self.assertIsNone(entries)
        self.assertTrue(reason)
        with mock.patch.object(
            mod.subprocess, "run", side_effect=FileNotFoundError("git")
        ):
            lines = mod.worktree_report(self.project, "agent/codex/mvp-001", {})
        self.assertEqual(lines, [])

    def test_discover_worktrees_nonzero_exit_is_non_gating(self) -> None:
        mod = self.load_session_init()
        fake = subprocess.CompletedProcess(
            args=[],
            returncode=128,
            stdout="",
            stderr="fatal: not a git repository",
        )
        with mock.patch.object(mod.subprocess, "run", return_value=fake):
            entries, reason = mod.discover_worktrees(self.project)
        self.assertIsNone(entries)
        self.assertIn("not a git repository", reason)

    def test_session_init_non_git_reports_no_worktree_diagnostic(self) -> None:
        self.write_checklist([base_item("mvp-001")])
        started = self.run_harness("start", "mvp-001", "codex", "codex-1")
        self.assertEqual(started.returncode, 0, started.stderr)
        result = self.run_harness("session-init")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn("Worktree Discovery", result.stdout)
        self.assertNotIn("Active item worktree", result.stdout)

    def test_session_init_git_current_branch_match_no_recommendation(self) -> None:
        self.init_git_repo(self.project)
        self.write_checklist([base_item("mvp-001")])
        started = self.run_harness("start", "mvp-001", "codex", "codex-1")
        self.assertEqual(started.returncode, 0, started.stderr)
        subprocess.run(
            ["git", "-C", str(self.project), "switch", "-c", "agent/codex/mvp-001"],
            check=True,
            capture_output=True,
        )
        result = self.run_harness("session-init")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Worktree Discovery", result.stdout)
        self.assertIn("Active item worktree:", result.stdout)
        self.assertIn(str(self.project), result.stdout)
        self.assertIn("base=main", result.stdout)
        self.assertNotIn("Recommendation:", result.stdout)
        self.assertNotIn("WARNING", result.stdout)

    def test_session_init_git_linked_worktree_match_recommends_switch(self) -> None:
        self.init_git_repo(self.project)
        self.write_checklist([base_item("mvp-001")])
        started = self.run_harness("start", "mvp-001", "codex", "codex-1")
        self.assertEqual(started.returncode, 0, started.stderr)
        with tempfile.TemporaryDirectory() as wt_area:
            other = Path(wt_area) / "wt mvp-001"
            subprocess.run(
                [
                    "git",
                    "-C",
                    str(self.project),
                    "worktree",
                    "add",
                    "-b",
                    "agent/codex/mvp-001",
                    str(other),
                ],
                check=True,
                capture_output=True,
            )
            result = self.run_harness("session-init")
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("Active item worktree:", result.stdout)
            self.assertIn(str(other), result.stdout)
            self.assertIn("Recommendation:", result.stdout)

    def test_session_init_git_no_match_warns_but_exit_stays_clean(self) -> None:
        self.init_git_repo(self.project)
        self.write_checklist([base_item("mvp-001")])
        started = self.run_harness("start", "mvp-001", "codex", "codex-1")
        self.assertEqual(started.returncode, 0, started.stderr)
        result = self.run_harness("session-init")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("WARNING", result.stdout)
        self.assertIn("no worktree", result.stdout)

    def test_session_init_git_reports_context_without_item_branch(self) -> None:
        self.init_git_repo(self.project)
        self.write_checklist([base_item("mvp-001")])
        result = self.run_harness("session-init")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Worktree Discovery", result.stdout)
        self.assertIn("branch=main", result.stdout)
        self.assertNotIn("WARNING", result.stdout)


if __name__ == "__main__":
    unittest.main()
