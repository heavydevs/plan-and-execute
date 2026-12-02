#!/usr/bin/env python3
"""Resumable workspace lifecycle for plan-and-execute.

This module owns active-plan discovery, interruption recovery, runner leases,
resume dispatch, and guarded cancellation. It intentionally uses only the
Python standard library and never deletes repository implementation changes.
"""

from __future__ import annotations

import argparse
import contextlib
import datetime as dt
import json
import os
import secrets
import select
import shutil
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Iterator

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))

import planctl  # noqa: E402
import jobctl  # noqa: E402

ACTIVE_FILE = ".active-plan.json"
LEASE_FILE = ".runner-lease.json"
LIFECYCLE_SCHEMA_VERSION = 1
DEFAULT_WORK_ROOT = ".ai-work"
RUNNER_LEASE_SCHEMA_VERSION = 2


class LifecycleError(RuntimeError):
    """Raised when lifecycle state is ambiguous, unsafe, or invalid."""


def utc_now() -> str:
    # Preserve sub-second precision for legacy lease migration checks; a rounded
    # timestamp could otherwise make a newly started PID look older than its lease.
    return dt.datetime.now(dt.timezone.utc).isoformat()


def parse_time(value: Any) -> dt.datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = dt.datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=dt.timezone.utc)
    return parsed.astimezone(dt.timezone.utc)


def resolve_repo_root(value: str | Path) -> Path:
    root = Path(value).expanduser().resolve()
    if not root.is_dir():
        raise LifecycleError(f"Repository root is not a directory: {root}")
    return root


def checked_work_root(value: str) -> Path:
    path = Path(value)
    if path.anchor or not path.parts or ".." in path.parts:
        raise LifecycleError("work_root must be a non-empty repository-relative path")
    return path


def work_directory(repo_root: Path, work_root: str = DEFAULT_WORK_ROOT) -> Path:
    relative = checked_work_root(work_root)
    current = repo_root
    for part in relative.parts:
        current = current / part
        if current.is_symlink() or getattr(current, "is_junction", lambda: False)():
            raise LifecycleError(f"Lifecycle work root must not traverse a symlink or junction: {current}")
    return repo_root / relative


def active_path(repo_root: Path, work_root: str = DEFAULT_WORK_ROOT) -> Path:
    return work_directory(repo_root, work_root) / ACTIVE_FILE


def lease_path(plan_dir: Path) -> Path:
    return plan_dir / LEASE_FILE


def plan_requires_attention(manifest: dict[str, Any]) -> bool:
    if manifest.get("state") != "completed":
        return True
    return manifest.get("summary_status") != "generated"


def task_counts(manifest: dict[str, Any]) -> dict[str, int]:
    result = {"pending": 0, "in_progress": 0, "completed": 0, "blocked": 0}
    for task in manifest.get("tasks", []):
        status = str(task.get("status", ""))
        if status in result:
            result[status] += 1
    return result


def read_json_file(path: Path) -> dict[str, Any] | None:
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    return raw if isinstance(raw, dict) else None


def unlink_if_present(path: Path) -> None:
    try:
        path.unlink()
    except FileNotFoundError:
        return


def relative_plan_path(repo_root: Path, plan_dir: Path) -> str:
    try:
        return plan_dir.resolve().relative_to(repo_root.resolve()).as_posix()
    except ValueError as exc:
        raise LifecycleError(f"Plan is outside the repository: {plan_dir}") from exc


def active_record(plan_dir: Path, manifest: dict[str, Any]) -> dict[str, Any]:
    repo_root = Path(manifest["repo_root"]).resolve()
    return {
        "schema_version": LIFECYCLE_SCHEMA_VERSION,
        "plan_id": manifest["plan_id"],
        "plan_path": relative_plan_path(repo_root, plan_dir),
        "repo_root": str(repo_root),
        "activated_at": utc_now(),
        "updated_at": utc_now(),
    }


def write_active(plan_dir: Path, manifest: dict[str, Any]) -> Path:
    repo_root = Path(manifest["repo_root"]).resolve()
    path = active_path(repo_root, str(manifest.get("work_root", DEFAULT_WORK_ROOT)))
    path.parent.mkdir(parents=True, exist_ok=True)
    planctl.atomic_write_json(path, active_record(plan_dir, manifest))
    return path


