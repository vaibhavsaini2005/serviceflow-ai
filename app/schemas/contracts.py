from __future__ import annotations

from datetime import datetime
from typing import Any, Literal, Optional

from pydantic import BaseModel, Field

DocumentLabel = Literal[
    "jobsheet",
    "indoor_unit",
    "outdoor_unit",
    "product_id_label",
    "serial_label",
    "idu_serial_label",
    "odu_serial_label",
    "unrelated",
    "duplicate",
    "unknown",
]

MatchStatus = Literal[
    "exact",
    "probable",
    "multiple",
    "missing_reference",
    "no_match",
    "conflict",
]

EligibilityStatus = Literal[
    "ready_for_approval",
    "missing_information",
    "needs_clarification",
    "manual_review",
    "eligible_for_automation",
]

CrmTransactionState = Literal[
    "draft",
    "awaiting_approval",
    "approved",
    "submitting",
    "submitted",
    "verified",
    "failed",
    "requires_manual_intervention",
]


class OCRLine(BaseModel):
    text: str
    confidence: float = Field(ge=0.0, le=1.0, default=0.0)
    bbox: Optional[list[int]] = None


class OCRResult(BaseModel):
    engine: str
    version: str = "1.0"
    full_text: str = ""
    lines: list[OCRLine] = Field(default_factory=list)
    avg_confidence: float = Field(ge=0.0, le=1.0, default=0.0)
    runtime_ms: int = 0
    available: bool = True
    warning: str = ""


class ExtractedFieldDraft(BaseModel):
    field_key: str
    raw_value: Optional[str] = None
    normalised_value: Optional[str] = None
    confidence: float = Field(ge=0.0, le=1.0, default=0.0)
    source_type: Literal["attachment", "message", "manual"] = "attachment"
    source_id: Optional[int] = None
    extraction_method: str = "pattern_v1"
    engine_version: str = "1.0"
    validation_status: str = "ok"


class MessageInterpretationResult(BaseModel):
    outcome: Literal["closed", "pending", "on_hold", "cancelled", "unclear"]
    pending_reason: Optional[str] = None
    required_spare: Optional[str] = None
    customer_informed: Optional[bool] = None
    contact_attempted: bool = False
    contradiction_flag: bool = False
    contradiction_detail: str = ""
    summary: str = ""
    signals: dict[str, Any] = Field(default_factory=dict)
    confidence: float = Field(ge=0.0, le=1.0, default=0.0)
    method: str = "hinglish_rule_v1"


class GroupingDecision(BaseModel):
    report_id: Optional[int] = None
    create_new: bool = True
    confidence: float = Field(ge=0.0, le=1.0, default=0.0)
    status: Literal["confirmed", "needs_grouping_review"] = "confirmed"
    reason: str = ""


class MatchCandidate(BaseModel):
    service_call_id: int
    complaint_no: str
    customer_name: str
    customer_area: Optional[str] = None
    assigned_technician_name: Optional[str] = None
    job_category: str
    call_status: str
    score: float
    matched_signals: list[str] = Field(default_factory=list)
    conflicts: list[str] = Field(default_factory=list)


class MatchDecision(BaseModel):
    status: MatchStatus
    matched_service_call_id: Optional[int] = None
    confidence: float = Field(ge=0.0, le=1.0, default=0.0)
    candidates: list[MatchCandidate] = Field(default_factory=list)
    reason: str = ""


class ValidationCheck(BaseModel):
    key: str
    label: str
    status: Literal["pass", "fail", "warn"]
    detail: str


class ValidationOutcome(BaseModel):
    eligibility: EligibilityStatus
    checks: list[ValidationCheck] = Field(default_factory=list)
    missing_docs: list[str] = Field(default_factory=list)
    missing_fields: list[str] = Field(default_factory=list)
    conflicts: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    proposed_call_status: Optional[str] = None
    proposed_pending_reason: Optional[str] = None


class IngestedFileInput(BaseModel):
    filename: str
    mime_type: str
    content: bytes


class ReportSubmissionRequest(BaseModel):
    technician_name: str
    job_category: str = "pms"
    complaint_hint: Optional[str] = None
    message_text: str = ""
    sent_at: Optional[datetime] = None
    source_channel: str = "manual_upload"
    force_report_id: Optional[int] = None
    auto_group: bool = True
    files: list[IngestedFileInput] = Field(default_factory=list)


class FieldCorrectionInput(BaseModel):
    field_key: str
    new_value: Optional[str]
    reason: str = ""


class ReviewDecisionRequest(BaseModel):
    decision: Literal[
        "approve", "reject", "request_info", "escalate", "save_corrections"
    ]
    reviewer: str
    call_status: Optional[str] = None
    pending_reason: Optional[str] = None
    remarks: Optional[str] = None
    selected_service_call_id: Optional[int] = None
    corrections: list[FieldCorrectionInput] = Field(default_factory=list)
    notes: str = ""
