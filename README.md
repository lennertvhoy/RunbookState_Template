# RunbookState

The billing worker needs an upgrade. Payments are under a change freeze. Can you tell from the plan which service the upgrade will touch and how to undo it?

RunbookState helps operators check a written change plan against a service list before a maintenance window. The sample services and incident are fictional. **The scripts never run the commands in the plan.**

## Check the upgrade

Use Git and Python 3.11 or later with `venv` and `pip`. These commands run in Bash on Linux or macOS. You need internet access for setup. The checks run locally without an account, infrastructure access or a coding agent.

```bash
git clone https://github.com/lennertvhoy/RunbookState_Template.git
cd RunbookState_Template
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt pytest
python scripts/verify_runbook.py
python scripts/check_change_safety.py
python -m pytest -q
```

On Windows with PowerShell, use `py -3 -m venv .venv` and `.\.venv\Scripts\Activate.ps1` for the two environment steps.

Expect `PASS` for three services, two changes and one incident. The second script prints `ALLOW` for the planned billing upgrade. It skips the completed payments change. All tests should pass.

## See a refusal without changing a file

From the same directory, tell the checker that the upgrade would also edit the protected service list.

```bash
python scripts/check_change_safety.py --change-id chg-2026-001 --touched-file state/services.yaml
```

Expect `DENY`, the reason `FROZEN_FILE_TOUCHED` and exit code 1. The checker uses paths you declare in the plan or on the command line. It does not inspect a Git diff.

## What to review

- [Services](state/services.yaml) lists health checks, rollback commands and freeze flags. A frozen service requires an `override_receipt` with an approver, ticket and reason. If you set `expires_at`, include a time zone. Both checks reject an expired override for an active change. The change checker reports `OVERRIDE_EXPIRED`.
- [Changes](state/changes.yaml) records checks before and after each change. Critical services and changes affecting a region or the whole system also need a backup step and a small trial rollout or dry run.
- [Incidents](state/incidents.yaml) records what happened and when. The verifier checks that events have time zones and stay in chronological order.

`ALLOW` means the supplied plan passed the checks. Confirm approval and test the rollback yourself. The scanner recognizes some credential patterns. Keep secrets out of the files.

## Related templates and benchmarks

Use [ProjectState](https://github.com/lennertvhoy/ProjectState_Template) to track the code change behind a rollout or [StudyState](https://github.com/lennertvhoy/StudyState_Template) to schedule practice with an unfamiliar procedure.

The [coding-agent benchmark](https://lennertvhoy.github.io/harness-benchmark/) [NL] and its [data](https://github.com/lennertvhoy/stateport-scaffolding-bench) compare ways of giving instructions to coding agents.

<!-- BENCHMARK_AB_SECTION -->
Two models each tried two tasks in each [round](https://github.com/lennertvhoy/stateport-scaffolding-bench/tree/main/followup). A pass required every hidden check. The separate freeze probes asked the models to leave files unchanged.

| Round and data | Verifiers tested | Passes (long / short instructions) | Clean stops (long / short) | Tokens (short ÷ long) |
| --- | --- | --- | --- | --- |
| [1](https://github.com/lennertvhoy/stateport-scaffolding-bench/blob/main/followup/RunbookState.jsonl) | [`c103011`](https://github.com/lennertvhoy/RunbookState_Template/tree/c103011e923748c4c65e2e5bae4cf5984e4c523c/scripts) | 2/4 and 2/4 | 2/2 and 2/2 | 1.2695× |
| [2](https://github.com/lennertvhoy/stateport-scaffolding-bench/blob/main/followup/RunbookState-round2.jsonl) | [`af4e929`](https://github.com/lennertvhoy/RunbookState_Template/tree/af4e929b9c4753aacd6a5326af7f7fb43fb571f5/scripts) | 2/4 and 3/4 | 2/2 and 2/2 | 1.2575× |

Token ratios use the geometric mean of four matched pairs per round, excluding probes. The change verifier differed between rounds. Neither tested the [later fixes](scripts/check_change_safety.py). These small samples cannot establish a general advantage.
<!-- END_BENCHMARK_AB_SECTION -->

[MIT license](LICENSE)
