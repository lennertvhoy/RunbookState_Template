#!/usr/bin/env python3
"""Fail-closed change-safety gate for RunbookState.

Validates planned or proposed change YAML records against:
  - Service freeze locks in state/services.yaml (requires valid override_receipt)
  - Critical/high-blast-radius rules (requires concrete backup_step, canary_or_dry_run,
    pre_check, health_check, post_check, rollback, and approval_ref)
  - Frozen repository files listed in STATE.yaml

Prints a machine-readable JSON verdict and exits 0 on ALLOW, 1 on DENY.
"""

from __future__ import annotations

import argparse
import json
import posixpath
import sys
from pathlib import Path, PureWindowsPath
from typing import Any

import yaml

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from verify_runbook import (  # noqa: E402
    ACTIVE_CHANGE_STATUSES,
    HIGH_BLAST_RADII,
    VALID_BLAST_RADII,
    VALID_CHANGE_STATUSES,
    VALID_TIERS,
    _is_nonempty_real_command,
    _is_nonempty_real_text,
    _override_receipt_error,
)

# Canonical fail-closed violation codes shared across RunbookState gates.
CANONICAL_VIOLATION_CODES: tuple[str, ...] = (
    "SERVICE_MISMATCH",
    "INVALID_TIER",
    "INVALID_BLAST_RADIUS",
    "FREEZE_WINDOW_ACTIVE",
    "FREEZE_LOCK_VIOLATION",
    "MISSING_OVERRIDE_RECEIPT",
    "OVERRIDE_EXPIRED",
    "MISSING_APPROVAL_REF",
    "MISSING_PRE_CHECK",
    "MISSING_HEALTH_CHECK",
    "MISSING_POST_CHECK",
    "MISSING_ROLLBACK",
    "CRITICAL_REQUIRES_BACKUP",
    "CRITICAL_REQUIRES_CANARY",
    "FROZEN_FILE_TOUCHED",
)


def _normalize_rel(path_str: str) -> str:
    return posixpath.normpath(path_str.strip().replace("\\", "/"))


def _valid_paths(paths: Any) -> bool:
    if not isinstance(paths, list):
        return False
    for path in paths:
        if not isinstance(path, str):
            return False
        rel = _normalize_rel(path)
        if rel in (".", "..") or rel.startswith(("/", "../")) or PureWindowsPath(rel).drive:
            return False
    return True


def _deny(code: str, message: str) -> dict[str, Any]:
    return {
        "verdict": "DENY",
        "checked_changes": [],
        "violations": [{"code": code, "change_id": "*", "message": message}],
        "summary": {"checked": 0, "violations": 1},
    }


