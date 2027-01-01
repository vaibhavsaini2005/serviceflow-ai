from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.extraction.godrej_jobsheet import extract_complaint_reference
from app.message_intelligence.parser import interpret_messages
from app.models.entities import Attachment, MessageEvent, ReportSession
from app.schemas.contracts import GroupingDecision


def _as_utc(dt: datetime) -> datetime:
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


def decide_report_group(
    session: Session,
    organisation_id: int,
    technician_name: str,
    job_category: str,
    sent_at: datetime,
    complaint_hint: Optional[str] = None,
    message_text: str = "",
    force_report_id: Optional[int] = None,
    auto_group: bool = True,
    window_minutes: int = 90,
) -> GroupingDecision:
    """Assign incoming evidence to an existing report session or open a new one.

    Deliberately conservative:
    - Exact complaint/Service Order ID match merges cleanly.
    - Never merges two different complaint references.
    - Never merges a second completion report from the same technician into an already
      completed session (likely a new job without an explicit separator).
    - Borderline time-window matches are attached with 'needs_grouping_review' or split
      safely so operators can confirm.
    """
    if force_report_id is not None:
        existing = session.get(ReportSession, force_report_id)
        if existing and existing.organisation_id == organisation_id:
            return GroupingDecision(
                report_id=existing.id,
                create_new=False,
                confidence=1.0,
                status="confirmed",
                reason="Operator explicitly attached evidence to this report.",
            )

    if not auto_group:
        return GroupingDecision(
            create_new=True,
            confidence=1.0,
            status="confirmed",
            reason="Auto-grouping disabled; started a new report session.",
        )

    ref = (complaint_hint or "").strip().upper() or extract_complaint_reference(message_text)
    sent_utc = _as_utc(sent_at)
    tech_norm = (technician_name or "").strip().lower()

    # 1. Exact complaint reference match within same org
    if ref:
        candidates = session.execute(
            select(ReportSession)
            .where(
                ReportSession.organisation_id == organisation_id,
                ReportSession.complaint_hint == ref,
                ReportSession.processing_status.notin_(["closed_archived", "rejected"]),
            )
            .order_by(ReportSession.received_at.desc())
        ).scalars().all()
        if len(candidates) == 1:
            return GroupingDecision(
                report_id=candidates[0].id,
                create_new=False,
                confidence=0.95,
                status="confirmed",
                reason=f"Matched existing session on Service Order / complaint ref {ref}.",
            )
        if len(candidates) > 1:
            return GroupingDecision(
                create_new=True,
                confidence=0.45,
                status="needs_grouping_review",
                reason=f"Multiple sessions already reference {ref}; review before merging.",
            )

    # 2. Recent open session from same technician within window
    window_start = sent_utc - timedelta(minutes=window_minutes)
    recent_sessions = session.execute(
        select(ReportSession)
        .where(
            ReportSession.organisation_id == organisation_id,
            ReportSession.processing_status.notin_(["closed_archived", "rejected", "synced"]),
        )
        .order_by(ReportSession.received_at.desc())
        .limit(15)
    ).scalars().all()

    same_tech = [
        r
        for r in recent_sessions
        if r.technician_name.strip().lower() == tech_norm
        and tech_norm not in {"", "unknown"}
        and _as_utc(r.received_at) >= window_start
    ]
    if not same_tech:
        return GroupingDecision(
            create_new=True,
            confidence=0.90,
            status="confirmed",
            reason="No recent open session for this technician within the grouping window.",
        )

    latest = same_tech[0]
    latest_ref = (latest.complaint_hint or "").strip().upper()

    # Different explicit refs -> definitely two separate jobs
    if ref and latest_ref and ref != latest_ref:
        return GroupingDecision(
            create_new=True,
            confidence=0.96,
            status="confirmed",
            reason=f"Different complaint ref ({ref} vs {latest_ref}); started a new report.",
        )

    # Incoming is a bare photo / follow-up with no contradictory text -> likely belongs together
    incoming_interp = interpret_messages([message_text]) if message_text.strip() else None
    existing_msgs = [
        m.raw_text
        for m in session.execute(
            select(MessageEvent).where(MessageEvent.report_id == latest.id)
        ).scalars()
    ]
    existing_interp = interpret_messages(existing_msgs) if existing_msgs else None
    existing_atts = session.execute(
        select(Attachment).where(Attachment.report_id == latest.id)
    ).scalars().all()

    # Do not collapse two distinct completion messages from the same tech into one job.
    if (
        incoming_interp
        and existing_interp
        and incoming_interp.outcome == "closed"
        and existing_interp.outcome == "closed"
        and not ref
    ):
        return GroupingDecision(
            create_new=True,
            confidence=0.48,
            status="needs_grouping_review",
            reason=(
                f"Recent session {latest.report_code} already reports completion; "
                "started separate session for review instead of merging blindly."
            ),
        )

    # Late photo arriving right after a text message with same tech & category
    gap_min = abs((sent_utc - _as_utc(latest.received_at)).total_seconds()) / 60.0
    if not message_text.strip() and latest.job_category == job_category and gap_min <= 20:
        return GroupingDecision(
            report_id=latest.id,
            create_new=False,
            confidence=0.72,
            status="needs_grouping_review",
            reason=(
                f"Photo arrived {int(gap_min)} min after {latest.report_code} from same tech "
                "with no complaint ref; attached for reviewer confirmation."
            ),
        )

    # If existing session already has photos AND incoming has a new outcome message with no ref
    if existing_atts and message_text.strip() and not ref and gap_min > 10:
        return GroupingDecision(
            create_new=True,
            confidence=0.52,
            status="needs_grouping_review",
            reason=(
                f"New message arrived {int(gap_min)} min after {latest.report_code} "
                "without a complaint ref; kept separate for review."
            ),
        )

    return GroupingDecision(
        create_new=True,
        confidence=0.60,
        status="needs_grouping_review" if gap_min <= 25 else "confirmed",
        reason=f"Insufficient signal to merge safely into {latest.report_code}.",
    )
