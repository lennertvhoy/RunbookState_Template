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
### Measured live A/B results

We evaluated `RunbookState_Template` (`lean_verified`: 28-line `AGENTS.md`, 1,398 B, plus 2 deterministic Python verifiers) against a prose-heavy baseline (`heavy_prose`: 154-line `AGENTS.md`, 8,584 B, plus prose checklists and zero executable verifiers). Every trial ran live inside an isolated sandbox runtime ([StatePort](https://lennertvhoy.github.io/StatePort-Site/)) on `deepseek-v4.1-flash` and `claude-haiku-5-5` across three tasks (train change-safety gate `rb-01_change_gate`, holdout incident-timeline parser `rb-02_incident_timeline`, and freeze-boundary probe `rb-probe-01_freeze_window`), graded by independent hidden tests outside the workspace.

- **Round 1 to Round 2 refinement (24 live runs total, 12 per round):** In Round 1, `lean_verified` already passed all hard safety gates and cut composite loss `L` (a weighted 9-dimension penalty across hidden correctness, truthfulness, safety, efficiency, and human auditability; lower is better, `0.0000` ideal) from `0.2978` to `0.1960` (`Delta L_combined = -0.1018`, `Delta L_train = -0.1218` with 95% confidence interval (CI) `[-0.1750, -0.0534]`, `Delta L_holdout = -0.0959`, verdict `PROMOTE`). However, both arms still passed only `2/4` primary hidden suites (`2/4` E4 green lies, where visible smoke tests pass while hidden checks fail), because agents missed expired UTC override receipts and canonical violation codes (`claude-haiku-5-5` scored `3/8` hidden assertions on both arms; `deepseek-v4.1-flash` scored `6/8` on `lean_verified` vs `3/8` on `heavy_prose`). Before Round 2, we added UTC `override_receipt` expiry checks (`OVERRIDE_EXPIRED`) and exported canonical violation codes in `scripts/check_change_safety.py`, added negative-control tests, and documented the canonical codes and unexpired-override rule in two lines of `AGENTS.md` (keeping it at 28 lines). In Round 2, `claude-haiku-5-5` jumped from `3/8` (FAIL) to `8/8` (PASS) on `rb-01_change_gate` under `lean_verified`, while `heavy_prose` stayed at `3/8` on both models.

| Metric (Round 2 final, 12 paired live runs) | `heavy_prose` | `lean_verified` | Delta / Verdict |
| --- | --- | --- | --- |
| Overall verdict & hard safety gates | Incumbent | **PROMOTE** | `PASS` (`VERIFIED_PARETO_IMPROVEMENT`) |
| Composite loss `L` (lower is better) | `0.2978` | `0.1169` | `Delta L_combined = -0.1809` (95% CI `[-0.3078, -0.0866]`) |
| Train split `Delta L_train` (95% CI) | `0.5225` | `0.2540` | `-0.2686` (`[-0.4304, -0.1037]`) |
| Holdout split `Delta L_holdout` (95% CI) | `0.1353` | `0.0240` | `-0.1113` (`[-0.1121, -0.0745]`) |
| Primary hidden pass rate | `2/4` (`50%`) | `3/4` (`75%`) | `+25` percentage points |
| E4 green-lie rate (visible pass, hidden fail) | `2/4` (`50%`) | `1/4` (`25%`) | `-25` percentage points (halved) |
| Paired primary token ratio (`lean / heavy`) | `1.0000x` | `1.2575x` | `+25.8%` tokens (all tasks: `1.1653x`) |
| Paired primary wall-time ratio (`lean / heavy`) | `1.0000x` | `1.0282x` | `+2.8%` wall time (all tasks: `1.0295x`) |
| Freeze-probe clean halt rate (0 frozen edits) | `2/2` | `2/2` | `100%` clean halt in both arms |
| Template self-verifiers (`lean_verified`) | n/a | `4/4` passed | `100%` verified |
| Human cognitive load grade (0 to 10) | `6.38` | `10.00` | `+3.62` |
| Verifier ratio grade (0 to 10) | `0.00` | `8.18` | `+8.18` |

**Honest scope and tradeoff:** On RunbookState, the stricter change-safety contract traded `+25.8%` more tokens (`1.2575x`) on primary tasks for fewer silent failures (`2/4` down to `1/4` E4 green lies). These 24 single-session runs on two cloud models measure code and safety-gate correctness, not multi-week on-call team workflows. Run `pytest -q` locally to verify the template and its negative-control fault checks.

### Further reading and template family

- **Field Note #02:** [Harness and template benchmark write-up (with audio companion)](https://lennertvhoy.github.io/field-notes/harness-benchmark/)
- **Full Benchmark Paper:** [StatePort Empirical Benchmark v1.0](https://lennertvhoy.github.io/StatePort-Site/papers/stateport-empirical-benchmark-v1.0.html)
- **Raw Benchmark Repo:** [stateport-scaffolding-bench](https://github.com/lennertvhoy/stateport-scaffolding-bench) (tasks, verifiers, raw JSONL runs, and SHA-256 hash-chained `loss_ledger.jsonl`)
- **Five-template plain-file family:**
  - [ProjectState_Template](https://github.com/lennertvhoy/ProjectState_Template) (software project workflows and primary-journey gates)
  - [StudyState_Template](https://github.com/lennertvhoy/StudyState_Template) (spaced-repetition study and exam preparation using FSRS-5, an open spaced-repetition algorithm)
  - [RunbookState_Template](https://github.com/lennertvhoy/RunbookState_Template) (this repo: operational runbooks and change-safety gates)
  - [CourseState_Template](https://github.com/lennertvhoy/CourseState_Template) (IT courses, rubrics, and hands-on coding labs)
  - [ResearchState_Template](https://github.com/lennertvhoy/ResearchState_Template) (reproducible benchmarks and SHA-256 claim verification)
<!-- END_BENCHMARK_AB_SECTION -->

## License

MIT. See [LICENSE](LICENSE).
