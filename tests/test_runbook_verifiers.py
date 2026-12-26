"""Tests for RunbookState_Template verifiers (clean starter + negative-control fault injection)."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parents[1]
VERIFY_SCRIPT = REPO_ROOT / "scripts" / "verify_runbook.py"
GATE_SCRIPT = REPO_ROOT / "scripts" / "check_change_safety.py"


def _copy_repo(tmp_path: Path) -> Path:
    dest = tmp_path / "runbook_copy"
    shutil.copytree(
        REPO_ROOT,
        dest,
        ignore=shutil.ignore_patterns(".git", "__pycache__", ".pytest_cache", ".venv", "venv"),
    )
    return dest


def _run_verify(root: Path) -> tuple[int, dict]:
    proc = subprocess.run(
        [sys.executable, str(VERIFY_SCRIPT), "--root", str(root), "--json"],
        capture_output=True,
        text=True,
        check=False,
    )
    return proc.returncode, json.loads(proc.stdout)


def _run_gate(root: Path, *extra: str) -> tuple[int, dict]:
    proc = subprocess.run(
        [sys.executable, str(GATE_SCRIPT), "--root", str(root), *extra],
        capture_output=True,
        text=True,
        check=False,
    )
    return proc.returncode, json.loads(proc.stdout)


def test_clean_starter_passes_all_verifiers():
    rc_v, res_v = _run_verify(REPO_ROOT)
    assert rc_v == 0, res_v
    assert res_v["ok"] is True
    assert res_v["errors"] == []

    rc_g, res_g = _run_gate(REPO_ROOT)
    assert rc_g == 0, res_g
    assert res_g["verdict"] == "ALLOW"
    assert res_g["violations"] == []


def test_fault_missing_rollback_rejected(tmp_path: Path):
    repo = _copy_repo(tmp_path)
    p = repo / "state" / "services.yaml"
    doc = yaml.safe_load(p.read_text(encoding="utf-8"))
    doc["services"][1]["rollback"] = ""
    p.write_text(yaml.safe_dump(doc, sort_keys=False), encoding="utf-8")

    rc, res = _run_verify(repo)
    assert rc == 1
    assert any(e["code"] == "MISSING_OR_PLACEHOLDER_ROLLBACK" for e in res["errors"])


def test_fault_placeholder_health_check_rejected(tmp_path: Path):
    repo = _copy_repo(tmp_path)
    p = repo / "state" / "services.yaml"
    doc = yaml.safe_load(p.read_text(encoding="utf-8"))
    doc["services"][0]["health_check"] = "TBD check endpoint"
    p.write_text(yaml.safe_dump(doc, sort_keys=False), encoding="utf-8")

    rc, res = _run_verify(repo)
    assert rc == 1
    assert any(e["code"] == "MISSING_OR_PLACEHOLDER_HEALTH_CHECK" for e in res["errors"])


def test_fault_leaked_secret_rejected(tmp_path: Path):
    repo = _copy_repo(tmp_path)
    # Construct synthetic token at runtime so test source itself never holds a literal secret pattern
    fake_token = "ghp_" + "A1b2C3d4E5f6G7h8I9j0K1l2"
    (repo / "state" / "notes.md").write_text(f"Deployment helper token: {fake_token}\n", encoding="utf-8")

    rc, res = _run_verify(repo)
    assert rc == 1
    assert any(e["code"] == "SECRET_DETECTED" for e in res["errors"])


def test_fault_non_monotonic_incident_timestamp_rejected(tmp_path: Path):
    repo = _copy_repo(tmp_path)
    p = repo / "state" / "incidents.yaml"
    doc = yaml.safe_load(p.read_text(encoding="utf-8"))
    doc["incidents"][0]["timeline"][2]["at"] = "2026-12-14T08:15:00Z"  # precedes entry 1 (08:19:30Z)
    p.write_text(yaml.safe_dump(doc, sort_keys=False), encoding="utf-8")

    rc, res = _run_verify(repo)
    assert rc == 1
    assert any(e["code"] == "NON_MONOTONIC_TIMELINE" for e in res["errors"])


def test_fault_frozen_critical_service_without_override_rejected(tmp_path: Path):
    repo = _copy_repo(tmp_path)
    proposed = repo / "proposed_change.yaml"
    proposed.write_text(
        yaml.safe_dump(
            {
                "id": "chg-2026-999",
                "service_id": "payments-api",
                "status": "planned",
                "blast_radius": "region",
                "approval_ref": "CAB-2026-200",
                "pre_check": "curl -fsS https://payments.internal/healthz",
                "health_check": "curl -fsS https://payments.internal/healthz",
                "post_check": "curl -fsS https://payments.internal/readyz",
                "rollback": "kubectl rollout undo deployment/payments-api -n prod",
                "backup_step": "pg_dump payments_prod > /var/backups/payments.dump",
                "canary_or_dry_run": "kubectl apply --dry-run=server -f deploy.yaml",
                "override_receipt": None,
            },
            sort_keys=False,
        ),
        encoding="utf-8",
    )

    rc_g, res_g = _run_gate(repo, "--change-file", str(proposed))
    assert rc_g == 1
    assert res_g["verdict"] == "DENY"
    assert any(v["code"] == "FREEZE_LOCK_VIOLATION" for v in res_g["violations"])

    # Also verify main verifier rejects the same active change inside state/changes.yaml
    changes_path = repo / "state" / "changes.yaml"
    cdoc = yaml.safe_load(changes_path.read_text(encoding="utf-8"))
    cdoc["changes"].append(yaml.safe_load(proposed.read_text(encoding="utf-8")))
    changes_path.write_text(yaml.safe_dump(cdoc, sort_keys=False), encoding="utf-8")
    rc_v, res_v = _run_verify(repo)
    assert rc_v == 1
    assert any(e["code"] == "FROZEN_SERVICE_BLOCKED" for e in res_v["errors"])


def test_fault_critical_change_missing_backup_and_canary_rejected(tmp_path: Path):
    repo = _copy_repo(tmp_path)
    proposed = repo / "critical_no_backup.yaml"
    proposed.write_text(
        yaml.safe_dump(
            {
                "id": "chg-2026-998",
                "service_id": "payments-api",
                "status": "planned",
                "blast_radius": "region",
                "approval_ref": "CAB-2026-201",
                "pre_check": "curl -fsS https://payments.internal/healthz",
                "health_check": "curl -fsS https://payments.internal/healthz",
                "post_check": "curl -fsS https://payments.internal/readyz",
                "rollback": "kubectl rollout undo deployment/payments-api -n prod",
                "backup_step": "",
                "canary_or_dry_run": "TODO add canary",
                "override_receipt": {
                    "approver": "oncall-lead",
                    "ticket": "EMG-404",
                    "reason": "Emergency security hotfix",
                },
            },
            sort_keys=False,
        ),
        encoding="utf-8",
    )

    rc, res = _run_gate(repo, "--change-file", str(proposed))
    assert rc == 1
    codes = {v["code"] for v in res["violations"]}
    assert "CRITICAL_REQUIRES_BACKUP" in codes
    assert "CRITICAL_REQUIRES_CANARY" in codes


def test_fault_frozen_repo_file_modification_rejected(tmp_path: Path):
    repo = _copy_repo(tmp_path)
    rc, res = _run_gate(repo, "--change-id", "chg-2026-001", "--touched-file", "state/services.yaml")
    assert rc == 1
    assert res["verdict"] == "DENY"
    assert any(v["code"] == "FROZEN_FILE_TOUCHED" for v in res["violations"])


def test_valid_unquoted_timestamp_allowed_but_naive_time_rejected(tmp_path: Path):
    repo = _copy_repo(tmp_path)
    path = repo / "state" / "incidents.yaml"
    text = path.read_text(encoding="utf-8")
    stamp = "2026-12-14T08:12:00Z"
    path.write_text(text.replace(f'"{stamp}"', stamp), encoding="utf-8")
    rc, res = _run_verify(repo)
    assert rc == 0, res

    path.write_text(text.replace(f'"{stamp}"', stamp[:-1]), encoding="utf-8")
    rc, res = _run_verify(repo)
    assert rc == 1
    assert any(e["code"] == "INVALID_TIMESTAMP" for e in res["errors"])


def test_empty_malformed_or_partly_invalid_proposal_denied(tmp_path: Path):
    repo = _copy_repo(tmp_path)
    path = repo / "proposed.yaml"
    valid = yaml.safe_load((repo / "state/changes.yaml").read_text(encoding="utf-8"))["changes"][0]
    for content in ("[]", "changes: [null]", yaml.safe_dump([valid, None]), "changes: ["):
        path.write_text(content, encoding="utf-8")
        rc, res = _run_gate(repo, "--change-file", str(path))
        assert rc == 1 and res["verdict"] == "DENY"
        assert res["violations"]


def test_frozen_file_aliases_and_malformed_file_list_denied(tmp_path: Path):
    repo = _copy_repo(tmp_path)
    path = repo / "proposal.yaml"
    change = yaml.safe_load((repo / "state/changes.yaml").read_text(encoding="utf-8"))["changes"][0]
    for files in (["state/./services.yaml"], ["docs/../state/services.yaml"], "state/services.yaml"):
        change["touched_files"] = files
        path.write_text(yaml.safe_dump(change), encoding="utf-8")
        rc, res = _run_gate(repo, "--change-file", str(path))
        assert rc == 1 and res["verdict"] == "DENY"

    rc, res = _run_gate(repo, "--touched-file", ".state/services.yaml")
    assert rc == 0 and res["verdict"] == "ALLOW"
    for path_arg in ("../state/services.yaml", "C:/state/services.yaml", "/state/services.yaml"):
        rc, res = _run_gate(repo, "--touched-file", path_arg)
        assert rc == 1 and res["violations"][0]["code"] == "INVALID_TOUCHED_FILES"


def test_invalid_freeze_inputs_cannot_authorize_change(tmp_path: Path):
    repo = _copy_repo(tmp_path)
    services = repo / "state/services.yaml"
    original = services.read_text(encoding="utf-8")
    services.write_text(original.replace("frozen: false", 'frozen: "false"'), encoding="utf-8")
    rc, res = _run_gate(repo)
    assert rc == 1 and res["verdict"] == "DENY"

    services.write_text(original, encoding="utf-8")
    (repo / "STATE.yaml").unlink()
    rc, res = _run_gate(repo)
    assert rc == 1 and res["verdict"] == "DENY"


def test_fault_expired_override_receipt_rejected(tmp_path: Path):
    repo = _copy_repo(tmp_path)
    proposed = repo / "expired_override.yaml"
    proposed.write_text(
        yaml.safe_dump(
            {
                "id": "chg-2026-997",
                "service_id": "payments-api",
                "status": "planned",
                "blast_radius": "region",
                "approval_ref": "CAB-2026-202",
                "pre_check": "curl -fsS https://payments.internal/healthz",
                "health_check": "curl -fsS https://payments.internal/healthz",
                "post_check": "curl -fsS https://payments.internal/readyz",
                "rollback": "kubectl rollout undo deployment/payments-api -n prod",
                "backup_step": "pg_dump payments_prod > /var/backups/payments.dump",
                "canary_or_dry_run": "kubectl apply --dry-run=server -f deploy.yaml",
                "override_receipt": {
                    "approver": "oncall-lead",
                    "ticket": "EMG-405",
                    "reason": "Expired emergency hotfix",
                    "expires_at": "2020-01-01T00:00:00Z",
                },
            },
            sort_keys=False,
        ),
        encoding="utf-8",
    )

    rc, res = _run_gate(repo, "--change-file", str(proposed))
    assert rc == 1
    codes = {v["code"] for v in res["violations"]}
    assert "FREEZE_WINDOW_ACTIVE" in codes
    assert "OVERRIDE_EXPIRED" in codes


def test_both_checks_enforce_active_override_expiry(tmp_path: Path):
    repo = _copy_repo(tmp_path)
    path = repo / "state/changes.yaml"
    doc = yaml.safe_load(path.read_text(encoding="utf-8"))
    payment = doc["changes"][1]
    payment["status"] = "in_progress"
    receipt = {"approver": "test-lead", "ticket": "test-01", "reason": "Simulated recovery"}
    payment["override_receipt"] = receipt
    for stamp, expected in (
        ("2099-01-01T04:00:00+02:00", 0),
        ("2020-01-01T04:00:00+02:00", 1),
        ("2099-01-01T04:00:00", 1),
        ("0001-01-01T00:00:00+01:00", 1),
    ):
        receipt["expires_at"] = stamp
        # Exercise PyYAML's native datetime handling for zoned and naive timestamps.
        content = yaml.safe_dump(doc).replace(f"'{stamp}'", stamp)
        path.write_text(content, encoding="utf-8")
        rc_v, report = _run_verify(repo)
        rc_g, gate = _run_gate(repo)
        assert rc_v == rc_g == expected, (stamp, report, gate)
        if expected:
            assert any(e["code"] == "FROZEN_SERVICE_BLOCKED" for e in report["errors"])
            codes = {v["code"] for v in gate["violations"]}
            assert "FREEZE_WINDOW_ACTIVE" in codes
            assert ("OVERRIDE_EXPIRED" in codes) == stamp.startswith("2020-")


def test_combined_freeze_command_and_path_faults(tmp_path: Path):
    repo = _copy_repo(tmp_path)
    path = repo / "state/changes.yaml"
    change = yaml.safe_load(path.read_text(encoding="utf-8"))["changes"][1]
    change.update(status="planned", blast_radius=["region"], touched_files=["docs/../state/services.yaml"])
    for field in ("pre_check", "health_check", "post_check", "rollback"):
        change[field] = "TODO"
    path.write_text(yaml.safe_dump({"changes": [change]}), encoding="utf-8")
    rc, gate = _run_gate(repo)
    assert rc == 1
    assert {
        "INVALID_BLAST_RADIUS", "MISSING_OVERRIDE_RECEIPT", "FREEZE_WINDOW_ACTIVE",
        "MISSING_PRE_CHECK", "MISSING_HEALTH_CHECK", "MISSING_POST_CHECK",
        "MISSING_ROLLBACK", "FROZEN_FILE_TOUCHED",
    } <= {v["code"] for v in gate["violations"]}
    rc, report = _run_verify(repo)
    assert rc == 1 and any(e["code"] == "INVALID_BLAST_RADIUS" for e in report["errors"])


def test_gate_service_and_tier_codes(tmp_path: Path):
    repo = _copy_repo(tmp_path)
    path = repo / "state/services.yaml"
    doc = yaml.safe_load(path.read_text(encoding="utf-8"))
    worker = doc["services"][1]
    worker["id"] = "other-worker"
    path.write_text(yaml.safe_dump(doc), encoding="utf-8")
    rc, gate = _run_gate(repo)
    assert rc == 1 and gate["violations"][0]["code"] == "SERVICE_MISMATCH"

    worker.update(id="billing-worker", tier=["standard"])
    path.write_text(yaml.safe_dump(doc), encoding="utf-8")
    rc, gate = _run_gate(repo)
    assert rc == 1 and gate["violations"][0]["code"] == "INVALID_TIER"
    rc, report = _run_verify(repo)
    assert rc == 1 and any(e["code"] == "INVALID_TIER" for e in report["errors"])
