from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Optional

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.session import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Organisation(Base):
    __tablename__ = "organisations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    slug: Mapped[str] = mapped_column(String(80), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(160))
    brand_label: Mapped[str] = mapped_column(String(120), default="Godrej Smartcare")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Technician(Base):
    __tablename__ = "technicians"
    __table_args__ = (UniqueConstraint("organisation_id", "code", name="uq_tech_org_code"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    organisation_id: Mapped[int] = mapped_column(ForeignKey("organisations.id"), index=True)
    code: Mapped[str] = mapped_column(String(40))
    name: Mapped[str] = mapped_column(String(120))
    phone: Mapped[Optional[str]] = mapped_column(String(24), nullable=True)
    service_area: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class WorkflowTemplate(Base):
    __tablename__ = "workflow_templates"
    __table_args__ = (
        UniqueConstraint("organisation_id", "category_key", name="uq_wf_org_cat"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    organisation_id: Mapped[int] = mapped_column(ForeignKey("organisations.id"), index=True)
    category_key: Mapped[str] = mapped_column(String(40), index=True)
    display_name: Mapped[str] = mapped_column(String(120))
    description: Mapped[str] = mapped_column(Text, default="")
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    versions: Mapped[list["WorkflowVersion"]] = relationship(
        back_populates="template",
        order_by="WorkflowVersion.version_number.desc()",
        cascade="all, delete-orphan",
    )


class WorkflowVersion(Base):
    __tablename__ = "workflow_versions"
    __table_args__ = (
        UniqueConstraint("template_id", "version_number", name="uq_wf_template_version"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    template_id: Mapped[int] = mapped_column(ForeignKey("workflow_templates.id"), index=True)
    version_number: Mapped[int] = mapped_column(Integer)
    config_json: Mapped[dict[str, Any]] = mapped_column(JSON)
    change_note: Mapped[str] = mapped_column(String(255), default="")
    created_by: Mapped[str] = mapped_column(String(80), default="system")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    template: Mapped["WorkflowTemplate"] = relationship(back_populates="versions")


class ServiceCall(Base):
    """Cached/mock CRM complaint record (Salesforce case / service order)."""

    __tablename__ = "service_calls"
    __table_args__ = (
        UniqueConstraint("organisation_id", "complaint_no", name="uq_call_org_complaint"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    organisation_id: Mapped[int] = mapped_column(ForeignKey("organisations.id"), index=True)
    crm_source: Mapped[str] = mapped_column(String(40), default="mock")
    external_id: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    complaint_no: Mapped[str] = mapped_column(String(64), index=True)
    job_category: Mapped[str] = mapped_column(String(40), index=True)
    customer_name: Mapped[str] = mapped_column(String(160))
    customer_mobile: Mapped[Optional[str]] = mapped_column(String(24), nullable=True, index=True)
    customer_area: Mapped[Optional[str]] = mapped_column(String(160), nullable=True)
    customer_address: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    pincode: Mapped[Optional[str]] = mapped_column(String(12), nullable=True)
    assigned_technician_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("technicians.id"), nullable=True
    )
    assigned_technician_name: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    product_type: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    model_no: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    idu_serial_no: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    odu_serial_no: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    visit_category: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    warranty_info: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    call_status: Mapped[str] = mapped_column(String(40), default="Open", index=True)
    pending_reason: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    crm_remarks: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    csn_code: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    created_date: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )
    crm_version: Mapped[int] = mapped_column(Integer, default=1)


class ReportSession(Base):
    """One grouped service-visit report assembled from 1+ messages and/or attachments."""

    __tablename__ = "report_sessions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    organisation_id: Mapped[int] = mapped_column(ForeignKey("organisations.id"), index=True)
    report_code: Mapped[str] = mapped_column(String(40), unique=True, index=True)
    technician_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("technicians.id"), nullable=True
    )
    technician_name: Mapped[str] = mapped_column(String(120), default="Unknown")
    job_category: Mapped[str] = mapped_column(String(40), index=True, default="pms")
    workflow_version_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("workflow_versions.id"), nullable=True
    )
    source_channel: Mapped[str] = mapped_column(String(40), default="manual_upload")
    complaint_hint: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)

    # Grouping metadata
    grouping_confidence: Mapped[float] = mapped_column(Float, default=1.0)
    grouping_status: Mapped[str] = mapped_column(String(40), default="confirmed")
    grouping_reason: Mapped[str] = mapped_column(String(255), default="")

    # Matching metadata
    matched_service_call_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("service_calls.id"), nullable=True
    )
    match_status: Mapped[str] = mapped_column(String(40), default="pending", index=True)
    match_confidence: Mapped[float] = mapped_column(Float, default=0.0)
    match_candidates_json: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)

    # Workflow outcome (kept separate: call_status vs pending_reason vs remarks)
    processing_status: Mapped[str] = mapped_column(String(40), default="received", index=True)
    eligibility_status: Mapped[str] = mapped_column(String(40), default="manual_review", index=True)
    proposed_call_status: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    proposed_pending_reason: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    proposed_remarks: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    # Final human-confirmed fields
    final_call_status: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    final_pending_reason: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    final_remarks: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    processed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )

    messages: Mapped[list["MessageEvent"]] = relationship(
        back_populates="report", order_by="MessageEvent.sent_at.asc()"
    )
    attachments: Mapped[list["Attachment"]] = relationship(
        back_populates="report", order_by="Attachment.id.asc()"
    )


