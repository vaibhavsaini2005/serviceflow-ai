from __future__ import annotations

from sqlalchemy import select

from app.models.entities import ReportSession, WorkflowVersion
from app.schemas.contracts import ReportSubmissionRequest
from app.workflows.store import get_active_workflow, publish_workflow_version


def test_workflow_versioning_preserves_old_report_version(test_env):
    _cfg, db, pipe, org_id = test_env
    with db.session() as s:
        v1 = get_active_workflow(s, org_id, "pms")
        assert v1 is not None and v1.version_number == 1

        rpt1 = pipe.ingest_and_process(
            s,
            ReportSubmissionRequest(
                technician_name="Imran Khan",
                job_category="pms",
                complaint_hint="700102",
                message_text="700102 call not pick",
            ),
        )
        assert rpt1.workflow_version_id == v1.id

        new_cfg = dict(v1.config_json)
        new_cfg["rules"] = {**new_cfg["rules"], "require_csn_to_close": True}
        v2 = publish_workflow_version(
            s, org_id, "pms", new_cfg, actor="owner", change_note="Require CSN"
        )
        assert v2.version_number == 2

        rpt2 = pipe.ingest_and_process(
            s,
            ReportSubmissionRequest(
                technician_name="Sandeep Yadav",
                job_category="pms",
                complaint_hint="700103",
                message_text="700103 pms done",
                auto_group=False,
            ),
        )
        s.refresh(rpt1)
        assert rpt1.workflow_version_id == v1.id
        assert rpt2.workflow_version_id == v2.id
        all_vers = s.execute(select(WorkflowVersion).where(WorkflowVersion.template_id == v1.template_id)).scalars().all()
        assert len(all_vers) == 2


def test_fastapi_endpoints_smoke():
    from fastapi.testclient import TestClient
    from app.api.main import app

    client = TestClient(app)
    r_health = client.get("/health")
    assert r_health.status_code == 200
    assert r_health.json()["status"] == "ok"

    r_calls = client.get("/calls")
    assert r_calls.status_code == 200
    assert isinstance(r_calls.json(), list)
    assert len(r_calls.json()) >= 1

    r_wf = client.get("/workflows")
    assert r_wf.status_code == 200
    cats = {w["category_key"] for w in r_wf.json()}
    assert {"pms", "installation"}.issubset(cats)
