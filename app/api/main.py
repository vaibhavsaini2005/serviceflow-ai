from __future__ import annotations

from typing import Optional

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from sqlalchemy import desc, select

from app import __version__
from app.core.config import load_settings
from app.core.logging import setup_logging
from app.database.session import Database
from app.models.entities import (
    AuditLog,
    CrmTransaction,
    ReportSession,
    ServiceCall,
    ValidationResult,
)
from app.ocr.engines import list_ocr_availability
from app.schemas.contracts import (
    IngestedFileInput,
    ReportSubmissionRequest,
    ReviewDecisionRequest,
)
from app.services.pipeline import ServiceFlowPipeline
from app.services.seed import seed_database
from app.workflows.store import list_workflow_templates

settings = load_settings()
settings.ensure_dirs()
setup_logging(settings.log_level, settings.logs_dir)

db = Database(settings.database_url)
db.create_all()
with db.session() as _s:
    seed_database(_s, settings, include_demo_reports=False)

pipeline = ServiceFlowPipeline(settings)

app = FastAPI(
    title="ServiceFlow AI API",
    version=__version__,
    description="Internal service-centre workflow automation backend.",
)


@app.get("/health")
def health() -> dict:
    return {
        "status": "ok",
        "version": __version__,
        "crm_adapter": settings.crm_adapter,
        "ocr": list_ocr_availability(settings),
    }


@app.get("/calls")
def list_calls(status: Optional[str] = None) -> list[dict]:
    with db.session() as s:
        org = pipeline.get_default_org(s)
        q = select(ServiceCall).where(ServiceCall.organisation_id == org.id)
        if status:
            q = q.where(ServiceCall.call_status == status)
        rows = s.execute(q.order_by(ServiceCall.complaint_no.asc())).scalars().all()
        return [
            {
                "id": c.id,
                "complaint_no": c.complaint_no,
                "job_category": c.job_category,
                "customer_name": c.customer_name,
                "customer_area": c.customer_area,
                "assigned_technician_name": c.assigned_technician_name,
                "call_status": c.call_status,
                "pending_reason": c.pending_reason,
                "crm_version": c.crm_version,
            }
            for c in rows
        ]


@app.get("/reports")
def list_reports() -> list[dict]:
    with db.session() as s:
        org = pipeline.get_default_org(s)
        rows = s.execute(
            select(ReportSession)
            .where(ReportSession.organisation_id == org.id)
            .order_by(desc(ReportSession.received_at))
        ).scalars().all()
        return [
            {
                "id": r.id,
                "report_code": r.report_code,
                "technician_name": r.technician_name,
                "job_category": r.job_category,
                "complaint_hint": r.complaint_hint,
                "processing_status": r.processing_status,
                "eligibility_status": r.eligibility_status,
                "match_status": r.match_status,
                "proposed_call_status": r.proposed_call_status,
                "proposed_pending_reason": r.proposed_pending_reason,
                "received_at": r.received_at.isoformat(),
            }
            for r in rows
        ]


@app.post("/reports")
async def create_report(
    technician_name: str = Form(...),
    job_category: str = Form("pms"),
    complaint_hint: Optional[str] = Form(None),
    message_text: str = Form(""),
    auto_group: bool = Form(True),
    files: list[UploadFile] = File(default=[]),
) -> dict:
    ingested: list[IngestedFileInput] = []
    for f in files:
        content = await f.read()
        ingested.append(
            IngestedFileInput(
                filename=f.filename or "upload.jpg",
                mime_type=f.content_type or "application/octet-stream",
                content=content,
            )
        )
    try:
        with db.session() as s:
            rpt = pipeline.ingest_and_process(
                s,
                ReportSubmissionRequest(
                    technician_name=technician_name,
                    job_category=job_category,
                    complaint_hint=complaint_hint,
                    message_text=message_text,
                    auto_group=auto_group,
                    files=ingested,
                ),
            )
            val = s.execute(
                select(ValidationResult)
                .where(ValidationResult.report_id == rpt.id)
                .order_by(desc(ValidationResult.id))
            ).scalars().first()
            return {
                "id": rpt.id,
                "report_code": rpt.report_code,
                "eligibility": rpt.eligibility_status,
                "match_status": rpt.match_status,
                "proposed_call_status": rpt.proposed_call_status,
                "proposed_pending_reason": rpt.proposed_pending_reason,
                "missing_docs": val.missing_docs_json if val else [],
                "missing_fields": val.missing_fields_json if val else [],
                "warnings": val.warnings_json if val else [],
            }
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/reports/{report_id}/review")
def review_report(report_id: int, req: ReviewDecisionRequest) -> dict:
    try:
        with db.session() as s:
            rpt, tx = pipeline.apply_review_decision(s, report_id, req)
            return {
                "report_id": rpt.id,
                "processing_status": rpt.processing_status,
                "eligibility_status": rpt.eligibility_status,
                "crm_transaction_id": tx.id if tx else None,
                "crm_transaction_state": tx.state if tx else None,
            }
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/crm/transactions/{tx_id}/submit")
def submit_transaction(tx_id: int, actor: str = "backoffice_ops", simulate_mode: str = "normal") -> dict:
    try:
        with db.session() as s:
            tx = pipeline.execute_crm_transaction(
                s, tx_id, actor=actor, simulate_mode=simulate_mode
            )
            return {
                "id": tx.id,
                "state": tx.state,
                "attempt_count": tx.attempt_count,
                "failure_reason": tx.failure_reason,
                "verification": tx.verification_json,
            }
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/workflows")
def get_workflows() -> list[dict]:
    with db.session() as s:
        org = pipeline.get_default_org(s)
        templates = list_workflow_templates(s, org.id)
        out = []
        for t in templates:
            active = next((v for v in t.versions if v.is_active), None)
            out.append(
                {
                    "category_key": t.category_key,
                    "display_name": t.display_name,
                    "active_version": active.version_number if active else None,
                    "config": active.config_json if active else None,
                }
            )
        return out


@app.get("/audit")
def get_audit(limit: int = 50) -> list[dict]:
    with db.session() as s:
        org = pipeline.get_default_org(s)
        rows = s.execute(
            select(AuditLog)
            .where(AuditLog.organisation_id == org.id)
            .order_by(desc(AuditLog.id))
            .limit(min(limit, 200))
        ).scalars().all()
        return [
            {
                "id": a.id,
                "entity_type": a.entity_type,
                "entity_id": a.entity_id,
                "action": a.action,
                "actor": a.actor,
                "detail": a.detail_json,
                "created_at": a.created_at.isoformat(),
            }
            for a in rows
        ]
