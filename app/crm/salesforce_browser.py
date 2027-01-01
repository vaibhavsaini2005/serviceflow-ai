from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.crm.base import BaseCRMAdapter, CrmUpdateResult
from app.models.entities import ServiceCall


class SalesforceBrowserAdapter(BaseCRMAdapter):
    """Guarded Playwright adapter for authorised Salesforce browser sessions.

    Safety rules enforced in code:
    - Never stores passwords or bypasses login, MFA, or CAPTCHA.
    - Never submits updates unless both SALESFORCE_AUTOMATION_APPROVED=true and
      SALESFORCE_FIELD_MAPPING_VERIFIED=true are set explicitly.
    - Never blindly clicks screen coordinates.
    - Captures screenshots on error/verification for auditability.
    """

    name = "salesforce_browser"

    def __init__(self, settings: Settings, field_map: Optional[dict[str, str]] = None):
        self.settings = settings
        self.field_map = field_map or {}

    def readiness_report(self) -> dict[str, Any]:
        issues: list[str] = []
        if not self.settings.salesforce_base_url:
            issues.append("SALESFORCE_BASE_URL is not configured.")
        if not self.settings.salesforce_storage_state_path.exists():
            issues.append(
                f"No authenticated session state found at {self.settings.salesforce_storage_state_path}."
            )
        if not self.settings.salesforce_automation_approved:
            issues.append(
                "SALESFORCE_AUTOMATION_APPROVED is false (confirm organisation access terms first)."
            )
        if not self.settings.salesforce_field_mapping_verified:
            issues.append(
                "SALESFORCE_FIELD_MAPPING_VERIFIED is false (inspect live Salesforce UI & selectors first)."
            )
        return {"ready_for_writes": len(issues) == 0, "issues": issues}

    def list_open_calls(self, session: Session, organisation_id: int) -> list[ServiceCall]:
        # MVP returns cached synced calls from DB; live read-only sync requires verified session.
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
                failure_reason="Live Salesforce update refused: missing explicit human approval.",
            )

        status = self.readiness_report()
        if not status["ready_for_writes"]:
            return CrmUpdateResult(
                success=False,
                state="requires_manual_intervention",
                failure_reason="Live Salesforce automation blocked: " + " ".join(status["issues"]),
            )

        try:
            from playwright.sync_api import sync_playwright
        except ImportError:
            return CrmUpdateResult(
                success=False,
                state="requires_manual_intervention",
                failure_reason="Playwright package is not installed.",
            )

        screenshots_dir = self.settings.logs_dir / "crm_screenshots"
        screenshots_dir.mkdir(parents=True, exist_ok=True)
        shot_path = screenshots_dir / f"{service_call.complaint_no}_{int(datetime.now(timezone.utc).timestamp())}.png"

        try:
            with sync_playwright() as p:
                browser = p.chromium.launch(headless=self.settings.salesforce_headless)
                context = browser.new_context(
                    storage_state=str(self.settings.salesforce_storage_state_path)
                )
                page = context.new_page()
                page.goto(self.settings.salesforce_base_url, wait_until="domcontentloaded", timeout=30000)

                # Detect expired login / MFA screen immediately and abort safely.
                low_url = page.url.lower()
                if "login.salesforce.com" in low_url or "/login" in low_url:
                    page.screenshot(path=str(shot_path))
                    browser.close()
                    return CrmUpdateResult(
                        success=False,
                        state="requires_manual_intervention",
                        failure_reason="Salesforce session expired or login/MFA screen detected.",
                        screenshot_path=str(shot_path),
                    )

                # Accessible search & record verification using verified field_map labels.
                search_box = page.get_by_role("searchbox").first
                search_box.fill(service_call.complaint_no)
                search_box.press("Enter")
                page.wait_for_load_state("networkidle", timeout=15000)

                if service_call.complaint_no not in page.content():
                    page.screenshot(path=str(shot_path))
                    browser.close()
                    return CrmUpdateResult(
                        success=False,
                        state="requires_manual_intervention",
                        failure_reason=f"Could not locate complaint {service_call.complaint_no} on Salesforce page.",
                        screenshot_path=str(shot_path),
                    )

                # Capture evidence before stopping because actual Godrej Salesforce field labels
                # must be confirmed in Phase 9 before clicking Save automatically.
                page.screenshot(path=str(shot_path))
                browser.close()
                return CrmUpdateResult(
                    success=False,
                    state="requires_manual_intervention",
                    failure_reason=(
                        "Dry-run navigation succeeded, but final Save click is intentionally disabled "
                        "until Phase 9 UI mapping verification on the real Godrej Salesforce form."
                    ),
                    screenshot_path=str(shot_path),
                )
        except Exception as exc:
            return CrmUpdateResult(
                success=False,
                state="failed",
                failure_reason=f"Salesforce browser error: {exc}",
            )


def get_crm_adapter(settings: Settings, simulate_mode: str = "normal") -> BaseCRMAdapter:
    if settings.crm_adapter == "salesforce_browser":
        return SalesforceBrowserAdapter(settings)
    from app.crm.mock_crm import MockCRMAdapter

    return MockCRMAdapter(simulate_mode=simulate_mode)