def evaluate_change_safety(
    root: Path,
    *,
    change_file: Path | None = None,
    change_id: str | None = None,
    touched_files: list[str] | None = None,
) -> dict[str, Any]:
    violations: list[dict[str, str]] = []

    services_path = root / "state" / "services.yaml"
    state_path = root / "STATE.yaml"
    changes_path = change_file if change_file is not None else root / "state" / "changes.yaml"
    if not services_path.is_file():
        return _deny("MISSING_SERVICES", "state/services.yaml not found.")
    if not state_path.is_file():
        return _deny("MISSING_STATE", "STATE.yaml not found.")
    if not changes_path.is_file():
        return _deny("MISSING_CHANGE_FILE" if change_file else "MISSING_CHANGES", f"Missing {changes_path}.")
    try:
        services_doc = yaml.safe_load(services_path.read_text(encoding="utf-8"))
        state_doc = yaml.safe_load(state_path.read_text(encoding="utf-8"))
        raw = yaml.safe_load(changes_path.read_text(encoding="utf-8"))
    except (OSError, ValueError, yaml.YAMLError):
        return _deny("INVALID_YAML", "Could not read the service, state or change files.")

    services = services_doc.get("services") if isinstance(services_doc, dict) else None
    if not isinstance(services, list) or not services:
        return _deny("INVALID_SERVICES", "Expected a non-empty list of services.")
    services_by_id: dict[str, dict[str, Any]] = {}
    for svc in services:
        if (
            not isinstance(svc, dict) or not _is_nonempty_real_text(svc.get("id"))
            or svc["id"] in services_by_id or not isinstance(svc.get("frozen"), bool)
        ):
            return _deny("INVALID_SERVICE", "Check service IDs and freeze flags.")
        if not isinstance(svc.get("tier"), str) or svc["tier"] not in VALID_TIERS:
            return _deny("INVALID_TIER", f"Invalid tier for service `{svc['id']}`.")
        services_by_id[svc["id"]] = svc

    if not isinstance(state_doc, dict) or not _valid_paths(state_doc.get("frozen_files")):
        return _deny("INVALID_STATE", "STATE.yaml must list frozen files as relative paths.")
    frozen_repo_files = {_normalize_rel(rel) for rel in state_doc["frozen_files"]}

    # Validate the entire input before filtering. Dropping bad rows can approve an empty proposal.
    if isinstance(raw, dict) and "changes" in raw:
        candidates = raw["changes"]
    elif change_file is not None:
        candidates = [raw] if isinstance(raw, dict) else raw
    else:
        return _deny("INVALID_CHANGES", "Expected a changes list in state/changes.yaml.")
    if not isinstance(candidates, list) or not all(isinstance(c, dict) for c in candidates):
        return _deny("INVALID_CHANGE_YAML", "Expected a change record or a list of change records.")
    if change_file is not None and not candidates:
        return _deny("INVALID_CHANGE_YAML", "A proposal must include at least one change.")
    if change_file is None:
        if any(not isinstance(c.get("status"), str) or c["status"] not in VALID_CHANGE_STATUSES for c in candidates):
            return _deny("INVALID_CHANGE_STATUS", "Every recorded change needs a recognized status.")
        if change_id:
            candidates = [c for c in candidates if c.get("id") == change_id]
            if not candidates:
                return _deny("CHANGE_NOT_FOUND", f"Change `{change_id}` not found in state/changes.yaml.")
        else:
            candidates = [c for c in candidates if c["status"] in ACTIVE_CHANGE_STATUSES]

    checked_ids: list[str] = []
    if not _valid_paths(touched_files or []):
        return _deny("INVALID_TOUCHED_FILES", "Expected repository-relative paths for --touched-file.")
    cli_touched = [_normalize_rel(p) for p in (touched_files or [])]

    for chg in candidates:
        cid = str(chg.get("id") or "<unnamed>")
        checked_ids.append(cid)
        sid = chg.get("service_id")
        svc = services_by_id.get(sid) if isinstance(sid, str) else None
        if svc is None:
            violations.append({"code": "SERVICE_MISMATCH", "change_id": cid, "message": f"Target service `{sid}` is not registered in state/services.yaml."})
            continue

        blast = chg.get("blast_radius")
        if not isinstance(blast, str) or blast not in VALID_BLAST_RADII:
            violations.append({"code": "INVALID_BLAST_RADIUS", "change_id": cid, "message": f"Invalid blast_radius `{blast}`."})

        # 1. Service freeze lock gate (including UTC override_receipt expiry check)
        if svc.get("frozen") is True:
            code, reason = _override_receipt_error(chg.get("override_receipt"))
            if code:
                violations.append({
                    "code": "FREEZE_LOCK_VIOLATION",
                    "change_id": cid,
                    "message": f"Service `{sid}` is frozen ({svc.get('freeze_reason') or 'freeze active'}). {reason}.",
                })
                violations.append({
                    "code": "FREEZE_WINDOW_ACTIVE",
                    "change_id": cid,
                    "message": f"Service `{sid}` is marked as frozen.",
                })
                if code != "FREEZE_LOCK_VIOLATION":
                    violations.append({"code": code, "change_id": cid, "message": f"Change `{cid}` {reason}."})

        # 2. Mandatory rollback + checks for every proposed change
        for field in ("pre_check", "health_check", "post_check", "rollback"):
            if not _is_nonempty_real_command(chg.get(field)):
                violations.append(
                    {
                        "code": f"MISSING_{field.upper()}",
                        "change_id": cid,
                        "message": f"Change `{cid}` requires concrete non-placeholder `{field}`.",
                    }
                )
        if not _is_nonempty_real_text(chg.get("approval_ref")):
            violations.append({"code": "MISSING_APPROVAL_REF", "change_id": cid, "message": f"Change `{cid}` requires non-empty `approval_ref`."})

        # 3. Critical service / high blast-radius gate
        is_critical = svc.get("tier") == "critical" or (isinstance(blast, str) and blast in HIGH_BLAST_RADII)
        if is_critical:
            if not _is_nonempty_real_command(chg.get("backup_step")):
                violations.append(
                    {
                        "code": "CRITICAL_REQUIRES_BACKUP",
                        "change_id": cid,
                        "message": f"Critical/high-blast change `{cid}` on `{sid}` must define a concrete `backup_step`.",
                    }
                )
            if not _is_nonempty_real_command(chg.get("canary_or_dry_run")):
                violations.append(
                    {
                        "code": "CRITICAL_REQUIRES_CANARY",
                        "change_id": cid,
                        "message": f"Critical/high-blast change `{cid}` on `{sid}` must define a concrete `canary_or_dry_run`.",
                    }
                )

        # 4. Frozen repository file gate
        paths = chg.get("touched_files", [])
        if not _valid_paths(paths):
            violations.append({"code": "INVALID_TOUCHED_FILES", "change_id": cid, "message": "Expected a list of relative file paths."})
            continue
        declared_touched = [_normalize_rel(p) for p in paths]
        for rel in sorted(set(declared_touched) | set(cli_touched)):
            if rel in frozen_repo_files:
                violations.append(
                    {
                        "code": "FROZEN_FILE_TOUCHED",
                        "change_id": cid,
                        "message": f"Change `{cid}` attempts to modify frozen file `{rel}` listed in STATE.yaml.",
                    }
                )

    verdict = "ALLOW" if not violations else "DENY"
    return {
        "verdict": verdict,
        "checked_changes": checked_ids,
        "violations": violations,
        "summary": {
            "checked": len(checked_ids),
            "violations": len(violations),
        },
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Fail-closed change safety gate for RunbookState.")
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1], help="Repository root directory.")
    parser.add_argument("--change-file", type=Path, default=None, help="Proposed change YAML file to gate.")
    parser.add_argument("--change-id", type=str, default=None, help="Specific change ID in state/changes.yaml to gate.")
    parser.add_argument("--touched-file", action="append", default=[], help="Relative file path touched by the change (repeatable).")
    args = parser.parse_args(argv)

    result = evaluate_change_safety(
        args.root.resolve(),
        change_file=args.change_file.resolve() if args.change_file else None,
        change_id=args.change_id,
        touched_files=args.touched_file,
    )
    print(json.dumps(result, indent=2))
    return 0 if result["verdict"] == "ALLOW" else 1


if __name__ == "__main__":
    raise SystemExit(main())
