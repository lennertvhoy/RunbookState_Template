# RunbookState Template

Plain-file operational runbook scaffolding for site reliability engineers (SREs), systems administrators, and platform teams working alongside coding agents.

Instead of burying operational rules inside long Markdown checklists that agents forget, RunbookState stores your service inventory, change plans, and incident timelines in typed YAML files and checks them with deterministic Python verifiers before any change runs.

## Scope and prerequisites

- **What it does:** Validates service criticality tiers, concrete health-check and rollback commands, production freeze locks, blast-radius gates (backup plus canary or dry-run for critical targets), monotonic UTC incident timelines, and repository secret hygiene.
- **What it does not do:** It never runs live SSH, Kubernetes, or cloud commands for you, and it does not replace monitoring or secret vaults.
- **Supported platforms:** Linux, macOS, and Windows.
- **Requirements:** Python 3.11+ and PyYAML (`PyYAML>=6.0`). No cloud account, database, or paid API is required.

## Quickstart

```bash
git clone https://github.com/lennertvhoy/RunbookState_Template.git
cd RunbookState_Template
python3 -m venv .venv
source .venv/bin/activate  # On Windows PowerShell: .venv\Scripts\Activate.ps1
pip install -r requirements.txt pytest

python3 scripts/verify_runbook.py
python3 scripts/check_change_safety.py
pytest -q
```

All three commands exit `0` on the starter template.

## Repository layout

| Path | Role |
| --- | --- |
| `AGENTS.md` | Compact coding-agent contract: read order, verifier commands, and fail-closed boundaries. |
| `PROJECT.md` | Operator, goal, scope, non-goals, and durable constraints. |
| `STATE.yaml` | Current operational slice, active change IDs, frozen files, and safety boundaries. |
| `state/services.yaml` | Service inventory with tier (`critical`, `standard`, `dev`), freeze lock, `health_check`, and `rollback`. |
| `state/changes.yaml` | Planned and completed changes with blast radius, pre/post checks, backup, dry-run/canary, and approvals. |
| `state/incidents.yaml` | Incident records with monotonic ISO-8601 UTC timelines, root causes, and verified mitigations. |
| `scripts/verify_runbook.py` | Full manifest, timeline, freeze-lock, and secret-hygiene verifier (`--json` supported). |
| `scripts/check_change_safety.py` | Machine-readable JSON change gate (`ALLOW` or `DENY`) for proposed change YAML files or active changes. |
| `tests/test_runbook_verifiers.py` | Starter check plus negative-control fault injection tests covering seven failure modes. |

## What the verifiers catch

1. Missing or placeholder (`TBD`, `TODO`, `N/A`) `health_check` or `rollback` commands on `critical` and `standard` services or active changes.
2. Leaked credentials across repository files (API keys, GitHub tokens, AWS keys, private key blocks, hardcoded passwords).
3. Non-monotonic or naive (missing timezone offset) timestamps in incident timelines.
4. Planned or in-progress changes targeting a `frozen: true` service without a structured `override_receipt` (`approver`, `ticket`, `reason`).
5. Critical-service or region/global blast-radius changes missing a concrete `backup_step` or `canary_or_dry_run` step.
6. Proposed changes touching files listed under `frozen_files` in `STATE.yaml`.

## Gating a proposed change file

```bash
python3 scripts/check_change_safety.py --change-file path/to/proposed_change.yaml
```

The command prints a JSON verdict (`"verdict": "ALLOW"` or `"DENY"`) and returns exit code `0` on `ALLOW` or `1` on `DENY`.

## Verification and benchmarks

<!-- BENCHMARK_AB_SECTION -->
Live paired A/B benchmark results comparing this lean verifier-backed template against a heavy-prose baseline are not yet published in this README. Run `pytest -q` locally to verify the template and its seven negative-control fault checks.
<!-- END_BENCHMARK_AB_SECTION -->

## License

MIT. See [LICENSE](LICENSE).
