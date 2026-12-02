#!/usr/bin/env python3
"""Task 018 regression cases. More lifecycle and fencing cases belong here."""
from __future__ import annotations

import datetime as dt
import json
import os
import socket
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "skill" / "plan-and-execute" / "scripts"))
import planctl  # noqa: E402
import lifecyclectl  # noqa: E402
from lifecycle_self_test import sample_spec  # noqa: E402


class GuardedCleanupTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.repo = Path(self.tmp.name).resolve()
        self.work = self.repo / ".ai-work"
        self.plan = self.work / "owned-plan"
        self.plan.mkdir(parents=True)
        self.manifest = {
            "plan_id": self.plan.name,
            "repo_root": str(self.repo),
            "work_root": ".ai-work",
            "state": "completed",
            "summary_status": "generated",
        }
        self.write_manifest()
        self.sentinel = self.plan / planctl.SENTINEL
        self.sentinel.write_text(json.dumps({"plan_id": self.plan.name}), encoding="utf-8")
        self.product = self.repo / "product.txt"
        self.product.write_text("keep", encoding="utf-8")
        self.resource_map = self.work / "SERVICE_MAP.md"
        self.resource_map.write_text("keep inventory", encoding="utf-8")
        self.research = self.repo / "research.md"
        self.research.write_text("keep research", encoding="utf-8")

    def write_manifest(self):
        (self.plan / planctl.MANIFEST).write_text(json.dumps(self.manifest), encoding="utf-8")

    def assert_preserved(self):
        self.assertTrue(self.plan.is_dir())
        self.assertEqual(self.product.read_text(encoding="utf-8"), "keep")
        self.assertEqual(self.resource_map.read_text(encoding="utf-8"), "keep inventory")
        self.assertEqual(self.research.read_text(encoding="utf-8"), "keep research")

    def link(self, path, target, *, directory=False):
        try:
            path.symlink_to(target, target_is_directory=directory)
        except (OSError, NotImplementedError) as exc:
            self.skipTest(f"Symlinks unavailable on this host: {exc}")

    def test_success_preserves_product_map_and_research(self):
        planctl.cleanup_plan(self.plan, self.manifest)
        self.assertFalse(self.plan.exists())
        self.assertTrue(self.product.is_file())
        self.assertTrue(self.resource_map.is_file())
        self.assertTrue(self.research.is_file())

    def test_missing_or_mismatched_sentinel_is_not_force_removable(self):
        self.sentinel.unlink()
        with self.assertRaises(planctl.PlanError):
            planctl.cleanup_plan(self.plan, self.manifest, force=True)
        self.assert_preserved()
        self.sentinel.write_text(json.dumps({"plan_id": "not-owned"}), encoding="utf-8")
        with self.assertRaises(planctl.PlanError):
            planctl.cleanup_plan(self.plan, self.manifest, force=True)
        self.assert_preserved()

    def test_parent_traversal_rejected(self):
        path = self.plan / ".." / self.plan.name
        with self.assertRaises(planctl.PlanError):
            planctl.cleanup_plan(path, self.manifest, force=True)
        self.assert_preserved()

    def test_manifest_cannot_claim_parent_work_root(self):
        self.manifest["work_root"] = ".ai-work/../.ai-work"
        self.write_manifest()
        with self.assertRaises(planctl.PlanError):
            planctl.cleanup_plan(self.plan, self.manifest, force=True)
        self.assert_preserved()

    def test_incomplete_disk_state_cannot_be_overridden_by_caller(self):
        caller = dict(self.manifest)
        self.manifest["state"] = "running"
        self.write_manifest()
        with self.assertRaises(planctl.PlanError):
            planctl.cleanup_plan(self.plan, caller)
        self.assert_preserved()

    def test_symlink_sentinel_rejected_even_with_force(self):
        target = self.repo / "foreign-sentinel"
        self.sentinel.rename(target)
        self.link(self.sentinel, target)
        with self.assertRaises(planctl.PlanError):
            planctl.cleanup_plan(self.plan, self.manifest, force=True)
        with self.assertRaises(planctl.PlanError):
            lifecyclectl.remove_plan_workspace(self.plan)
        self.assertTrue(target.is_file())
        self.assert_preserved()

    def test_symlink_manifest_rejected_even_with_force(self):
        path = self.plan / planctl.MANIFEST
        target = self.repo / "foreign-manifest"
        path.rename(target)
        self.link(path, target)
        with self.assertRaises(planctl.PlanError):
            planctl.cleanup_plan(self.plan, self.manifest, force=True)
        self.assertTrue(target.is_file())
        self.assert_preserved()

    def test_symlink_job_root_rejected_even_with_force(self):
        foreign = self.repo / "foreign-jobs"
        foreign.mkdir()
        self.link(self.plan / "jobs", foreign, directory=True)
        with self.assertRaises(planctl.PlanError):
            planctl.cleanup_plan(self.plan, self.manifest, force=True)
        self.assertTrue(foreign.is_dir())
        self.assert_preserved()


class ScopedReceiptTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.repo = Path(self.tmp.name).resolve()
        self.source = self.repo / "dependency.txt"
        self.source.write_text("original", encoding="utf-8")
        self.other = self.repo / "unrelated.txt"
        self.other.write_text("unrelated", encoding="utf-8")
        self.dep = {"id": "001", "scoped_input_digests": {
            "dependency.txt": planctl.file_sha256(self.source)}}
        self.consumer = {"id": "002", "dependencies": ["001"]}
        self.unrelated = {"id": "003", "scoped_input_digests": {
            "unrelated.txt": planctl.file_sha256(self.other)}}
        self.manifest = {"repo_root": str(self.repo), "tasks": [
            self.dep, self.consumer, self.unrelated]}
        planctl.assign_task_contract_digests(self.manifest["tasks"])
        self.receipt = planctl.build_task_receipt(
            self.manifest, self.consumer, None, None)

    def verdict(self):
        return planctl.validate_receipt(
            self.receipt, self.consumer, manifest=self.manifest)

    def test_unrelated_change_does_not_invalidate_receipt(self):
        self.assertTrue(self.verdict()["valid"])
        self.other.write_text("different", encoding="utf-8")
        self.assertTrue(self.verdict()["valid"])

    def test_dependency_change_invalidates_receipt_without_revision(self):
        self.assertTrue(self.verdict()["valid"])
        self.source.write_text("changed", encoding="utf-8")
        result = self.verdict()
        self.assertFalse(result["valid"])
        self.assertIn("contract_digest_mismatch", result["reasons"])

    def test_dependency_disappearance_invalidates_receipt(self):
        self.assertTrue(self.verdict()["valid"])
        self.source.unlink()
        self.assertFalse(self.verdict()["valid"])

    def test_direct_input_change_invalidates_receipt(self):
        receipt = planctl.build_task_receipt(
            self.manifest, self.dep, None, None)
        self.assertTrue(planctl.validate_receipt(
            receipt, self.dep, manifest=self.manifest)["valid"])
        self.source.write_text("changed", encoding="utf-8")
        verdict = planctl.validate_receipt(
            receipt, self.dep, manifest=self.manifest)
        self.assertFalse(verdict["valid"])
        self.assertIn("scoped_input_mismatch:dependency.txt", verdict["reasons"])


class RunnerLeaseTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.repo = Path(self.tmp.name).resolve()
        self.plan = self.repo / ".ai-work" / "owned-plan"
        self.plan.mkdir(parents=True)
        self.manifest = {
            "plan_id": self.plan.name, "repo_root": str(self.repo),
            "work_root": ".ai-work", "state": "running", "summary_status": "pending",
            "schema_version": 4, "generation": 1, "tasks": [],
        }
        planctl.atomic_write_json(self.plan / planctl.MANIFEST, self.manifest)
        planctl.atomic_write_json(self.plan / planctl.SENTINEL, {"plan_id": self.plan.name})

    def test_reused_pid_is_stale_and_never_signalled(self):
        old = {"schema_version": 2, "plan_id": self.plan.name,
               "hostname": socket.gethostname(), "pid": os.getpid(),
               "process_start": "old-start", "nonce": "old", "generation": "old", "state": "owned"}
        planctl.atomic_write_json(lifecyclectl.lease_path(self.plan), old)
        with patch.object(lifecyclectl, "process_start_identity", return_value="new-start"), \
             patch.object(lifecyclectl, "_terminate_owned_runner") as terminate:
            self.assertFalse(lifecyclectl.lease_is_live(old))
            lifecyclectl.terminate_live_runner(self.plan, force=True)
            terminate.assert_not_called()

    def test_legacy_live_and_remote_leases_block_without_signalling(self):
        for host in (socket.gethostname(), "remote-host.example"):
            old = {"schema_version": 1, "plan_id": self.plan.name,
                   "hostname": host, "pid": os.getpid(), "nonce": "legacy"}
            planctl.atomic_write_json(lifecyclectl.lease_path(self.plan), old)
            self.assertTrue(lifecyclectl.lease_is_live(old))
            with self.assertRaises(lifecyclectl.LifecycleError):
                lifecyclectl.acquire_lease(self.plan, force=True)
            with patch.object(lifecyclectl, "_terminate_owned_runner") as terminate:
                with self.assertRaises(lifecyclectl.LifecycleError):
                    lifecyclectl.terminate_live_runner(self.plan, force=True)
                terminate.assert_not_called()
            self.assertEqual(lifecyclectl.read_lease(self.plan), old)

    def test_legacy_pid_reused_after_lease_is_not_signalled(self):
        if not sys.platform.startswith("linux"):
            self.skipTest("The verified legacy-child pidfd compatibility path is Linux-only")
        child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
        try:
            old = {
                "schema_version": 1,
                "plan_id": self.plan.name,
                "hostname": socket.gethostname(),
                "pid": child.pid,
                "nonce": "legacy-reused-pid",
                "created_at": (
                    dt.datetime.now(dt.timezone.utc) - dt.timedelta(minutes=1)
                ).isoformat(),
            }
            planctl.atomic_write_json(lifecyclectl.lease_path(self.plan), old)
            with patch.object(lifecyclectl, "_terminate_owned_runner") as terminate:
                with self.assertRaisesRegex(
                    lifecyclectl.LifecycleError, "PID may have been reused"
                ):
                    lifecyclectl.terminate_live_runner(self.plan, force=True)
                terminate.assert_not_called()
            self.assertIsNone(child.poll(), "A post-lease child must not be signalled")
            self.assertEqual(lifecyclectl.read_lease(self.plan), old)
        finally:
            if child.poll() is None:
                child.terminate()
                child.wait(timeout=5)

    def test_stale_release_cannot_remove_replacement(self):
        old = lifecyclectl.acquire_lease(self.plan)
        self.assertTrue(lifecyclectl.release_lease(self.plan, old))
        replacement = lifecyclectl.acquire_lease(self.plan)
        self.addCleanup(lifecyclectl.release_lease, self.plan, replacement)
        self.assertNotEqual(old["generation"], replacement["generation"])
        self.assertFalse(lifecyclectl.release_lease(self.plan, old))
        self.assertEqual(lifecyclectl.read_lease(self.plan), replacement)

    def test_revocation_fences_old_runner_even_after_manifest_refresh(self):
        with lifecyclectl.runner_lease(self.plan) as token:
            _, manifest = planctl.load_plan(self.plan)
            replacement = {**token, "nonce": "replacement", "generation": "replacement"}
            with planctl.plan_writer_lock(self.plan):
                planctl.atomic_write_json(lifecyclectl.lease_path(self.plan), replacement)
            _, refreshed = planctl.load_plan(self.plan)
            with self.assertRaisesRegex(planctl.PlanError, "lease generation lost"):
                planctl.save_manifest(self.plan, refreshed)
            with self.assertRaisesRegex(planctl.PlanError, "lease generation lost"):
                planctl.complete_task(self.plan, manifest, "001", {}, None)
        self.assertEqual(lifecyclectl.read_lease(self.plan), replacement)

    def test_owned_process_handle_stops_child_without_pid_only_kill(self):
        if not (os.name == "nt" or (hasattr(os, "pidfd_open") and hasattr(__import__("signal"), "pidfd_send_signal"))):
            self.skipTest("Stable signalling handle unavailable")
        child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
        try:
            identity = lifecyclectl.process_start_identity(child.pid)
            if not identity:
                self.skipTest("Cannot query child process identity")
            lease = {"schema_version": 2, "plan_id": self.plan.name, "hostname": socket.gethostname(),
                     "pid": child.pid, "process_start": identity, "nonce": "child", "generation": "child", "state": "owned"}
            planctl.atomic_write_json(lifecyclectl.lease_path(self.plan), lease)
            lifecyclectl.terminate_live_runner(self.plan, force=True)
            child.wait(timeout=5)
            self.assertIsNone(lifecyclectl.read_lease(self.plan))
        finally:
            if child.poll() is None:
                child.kill()
                child.wait(timeout=5)


class InterruptionRecoveryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.repo = Path(self.tmp.name).resolve()
        spec = sample_spec()
        spec["tasks"][0]["subtasks"].append({
            "id": "S002",
            "title": "Verify external side effect",
            "objective": "A second resumable subtask used to exercise interruption recovery.",
        })
        self.plan = planctl.create_plan(
            self.repo, spec, ".ai-work", "interrupted-lifecycle-plan"
        )

    def start_task(self):
        _, manifest = planctl.load_plan(self.plan)
        planctl.claim_task(self.plan, manifest, "001", None)
        _, manifest = planctl.load_plan(self.plan)
        planctl.set_subtask_state(self.plan, manifest, "001", "S001", "completed")
        _, manifest = planctl.load_plan(self.plan)
        planctl.set_subtask_state(self.plan, manifest, "001", "S002", "in_progress")
        return planctl.load_plan(self.plan)[1]

    def start_and_interrupt(self):
        self.start_task()
        self.assertEqual(lifecyclectl.recover_interrupted_tasks(self.plan), 1)
        return planctl.load_plan(self.plan)[1]

    def make_reconciliation_report(self, manifest, *, outcome="not_applied", disposition="safe_to_retry", attempt=None):
        evidence_file = self.repo / "external-effect-check.txt"
        evidence_file.write_text(
            "The provider operation lookup returned no matching operation for this task attempt.\n",
            encoding="utf-8",
        )
        report = {
            "schema_version": 1,
            "task_id": "001",
            "attempt": (
                planctl.find_task(manifest, "001")["attempts"]
                if attempt is None else attempt
            ),
            "outcome": outcome,
            "disposition": disposition,
            "summary": (
                "The external operation was queried by its stable request identifier. "
                "No matching operation or committed side effect was found."
            ),
            "reconciled_by": "lifecycle regression fixture",
            "evidence": [{
                "path": evidence_file.name,
                "sha256": planctl.file_sha256(evidence_file),
            }],
        }
        report_file = self.repo / "reconciliation.json"
        report_file.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        return report_file

    def test_recovery_preserves_completed_subtasks_and_blocks_uncertain_replay(self):
        manifest = self.start_and_interrupt()
        task = planctl.find_task(manifest, "001")
        states = {item["id"]: item["status"] for item in task["subtasks"]}
        self.assertEqual(states, {"S001": "completed", "S002": "pending"})
        self.assertEqual(task["status"], "pending")
        self.assertTrue(planctl.execution_outcome_uncertain(task))
        self.assertIsNone(planctl.next_runnable_task(manifest))
        with self.assertRaisesRegex(planctl.PlanError, "uncertain execution outcome"):
            planctl.claim_task(self.plan, manifest, "001", None)

    def test_reconciliation_is_bound_to_task_attempt_and_evidence_hashes(self):
        manifest = self.start_and_interrupt()
        wrong_attempt = planctl.find_task(manifest, "001")["attempts"] + 1
        report = self.make_reconciliation_report(manifest, attempt=wrong_attempt)
        with self.assertRaisesRegex(planctl.PlanError, "different attempt"):
            planctl.reset_task(
                self.plan, manifest, "001", reconciliation_report=report.name
            )
        task = planctl.find_task(planctl.load_plan(self.plan)[1], "001")
        self.assertTrue(planctl.execution_outcome_uncertain(task))

        report = self.make_reconciliation_report(manifest)
        _, current = planctl.load_plan(self.plan)
        reset = planctl.reset_task(
            self.plan, current, "001", reconciliation_report=report.name
        )
        self.assertEqual(reset["status"], "pending")
        self.assertEqual(reset["execution_uncertainty"]["status"], "reconciled")
        self.assertEqual(planctl.next_runnable_task(planctl.load_plan(self.plan)[1])["id"], "001")

        original_report = report.read_bytes()
        report.write_bytes(original_report + b" ")
        _, changed_report = planctl.load_plan(self.plan)
        report_errors = planctl.validate_plan(self.plan, changed_report)
        self.assertTrue(any("Reconciliation report changed" in error for error in report_errors))
        with self.assertRaisesRegex(planctl.PlanError, "Reconciliation report changed"):
            planctl.next_runnable_task(changed_report)
        report.write_bytes(original_report)

        (self.repo / "external-effect-check.txt").write_text(
            "Evidence altered after reconciliation and must invalidate the reset.\n",
            encoding="utf-8",
        )
        _, changed = planctl.load_plan(self.plan)
        errors = planctl.validate_plan(self.plan, changed)
        self.assertTrue(any("Reconciliation evidence changed" in error for error in errors))
        with self.assertRaisesRegex(planctl.PlanError, "Reconciliation evidence changed"):
            planctl.next_runnable_task(changed)
        with self.assertRaisesRegex(planctl.PlanError, "Reconciliation evidence changed"):
            planctl.claim_task(self.plan, changed, "001", None)

    def test_completion_revalidates_reconciliation_evidence(self):
        manifest = self.start_and_interrupt()
        report = self.make_reconciliation_report(manifest)
        planctl.reset_task(
            self.plan, manifest, "001", reconciliation_report=report.name
        )
        _, current = planctl.load_plan(self.plan)
        planctl.claim_task(self.plan, current, "001", None)
        _, claimed = planctl.load_plan(self.plan)
        (self.repo / "external-effect-check.txt").write_text(
            "The reconciliation evidence was replaced after the task was claimed.\n",
            encoding="utf-8",
        )
        with self.assertRaisesRegex(planctl.PlanError, "Reconciliation evidence changed"):
            planctl.complete_task(self.plan, claimed, "001", {}, None)

    def test_reconciliation_rejects_a_symlinked_report(self):
        manifest = self.start_and_interrupt()
        report = self.make_reconciliation_report(manifest)
        target = self.repo / "reconciliation-real.json"
        report.rename(target)
        try:
            report.symlink_to(target)
        except (OSError, NotImplementedError) as exc:
            self.skipTest(f"Symlinks unavailable on this host: {exc}")
        with self.assertRaisesRegex(planctl.PlanError, "symlink"):
            planctl.reset_task(
                self.plan, manifest, "001", reconciliation_report=report.name
            )

    def test_force_cleanup_preserves_an_uncertain_plan_workspace(self):
        manifest = self.start_and_interrupt()
        with self.assertRaisesRegex(planctl.PlanError, "uncertain execution outcome"):
            planctl.cleanup_plan(self.plan, manifest, force=True)
        self.assertTrue(self.plan.is_dir())
        self.assertTrue((self.plan / planctl.MANIFEST).is_file())

    def test_applied_or_unknown_external_effect_cannot_be_reset_for_replay(self):
        manifest = self.start_and_interrupt()
        report = self.make_reconciliation_report(
            manifest, outcome="unknown", disposition="manual_followup"
        )
        with self.assertRaisesRegex(planctl.PlanError, "only when reconciliation proves"):
            planctl.reset_task(
                self.plan, manifest, "001", reconciliation_report=report.name
            )
        task = planctl.find_task(planctl.load_plan(self.plan)[1], "001")
        self.assertTrue(planctl.execution_outcome_uncertain(task))
        with self.assertRaisesRegex(planctl.PlanError, "uncertain execution outcome"):
            planctl.claim_task(self.plan, planctl.load_plan(self.plan)[1], "001", None)

    def test_crash_after_manifest_replace_recovers_authoritative_subtask_state(self):
        manifest = self.start_task()
        task = planctl.find_task(manifest, "001")
        task["last_error"] = "Checkpoint was committed before the simulated crash."

        def simulated_crash(_plan_dir, _manifest):
            raise RuntimeError("simulated process loss after manifest replace")

        with self.assertRaisesRegex(RuntimeError, "simulated process loss"):
            planctl.save_manifest(
                self.plan, manifest, _after_manifest_replace=simulated_crash
            )
        recovered_projection = planctl.recover_projections(self.plan)
        self.assertTrue(recovered_projection["projection_lag_detected"])
        disk_manifest = planctl.load_plan(self.plan)[1]
        disk_task = planctl.find_task(disk_manifest, "001")
        self.assertEqual(disk_task["subtasks"][0]["status"], "completed")
        self.assertEqual(disk_task["subtasks"][1]["status"], "in_progress")

        self.assertEqual(lifecyclectl.recover_interrupted_tasks(self.plan), 1)
        final_task = planctl.find_task(planctl.load_plan(self.plan)[1], "001")
        self.assertEqual(
            {item["id"]: item["status"] for item in final_task["subtasks"]},
            {"S001": "completed", "S002": "pending"},
        )
        self.assertTrue(planctl.execution_outcome_uncertain(final_task))

    def test_failed_manifest_replace_does_not_fabricate_a_checkpoint(self):
        manifest = self.start_task()
        task = planctl.find_task(manifest, "001")
        task["subtasks"][1]["status"] = "completed"
        task["subtasks"][1]["completed_at"] = planctl.now_utc()
        original_write = planctl.atomic_write_json

        def fail_before_manifest_replace(path, value):
            if Path(path) == self.plan / planctl.MANIFEST:
                raise OSError("simulated failure before manifest replace")
            return original_write(path, value)

        with patch.object(planctl, "atomic_write_json", side_effect=fail_before_manifest_replace):
            with self.assertRaisesRegex(OSError, "before manifest replace"):
                planctl.save_manifest(self.plan, manifest)
        disk_manifest = planctl.load_plan(self.plan)[1]
        disk_task = planctl.find_task(disk_manifest, "001")
        self.assertEqual(disk_task["subtasks"][0]["status"], "completed")
        self.assertEqual(disk_task["subtasks"][1]["status"], "in_progress")
        self.assertEqual(lifecyclectl.recover_interrupted_tasks(self.plan), 1)
        recovered = planctl.find_task(planctl.load_plan(self.plan)[1], "001")
        self.assertEqual(recovered["subtasks"][0]["status"], "completed")
        self.assertEqual(recovered["subtasks"][1]["status"], "pending")
        self.assertTrue(planctl.execution_outcome_uncertain(recovered))


if __name__ == "__main__":
    unittest.main()
