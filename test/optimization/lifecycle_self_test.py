#!/usr/bin/env python3
"""Task 018 regression cases. More lifecycle and fencing cases belong here."""
from __future__ import annotations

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


if __name__ == "__main__":
    unittest.main()
