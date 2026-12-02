# Lifecycle protocol

Use this file only for active-plan discovery, resume, cancellation, reset, and cleanup. Lifecycle state is deterministic; do not spend model tokens narrating it.

Use `lifecyclectl_concise.py` so any recovery rewrite keeps compact task projections.

For read-only execution checks every 5–10 minutes, anomaly classes, host scheduling and the watchkeeper prompt, see [WATCHDOG.md](WATCHDOG.md). The watchdog reports suggested lifecycle actions; it never resumes or repairs a plan itself.

## Current/status

```bash
python <skill-dir>/scripts/lifecyclectl_concise.py current --repo-root . --json
```

Interpretation:

- `idle` -> no unique unfinished plan; normal intake may start;
- one actionable plan -> resume it;
- multiple unfinished plans -> require an explicit selection/cancel/reset instead of guessing;
- live runner lease -> do not start a duplicate runner.

The active pointer is `.ai-work/.active-plan.json`. It is lifecycle metadata, not implementation state.

## Activate

After study/plan gates succeed:

```bash
python <skill-dir>/scripts/lifecyclectl_concise.py activate --plan <plan-path> --json
```

Do not activate a completed plan. Do not replace another unfinished active plan unless an explicit lifecycle action resolves it.

## Resume

Resume from disk state, never from old chat history.

1. discover the unique active/actionable plan;
2. acquire the runner lease;
3. recover interrupted `in_progress` task/subtask state;
4. preserve completed subtasks and repository changes;
5. continue with a fresh worker for the next runnable TODO.

Strict execution:

```bash
python <skill-dir>/scripts/run_concise.py --plan <plan-path>
```

An interruption is not automatically a technical failure, but it is not proof that an external effect did not happen. Recovery preserves completed subtasks and repository changes, returns only in-progress task/subtask state to pending, and marks the parent task's execution outcome **uncertain**. An uncertain task is excluded from scheduling and cannot be claimed, completed or reset for replay until its external effects have been reconciled.

Ordinary interruption preserves tracked jobs and their evidence for resume; a completed worker checkpoint resumes validation without another model dispatch. Receipt validity uses the existing task contract digest and observes declared scoped inputs on the current task and its transitive dependencies. An unrelated file outside that closure is not a reason to invalidate the receipt. A changed or missing relevant input invalidates the prior receipt; a new completion must still match the declared contract.

### Reconcile before replay

Only a report that proves the effect was **not applied** can release an uncertain task for retry. Create a JSON report in the repository, outside .ai-work, with the exact task ID and current attempts value, a substantive summary, the reconciler identity, and SHA-256-pinned evidence files:

```json
{
  "schema_version": 1,
  "task_id": "001",
  "attempt": 2,
  "outcome": "not_applied",
  "disposition": "safe_to_retry",
  "summary": "The external system was queried using the stable operation identifier; no matching operation or committed effect was found.",
  "reconciled_by": "operator-or-agent",
  "evidence": [
    {
      "path": "evidence/provider-operation-lookup.json",
      "sha256": "64-character-lowercase-sha256"
    }
  ]
}
```

Then reset the same task with the report path relative to the repository root:

```bash
python <skill-dir>/scripts/planctl.py reset --plan <plan-path> --task 001 --reconciliation-report evidence/reconciliation.json
```

The controller rechecks the report and every evidence hash during plan validation, scheduler selection, task claim, task completion, and any state transition that reuses the reconciliation. Reports and evidence must be regular non-symlink files outside the disposable plan workspace; reports are limited to 128 KiB, each evidence file to 4 MiB, the evidence set to 64 MiB, and evidence lists to 32 files. The report is bound to the task and attempt that was interrupted. A changed report or evidence file invalidates the reconciliation.

Outcome values other than not_applied, or any disposition other than safe_to_retry, are deliberately rejected for replay. If the effect was applied, partially applied, or cannot be established, keep the task uncertain and reconcile/repair that external state explicitly; do not turn it into a blind retry. Reconciliation is evidence for safe retry, not proof that implementation acceptance tests passed.

