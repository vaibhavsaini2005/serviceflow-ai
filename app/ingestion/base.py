from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional

from app.schemas.contracts import IngestedFileInput


@dataclass
class IncomingReportPayload:
    source_channel: str
    technician_name: str
    job_category: str
    message_text: str = ""
    complaint_hint: Optional[str] = None
    sent_at: Optional[datetime] = None
    files: list[IngestedFileInput] = field(default_factory=list)
    external_message_id: Optional[str] = None


class BaseChannelAdapter(ABC):
    """Replaceable channel edge (manual upload now; approved WhatsApp/webhook later)."""

    channel_name: str = "base"

    @abstractmethod
    def normalize(self, raw_input: object) -> IncomingReportPayload:
        raise NotImplementedError