def clear_active(plan_dir: str | Path | None = None, *, repo_root: str | Path | None = None,
                 work_root: str = DEFAULT_WORK_ROOT) -> bool:
    if plan_dir is not None:
        try:
            loaded_dir, manifest = planctl.load_plan(plan_dir)
            root = Path(manifest["repo_root"]).resolve()
            work_root = str(manifest.get("work_root", work_root))
            expected_id = manifest.get("plan_id")
        except planctl.PlanError:
            loaded_dir = Path(plan_dir).expanduser().resolve()
            root = resolve_repo_root(repo_root or loaded_dir.parent.parent)
            expected_id = loaded_dir.name
    elif repo_root is not None:
        root = resolve_repo_root(repo_root)
        expected_id = None
    else:
        raise LifecycleError("clear_active requires plan_dir or repo_root")

    path = active_path(root, work_root)
    if not path.exists():
        return False
    record = read_json_file(path)
    if expected_id is not None and record and record.get("plan_id") != expected_id:
        return False
    unlink_if_present(path)
    return True


def load_plan_candidate(path: Path, repo_root: Path) -> tuple[Path, dict[str, Any]] | None:
    try:
        plan_dir, manifest = planctl.load_plan(path)
    except planctl.PlanError:
        return None
    try:
        manifest_root = Path(manifest["repo_root"]).resolve()
    except (KeyError, TypeError):
        return None
    if manifest_root != repo_root.resolve():
        return None
    return plan_dir, manifest


def scan_actionable_plans(repo_root: Path, work_root: str = DEFAULT_WORK_ROOT) -> list[tuple[Path, dict[str, Any]]]:
    directory = work_directory(repo_root, work_root)
    if not directory.is_dir() or directory.is_symlink():
        return []
    candidates: list[tuple[Path, dict[str, Any]]] = []
    for child in sorted(directory.iterdir(), key=lambda item: item.name):
        if not child.is_dir() or child.is_symlink() or child.name == "intake":
            continue
        loaded = load_plan_candidate(child, repo_root)
        if loaded and plan_requires_attention(loaded[1]):
            candidates.append(loaded)
    return candidates


def _record_plan_path(record: dict[str, Any], repo_root: Path) -> Path | None:
    if record.get("schema_version") != LIFECYCLE_SCHEMA_VERSION:
        return None
    if Path(str(record.get("repo_root", ""))).expanduser().resolve() != repo_root.resolve():
        return None
    raw = record.get("plan_path")
    if not isinstance(raw, str) or not raw.strip():
        return None
    relative = Path(raw)
    if relative.is_absolute() or ".." in relative.parts:
        return None
    return repo_root / relative


def discover_active(repo_root: str | Path = ".", work_root: str = DEFAULT_WORK_ROOT,
                    *, repair: bool = True) -> tuple[Path, dict[str, Any]] | None:
    root = resolve_repo_root(repo_root)
    pointer = active_path(root, work_root)
    if pointer.is_symlink():
        raise LifecycleError(f"Active-plan pointer must not be a symlink: {pointer}")
    record = read_json_file(pointer) if pointer.is_file() else None
    if record:
        candidate_path = _record_plan_path(record, root)
        if candidate_path is not None:
            loaded = load_plan_candidate(candidate_path, root)
            if loaded and plan_requires_attention(loaded[1]):
                return loaded
        unlink_if_present(pointer)
    elif pointer.exists():
        raise LifecycleError(f"Invalid active-plan pointer: {pointer}")

    candidates = scan_actionable_plans(root, work_root)
    if not candidates:
        return None
    if len(candidates) > 1:
        paths = ", ".join(relative_plan_path(root, item[0]) for item in candidates)
        raise LifecycleError(
            "Multiple unfinished plans were found. Select or cancel one explicitly: " + paths
        )
    plan_dir, manifest = candidates[0]
    if repair:
        write_active(plan_dir, manifest)
    return plan_dir, manifest


def activate_plan(plan_arg: str | Path, *, force: bool = False) -> tuple[Path, dict[str, Any]]:
    plan_dir, manifest = planctl.load_plan(plan_arg)
    if not plan_requires_attention(manifest):
        clear_active(plan_dir)
        return plan_dir, manifest
    root = Path(manifest["repo_root"]).resolve()
    work_root = str(manifest.get("work_root", DEFAULT_WORK_ROOT))
    try:
        existing = discover_active(root, work_root, repair=False)
    except LifecycleError:
        if not force:
            raise
        existing = None
    if existing and existing[0] != plan_dir and not force:
        raise LifecycleError(
            f"Another unfinished plan is active: {relative_plan_path(root, existing[0])}"
        )
    write_active(plan_dir, manifest)
    return plan_dir, manifest


def _windows_pid_is_alive(numeric: int) -> bool:
    """Query the process without signalling it (os.kill semantics on Windows are
    version-dependent and can terminate the target)."""
    import ctypes
    from ctypes import wintypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)  # type: ignore[attr-defined]
    process_query_limited_information = 0x1000
    still_active = 259
    handle = kernel32.OpenProcess(process_query_limited_information, False, numeric)
    if not handle:
        error = ctypes.get_last_error()
        return error == 5  # ERROR_ACCESS_DENIED: exists but belongs to another user
    try:
        exit_code = wintypes.DWORD()
        if not kernel32.GetExitCodeProcess(handle, ctypes.byref(exit_code)):
            return False
        return exit_code.value == still_active
    finally:
        kernel32.CloseHandle(handle)


