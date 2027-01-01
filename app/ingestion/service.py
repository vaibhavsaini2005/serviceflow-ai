from __future__ import annotations

import hashlib
import mimetypes
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.ingestion.base import BaseChannelAdapter, IncomingReportPayload
from app.models.entities import Attachment, MessageEvent
from app.schemas.contracts import IngestedFileInput, ReportSubmissionRequest

SAFE_EXTS = {
    "image/jpeg": ".jpg",
    "image/png": ".png",
    "image/webp": ".webp",
    "application/pdf": ".pdf",
}

_EXT_TO_MIME = {
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".webp": "image/webp",
    ".pdf": "application/pdf",
}

_FILENAME_CLEAN_RE = re.compile(r"[^a-zA-Z0-9._-]+")


class ManualUploadAdapter(BaseChannelAdapter):
    channel_name = "manual_upload"

    def normalize(self, raw_input: object) -> IncomingReportPayload:
        if not isinstance(raw_input, ReportSubmissionRequest):
            raise TypeError("Expected ReportSubmissionRequest")
        return IncomingReportPayload(
            source_channel=raw_input.source_channel or self.channel_name,
            technician_name=(raw_input.technician_name or "Unknown").strip(),
            job_category=(raw_input.job_category or "pms").strip().lower(),
            message_text=(raw_input.message_text or "").strip(),
            complaint_hint=(raw_input.complaint_hint or "").strip() or None,
            sent_at=raw_input.sent_at or datetime.now(timezone.utc),
            files=list(raw_input.files),
        )


def detect_mime(filename: str, declared_mime: Optional[str], content: bytes) -> str:
    """Validate actual file magic bytes first, then fallback to extension/declared type."""
    if content.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if content.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if content[:4] == b"RIFF" and content[8:12] == b"WEBP":
        return "image/webp"
    if content.startswith(b"%PDF-"):
        return "application/pdf"
    ext = Path(filename).suffix.lower()
    if ext in _EXT_TO_MIME:
        return _EXT_TO_MIME[ext]
    if declared_mime and declared_mime in SAFE_EXTS:
        return declared_mime
    guessed, _ = mimetypes.guess_type(filename)
    return guessed or "application/octet-stream"


def sanitize_filename(name: str) -> str:
    base = Path(name).name or "upload.bin"
    cleaned = _FILENAME_CLEAN_RE.sub("_", base).strip("._")
    return cleaned[:120] or "upload.bin"


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def save_message_event(
    session: Session,
    organisation_id: int,
    report_id: Optional[int],
    technician_name: str,
    source_channel: str,
    raw_text: str,
    sent_at: datetime,
    external_message_id: Optional[str] = None,
) -> MessageEvent:
    digest = hashlib.sha256(
        f"{organisation_id}|{technician_name}|{sent_at.isoformat()}|{raw_text}".encode(
            "utf-8"
        )
    ).hexdigest()
    msg = MessageEvent(
        organisation_id=organisation_id,
        report_id=report_id,
        technician_name=technician_name,
        source_channel=source_channel,
        raw_text=raw_text,
        sent_at=sent_at,
        content_hash=digest,
        external_message_id=external_message_id,
    )
    session.add(msg)
    session.flush()
    return msg


def save_attachment_file(
    session: Session,
    settings: Settings,
    organisation_id: int,
    org_slug: str,
    report_id: Optional[int],
    file_input: IngestedFileInput,
) -> Attachment:
    if not file_input.content:
        raise ValueError(f"Empty file uploaded: {file_input.filename}")
    if len(file_input.content) > settings.max_upload_bytes:
        raise ValueError(
            f"File exceeds {settings.max_upload_mb} MB limit: {file_input.filename}"
        )

    mime = detect_mime(file_input.filename, file_input.mime_type, file_input.content)
    if mime not in settings.allowed_mime_types:
        raise ValueError(
            f"Unsupported file type '{mime}' for '{file_input.filename}'. "
            f"Allowed: {', '.join(settings.allowed_mime_types)}"
        )

    digest = sha256_bytes(file_input.content)
    existing_dup = session.execute(
        select(Attachment)
        .where(
            Attachment.organisation_id == organisation_id,
            Attachment.sha256 == digest,
        )
        .order_by(Attachment.id.asc())
    ).scalars().first()

    month_dir = datetime.now(timezone.utc).strftime("%Y-%m")
    target_dir = settings.upload_dir / org_slug / month_dir
    target_dir.mkdir(parents=True, exist_ok=True)
    safe_name = sanitize_filename(file_input.filename)
    ext = SAFE_EXTS[mime]
    stored_path = target_dir / f"{uuid.uuid4().hex}{ext}"
    stored_path.write_bytes(file_input.content)

    att = Attachment(
        organisation_id=organisation_id,
        report_id=report_id,
        original_filename=safe_name,
        stored_path=str(stored_path.resolve()),
        mime_type=mime,
        size_bytes=len(file_input.content),
        sha256=digest,
        is_duplicate=existing_dup is not None,
        duplicate_of_id=existing_dup.id if existing_dup is not None else None,
    )
    session.add(att)
    session.flush()
    return att
