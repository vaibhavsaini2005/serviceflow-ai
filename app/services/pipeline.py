from __future__ import annotations

import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.logging import get_logger
from app.crm.mock_crm import MockCRMAdapter
from app.crm.salesforce_browser import get_crm_adapter
from app.extraction.godrej_jobsheet import extract_complaint_reference, extract_fields_from_text
from app.grouping.engine import decide_report_group
from app.image_processing.classifier import classify_document
from app.image_processing.pipeline import hamming_distance_hex, preprocess_image
from app.ingestion.service import (
    ManualUploadAdapter,
    save_attachment_file,
    save_message_event,
)
from app.matching.matcher import match_report_to_calls
from app.message_intelligence.parser import interpret_messages
from app.models.entities import (
    Attachment,
    AuditLog,
    CrmTransaction,
    DocumentClassification,
    ExtractedField,
    ManualCorrection,
    MessageEvent,
    MessageInterpretation,
    Organisation,
    ReportSession,
    ReviewTask,
    ServiceCall,
    Technician,
    ValidationResult,
    WorkflowVersion,
)
from app.ocr.engines import select_ocr_engine
from app.schemas.contracts import (
    MatchCandidate,
    MatchDecision,
    ReportSubmissionRequest,
    ReviewDecisionRequest,
)
from app.validation.engine import evaluate_report
from app.workflows.store import get_active_workflow, get_workflow_by_id

log = get_logger("pipeline")


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _generate_report_code() -> str:
    return f"RPT-{datetime.now(timezone.utc).strftime('%y%m%d')}-{uuid.uuid4().hex[:5].upper()}"


def _audit(
    session: Session,
    org_id: int,
    entity_type: str,
    entity_id: int,
    action: str,
    actor: str = "system",
    detail: Optional[dict[str, Any]] = None,
) -> None:
    session.add(
        AuditLog(
            organisation_id=org_id,
            entity_type=entity_type,
            entity_id=entity_id,
            action=action,
            actor=actor,
            detail_json=detail or {},
        )
    )