class MessageEvent(Base):
    """Immutable raw technician message."""

    __tablename__ = "message_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    organisation_id: Mapped[int] = mapped_column(ForeignKey("organisations.id"), index=True)
    report_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("report_sessions.id"), nullable=True, index=True
    )
    technician_name: Mapped[str] = mapped_column(String(120), default="Unknown")
    source_channel: Mapped[str] = mapped_column(String(40), default="manual_upload")
    raw_text: Mapped[str] = mapped_column(Text)
    sent_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    ingested_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    content_hash: Mapped[str] = mapped_column(String(64), index=True)
    external_message_id: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)

    report: Mapped[Optional["ReportSession"]] = relationship(back_populates="messages")


class Attachment(Base):
    """Immutable metadata for an uploaded file; derived copies stored separately."""

    __tablename__ = "attachments"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    organisation_id: Mapped[int] = mapped_column(ForeignKey("organisations.id"), index=True)
    report_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("report_sessions.id"), nullable=True, index=True
    )
    original_filename: Mapped[str] = mapped_column(String(255))
    stored_path: Mapped[str] = mapped_column(String(500))
    derived_path: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    mime_type: Mapped[str] = mapped_column(String(100))
    size_bytes: Mapped[int] = mapped_column(Integer)
    sha256: Mapped[str] = mapped_column(String(64), index=True)
    perceptual_hash: Mapped[Optional[str]] = mapped_column(String(32), nullable=True, index=True)
    width: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    height: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    rotation_applied: Mapped[int] = mapped_column(Integer, default=0)
    blur_score: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    brightness: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    quality_flags_json: Mapped[list[str]] = mapped_column(JSON, default=list)
    is_duplicate: Mapped[bool] = mapped_column(Boolean, default=False)
    duplicate_of_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("attachments.id"), nullable=True
    )
    ocr_text: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    ocr_engine: Mapped[Optional[str]] = mapped_column(String(60), nullable=True)
    ocr_confidence: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    uploaded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    report: Mapped[Optional["ReportSession"]] = relationship(back_populates="attachments")
    classification: Mapped[Optional["DocumentClassification"]] = relationship(
        back_populates="attachment", uselist=False, cascade="all, delete-orphan"
    )