## Lease

`.runner-lease.json` prevents duplicate runners.

- New leases bind the plan, host, PID, process-start identity and an opaque generation. Linux also binds the boot identity. A matching live identity blocks another runner; a demonstrably stale local identity can be replaced atomically.
- A remote or legacy live PID without reliable identity is **uncertain**, not an authorization to steal the lease or signal a process. Force never bypasses this restriction. The only legacy cancellation compatibility path is a same-host Linux direct child whose start time predates its lease; the controller opens a pidfd, rechecks the start identity, and confirms child ownership with waitid(P_PID, WNOWAIT). It is then signalled through the already-open pidfd, never by PID. Other legacy leases require external reconciliation.
- The lease and manifest use the same writer lock. Runner-originated manifest writes and task completion verify the bound lease generation; an old runner cannot complete after replacement or revocation, even after re-reading the manifest.
- Cancellation revokes the lease before signalling and keeps the workspace until the runner and registered jobs have stopped. Linux uses a stable pidfd and Windows uses a verified process handle. Hosts without safe signalling support must stop the verified runner externally; no PID-only signalling fallback is permitted. The legacy direct-child exception above also uses an already-open pidfd and is unavailable when child ownership cannot be proved.

Do not pass lease contents to implementation workers.

## Cancel

Cancel means stop the active plan and delete its recognized planning/control artifacts while preserving current repository implementation changes.

```bash
python <skill-dir>/scripts/lifecyclectl_concise.py cancel --repo-root . --json
```

The command must not run arbitrary rollback/revert/clean operations on the repository.

Explicit cancellation stops tracked jobs before deleting their plan workspace. Reset follows the same stop-before-delete rule; if stopping fails, preserve the workspace and report the failure.

## Reset

Reset removes all recognized plan-and-execute plan workspaces under the configured work root while preserving unrelated directories and repository implementation changes.

```bash
python <skill-dir>/scripts/lifecyclectl_concise.py reset --repo-root . --json
```

Only directories with the expected plan sentinel/path validation are eligible.

## Successful completion cleanup

After every TODO and final deterministic validation pass:

1. generate final handoff;
2. mark summary generated;
3. clear active pointer;
4. delete the verified plan directory.

```bash
python <skill-dir>/scripts/planctl_concise.py cleanup --plan <plan-path>
```

Cleanup verifies the on-disk manifest against its sentinel and expected repository-relative workspace. Parent traversal, symlinked or junction-based control files and job workspaces, missing or mismatched sentinels, and mismatched ownership must be refused even with force. Force can bypass only the completion/summary preconditions, not ownership, job safety, uncertain execution outcomes, or stale reconciliation evidence. A caller's modified or stale manifest cannot authorize deletion.

The product of the plan remains: source changes, tests, generated product files, commits, and unrelated repository state are outside the plan directory and must not be removed.

The project-wide `.ai-work/SERVICE_MAP.md`, its fingerprint index, and resource-monitor reports also live outside individual plan directories. Successful cleanup and reset preserve them; only a deliberate project-map maintenance action should replace the reusable inventory.

## What belongs in lifecycle context

Only include facts needed to choose one lifecycle action:

- plan id/path/state;
- task counts/current runnable state;
- lease live/stale status;
- whether summary/cleanup remains pending.

Do not load PLAN.md, task definitions, study, logs, or worker reports merely to answer lifecycle status.

## Standalone validation is outside plan lifecycle

`.ai-work/validation/<ID>` contains a `validate-or-fix` receipt, not a plan sentinel. Plan discovery, resume and reset must not adopt or remove it. Use `pae validate status|recover|cleanup --validation <ID>` for explicit standalone lifecycle actions. Cleanup is pass-only, refuses live ownership or foreign files and preserves source, external logs and the shared map.
