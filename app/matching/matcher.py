from __future__ import annotations

import re
from typing import Optional

from app.models.entities import ServiceCall
from app.schemas.contracts import MatchCandidate, MatchDecision


def _norm_token(val: Optional[str]) -> str:
    return re.sub(r"[^a-z0-9]", "", (val or "").lower())


def _token_overlap(a: Optional[str], b: Optional[str]) -> float:
    ta = {t for t in re.split(r"[^a-z0-9]+", (a or "").lower()) if len(t) >= 3}
    tb = {t for t in re.split(r"[^a-z0-9]+", (b or "").lower()) if len(t) >= 3}
    if not ta or not tb:
        return 0.0
    return len(ta & tb) / max(len(ta | tb), 1)


def match_report_to_calls(
    calls: list[ServiceCall],
    fields: dict[str, Optional[str]],
    technician_name: str,
    job_category: str,
    complaint_hint: Optional[str] = None,
) -> MatchDecision:
    """Match extracted report fields to candidate CRM complaints without guessing.

    Statuses:
    - exact: single unambiguous complaint ID / serial match with no conflicts
    - probable: strong secondary signals (single clear leader, needs review)
    - multiple: 2+ plausible candidates (never auto-selected)
    - conflict: exact complaint ID matched, but critical fields disagree
    - missing_reference: no complaint ID / mobile / serial available to match reliably
    - no_match: reference provided, no matching record found
    """
    ref = _norm_token(complaint_hint or fields.get("service_order_no"))
    mobile = re.sub(r"\D", "", fields.get("customer_mobile") or "")[-10:]
    idu_sn = _norm_token(fields.get("idu_serial_no"))
    odu_sn = _norm_token(fields.get("odu_serial_no"))
    model_no = _norm_token(fields.get("model_no"))
    cust_name = (fields.get("customer_name") or "").strip()
    address = (fields.get("address") or "").strip()
    tech_norm = _norm_token(technician_name)

    has_strong_key = bool(ref or len(mobile) == 10 or idu_sn or odu_sn)
    if not has_strong_key and not cust_name and not address:
        return MatchDecision(
            status="missing_reference",
            confidence=0.0,
            candidates=[],
            reason="No Service Order No, mobile, serial number, or customer name available.",
        )

    scored: list[MatchCandidate] = []
    for call in calls:
        score = 0.0
        signals: list[str] = []
        conflicts: list[str] = []

        call_ref = _norm_token(call.complaint_no)
        call_mob = re.sub(r"\D", "", call.customer_mobile or "")[-10:]
        call_idu = _norm_token(call.idu_serial_no)
        call_odu = _norm_token(call.odu_serial_no)
        call_model = _norm_token(call.model_no)
        call_tech = _norm_token(call.assigned_technician_name)

        if ref and call_ref == ref:
            score += 0.72
            signals.append("exact_complaint_no")
            if call_idu and idu_sn and call_idu != idu_sn:
                conflicts.append(f"IDU serial mismatch ({idu_sn} vs CRM {call_idu})")
            if call_odu and odu_sn and call_odu != odu_sn:
                conflicts.append(f"ODU serial mismatch ({odu_sn} vs CRM {call_odu})")
            if call_model and model_no and call_model != model_no:
                conflicts.append(f"Model mismatch ({model_no} vs CRM {call_model})")
            if call.job_category and job_category and call.job_category != job_category:
                conflicts.append(
                    f"Job category mismatch ({job_category} vs CRM {call.job_category})"
                )

        if len(mobile) == 10 and call_mob == mobile:
            score += 0.30
            signals.append("customer_mobile")
        if idu_sn and call_idu == idu_sn:
            score += 0.35
            signals.append("idu_serial_no")
        if odu_sn and call_odu == odu_sn:
            score += 0.30
            signals.append("odu_serial_no")
        if model_no and call_model == model_no:
            score += 0.12
            signals.append("model_no")

        name_ov = _token_overlap(cust_name, call.customer_name)
        if name_ov >= 0.45:
            score += 0.22 * name_ov
            signals.append("customer_name")

        addr_ov = _token_overlap(address, f"{call.customer_area or ''} {call.customer_address or ''}")
        if addr_ov >= 0.25:
            score += 0.15 * addr_ov
            signals.append("address_area")

        if tech_norm and call_tech and (tech_norm in call_tech or call_tech in tech_norm):
            score += 0.10
            signals.append("assigned_technician")

        if call.job_category == job_category and signals:
            score += 0.05
            signals.append("job_category")

        if signals:
            scored.append(
                MatchCandidate(
                    service_call_id=call.id,
                    complaint_no=call.complaint_no,
                    customer_name=call.customer_name,
                    customer_area=call.customer_area,
                    assigned_technician_name=call.assigned_technician_name,
                    job_category=call.job_category,
                    call_status=call.call_status,
                    score=round(min(1.0, score), 3),
                    matched_signals=signals,
                    conflicts=conflicts,
                )
            )

    if not scored:
        return MatchDecision(
            status="no_match" if has_strong_key else "missing_reference",
            confidence=0.0,
            candidates=[],
            reason=(
                f"No CRM complaint matched reference '{complaint_hint or fields.get('service_order_no') or mobile or idu_sn}'."
                if has_strong_key
                else "Weak signals did not match any CRM complaint."
            ),
        )

    scored.sort(key=lambda c: c.score, reverse=True)
    top = scored[0]
    top_candidates = scored[:5]

    if "exact_complaint_no" in top.matched_signals:
        if top.conflicts:
            return MatchDecision(
                status="conflict",
                matched_service_call_id=top.service_call_id,
                confidence=round(max(0.4, top.score - 0.35), 2),
                candidates=top_candidates,
                reason=f"Matched {top.complaint_no} but found conflicts: {'; '.join(top.conflicts)}",
            )
        return MatchDecision(
            status="exact",
            matched_service_call_id=top.service_call_id,
            confidence=round(max(0.92, top.score), 2),
            candidates=top_candidates,
            reason=f"Exact Service Order / complaint match on {top.complaint_no}.",
        )

    # Check ambiguity: multiple close candidates must NEVER auto-match.
    close_second = (
        len(scored) >= 2 and scored[1].score >= max(0.32, top.score - 0.14)
    )
    if close_second:
        return MatchDecision(
            status="multiple",
            matched_service_call_id=None,
            confidence=round(top.score * 0.65, 2),
            candidates=top_candidates,
            reason=(
                f"{len([c for c in scored if c.score >= top.score - 0.14])} complaints "
                "scored closely; select manually."
            ),
        )

    if top.score >= 0.42:
        return MatchDecision(
            status="probable",
            matched_service_call_id=top.service_call_id,
            confidence=round(top.score, 2),
            candidates=top_candidates,
            reason=f"Probable match via {', '.join(top.matched_signals)} (no exact complaint ID).",
        )

    return MatchDecision(
        status="missing_reference" if not ref else "no_match",
        matched_service_call_id=None,
        confidence=round(top.score, 2),
        candidates=top_candidates,
        reason="Match signals are too weak to link safely without manual verification.",
    )