def pid_is_alive(pid: Any) -> bool:
    try:
        numeric = int(pid)
    except (TypeError, ValueError):
        return False
    if numeric <= 0:
        return False
    if os.name == "nt":
        return _windows_pid_is_alive(numeric)
    try:
        os.kill(numeric, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False

    # On Linux a terminated child remains visible to kill(pid, 0) while it is
    # a zombie waiting to be reaped. Treat that state as stopped so cancel can
    # clean lifecycle artifacts without requiring an unnecessary --force.
    proc_stat = Path(f"/proc/{numeric}/stat")
    if proc_stat.is_file():
        try:
            raw = proc_stat.read_text(encoding="utf-8", errors="replace")
        except OSError:
            raw = ""
        closing = raw.rfind(")")
        if closing >= 0:
            fields = raw[closing + 2 :].split()
            if fields and fields[0] == "Z":
                return False
    return True


def read_lease(plan_dir: Path) -> dict[str, Any] | None:
    try:
        return planctl.read_runner_lease(plan_dir)
    except planctl.PlanError as exc:
        raise LifecycleError(str(exc)) from exc


def process_start_identity(pid: int) -> str | None:
    """Use the existing process identity query; include the Linux boot identity."""
    if type(pid) is not int or pid <= 0:
        return None
    identity = jobctl.pid_identity(pid)
    if not identity:
        return None
    if os.name == "nt":
        return "nt:" + identity
    if sys.platform.startswith("linux"):
        try:
            boot = Path("/proc/sys/kernel/random/boot_id").read_text(encoding="ascii").strip()
        except OSError:
            return None
        return f"linux:{boot}:{identity}" if boot else None
    return "posix:" + identity


def lease_owner_state(lease: dict[str, Any] | None) -> str:
    """Absent/stale/owned/uncertain are distinct; uncertainty never authorizes a signal."""
    if not lease:
        return "absent"
    if lease.get("runner_absent") is True and lease.get("state") == "cancelling":
        return "stale"
    if lease.get("hostname") != socket.gethostname():
        return "uncertain"
    pid = lease.get("pid")
    if type(pid) is not int or pid <= 0:
        return "uncertain"
    if not pid_is_alive(pid):
        return "stale"
    recorded = lease.get("process_start")
    observed = process_start_identity(pid)
    if not isinstance(recorded, str) or not recorded or not observed:
        return "uncertain"
    return "owned" if observed == recorded else "stale"


def lease_is_live(lease: dict[str, Any] | None) -> bool:
    # Compatibility predicate used by the watchdog: true also means that
    # liveness is uncertain and launching another runner would be unsafe.
    return bool(lease and (lease.get("state") == "cancelling"
                or lease_owner_state(lease) in {"owned", "uncertain"}))


def acquire_lease(plan_arg: str | Path, *, force: bool = False) -> dict[str, Any]:
    plan_dir, manifest = planctl.load_plan(plan_arg)
    with planctl.plan_writer_lock(plan_dir):
        _, manifest = planctl.load_plan(plan_dir)
        existing = read_lease(plan_dir)
        if existing and existing.get("plan_id") != manifest["plan_id"]:
            raise LifecycleError("Runner lease belongs to a different plan")
        if lease_is_live(existing):
            raise LifecycleError(
                f"Plan {manifest['plan_id']} is already running or ownership is uncertain "
                f"(host={existing.get('hostname')}, pid={existing.get('pid')}); "
                "force cannot steal a live, uncertain or cancelling lease"
            )
        identity = process_start_identity(os.getpid())
        if not identity:
            raise LifecycleError("Cannot establish the runner process-start identity")
        generation = secrets.token_hex(16)
        token = {
            "schema_version": RUNNER_LEASE_SCHEMA_VERSION,
            "plan_id": manifest["plan_id"],
            "pid": os.getpid(),
            "hostname": socket.gethostname(),
            "process_start": identity,
            "nonce": generation,
            "generation": generation,
            "state": "owned",
            "created_at": utc_now(),
        }
        # The same writer lock fences manifest commits and lease replacement.
        # Atomic replacement avoids an unowned gap and torn lease payloads.
        planctl.atomic_write_json(lease_path(plan_dir), token)
        return token


def release_lease(plan_arg: str | Path, token: dict[str, Any] | None) -> bool:
    plan_dir = Path(plan_arg).expanduser().resolve()
    if token is None or not plan_dir.is_dir():
        return False
    if read_lease(plan_dir) != token:
        return False
    with planctl.plan_writer_lock(plan_dir):
        if read_lease(plan_dir) != token:
            return False
        unlink_if_present(lease_path(plan_dir))
        return True


@contextlib.contextmanager
def runner_lease(plan_arg: str | Path, *, force: bool = False) -> Iterator[dict[str, Any]]:
    plan_dir, _ = planctl.load_plan(plan_arg)
    token = acquire_lease(plan_dir, force=force)
    try:
        with planctl.bind_runner_lease(plan_dir, token):
            yield token
    finally:
        release_lease(plan_dir, token)

def recover_interrupted_tasks(plan_arg: str | Path, *, allow_live_lease: bool = False) -> int:
    plan_dir, _ = planctl.load_plan(plan_arg)
    with planctl.plan_writer_lock(plan_dir):
        plan_dir, manifest = planctl.load_plan(plan_dir)
        lease = read_lease(plan_dir)
        if lease_is_live(lease):
            if not allow_live_lease or planctl.bound_runner_lease(plan_dir) is None:
                raise LifecycleError("Cannot recover while another runner is live or ownership is uncertain")
            planctl.assert_runner_lease(plan_dir, require_owned_if_present=True)
        recovered = 0
        recovered_subtasks: list[dict[str, str]] = []
        uncertain_tasks: list[str] = []
        reason = (
            "Previous execution ended after task claim; external effects may have occurred "
            "without a saved result. Reconcile before replay."
        )
        for task in manifest.get("tasks", []):
            if task.get("status") != "in_progress":
                continue
            for subtask_id in planctl.recover_in_progress_subtasks(task, reason):
                recovered_subtasks.append(
                    {"task_id": str(task.get("id")), "subtask_id": subtask_id}
                )
            task["status"] = "pending"
            task["last_error"] = reason
            task["execution_uncertainty"] = {
                "status": "uncertain",
                "detected_at": planctl.now_utc(),
                "reason": reason,
                "task_id": str(task.get("id")),
                "attempt": int(task.get("attempts", 0) or 0),
            }
            task.setdefault("history", []).append(
                {
                    "at": planctl.now_utc(),
                    "event": "recovered_after_interruption",
                    "execution_uncertain": True,
                    "reconciliation_required": True,
                }
            )
            uncertain_tasks.append(str(task.get("id")))
            recovered += 1
        if recovered:
            planctl.append_event(
                manifest,
                "execution_recovered",
                recovered_tasks=recovered,
                recovered_subtasks=recovered_subtasks,
                uncertain_tasks=uncertain_tasks,
                technical_failures_added=0,
            )
            planctl.save_manifest(plan_dir, manifest)
        return recovered


def status_payload(repo_root: str | Path = ".", work_root: str = DEFAULT_WORK_ROOT) -> dict[str, Any]:
    root = resolve_repo_root(repo_root)
    active = discover_active(root, work_root)
    if not active:
        return {
            "status": "idle",
            "repo_root": str(root),
            "active": False,
            "action": "create_request",
        }
    plan_dir, manifest = active
    lease = read_lease(plan_dir)
    live = lease_is_live(lease)
    uncertain_tasks: list[str] = []
    for task in manifest.get("tasks", []):
        try:
            planctl.assert_execution_reconciliation_current(manifest, task)
        except planctl.PlanError:
            uncertain_tasks.append(str(task.get("id")))
            continue
        if planctl.execution_outcome_uncertain(task):
            uncertain_tasks.append(str(task.get("id")))
    return {
        "status": "running" if live else str(manifest.get("state", "planned")),
        "repo_root": str(root),
        "active": True,
        "action": "already_running" if live else "resume",
        "plan_id": manifest.get("plan_id"),
        "plan": str(plan_dir),
        "plan_relative": relative_plan_path(root, plan_dir),
        "summary_status": manifest.get("summary_status"),
        "tasks": task_counts(manifest),
        "uncertain_tasks": uncertain_tasks,
        "reconciliation_required": bool(uncertain_tasks and not live),
        "runner": lease if live else None,
    }


def _terminate_owned_runner(lease: dict[str, Any], *, force: bool) -> None:
    """Signal only a stable process reference after checking its creation identity."""
    pid = lease["pid"]
    if os.name == "nt":
        import ctypes
        from ctypes import wintypes
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        kernel.OpenProcess.restype = wintypes.HANDLE
        kernel.GetProcessTimes.argtypes = [wintypes.HANDLE, *([ctypes.POINTER(wintypes.FILETIME)] * 4)]
        kernel.CloseHandle.argtypes = [wintypes.HANDLE]
        kernel.TerminateProcess.argtypes = [wintypes.HANDLE, wintypes.UINT]
        kernel.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
        kernel.WaitForSingleObject.restype = wintypes.DWORD
        handle = kernel.OpenProcess(0x1000 | 0x00100000 | 0x0001, False, pid)
        if not handle:
            if lease_owner_state(lease) == "stale":
                return
            raise LifecycleError("Cannot open an owned Windows runner process handle")
        try:
            times = [wintypes.FILETIME() for _ in range(4)]
            if not kernel.GetProcessTimes(handle, *[ctypes.byref(item) for item in times]):
                raise LifecycleError("Cannot verify Windows runner creation identity")
            identity = "nt:" + str((times[0].dwHighDateTime << 32) | times[0].dwLowDateTime)
            if identity != lease.get("process_start"):
                return
            if kernel.WaitForSingleObject(handle, 0) == 0:
                return
            if not kernel.TerminateProcess(handle, 1) and kernel.WaitForSingleObject(handle, 0) != 0:
                raise LifecycleError("Could not terminate the owned Windows runner")
            if kernel.WaitForSingleObject(handle, 7000) != 0:
                raise LifecycleError("Owned Windows runner has not stopped; preserving workspace")
        finally:
            kernel.CloseHandle(handle)
        return

    # A PID check followed by os.kill still has a PID-reuse race. On a host
    # without a stable process signalling handle, refuse rather than guess.
    if not (hasattr(os, "pidfd_open") and hasattr(signal, "pidfd_send_signal")):
        raise LifecycleError("Safe process-handle signalling unavailable; stop the verified runner externally")
    try:
        fd = os.pidfd_open(pid)
    except ProcessLookupError:
        return
    except OSError as exc:
        raise LifecycleError("Cannot acquire a stable runner process handle") from exc
    try:
        state = lease_owner_state(lease)
        if state == "stale":
            return
        if state != "owned":
            raise LifecycleError("Cannot verify runner process-start identity")
        poller = select.poll()
        poller.register(fd, select.POLLIN)
        if poller.poll(0):
            return
        try:
            signal.pidfd_send_signal(fd, signal.SIGTERM)
        except ProcessLookupError:
            return
        if poller.poll(7000):
            return
        if not force:
            raise LifecycleError("Owned runner did not stop; retry with --force or stop it externally")
        try:
            signal.pidfd_send_signal(fd, signal.SIGKILL)
        except ProcessLookupError:
            return
        if not poller.poll(3000):
            raise LifecycleError("Owned runner has not stopped; preserving workspace")
    finally:
        os.close(fd)


def _process_started_at_epoch(pid: int) -> float | None:
    """Best-effort Linux process start time, used only to reject reused legacy PIDs."""
    if not sys.platform.startswith("linux") or type(pid) is not int or pid <= 0:
        return None
    try:
        raw = Path(f"/proc/{pid}/stat").read_text(encoding="ascii")
        fields = raw[raw.rfind(")") + 2 :].split()
        start_ticks = int(fields[19])
        boot_line = next(
            line for line in Path("/proc/stat").read_text(encoding="ascii").splitlines()
            if line.startswith("btime ")
        )
        boot_epoch = int(boot_line.split()[1])
        ticks_per_second = int(os.sysconf("SC_CLK_TCK"))
        if ticks_per_second <= 0:
            return None
        return boot_epoch + start_ticks / ticks_per_second
    except (OSError, ValueError, IndexError, StopIteration, AttributeError):
        return None


def _open_verified_legacy_child_pidfd(lease: dict[str, Any]) -> int:
    """Open a stable handle only for a direct child that predates the legacy lease."""
    pid = lease.get("pid")
    if not (
        sys.platform.startswith("linux")
        and hasattr(os, "pidfd_open")
        and hasattr(os, "waitid")
        and hasattr(os, "P_PID")
        and hasattr(os, "WEXITED")
        and hasattr(os, "WNOHANG")
        and hasattr(os, "WNOWAIT")
        and hasattr(signal, "pidfd_send_signal")
        and type(pid) is int
        and pid > 0
        and lease.get("hostname") == socket.gethostname()
    ):
        raise LifecycleError(
            "Legacy PID-only runner ownership is uncertain; verify and stop it externally"
        )
    created_at = lease.get("created_at")
    if not isinstance(created_at, str) or not created_at.strip():
        raise LifecycleError("Legacy runner lease has no creation time; ownership cannot be reconciled")
    try:
        lease_epoch = dt.datetime.fromisoformat(created_at.replace("Z", "+00:00")).timestamp()
    except (TypeError, ValueError, OverflowError) as exc:
        raise LifecycleError("Legacy runner lease creation time is invalid") from exc
    started_before_open = _process_started_at_epoch(pid)
    if started_before_open is None or started_before_open > lease_epoch + 0.05:
        raise LifecycleError("Legacy PID may have been reused since its lease was written")
    try:
        fd = os.pidfd_open(pid)
    except OSError as exc:
        raise LifecycleError("Cannot acquire a stable handle for the legacy runner") from exc
    try:
        # Recheck the process start identity after opening the pidfd. If the old
        # process exited and the PID was reused between these reads, fail closed.
        started_after_open = _process_started_at_epoch(pid)
        if started_after_open is None or started_after_open != started_before_open:
            raise LifecycleError("Legacy PID changed while acquiring its stable process handle")
        # P_PID confirms direct-child ownership without reaping. The pidfd remains
        # the only handle used for signalling, so an exit/reuse after this check is safe.
        os.waitid(os.P_PID, pid, os.WEXITED | os.WNOHANG | os.WNOWAIT)
    except ChildProcessError as exc:
        os.close(fd)
        raise LifecycleError(
            "Legacy PID-only lease does not identify an unreaped child of this controller"
        ) from exc
    except OSError as exc:
        os.close(fd)
        raise LifecycleError("Cannot verify legacy runner child ownership through waitid") from exc
    except BaseException:
        os.close(fd)
        raise
    return fd


def _terminate_verified_legacy_child(pidfd: int, *, force: bool) -> None:
    """Stop a verified child through the already-open pidfd; never signal by PID."""
    try:
        poller = select.poll()
        poller.register(pidfd, select.POLLIN)
        if poller.poll(0):
            return
        try:
            signal.pidfd_send_signal(pidfd, signal.SIGTERM)
        except ProcessLookupError:
            return
        if poller.poll(7000):
            return
        if not force:
            raise LifecycleError(
                "Verified legacy child did not stop; retry with --force or stop it externally"
            )
        try:
            signal.pidfd_send_signal(pidfd, signal.SIGKILL)
        except ProcessLookupError:
            return
        if not poller.poll(3000):
            raise LifecycleError("Verified legacy child has not stopped; preserving workspace")
    finally:
        os.close(pidfd)


def terminate_live_runner(plan_dir: Path, *, force: bool, retain_lease: bool = False) -> dict[str, Any] | None:
    plan_dir, manifest = planctl.load_plan(plan_dir)
    with planctl.plan_writer_lock(plan_dir):
        lease = read_lease(plan_dir)
        if lease and lease.get("plan_id") != manifest["plan_id"]:
            raise LifecycleError("Runner lease belongs to a different plan")
        state = lease_owner_state(lease)
        legacy_child_fd = None
        if state == "uncertain":
            legacy_child = bool(
                lease
                and not lease.get("process_start")
                and lease.get("hostname") == socket.gethostname()
            )
            if not legacy_child:
                raise LifecycleError("Runner ownership is uncertain; verify it has stopped before cancellation")
            # The only safe compatibility path for a legacy PID-only lease is a
            # direct child whose process start predates the lease and whose child
            # ownership is verified with waitid(P_PID, WNOWAIT) after opening a stable pidfd.
            legacy_child_fd = _open_verified_legacy_child_pidfd(lease)
        if state == "owned" and lease.get("pid") == os.getpid():
            raise LifecycleError("Refusing to cancel the lifecycle process itself")
        # Revocation is published before a signal. A cancelled runner cannot
        # commit even if it handles SIGTERM or another writer refreshed state.
        marker = dict(lease) if lease else {
            "schema_version": RUNNER_LEASE_SCHEMA_VERSION,
            "plan_id": manifest["plan_id"],
            "runner_absent": True,
            "nonce": secrets.token_hex(16),
        }
        marker["state"] = "cancelling"
        try:
            planctl.atomic_write_json(lease_path(plan_dir), marker)
            if state == "owned":
                _terminate_owned_runner(lease, force=force)
                if lease_owner_state(lease) not in {"stale", "absent"}:
                    raise LifecycleError("Runner stop cannot be established; preserving workspace")
            elif legacy_child_fd is not None:
                fd, legacy_child_fd = legacy_child_fd, None
                _terminate_verified_legacy_child(fd, force=force)
                marker["runner_absent"] = True
                marker["legacy_child_pidfd_verified"] = True
                planctl.atomic_write_json(lease_path(plan_dir), marker)
        finally:
            if legacy_child_fd is not None:
                os.close(legacy_child_fd)
        if not retain_lease:
            unlink_if_present(lease_path(plan_dir))
        return lease

def stop_plan_jobs(plan_dir: Path) -> list[str]:
    """Cancellation stops known live jobs before deleting their ownership evidence."""
    jobs = plan_dir / "jobs"
    if jobs.is_symlink() or getattr(jobs, "is_junction", lambda: False)():
        raise LifecycleError("Refusing cancellation through a symlink job workspace")
    if not jobs.exists():
        return []
    if not jobs.is_dir():
        raise LifecycleError("Refusing cancellation of an invalid job workspace")
    stopped = []
    for directory in sorted(jobs.iterdir(), key=lambda item: item.name):
        if directory.is_symlink() or getattr(directory, "is_junction", lambda: False)() or not directory.is_dir():
            raise LifecycleError("Refusing cancellation with unknown job workspace ownership")
        try:
            identifier = jobctl.safe_id(directory.name)
            record = jobctl.status_job(plan_dir, identifier)
            if record.get("status") in jobctl.ACTIVE:
                record = jobctl.stop_job(plan_dir, identifier)
                stopped.append(identifier)
            if record.get("status") in jobctl.ACTIVE:
                raise LifecycleError(f"Job {identifier} is still running; its evidence was preserved")
            if record.get("state") == "lost" or record.get("reason") == "supervisor_lost":
                raise LifecycleError(f"Job {identifier} ownership is unknown; its evidence was preserved")
            if record.get("reason") == "supervisor_start_failed" and record.get("pid"):
                raise LifecycleError(f"Job {identifier} startup ownership is unknown; its evidence was preserved")
        except (jobctl.JobError, OSError) as exc:
            raise LifecycleError("Cannot stop tracked jobs safely; their evidence was preserved") from exc
    return stopped


def remove_plan_workspace(plan_arg: str | Path) -> dict[str, Any]:
    plan_dir, manifest = planctl.load_plan(plan_arg)
    with planctl.plan_writer_lock(plan_dir):
        plan_dir, manifest = planctl.load_plan(plan_dir)
        lease = read_lease(plan_dir)
        if lease and (lease.get("plan_id") != manifest["plan_id"]
                      or lease_owner_state(lease) in {"owned", "uncertain"}):
            raise LifecycleError("Refusing to remove a live or unowned runner workspace")
        plan_id = str(manifest.get("plan_id"))
        root = Path(manifest["repo_root"]).resolve()
        work_root = str(manifest.get("work_root", DEFAULT_WORK_ROOT))
        stopped_jobs = stop_plan_jobs(plan_dir)
        clear_active(plan_dir)
        shutil.rmtree(plan_dir)
        directory = work_directory(root, work_root)
        parent_removed = False
        try:
            directory.rmdir()
            parent_removed = True
        except OSError:
            pass
        if parent_removed:
            planctl.remove_git_exclude_entry(manifest.get("git_exclude"))
        return {"plan_id": plan_id, "plan": str(plan_dir), "jobs_stopped": stopped_jobs}

def all_recognized_plans(repo_root: Path, work_root: str) -> list[tuple[Path, dict[str, Any]]]:
    directory = work_directory(repo_root, work_root)
    if not directory.is_dir() or directory.is_symlink():
        return []
    result: list[tuple[Path, dict[str, Any]]] = []
    for child in sorted(directory.iterdir(), key=lambda item: item.name):
        if not child.is_dir() or child.is_symlink() or child.name == "intake":
            continue
        loaded = load_plan_candidate(child, repo_root)
        if loaded:
            result.append(loaded)
    return result


def remove_intake(repo_root: Path, work_root: str) -> bool:
    intake = work_directory(repo_root, work_root) / "intake"
    if not intake.exists():
        return False
    if intake.is_symlink() or not intake.is_dir():
        raise LifecycleError(f"Refusing to remove invalid intake path: {intake}")
    shutil.rmtree(intake)
    return True


def cancel_workspace(repo_root: str | Path = ".", work_root: str = DEFAULT_WORK_ROOT,
                     *, all_plans: bool = False, force: bool = False) -> dict[str, Any]:
    root = resolve_repo_root(repo_root)
    selected: list[tuple[Path, dict[str, Any]]]
    if all_plans:
        selected = all_recognized_plans(root, work_root)
    else:
        active = discover_active(root, work_root)
        selected = [active] if active else []
    removed: list[dict[str, Any]] = []
    for plan_dir, _ in selected:
        # Keep the lease revocation and workspace removal in one writer
        # critical section, including stop-before-delete for registered jobs.
        with planctl.plan_writer_lock(plan_dir):
            terminate_live_runner(plan_dir, force=force, retain_lease=True)
            removed.append(remove_plan_workspace(plan_dir))
    pointer_removed = clear_active(repo_root=root, work_root=work_root)
    intake_removed = remove_intake(root, work_root)
    directory = work_directory(root, work_root)
    try:
        directory.rmdir()
    except OSError:
        pass
    return {
        "status": "cancelled" if removed or pointer_removed or intake_removed else "idle",
        "repo_root": str(root),
        "plans_removed": removed,
        "active_pointer_removed": pointer_removed,
        "intake_removed": intake_removed,
        "implementation_changes_preserved": True,
    }


def resume_workspace(args: argparse.Namespace) -> int:
    root = resolve_repo_root(args.repo_root)
    active = discover_active(root, args.work_root)
    if not active:
        payload = {
            "status": "idle",
            "action": "create_request",
            "message": "No unfinished plan is active in this workspace.",
        }
        print(json.dumps(payload, ensure_ascii=False, indent=2) if args.json else payload["message"])
        return 3
    plan_dir, _ = active
    # The concise runner owns the adaptive routing, concise prompt, and
    # shared-pattern hooks; the raw run_isolated.py is only its base module.
    command = [sys.executable, str(SCRIPT_DIR / "run_concise.py"), "--plan", str(plan_dir)]
    if args.provider:
        command.extend(["--provider", args.provider])
    if args.once:
        command.append("--once")
    if args.no_wait:
        command.append("--no-wait")
    if args.no_cleanup:
        command.append("--no-cleanup")
    completed = subprocess.run(command, cwd=root)
    return int(completed.returncode)


def emit(payload: dict[str, Any], as_json: bool) -> None:
    if as_json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return
    if payload.get("active"):
        tasks = payload.get("tasks", {})
        print(
            f"Active plan {payload.get('plan_id')} ({payload.get('status')}): "
            f"{tasks.get('completed', 0)} completed, {tasks.get('pending', 0)} pending, "
            f"{tasks.get('in_progress', 0)} in progress, {tasks.get('blocked', 0)} blocked"
        )
        print(payload.get("plan"))
    elif payload.get("status") == "idle":
        print("No unfinished implementation is active; create a new request.")
    else:
        print(json.dumps(payload, ensure_ascii=False, indent=2))


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    def common(item: argparse.ArgumentParser) -> None:
        item.add_argument("--repo-root", default=".")
        item.add_argument("--work-root", default=DEFAULT_WORK_ROOT)
        item.add_argument("--json", action="store_true")

    current = sub.add_parser("current", help="Show or repair the active implementation pointer")
    common(current)

    activate = sub.add_parser("activate", help="Mark a validated plan as the active implementation")
    activate.add_argument("--plan", required=True)
    activate.add_argument("--force", action="store_true")
    activate.add_argument("--json", action="store_true")

    recover = sub.add_parser("recover", help="Return interrupted in-progress tasks to pending")
    recover.add_argument("--plan", required=True)
    recover.add_argument("--json", action="store_true")

    deactivate = sub.add_parser("deactivate", help="Clear the active pointer for a finished plan")
    deactivate.add_argument("--plan", required=True)
    deactivate.add_argument("--json", action="store_true")

    resume = sub.add_parser("resume", help="Resume the active implementation with the strict runner")
    common(resume)
    resume.add_argument(
        "--provider",
        choices=sorted(planctl.VALID_PROVIDERS - {"auto"}),
    )
    resume.add_argument("--once", action="store_true")
    resume.add_argument("--no-wait", action="store_true")
    resume.add_argument("--no-cleanup", action="store_true")

    cancel = sub.add_parser("cancel", help="Cancel the active implementation and remove its plan state")
    common(cancel)
    cancel.add_argument("--all", action="store_true", dest="all_plans")
    cancel.add_argument("--force", action="store_true")

    reset = sub.add_parser("reset", help="Remove every recognized plan-and-execute workspace artifact")
    common(reset)
    reset.add_argument("--force", action="store_true")

    return parser


def main() -> int:
    args = build_parser().parse_args()
    try:
        if args.command == "current":
            emit(status_payload(args.repo_root, args.work_root), args.json)
            return 0
        if args.command == "activate":
            plan_dir, manifest = activate_plan(args.plan, force=args.force)
            emit({
                "status": "active",
                "active": True,
                "plan": str(plan_dir),
                "plan_id": manifest["plan_id"],
                "tasks": task_counts(manifest),
            }, args.json)
            return 0
        if args.command == "recover":
            recovered = recover_interrupted_tasks(args.plan)
            emit({"status": "recovered", "recovered_tasks": recovered}, args.json)
            return 0
        if args.command == "deactivate":
            removed = clear_active(args.plan)
            emit({"status": "deactivated", "active_pointer_removed": removed}, args.json)
            return 0
        if args.command == "resume":
            return resume_workspace(args)
        if args.command == "cancel":
            payload = cancel_workspace(
                args.repo_root,
                args.work_root,
                all_plans=args.all_plans,
                force=args.force,
            )
            emit(payload, args.json)
            return 0
        if args.command == "reset":
            payload = cancel_workspace(
                args.repo_root,
                args.work_root,
                all_plans=True,
                force=args.force,
            )
            emit(payload, args.json)
            return 0
        raise LifecycleError(f"Unknown command: {args.command}")
    except (LifecycleError, planctl.PlanError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