class ServiceFlowPipeline:
    """Shared application service used by both the Streamlit UI and FastAPI layer."""

    def __init__(self, settings: Settings):
        self.settings = settings
        self.settings.ensure_dirs()
        self.upload_adapter = ManualUploadAdapter()

    def get_default_org(self, session: Session) -> Organisation:
        org = session.execute(
            select(Organisation).where(Organisation.slug == self.settings.default_org_slug)
        ).scalar_one_or_none()
        if org is None:
            org = Organisation(
                slug=self.settings.default_org_slug,
                name=self.settings.default_org_name,
                brand_label="Godrej Smartcare",
            )
            session.add(org)
            session.flush()
        return org

    def _find_or_create_technician(
        self, session: Session, org_id: int, name: str
    ) -> Optional[Technician]:
        cleaned = (name or "").strip()
        if not cleaned or cleaned.lower() == "unknown":
            return None
        existing = session.execute(
            select(Technician).where(
                Technician.organisation_id == org_id,
                Technician.name.ilike(cleaned),
            )
        ).scalars().first()
        if existing:
            return existing
        code = f"T-{uuid.uuid4().hex[:4].upper()}"
        tech = Technician(organisation_id=org_id, code=code, name=cleaned, active=True)
        session.add(tech)
        session.flush()
        return tech

    def _current_fields(
        self, session: Session, report_id: int
    ) -> tuple[dict[str, Optional[str]], dict[str, float]]:
        rows = session.execute(
            select(ExtractedField)
            .where(ExtractedField.report_id == report_id, ExtractedField.is_current.is_(True))
            .order_by(ExtractedField.id.asc())
        ).scalars().all()
        values: dict[str, Optional[str]] = {}
        confs: dict[str, float] = {}
        for r in rows:
            val = r.normalised_value if r.normalised_value is not None else r.raw_value
            prev_conf = confs.get(r.field_key, -1.0)
            # Manual values always supersede automated extractions.
            if r.source_type == "manual" or r.confidence >= prev_conf:
                values[r.field_key] = val
                confs[r.field_key] = 1.0 if r.source_type == "manual" else r.confidence
        return values, confs

    def _upsert_extracted_field(
        self,
        session: Session,
        report_id: int,
        field_key: str,
        raw_value: Optional[str],
        normalised_value: Optional[str],
        confidence: float,
        source_type: str,
        source_id: Optional[int],
        method: str,
        engine_version: str,
        validation_status: str = "ok",
    ) -> None:
        existing_manual = session.execute(
            select(ExtractedField).where(
                ExtractedField.report_id == report_id,
                ExtractedField.field_key == field_key,
                ExtractedField.source_type == "manual",
                ExtractedField.is_current.is_(True),
            )
        ).scalars().first()
        # Never overwrite an explicit human correction during reprocessing.
        if existing_manual and source_type != "manual":
            return

        if source_type == "manual":
            for old in session.execute(
                select(ExtractedField).where(
                    ExtractedField.report_id == report_id,
                    ExtractedField.field_key == field_key,
                    ExtractedField.is_current.is_(True),
                )
            ).scalars():
                old.is_current = False

        session.add(
            ExtractedField(
                report_id=report_id,
                field_key=field_key,
                raw_value=raw_value,
                normalised_value=normalised_value,
                confidence=confidence,
                source_type=source_type,
                source_id=source_id,
                extraction_method=method,
                engine_version=engine_version,
                validation_status=validation_status,
                is_current=True,
            )
        )

    def ingest_and_process(
        self,
        session: Session,
        request: ReportSubmissionRequest,
        actor: Optional[str] = None,
        seeded_manual_fields: Optional[dict[str, tuple[str, float]]] = None,
    ) -> ReportSession:
        org = self.get_default_org(session)
        payload = self.upload_adapter.normalize(request)
        actor_name = actor or self.settings.default_operator_name

        # 1. Decide report group
        group_dec = decide_report_group(
            session=session,
            organisation_id=org.id,
            technician_name=payload.technician_name,
            job_category=payload.job_category,
            sent_at=payload.sent_at or _utcnow(),
            complaint_hint=payload.complaint_hint,
            message_text=payload.message_text,
            force_report_id=request.force_report_id,
            auto_group=request.auto_group,
            window_minutes=self.settings.grouping_window_minutes,
        )

        ref_hint = (
            payload.complaint_hint
            or extract_complaint_reference(payload.message_text)
        )

        if group_dec.create_new or group_dec.report_id is None:
            wf = get_active_workflow(session, org.id, payload.job_category)
            tech = self._find_or_create_technician(session, org.id, payload.technician_name)
            report = ReportSession(
                organisation_id=org.id,
                report_code=_generate_report_code(),
                technician_id=tech.id if tech else None,
                technician_name=payload.technician_name,
                job_category=payload.job_category,
                workflow_version_id=wf.id if wf else None,
                source_channel=payload.source_channel,
                complaint_hint=ref_hint.upper() if ref_hint else None,
                grouping_confidence=group_dec.confidence,
                grouping_status=group_dec.status,
                grouping_reason=group_dec.reason,
                processing_status="processing",
                received_at=payload.sent_at or _utcnow(),
            )
            session.add(report)
            session.flush()
            _audit(
                session,
                org.id,
                "report",
                report.id,
                "report_created",
                actor=actor_name,
                detail={
                    "report_code": report.report_code,
                    "job_category": report.job_category,
                    "grouping_reason": group_dec.reason,
                },
            )
        else:
            report = session.get(ReportSession, group_dec.report_id)
            assert report is not None
            if group_dec.status == "needs_grouping_review":
                report.grouping_status = "needs_grouping_review"
                report.grouping_confidence = min(report.grouping_confidence, group_dec.confidence)
                report.grouping_reason = group_dec.reason
            if ref_hint and not report.complaint_hint:
                report.complaint_hint = ref_hint.upper()
            _audit(
                session,
                org.id,
                "report",
                report.id,
                "evidence_grouped_into_report",
                actor=actor_name,
                detail={"reason": group_dec.reason, "confidence": group_dec.confidence},
            )

        # 2. Save immutable message event
        msg_obj: Optional[MessageEvent] = None
        if payload.message_text:
            msg_obj = save_message_event(
                session=session,
                organisation_id=org.id,
                report_id=report.id,
                technician_name=payload.technician_name,
                source_channel=payload.source_channel,
                raw_text=payload.message_text,
                sent_at=payload.sent_at or _utcnow(),
            )

        # 3. Save immutable attachments & run preprocessing + OCR + classification
        ocr_engine = select_ocr_engine(self.settings)
        existing_hashes = [
            (a.id, a.perceptual_hash)
            for a in session.execute(
                select(Attachment).where(
                    Attachment.organisation_id == org.id,
                    Attachment.perceptual_hash.is_not(None),
                )
            ).scalars()
        ]

        for f_in in payload.files:
            att = save_attachment_file(
                session=session,
                settings=self.settings,
                organisation_id=org.id,
                org_slug=org.slug,
                report_id=report.id,
                file_input=f_in,
            )
            if att.mime_type.startswith("image/"):
                key = Path(att.stored_path).stem
                proc = preprocess_image(
                    source_path=Path(att.stored_path),
                    derived_dir=self.settings.derived_dir / org.slug,
                    attachment_key=key,
                )
                att.derived_path = str(proc.derived_path.resolve()) if proc.derived_path else None
                att.width = proc.width
                att.height = proc.height
                att.rotation_applied = proc.rotation_applied
                att.blur_score = proc.blur_score
                att.brightness = proc.brightness
                att.perceptual_hash = proc.perceptual_hash
                att.quality_flags_json = proc.quality_flags

                # Near-duplicate detection via perceptual dHash (distance <= 4)
                if not att.is_duplicate:
                    for other_id, other_hash in existing_hashes:
                        if other_id != att.id and hamming_distance_hex(proc.perceptual_hash, other_hash) <= 4:
                            att.is_duplicate = True
                            att.duplicate_of_id = other_id
                            break
                existing_hashes.append((att.id, proc.perceptual_hash))

                # OCR on enhanced working copy (never overwrites original)
                ocr_target = proc.ocr_image_path or Path(att.stored_path)
                ocr_res = ocr_engine.extract(ocr_target)
                att.ocr_text = ocr_res.full_text
                att.ocr_engine = ocr_res.engine
                att.ocr_confidence = ocr_res.avg_confidence

                cls = classify_document(
                    image_path=proc.derived_path,
                    filename=att.original_filename,
                    ocr_text=ocr_res.full_text,
                    is_duplicate=att.is_duplicate,
                )
                session.add(
                    DocumentClassification(
                        attachment_id=att.id,
                        predicted_label=cls.label,
                        confidence=cls.confidence,
                        method=cls.method,
                        notes=cls.notes,
                    )
                )

                # Structured field extraction from OCR text
                if ocr_res.full_text.strip():
                    for draft in extract_fields_from_text(
                        ocr_res.full_text,
                        source_type="attachment",
                        source_id=att.id,
                        base_confidence=max(0.5, ocr_res.avg_confidence),
                        method=f"ocr_{ocr_res.engine}",
                    ):
                        self._upsert_extracted_field(
                            session,
                            report.id,
                            draft.field_key,
                            draft.raw_value,
                            draft.normalised_value,
                            draft.confidence,
                            draft.source_type,
                            draft.source_id,
                            draft.extraction_method,
                            draft.engine_version,
                            draft.validation_status,
                        )
            else:
                # Non-image attachment (e.g., PDF)
                session.add(
                    DocumentClassification(
                        attachment_id=att.id,
                        predicted_label="duplicate" if att.is_duplicate else "jobsheet",
                        confidence=0.99 if att.is_duplicate else 0.55,
                        method="mime_type_hint",
                        notes="PDF uploaded — preview manually before closing.",
                    )
                )

        # 4. Extract structured field hints from the raw message too
        if msg_obj is not None:
            for draft in extract_fields_from_text(
                msg_obj.raw_text,
                source_type="message",
                source_id=msg_obj.id,
                base_confidence=0.80,
                method="message_pattern",
            ):
                self._upsert_extracted_field(
                    session,
                    report.id,
                    draft.field_key,
                    draft.raw_value,
                    draft.normalised_value,
                    draft.confidence,
                    draft.source_type,
                    draft.source_id,
                    draft.extraction_method,
                    draft.engine_version,
                    draft.validation_status,
                )

        # Optional pre-seeded extracted values for synthetic offline demo records
        if seeded_manual_fields:
            for fk, (val, conf) in seeded_manual_fields.items():
                self._upsert_extracted_field(
                    session,
                    report.id,
                    fk,
                    val,
                    val,
                    conf,
                    "attachment",
                    None,
                    "synthetic_fixture_ocr",
                    "demo_v1",
                    "ok",
                )

        # Flush all newly created classifications, messages, attachments, and extracted
        # fields before re-running validation (sessionmaker uses autoflush=False).
        session.flush()
        session.expire_all()

        # 5. Re-run message interpretation, matching, and deterministic validation
        self.evaluate_and_refresh(session, report.id)
        log.info("Processed report %s (eligibility=%s)", report.report_code, report.eligibility_status)
        return report

    def evaluate_and_refresh(
        self,
        session: Session,
        report_id: int,
        override_call_status: Optional[str] = None,
        override_pending_reason: Optional[str] = None,
        selected_service_call_id: Optional[int] = None,
    ) -> ValidationResult:
        report = session.get(ReportSession, report_id)
        assert report is not None

        wf_ver: Optional[WorkflowVersion] = (
            get_workflow_by_id(session, report.workflow_version_id)
            if report.workflow_version_id
            else get_active_workflow(session, report.organisation_id, report.job_category)
        )
        if wf_ver and report.workflow_version_id is None:
            report.workflow_version_id = wf_ver.id
        wf_cfg = wf_ver.config_json if wf_ver else {}

        # Messages -> structured interpretation (keep historical row cleanly)
        msgs = list(
            session.execute(
                select(MessageEvent)
                .where(MessageEvent.report_id == report.id)
                .order_by(MessageEvent.sent_at.asc())
            ).scalars()
        )
        interp = interpret_messages([m.raw_text for m in msgs])
        session.add(
            MessageInterpretation(
                report_id=report.id,
                outcome=interp.outcome,
                pending_reason=interp.pending_reason,
                required_spare=interp.required_spare,
                customer_informed=interp.customer_informed,
                contact_attempted=interp.contact_attempted,
                contradiction_flag=interp.contradiction_flag,
                contradiction_detail=interp.contradiction_detail,
                summary=interp.summary,
                signals_json=interp.signals,
                confidence=interp.confidence,
                method=interp.method,
            )
        )

        # Current extracted fields
        field_values, field_confs = self._current_fields(session, report.id)
        if report.complaint_hint and not field_values.get("service_order_no"):
            field_values["service_order_no"] = report.complaint_hint
            field_confs["service_order_no"] = 0.85

        # Document types & image quality
        atts = list(
            session.execute(
                select(Attachment).where(Attachment.report_id == report.id)
            ).scalars()
        )
        present_docs: list[str] = []
        quality_flags: list[str] = []
        has_dup = False
        for att in atts:
            if att.is_duplicate:
                has_dup = True
            quality_flags.extend(att.quality_flags_json or [])
            cls = att.classification
            if cls:
                label = cls.confirmed_label or cls.predicted_label
                present_docs.append(label)

        # Complaint matching (respect manual selection if provided)
        crm = get_crm_adapter(self.settings)
        calls = crm.list_open_calls(session, report.organisation_id)
        if selected_service_call_id is not None:
            chosen = crm.get_call_by_id(session, report.organisation_id, selected_service_call_id)
            if chosen:
                match_dec = MatchDecision(
                    status="exact",
                    matched_service_call_id=chosen.id,
                    confidence=1.0,
                    candidates=[
                        MatchCandidate(
                            service_call_id=chosen.id,
                            complaint_no=chosen.complaint_no,
                            customer_name=chosen.customer_name,
                            customer_area=chosen.customer_area,
                            assigned_technician_name=chosen.assigned_technician_name,
                            job_category=chosen.job_category,
                            call_status=chosen.call_status,
                            score=1.0,
                            matched_signals=["manual_selection"],
                        )
                    ],
                    reason=f"Manually linked to complaint {chosen.complaint_no}.",
                )
            else:
                match_dec = match_report_to_calls(
                    calls, field_values, report.technician_name, report.job_category, report.complaint_hint
                )
        else:
            match_dec = match_report_to_calls(
                calls, field_values, report.technician_name, report.job_category, report.complaint_hint
            )

        report.matched_service_call_id = match_dec.matched_service_call_id
        report.match_status = match_dec.status
        report.match_confidence = match_dec.confidence
        report.match_candidates_json = [c.model_dump() for c in match_dec.candidates]

        crm_call_status: Optional[str] = None
        if match_dec.matched_service_call_id:
            sc = session.get(ServiceCall, match_dec.matched_service_call_id)
            crm_call_status = sc.call_status if sc else None

        val = evaluate_report(
            workflow_config=wf_cfg,
            present_docs=present_docs,
            field_values=field_values,
            field_confidences=field_confs,
            match_decision=match_dec,
            interpretation=interp,
            grouping_status=report.grouping_status,
            quality_flags=quality_flags,
            has_duplicate_attachment=has_dup,
            crm_call_status=crm_call_status,
            override_call_status=override_call_status or report.final_call_status,
            override_pending_reason=override_pending_reason or report.final_pending_reason,
        )

        report.proposed_call_status = val.proposed_call_status
        report.proposed_pending_reason = val.proposed_pending_reason
        report.proposed_remarks = interp.summary
        report.eligibility_status = val.eligibility
        report.processing_status = "awaiting_review"
        report.processed_at = _utcnow()

        vr = ValidationResult(
            report_id=report.id,
            workflow_version_id=wf_ver.id if wf_ver else None,
            eligibility=val.eligibility,
            passed_count=sum(1 for c in val.checks if c.status == "pass"),
            failed_count=sum(1 for c in val.checks if c.status == "fail"),
            warning_count=sum(1 for c in val.checks if c.status == "warn"),
            checks_json=[c.model_dump() for c in val.checks],
            missing_docs_json=val.missing_docs,
            missing_fields_json=val.missing_fields,
            conflicts_json=val.conflicts,
            warnings_json=val.warnings,
        )
        session.add(vr)
        session.flush()

        # Ensure an open review task exists
        open_task = session.execute(
            select(ReviewTask).where(
                ReviewTask.report_id == report.id,
                ReviewTask.status.in_(["open", "escalated", "info_requested"]),
            )
        ).scalars().first()
        if open_task is None:
            priority = "high" if val.conflicts or interp.contradiction_flag else "normal"
            session.add(
                ReviewTask(
                    organisation_id=report.organisation_id,
                    report_id=report.id,
                    status="open",
                    priority=priority,
                )
            )
        return vr

    def apply_review_decision(
        self,
        session: Session,
        report_id: int,
        request: ReviewDecisionRequest,
    ) -> tuple[ReportSession, Optional[CrmTransaction]]:
        report = session.get(ReportSession, report_id)
        if report is None:
            raise ValueError(f"Report {report_id} not found.")

        # 1. Record manual corrections with audit trail
        cur_vals, _ = self._current_fields(session, report.id)
        for corr in request.corrections:
            old_val = cur_vals.get(corr.field_key)
            new_val = (corr.new_value or "").strip() or None
            if old_val == new_val:
                continue
            session.add(
                ManualCorrection(
                    report_id=report.id,
                    field_key=corr.field_key,
                    old_value=old_val,
                    new_value=new_val,
                    corrected_by=request.reviewer,
                    reason=corr.reason or "Manual reviewer correction",
                )
            )
            self._upsert_extracted_field(
                session=session,
                report_id=report.id,
                field_key=corr.field_key,
                raw_value=new_val,
                normalised_value=new_val,
                confidence=1.0,
                source_type="manual",
                source_id=None,
                method="human_correction",
                engine_version="manual",
                validation_status="verified",
            )
            if corr.field_key == "service_order_no" and new_val:
                report.complaint_hint = new_val.upper()
            _audit(
                session,
                report.organisation_id,
                "report",
                report.id,
                "field_corrected",
                actor=request.reviewer,
                detail={
                    "field_key": corr.field_key,
                    "old_value": old_val,
                    "new_value": new_val,
                },
            )

        if request.call_status:
            report.final_call_status = request.call_status
        if request.pending_reason is not None:
            report.final_pending_reason = (
                None if request.call_status == "Closed" else (request.pending_reason or None)
            )
        if request.remarks is not None:
            report.final_remarks = request.remarks

        if request.decision == "save_corrections":
            self.evaluate_and_refresh(
                session,
                report.id,
                override_call_status=request.call_status,
                override_pending_reason=request.pending_reason,
                selected_service_call_id=request.selected_service_call_id,
            )
            report.grouping_status = "confirmed"
            return report, None

        # Re-evaluate before terminal decisions
        self.evaluate_and_refresh(
            session,
            report.id,
            override_call_status=request.call_status,
            override_pending_reason=request.pending_reason,
            selected_service_call_id=request.selected_service_call_id,
        )

        task = session.execute(
            select(ReviewTask)
            .where(ReviewTask.report_id == report.id)
            .order_by(desc(ReviewTask.id))
        ).scalars().first()

        crm_tx: Optional[CrmTransaction] = None
        if request.decision == "approve":
            if report.matched_service_call_id is None:
                raise ValueError(
                    "Cannot approve without linking to an exact CRM complaint."
                )
            if report.match_status in {"multiple", "no_match", "missing_reference"}:
                raise ValueError(
                    f"Cannot approve while complaint match is '{report.match_status}'. Select a complaint first."
                )
            final_status = report.final_call_status or report.proposed_call_status
            if not final_status:
                raise ValueError("Choose a Call Status before approving.")

            call = session.get(ServiceCall, report.matched_service_call_id)
            assert call is not None

            # Idempotency key prevents duplicate submission for the same report & complaint & target status.
            final_reason = (
                None
                if final_status == "Closed"
                else (report.final_pending_reason or report.proposed_pending_reason)
            )
            idem_key = f"rpt-{report.id}-call-{call.complaint_no}-st-{final_status}"
            existing_tx = session.execute(
                select(CrmTransaction).where(CrmTransaction.idempotency_key == idem_key)
            ).scalar_one_or_none()
            if existing_tx and existing_tx.state in {"verified", "submitted", "submitting", "approved"}:
                raise ValueError(
                    f"Duplicate update blocked: transaction #{existing_tx.id} already exists ({existing_tx.state})."
                )

            field_vals, _ = self._current_fields(session, report.id)
            final_remarks = (
                report.final_remarks
                if report.final_remarks is not None
                else (report.proposed_remarks or "")
            )
            proposed_changes: dict[str, Any] = {
                "call_status": final_status,
                "pending_reason": final_reason,
                "crm_remarks": final_remarks,
            }
            for optional_key in ("csn_code", "idu_serial_no", "odu_serial_no", "model_no"):
                if field_vals.get(optional_key):
                    proposed_changes[optional_key] = field_vals[optional_key]

            before_snap = {
                "call_status": call.call_status,
                "pending_reason": call.pending_reason,
                "crm_remarks": call.crm_remarks,
                "csn_code": call.csn_code,
                "crm_version": call.crm_version,
            }

            crm_tx = existing_tx or CrmTransaction(
                organisation_id=report.organisation_id,
                report_id=report.id,
                service_call_id=call.id,
                complaint_no=call.complaint_no,
                adapter_name=self.settings.crm_adapter,
                idempotency_key=idem_key,
                state="approved",
                expected_crm_version=call.crm_version,
                before_snapshot_json=before_snap,
                proposed_changes_json=proposed_changes,
                approved_by=request.reviewer,
                approved_at=_utcnow(),
            )
            if existing_tx:
                crm_tx.state = "approved"
                crm_tx.proposed_changes_json = proposed_changes
                crm_tx.approved_by = request.reviewer
                crm_tx.approved_at = _utcnow()
                crm_tx.failure_reason = None
            else:
                session.add(crm_tx)
            session.flush()

            report.final_call_status = final_status
            report.final_pending_reason = final_reason
            report.final_remarks = final_remarks
            report.grouping_status = "confirmed"
            report.processing_status = "approved"
            if task:
                task.status = "completed"
                task.decision = "approve"
                task.reviewer = request.reviewer
                task.notes = request.notes
                task.decided_at = _utcnow()
            _audit(
                session,
                report.organisation_id,
                "crm_transaction",
                crm_tx.id,
                "approved_for_crm",
                actor=request.reviewer,
                detail={"complaint_no": call.complaint_no, "changes": proposed_changes},
            )
        elif request.decision == "reject":
            report.processing_status = "rejected"
            if task:
                task.status = "completed"
                task.decision = "reject"
                task.reviewer = request.reviewer
                task.notes = request.notes
                task.decided_at = _utcnow()
            _audit(session, report.organisation_id, "report", report.id, "rejected", actor=request.reviewer, detail={"notes": request.notes})
        elif request.decision == "request_info":
            report.processing_status = "info_requested"
            if task:
                task.status = "info_requested"
                task.decision = "request_info"
                task.reviewer = request.reviewer
                task.notes = request.notes
                task.decided_at = _utcnow()
            _audit(session, report.organisation_id, "report", report.id, "info_requested", actor=request.reviewer, detail={"notes": request.notes})
        elif request.decision == "escalate":
            report.processing_status = "escalated"
            if task:
                task.status = "escalated"
                task.priority = "high"
                task.decision = "escalate"
                task.reviewer = request.reviewer
                task.notes = request.notes
                task.decided_at = _utcnow()
            _audit(session, report.organisation_id, "report", report.id, "escalated", actor=request.reviewer, detail={"notes": request.notes})

        return report, crm_tx

    def execute_crm_transaction(
        self,
        session: Session,
        tx_id: int,
        actor: str,
        adapter_override: Optional[str] = None,
        simulate_mode: str = "normal",
    ) -> CrmTransaction:
        tx = session.get(CrmTransaction, tx_id)
        if tx is None:
            raise ValueError(f"Transaction {tx_id} not found.")
        if tx.state == "verified":
            raise ValueError("Transaction is already verified; duplicate submission blocked.")
        if tx.state not in {"approved", "failed", "requires_manual_intervention"}:
            raise ValueError(f"Transaction in state '{tx.state}' cannot be submitted.")
        if not tx.approved_by:
            raise ValueError("Transaction has no explicit approval record.")

        call = session.get(ServiceCall, tx.service_call_id)
        if call is None:
            tx.state = "requires_manual_intervention"
            tx.failure_reason = "Linked service call record no longer exists."
            return tx

        tx.state = "submitting"
        tx.attempt_count += 1
        session.flush()

        adapter = (
            MockCRMAdapter(simulate_mode=simulate_mode)
            if (adapter_override == "mock" or self.settings.crm_adapter == "mock")
            else get_crm_adapter(self.settings, simulate_mode=simulate_mode)
        )
        tx.adapter_name = adapter.name

        res = adapter.apply_update(
            session=session,
            organisation_id=tx.organisation_id,
            service_call=call,
            changes=tx.proposed_changes_json,
            expected_version=tx.expected_crm_version,
            idempotency_key=tx.idempotency_key,
            approved_by=tx.approved_by,
        )

        tx.state = res.state
        tx.submitted_changes_json = res.submitted_changes
        tx.verification_json = res.verification
        tx.failure_reason = res.failure_reason
        tx.screenshot_path = res.screenshot_path
        if res.success:
            tx.submitted_at = _utcnow()
            tx.verified_at = _utcnow()
            report = session.get(ReportSession, tx.report_id)
            if report:
                report.processing_status = "synced"
        else:
            report = session.get(ReportSession, tx.report_id)
            if report:
                report.processing_status = "crm_failed"

        _audit(
            session,
            tx.organisation_id,
            "crm_transaction",
            tx.id,
            f"crm_{res.state}",
            actor=actor,
            detail={
                "adapter": adapter.name,
                "attempt": tx.attempt_count,
                "complaint_no": tx.complaint_no,
                "failure_reason": res.failure_reason,
            },
        )
        return tx

    def override_document_label(
        self,
        session: Session,
        attachment_id: int,
        new_label: str,
        actor: str,
    ) -> None:
        att = session.get(Attachment, attachment_id)
        if att is None:
            raise ValueError(f"Attachment {attachment_id} not found.")
        cls = att.classification
        if cls is None:
            cls = DocumentClassification(
                attachment_id=att.id,
                predicted_label="unknown",
                confidence=0.0,
                method="manual",
            )
            session.add(cls)
        old = cls.confirmed_label or cls.predicted_label
        cls.confirmed_label = new_label
        cls.confirmed_by = actor
        session.flush()
        session.expire_all()
        if att.report_id:
            _audit(
                session,
                att.organisation_id,
                "attachment",
                att.id,
                "document_reclassified",
                actor=actor,
                detail={"old_label": old, "new_label": new_label},
            )
            self.evaluate_and_refresh(session, att.report_id)