class DocumentClassification(Base):
    __tablename__ = "document_classifications"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    attachment_id: Mapped[int] = mapped_column(ForeignKey("attachments.id"), unique=True)
    predicted_label: Mapped[str] = mapped_column(String(60))
    confidence: Mapped[float] = mapped_column(Float, default=0.0)
    method: Mapped[str] = mapped_column(String(80), default="heuristic_cv")
    confirmed_label: Mapped[Optional[str]] = mapped_column(String(60), nullable=True)
    confirmed_by: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    notes: Mapped[str] = mapped_column(String(255), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    attachment: Mapped["Attachment"] = relationship(back_populates="classification")


class ExtractedField(Base):
    """Structured field extracted from OCR, image, or text with provenance."""

    __tablename__ = "extracted_fields"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    report_id: Mapped[int] = mapped_column(ForeignKey("report_sessions.id"), index=True)
    field_key: Mapped[str] = mapped_column(String(80), index=True)
    raw_value: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    normalised_value: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    confidence: Mapped[float] = mapped_column(Float, default=0.0)
    source_type: Mapped[str] = mapped_column(String(30))  # attachment | message | manual
    source_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    extraction_method: Mapped[str] = mapped_column(String(80))
    engine_version: Mapped[str] = mapped_column(String(60), default="v1")
    validation_status: Mapped[str] = mapped_column(String(30), default="pending")
    is_current: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ManualCorrection(Base):
    __tablename__ = "manual_corrections"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    report_id: Mapped[int] = mapped_column(ForeignKey("report_sessions.id"), index=True)
    field_key: Mapped[str] = mapped_column(String(80))
    old_value: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    new_value: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    corrected_by: Mapped[str] = mapped_column(String(80))
    reason: Mapped[str] = mapped_column(String(255), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class MessageInterpretation(Base):
    """Structured AI/parser interpretation kept separate from raw MessageEvent."""

    __tablename__ = "message_interpretations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    report_id: Mapped[int] = mapped_column(ForeignKey("report_sessions.id"), index=True)
    outcome: Mapped[str] = mapped_column(String(40))  # closed | pending | on_hold | cancelled | unclear
    pending_reason: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    required_spare: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    customer_informed: Mapped[Optional[bool]] = mapped_column(Boolean, nullable=True)
    contact_attempted: Mapped[bool] = mapped_column(Boolean, default=False)
    contradiction_flag: Mapped[bool] = mapped_column(Boolean, default=False)
    contradiction_detail: Mapped[str] = mapped_column(String(255), default="")
    summary: Mapped[str] = mapped_column(Text, default="")
    signals_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    confidence: Mapped[float] = mapped_column(Float, default=0.0)
    method: Mapped[str] = mapped_column(String(80), default="hinglish_rule_v1")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ValidationResult(Base):
    __tablename__ = "validation_results"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    report_id: Mapped[int] = mapped_column(ForeignKey("report_sessions.id"), index=True)
    workflow_version_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("workflow_versions.id"), nullable=True
    )
    eligibility: Mapped[str] = mapped_column(String(40))
    passed_count: Mapped[int] = mapped_column(Integer, default=0)
    failed_count: Mapped[int] = mapped_column(Integer, default=0)
    warning_count: Mapped[int] = mapped_column(Integer, default=0)
    checks_json: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    missing_docs_json: Mapped[list[str]] = mapped_column(JSON, default=list)
    missing_fields_json: Mapped[list[str]] = mapped_column(JSON, default=list)
    conflicts_json: Mapped[list[str]] = mapped_column(JSON, default=list)
    warnings_json: Mapped[list[str]] = mapped_column(JSON, default=list)
    evaluated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ReviewTask(Base):
    __tablename__ = "review_tasks"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    organisation_id: Mapped[int] = mapped_column(ForeignKey("organisations.id"), index=True)
    report_id: Mapped[int] = mapped_column(ForeignKey("report_sessions.id"), index=True)
    status: Mapped[str] = mapped_column(String(40), default="open", index=True)
    priority: Mapped[str] = mapped_column(String(20), default="normal")
    decision: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    reviewer: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    notes: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    decided_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)


class CrmTransaction(Base):
    """Approval-gated CRM write with explicit state machine and idempotency key."""

    __tablename__ = "crm_transactions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    organisation_id: Mapped[int] = mapped_column(ForeignKey("organisations.id"), index=True)
    report_id: Mapped[int] = mapped_column(ForeignKey("report_sessions.id"), index=True)
    service_call_id: Mapped[int] = mapped_column(ForeignKey("service_calls.id"), index=True)
    complaint_no: Mapped[str] = mapped_column(String(64), index=True)
    adapter_name: Mapped[str] = mapped_column(String(40), default="mock")
    idempotency_key: Mapped[str] = mapped_column(String(100), unique=True, index=True)

    # States: draft | awaiting_approval | approved | submitting | submitted | verified | failed | requires_manual_intervention
    state: Mapped[str] = mapped_column(String(40), default="awaiting_approval", index=True)
    expected_crm_version: Mapped[int] = mapped_column(Integer, default=1)
    before_snapshot_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    proposed_changes_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    submitted_changes_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    verification_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)

    approved_by: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    approved_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    submitted_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    verified_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    attempt_count: Mapped[int] = mapped_column(Integer, default=0)
    failure_reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    screenshot_path: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )


class AuditLog(Base):
    """Append-only operational audit trail."""

    __tablename__ = "audit_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    organisation_id: Mapped[int] = mapped_column(ForeignKey("organisations.id"), index=True)
    entity_type: Mapped[str] = mapped_column(String(40), index=True)
    entity_id: Mapped[int] = mapped_column(Integer, index=True)
    action: Mapped[str] = mapped_column(String(60), index=True)
    actor: Mapped[str] = mapped_column(String(80), default="system")
    detail_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
