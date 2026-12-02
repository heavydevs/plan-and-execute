#!/usr/bin/env python3
"""Task 018 regression cases. More lifecycle and fencing cases belong here."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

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


if __name__ == "__main__":
    unittest.main()
