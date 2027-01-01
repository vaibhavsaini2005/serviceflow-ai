from __future__ import annotations

import pytest

from app.core.config import Settings
from app.crm.salesforce_browser import SalesforceBrowserAdapter
from app.models.entities import ServiceCall
from app.schemas.contracts import (
    FieldCorrectionInput,
    IngestedFileInput,
    ReportSubmissionRequest,
    ReviewDecisionRequest,
)
from app.services.seed import generate_synthetic_jobsheet_png, generate_synthetic_unit_png


def test_end_to_end_pms_approval_and_duplicate_guard(test_env):
    _cfg, db, pipe, _org_id = test_env
    sheet = generate_synthetic_jobsheet_png(
        "700101", "Anil Mehta", "Uttam Nagar", "9811100101",
        "22IC18UTC3-220M", "230201001-2024-00101", "21-05-26", "01-01-27",
        "Rakesh Verma", "window AC wet service done", "418",
    )
    with db.session() as s:
        rpt = pipe.ingest_and_process(
            s,
            ReportSubmissionRequest(
                technician_name="Rakesh Verma",
                job_category="pms",
                complaint_hint="700101",
                message_text="700101 ac wet service done csn 418",
                files=[IngestedFileInput(filename="jobsheet_700101.png", mime_type="image/png", content=sheet)],
            ),
        )
        # Missing visit_date & job_description until OCR runs -> missing_information honestly
        assert rpt.match_status == "exact"

        # Reviewer fills missing fields and approves
        rpt, tx = pipe.apply_review_decision(
            s,
            rpt.id,
            ReviewDecisionRequest(
                decision="approve",
                reviewer="vaibhav",
                call_status="Closed",
                remarks="PMS wet service done, CSN 418 verified",
                corrections=[
                    FieldCorrectionInput(field_key="visit_date", new_value="2027-01-01"),
                    FieldCorrectionInput(field_key="job_description", new_value="Window AC wet service done"),
                ],
            ),
        )
        assert tx is not None
        assert tx.state == "approved"

        # Execute simulated network timeout -> failed (retryable)
        tx_fail = pipe.execute_crm_transaction(s, tx.id, actor="vaibhav", simulate_mode="network_error")
        assert tx_fail.state == "failed"
        assert tx_fail.attempt_count == 1

        # Retry normally -> verified
        tx_ok = pipe.execute_crm_transaction(s, tx.id, actor="vaibhav", simulate_mode="normal")
        assert tx_ok.state == "verified"
        assert tx_ok.attempt_count == 2

        call = s.get(ServiceCall, tx_ok.service_call_id)
        assert call.call_status == "Closed"
        assert call.pending_reason is None

        # Duplicate submission MUST be blocked
        with pytest.raises(ValueError, match="duplicate"):
            pipe.execute_crm_transaction(s, tx.id, actor="vaibhav")


def test_stale_crm_version_blocks_overwrite(test_env):
    _cfg, db, pipe, _org_id = test_env
    with db.session() as s:
        rpt = pipe.ingest_and_process(
            s,
            ReportSubmissionRequest(
                technician_name="Imran Khan",
                job_category="pms",
                complaint_hint="700102",
                message_text="700102 call not pick pending",
            ),
        )
        _, tx = pipe.apply_review_decision(
            s,
            rpt.id,
            ReviewDecisionRequest(
                decision="approve",
                reviewer="ops",
                call_status="Pending",
                pending_reason="Call not picked",
            ),
        )
        assert tx is not None
        # Simulate someone editing the complaint in Salesforce directly
        call = s.get(ServiceCall, tx.service_call_id)
        call.crm_version += 1
        s.flush()

        tx_after = pipe.execute_crm_transaction(s, tx.id, actor="ops")
        assert tx_after.state == "requires_manual_intervention"
        assert "changed since review" in (tx_after.failure_reason or "").lower()


def test_installation_workflow_requires_unit_photos(test_env):
    _cfg, db, pipe, _org_id = test_env
    with db.session() as s:
        rpt = pipe.ingest_and_process(
            s,
            ReportSubmissionRequest(
                technician_name="Rakesh Verma",
                job_category="installation",
                complaint_hint="700201",
                message_text="700201 instal done cust ok",
                files=[
                    IngestedFileInput(
                        filename="indoor_unit.png",
                        mime_type="image/png",
                        content=generate_synthetic_unit_png("Indoor", "Demo"),
                    )
                ],
            ),
        )
        # Missing jobsheet + outdoor_unit -> cannot be ready_for_approval
        assert rpt.eligibility_status == "missing_information"


def test_seeded_demo_700101_is_ready_for_approval(tmp_path):
    from app.database.session import Database
    from app.models.entities import ReportSession
    from app.services.seed import seed_database
    from sqlalchemy import select

    cfg = Settings(
        app_env="test",
        database_url=f"sqlite:///{(tmp_path / 'seed.db').as_posix()}",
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
        seed_database(s, cfg, include_demo_reports=True)
        r700101 = s.execute(
            select(ReportSession).where(ReportSession.complaint_hint == "700101")
        ).scalar_one()
        assert r700101.match_status == "exact"
        assert r700101.proposed_call_status == "Closed"
        assert r700101.eligibility_status == "ready_for_approval"
    db.dispose()


def test_salesforce_browser_adapter_refuses_unapproved_writes(test_env):
    cfg, db, _pipe, _org_id = test_env
    sf = SalesforceBrowserAdapter(
        Settings(
            database_url=cfg.database_url,
            salesforce_automation_approved=False,
            salesforce_field_mapping_verified=False,
        )
    )
    report = sf.readiness_report()
    assert report["ready_for_writes"] is False
    assert len(report["issues"]) >= 3
