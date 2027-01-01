from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Optional

from sqlalchemy.orm import Session

from app.models.entities import ServiceCall


@dataclass
class CrmUpdateResult:
    success: bool
    state: str  # verified | submitted | failed | requires_manual_intervention
    submitted_changes: dict[str, Any] = field(default_factory=dict)
    verification: dict[str, Any] = field(default_factory=dict)
    failure_reason: Optional[str] = None
    screenshot_path: Optional[str] = None


class BaseCRMAdapter(ABC):
    name: str = "base"

    @abstractmethod
    def list_open_calls(self, session: Session, organisation_id: int) -> list[ServiceCall]:
        raise NotImplementedError

    @abstractmethod
    def get_call_by_id(
        self, session: Session, organisation_id: int, service_call_id: int
    ) -> Optional[ServiceCall]:
        raise NotImplementedError

    @abstractmethod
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
        raise NotImplementedError
