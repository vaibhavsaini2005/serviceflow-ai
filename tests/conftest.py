from __future__ import annotations

from pathlib import Path

import pytest

from app.core.config import Settings
from app.database.session import Database
from app.services.pipeline import ServiceFlowPipeline
from app.services.seed import seed_database


@pytest.fixture
def test_env(tmp_path: Path):
    cfg = Settings(
        app_env="test",
        database_url=f"sqlite:///{(tmp_path / 'test.db').as_posix()}",
        data_dir=tmp_path / "data",
        upload_dir=tmp_path / "data" / "uploads",
        derived_dir=tmp_path / "data" / "derived",
        logs_dir=tmp_path / "logs",
        ocr_backend="none",
        crm_adapter="mock",
    )
    cfg.ensure_dirs()
    db = Database(cfg.database_url)
    db.create_all()
    with db.session() as s:
        org_id = seed_database(s, cfg, include_demo_reports=False)
    pipe = ServiceFlowPipeline(cfg)
    yield cfg, db, pipe, org_id
    db.dispose()
