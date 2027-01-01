from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.crm.base import BaseCRMAdapter, CrmUpdateResult
from app.models.entities import ServiceCall

_ALLOWED_UPDATE_FIELDS = {
    "call_status",
    "pending_reason",
    "crm_remarks",
    "csn_code",
    "idu_serial_no",
    "odu_serial_no",
    "model_no",
}


class MockCRMAdapter(BaseCRMAdapter):
    """Local database-backed mock CRM simulating Godrej Salesforce operations safely."""

    name = "mock"

    def __init__(self, simulate_mode: str = "normal"):
        # simulate_mode: normal | network_error | session_expired
        self.simulate_mode = simulate_mode

    def list_open_calls(self, session: Session, organisation_id: int) -> list[ServiceCall]:
        stmt = (
            select(ServiceCall)
            .where(ServiceCall.organisation_id == organisation_id)
            .order_by(ServiceCall.complaint_no.asc())
        )
        return list(session.execute(stmt).scalars().all())

    def get_call_by_id(
        self, session: Session, organisation_id: int, service_call_id: int
    ) -> Optional[ServiceCall]:
        call = session.get(ServiceCall, service_call_id)
        if call and call.organisation_id == organisation_id:
            return call
        return None

    def apply_update(
        self,
        session: Session,
        organisation_id: int,
        service_call: ServiceCall,
        changes: dict[str, Any],
        expected_version: int,
        idempotency_key: str,
        approved_by: Optional[str] = None,
    ) -> CrmUpdateResult:
        if not approved_by:
            return CrmUpdateResult(
                success=False,
                state="requires_manual_intervention",
                failure_reason="Explicit human approval is required before CRM submission.",
            )

        if self.simulate_mode == "session_expired":
            return CrmUpdateResult(
                success=False,
                state="requires_manual_intervention",
                failure_reason="Simulated Salesforce session expired — sign in again before retrying.",
            )

        if self.simulate_mode == "network_error":
            return CrmUpdateResult(
                success=False,
                state="failed",
                failure_reason="Simulated network timeout while saving complaint update.",
            )

        if service_call.organisation_id != organisation_id:
            return CrmUpdateResult(
                success=False,
                state="requires_manual_intervention",
                failure_reason="Tenant mismatch blocked CRM write.",
            )

        if service_call.crm_version != expected_version:
            return CrmUpdateResult(
                success=False,
                state="requires_manual_intervention",
                failure_reason=(
                    f"CRM record changed since review (expected v{expected_version}, "
                    f"found v{service_call.crm_version}). Re-review before submitting."
                ),
            )

        applied: dict[str, Any] = {}
        for key, value in changes.items():
            if key not in _ALLOWED_UPDATE_FIELDS:
                continue
            if value is None and key != "pending_reason":
                continue
            setattr(service_call, key, value)
            applied[key] = value

        # Clear pending_reason automatically when closing
        if applied.get("call_status") == "Closed":
            service_call.pending_reason = None
            applied["pending_reason"] = None

        service_call.crm_version += 1
        service_call.updated_at = datetime.now(timezone.utc)
        session.flush()

        # Verify persisted values read back match submitted changes
        verified_fields: dict[str, bool] = {}
        for key, expected_val in applied.items():
            actual_val = getattr(service_call, key)
            verified_fields[key] = actual_val == expected_val

        all_ok = all(verified_fields.values())
        return CrmUpdateResult(
            success=all_ok,
            state="verified" if all_ok else "failed",
            submitted_changes=applied,
            verification={
                "idempotency_key": idempotency_key,
                "crm_version_after": service_call.crm_version,
                "field_checks": verified_fields,
                "verified_at": datetime.now(timezone.utc).isoformat(),
            },
            failure_reason=None if all_ok else "Post-write verification detected mismatch.",
        )
