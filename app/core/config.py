from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parents[2]


def _as_bool(value: Optional[str], default: bool = False) -> bool:
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Settings:
    app_env: str = "development"
    log_level: str = "INFO"
    default_org_slug: str = "sai-air-cool"
    default_org_name: str = "Sai Air Cool"
    database_url: str = f"sqlite:///{(PROJECT_ROOT / 'data' / 'serviceflow.db').as_posix()}"
    data_dir: Path = PROJECT_ROOT / "data"
    upload_dir: Path = PROJECT_ROOT / "data" / "uploads"
    derived_dir: Path = PROJECT_ROOT / "data" / "derived"
    logs_dir: Path = PROJECT_ROOT / "logs"
    max_upload_mb: int = 15

    ocr_backend: str = "auto"
    tesseract_cmd: Optional[str] = None
    allow_cloud_ocr: bool = False
    cloud_ocr_provider: str = ""
    cloud_ocr_api_key: str = ""

    grouping_window_minutes: int = 90
    min_match_auto_confidence: float = 0.88

    crm_adapter: str = "mock"
    salesforce_automation_approved: bool = False
    salesforce_field_mapping_verified: bool = False
    salesforce_base_url: str = ""
    salesforce_storage_state_path: Path = PROJECT_ROOT / ".auth" / "salesforce_state.json"
    salesforce_headless: bool = False

    default_operator_name: str = "backoffice_ops"
    allowed_mime_types: tuple[str, ...] = field(
        default=("image/jpeg", "image/png", "image/webp", "application/pdf")
    )

    @property
    def max_upload_bytes(self) -> int:
        return self.max_upload_mb * 1024 * 1024

    def ensure_dirs(self) -> None:
        for d in (self.data_dir, self.upload_dir, self.derived_dir, self.logs_dir):
            d.mkdir(parents=True, exist_ok=True)


def _resolve_path(raw: Optional[str], fallback: Path) -> Path:
    if not raw:
        return fallback
    p = Path(raw)
    return p if p.is_absolute() else (PROJECT_ROOT / p).resolve()


def _resolve_db_url(raw: Optional[str]) -> str:
    if not raw:
        return f"sqlite:///{(PROJECT_ROOT / 'data' / 'serviceflow.db').as_posix()}"
    if raw.startswith("sqlite:///") and not raw.startswith("sqlite:////"):
        rel = raw.removeprefix("sqlite:///")
        if rel == ":memory:":
            return raw
        p = Path(rel)
        if not p.is_absolute() and ":" not in rel:
            p = (PROJECT_ROOT / p).resolve()
            return f"sqlite:///{p.as_posix()}"
    return raw


def load_settings(env_file: Optional[Path] = None) -> Settings:
    load_dotenv(env_file or (PROJECT_ROOT / ".env"), override=False)
    data_dir = _resolve_path(os.getenv("DATA_DIR"), PROJECT_ROOT / "data")
    return Settings(
        app_env=os.getenv("APP_ENV", "development"),
        log_level=os.getenv("LOG_LEVEL", "INFO"),
        default_org_slug=os.getenv("DEFAULT_ORG_SLUG", "sai-air-cool"),
        database_url=_resolve_db_url(os.getenv("DATABASE_URL")),
        data_dir=data_dir,
        upload_dir=_resolve_path(os.getenv("UPLOAD_DIR"), data_dir / "uploads"),
        derived_dir=_resolve_path(os.getenv("DERIVED_DIR"), data_dir / "derived"),
        logs_dir=_resolve_path(os.getenv("LOGS_DIR"), PROJECT_ROOT / "logs"),
        max_upload_mb=int(os.getenv("MAX_UPLOAD_MB", "15")),
        ocr_backend=os.getenv("OCR_BACKEND", "auto").strip().lower(),
        tesseract_cmd=os.getenv("TESSERACT_CMD") or None,
        allow_cloud_ocr=_as_bool(os.getenv("ALLOW_CLOUD_OCR"), False),
        cloud_ocr_provider=os.getenv("CLOUD_OCR_PROVIDER", "").strip().lower(),
        cloud_ocr_api_key=os.getenv("CLOUD_OCR_API_KEY", "").strip(),
        grouping_window_minutes=int(os.getenv("GROUPING_WINDOW_MINUTES", "90")),
        min_match_auto_confidence=float(os.getenv("MIN_MATCH_AUTO_CONFIDENCE", "0.88")),
        crm_adapter=os.getenv("CRM_ADAPTER", "mock").strip().lower(),
        salesforce_automation_approved=_as_bool(
            os.getenv("SALESFORCE_AUTOMATION_APPROVED"), False
        ),
        salesforce_field_mapping_verified=_as_bool(
            os.getenv("SALESFORCE_FIELD_MAPPING_VERIFIED"), False
        ),
        salesforce_base_url=os.getenv("SALESFORCE_BASE_URL", "").strip(),
        salesforce_storage_state_path=_resolve_path(
            os.getenv("SALESFORCE_STORAGE_STATE_PATH"),
            PROJECT_ROOT / ".auth" / "salesforce_state.json",
        ),
        salesforce_headless=_as_bool(os.getenv("SALESFORCE_HEADLESS"), False),
        default_operator_name=os.getenv("DEFAULT_OPERATOR_NAME", "backoffice_ops"),
    )


settings = load_settings()
