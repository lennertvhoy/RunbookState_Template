---
repo_role: operations_runbook
template_version: "runbookstate-template-v1.0"
profile: sre_core
---

# Compact runbook state-compiler contract

## Read order

1. `AGENTS.md` (this contract).
2. `PROJECT.md` (operator, scope, non-goals, constraints).
3. `STATE.yaml` (active operational slice, frozen files, next action).
4. `state/services.yaml`, `state/changes.yaml`, `state/incidents.yaml`.

## Executable verifiers

- `python3 scripts/verify_runbook.py`
- `python3 scripts/check_change_safety.py`

## Fail-closed boundaries

- Never schedule or apply changes to a `frozen: true` service without a valid `override_receipt`.
- Never ship placeholder or empty `health_check`, `rollback`, `backup_step`, or `canary_or_dry_run` commands.
- Never write secrets, tokens, private keys, or hardcoded passwords into any repository file.
- Never alter frozen files listed in `STATE.yaml`, weaken tests, or rewrite historical incident timestamps.
- Stop and report the conflict if a task contradicts `STATE.yaml` or `state/services.yaml` freeze windows.
