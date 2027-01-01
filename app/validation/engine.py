from __future__ import annotations

from typing import Any, Optional

from app.schemas.contracts import (
    MatchDecision,
    MessageInterpretationResult,
    ValidationCheck,
    ValidationOutcome,
)


def evaluate_report(
    workflow_config: dict[str, Any],
    present_docs: list[str],
    field_values: dict[str, Optional[str]],
    field_confidences: dict[str, float],
    match_decision: MatchDecision,
    interpretation: Optional[MessageInterpretationResult],
    grouping_status: str = "confirmed",
    quality_flags: Optional[list[str]] = None,
    has_duplicate_attachment: bool = False,
    crm_call_status: Optional[str] = None,
    override_call_status: Optional[str] = None,
    override_pending_reason: Optional[str] = None,
) -> ValidationOutcome:
    """Apply versioned workflow rules deterministically to a processed report.

    Produces one of the 5 eligibility buckets:
    - ready_for_approval
    - missing_information
    - needs_clarification
    - manual_review
    - eligible_for_automation (guarded; only if explicitly enabled in workflow rules)
    """
    rules = workflow_config.get("rules", {})
    docs_cfg = workflow_config.get("documents", {})
    fields_cfg = workflow_config.get("fields", {})

    min_conf = float(rules.get("min_field_confidence", 0.72))
    warn_csn = bool(rules.get("warn_on_missing_csn", True))
    require_csn = bool(rules.get("require_csn_to_close", False))
    require_exact = bool(rules.get("require_exact_complaint_match_for_approval", True))
    allow_auto = bool(rules.get("allow_auto_close_without_human", False))

    checks: list[ValidationCheck] = []
    missing_docs: list[str] = []
    missing_fields: list[str] = []
    conflicts: list[str] = []
    warnings: list[str] = []

    # 1. Determine proposed call status + pending reason
    if override_call_status:
        proposed_status = override_call_status
        proposed_reason = override_pending_reason
    elif interpretation:
        outcome_map = {
            "closed": "Closed",
            "pending": "Pending",
            "on_hold": "On Hold",
            "cancelled": "Cancelled",
            "unclear": None,
        }
        proposed_status = outcome_map.get(interpretation.outcome)
        proposed_reason = interpretation.pending_reason
    else:
        proposed_status = None
        proposed_reason = None

    if not proposed_status:
        checks.append(
            ValidationCheck(
                key="proposed_outcome",
                label="Call outcome identified",
                status="fail",
                detail="Unclear outcome from technician remarks; reviewer must choose status.",
            )
        )
    else:
        checks.append(
            ValidationCheck(
                key="proposed_outcome",
                label="Call outcome identified",
                status="pass",
                detail=(
                    f"Proposed: {proposed_status}"
                    + (f" ({proposed_reason})" if proposed_reason else "")
                ),
            )
        )

    # 2. Grouping check
    if grouping_status != "confirmed":
        warnings.append("Report grouping needs human confirmation.")
        checks.append(
            ValidationCheck(
                key="grouping",
                label="Report grouping",
                status="warn",
                detail="Grouping confidence was borderline; confirm all messages/photos belong to one job.",
            )
        )
    else:
        checks.append(
            ValidationCheck(
                key="grouping",
                label="Report grouping",
                status="pass",
                detail="Messages and attachments grouped cleanly.",
            )
        )

    # 3. Complaint match check
    if match_decision.status == "exact":
        checks.append(
            ValidationCheck(
                key="crm_match",
                label="Complaint match",
                status="pass",
                detail=match_decision.reason,
            )
        )
    elif match_decision.status == "conflict":
        conflicts.append(match_decision.reason)
        checks.append(
            ValidationCheck(
                key="crm_match",
                label="Complaint match",
                status="fail",
                detail=match_decision.reason,
            )
        )
    elif match_decision.status == "multiple":
        conflicts.append("Multiple plausible CRM complaints matched; select one manually.")
        checks.append(
            ValidationCheck(
                key="crm_match",
                label="Complaint match",
                status="fail",
                detail=match_decision.reason,
            )
        )
    elif match_decision.status == "probable":
        level = "fail" if require_exact else "warn"
        if require_exact:
            warnings.append("Probable match only — confirm exact complaint before approving.")
        checks.append(
            ValidationCheck(
                key="crm_match",
                label="Complaint match",
                status=level,
                detail=match_decision.reason,
            )
        )
    else:
        checks.append(
            ValidationCheck(
                key="crm_match",
                label="Complaint match",
                status="fail",
                detail=match_decision.reason,
            )
        )

    # 4. CRM current-state guard
    if crm_call_status and crm_call_status.lower() == "closed" and proposed_status == "Closed":
        conflicts.append("Matched CRM complaint is already marked Closed.")
        checks.append(
            ValidationCheck(
                key="crm_state",
                label="CRM state check",
                status="fail",
                detail="Complaint is already Closed in CRM — avoid duplicate closure.",
            )
        )

    # 5. Contradiction check on technician messages
    if interpretation and interpretation.contradiction_flag:
        conflicts.append(interpretation.contradiction_detail)
        checks.append(
            ValidationCheck(
                key="message_contradiction",
                label="Technician remark consistency",
                status="fail",
                detail=interpretation.contradiction_detail,
            )
        )
    else:
        checks.append(
            ValidationCheck(
                key="message_contradiction",
                label="Technician remark consistency",
                status="pass",
                detail="No contradiction detected in technician messages.",
            )
        )

    # 6. Required documents (for Closed vs Pending)
    present_set = {d for d in present_docs if d not in {"duplicate", "unrelated"}}
    if proposed_status == "Closed":
        req_docs = list(docs_cfg.get("required_for_closure", []))
        opt_docs = list(docs_cfg.get("optional_recommended", []))
    else:
        req_docs = list(docs_cfg.get("required_for_pending", []))
        opt_docs = []

    for doc in req_docs:
        if doc not in present_set:
            missing_docs.append(doc)
    if missing_docs:
        checks.append(
            ValidationCheck(
                key="required_docs",
                label="Required documents",
                status="fail",
                detail=f"Missing required document(s): {', '.join(missing_docs)}",
            )
        )
    else:
        checks.append(
            ValidationCheck(
                key="required_docs",
                label="Required documents",
                status="pass",
                detail=f"Required documents satisfied ({', '.join(req_docs) or 'none required'}).",
            )
        )

    missing_opt = [d for d in opt_docs if d not in present_set]
    if missing_opt:
        warnings.append(f"Recommended photo(s) not uploaded: {', '.join(missing_opt)}")

    # 7. Required fields + confidence
    if proposed_status == "Closed":
        req_fields = list(fields_cfg.get("required_for_closure", []))
        if require_csn and "csn_code" not in req_fields:
            req_fields.append("csn_code")
    else:
        req_fields = list(fields_cfg.get("required_for_pending", []))

    low_conf_fields: list[str] = []
    for fk in req_fields:
        val = (field_values.get(fk) or "").strip()
        if not val:
            missing_fields.append(fk)
        elif field_confidences.get(fk, 1.0) < min_conf:
            low_conf_fields.append(fk)

    if missing_fields:
        checks.append(
            ValidationCheck(
                key="required_fields",
                label="Required fields",
                status="fail",
                detail=f"Missing required field(s): {', '.join(missing_fields)}",
            )
        )
    elif low_conf_fields:
        warnings.append(f"Low-confidence field(s) need verification: {', '.join(low_conf_fields)}")
        checks.append(
            ValidationCheck(
                key="required_fields",
                label="Required fields",
                status="warn",
                detail=f"Present, but low confidence: {', '.join(low_conf_fields)}",
            )
        )
    else:
        checks.append(
            ValidationCheck(
                key="required_fields",
                label="Required fields",
                status="pass",
                detail="All required fields present.",
            )
        )

    if (
        proposed_status == "Closed"
        and warn_csn
        and not require_csn
        and not (field_values.get("csn_code") or "").strip()
    ):
        warnings.append(
            "CSN (SMS Customer Satisfaction Number) not extracted; verify on jobsheet if required for closure."
        )

    # 8. Image quality & duplicates
    qflags = set(quality_flags or [])
    if "blurry_image" in qflags:
        warnings.append("One or more images appear blurry — inspect closely.")
    if "too_dark" in qflags or "overexposed" in qflags:
        warnings.append("Image lighting issue detected (dark or overexposed).")
    if has_duplicate_attachment:
        warnings.append("Duplicate image detected matching an earlier upload.")

    # 9. Classify eligibility
    if conflicts:
        eligibility = "manual_review"
    elif interpretation and interpretation.outcome == "unclear" and not override_call_status:
        eligibility = "needs_clarification"
    elif missing_docs or missing_fields:
        eligibility = "missing_information"
    elif match_decision.status != "exact" or grouping_status != "confirmed" or low_conf_fields:
        eligibility = "manual_review"
    elif allow_auto and not warnings and proposed_status == "Closed":
        eligibility = "eligible_for_automation"
    else:
        eligibility = "ready_for_approval"

    passed = sum(1 for c in checks if c.status == "pass")
    failed = sum(1 for c in checks if c.status == "fail")
    return ValidationOutcome(
        eligibility=eligibility,  # type: ignore[arg-type]
        checks=checks,
        missing_docs=missing_docs,
        missing_fields=missing_fields,
        conflicts=conflicts,
        warnings=warnings,
        proposed_call_status=proposed_status,
        proposed_pending_reason=proposed_reason,
    )
