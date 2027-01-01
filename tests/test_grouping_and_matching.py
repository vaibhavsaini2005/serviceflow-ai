from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from app.grouping.engine import decide_report_group
from app.matching.matcher import match_report_to_calls
from app.models.entities import ServiceCall
from app.schemas.contracts import ReportSubmissionRequest


def test_grouping_merges_same_ref_and_splits_different_refs(test_env):
    _cfg, db, pipe, org_id = test_env
    t0 = datetime.now(timezone.utc)
    with db.session() as s:
        r1 = pipe.ingest_and_process(
            s,
            ReportSubmissionRequest(
                technician_name="Rakesh Verma",
                job_category="pms",
                complaint_hint="700101",
                message_text="700101 ac wet service done",
                sent_at=t0,
            ),
        )
        # Same ref -> merges
        g_same = decide_report_group(
            s, org_id, "Rakesh Verma", "pms", t0 + timedelta(minutes=5), complaint_hint="700101"
        )
        assert g_same.create_new is False
        assert g_same.report_id == r1.id

        # Different ref -> splits
        g_diff = decide_report_group(
            s, org_id, "Rakesh Verma", "pms", t0 + timedelta(minutes=5), complaint_hint="700102"
        )
        assert g_diff.create_new is True

        # Second completion message from same tech with no ref -> splits to review instead of blind merge
        g_second = decide_report_group(
            s,
            org_id,
            "Rakesh Verma",
            "pms",
            t0 + timedelta(minutes=10),
            message_text="pms done",
        )
        assert g_second.create_new is True
        assert g_second.status == "needs_grouping_review"


def test_matcher_exact_conflict_multiple_and_missing(test_env):
    _cfg, db, _pipe, org_id = test_env
    with db.session() as s:
        calls = list(
            s.execute(select(ServiceCall).where(ServiceCall.organisation_id == org_id)).scalars()
        )

        # Exact match
        m_exact = match_report_to_calls(calls, {"service_order_no": "700101"}, "Rakesh Verma", "pms")
        assert m_exact.status == "exact"

        # Conflict: exact ID but wrong serial number
        m_conf = match_report_to_calls(
            calls,
            {"service_order_no": "700101", "idu_serial_no": "WRONGSERIAL999"},
            "Rakesh Verma",
            "pms",
        )
        assert m_conf.status == "conflict"

        # Missing reference
        m_miss = match_report_to_calls(calls, {}, "Rakesh Verma", "pms")
        assert m_miss.status == "missing_reference"

        # No match
        m_none = match_report_to_calls(calls, {"service_order_no": "999999"}, "Rakesh Verma", "pms")
        assert m_none.status == "no_match"

        # Multiple plausible candidates (same tech + same area, no complaint ID)
        s.add(
            ServiceCall(
                organisation_id=org_id,
                complaint_no="700998",
                job_category="pms",
                customer_name="Amit Kumar",
                customer_area="Uttam Nagar",
                assigned_technician_name="Rakesh Verma",
                call_status="Open",
            )
        )
        s.add(
            ServiceCall(
                organisation_id=org_id,
                complaint_no="700999",
                job_category="pms",
                customer_name="Amit Sharma",
                customer_area="Uttam Nagar",
                assigned_technician_name="Rakesh Verma",
                call_status="Open",
            )
        )
        s.flush()
        calls2 = list(
            s.execute(select(ServiceCall).where(ServiceCall.organisation_id == org_id)).scalars()
        )
        m_multi = match_report_to_calls(
            calls2,
            {"customer_name": "Amit", "address": "Uttam Nagar"},
            "Rakesh Verma",
            "pms",
        )
        assert m_multi.status == "multiple"
        assert m_multi.matched_service_call_id is None
