from __future__ import annotations

import html
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

import pandas as pd
import streamlit as st
from sqlalchemy import desc, select

# Ensure project root is importable when launched directly via `streamlit run app/dashboard/dashboard.py`
ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.core.config import load_settings
from app.core.logging import setup_logging
from app.crm.salesforce_browser import SalesforceBrowserAdapter
from app.dashboard.theme import CSS, pretty_label, status_chip
from app.database.session import Database
from app.models.entities import (
    Attachment,
    AuditLog,
    CrmTransaction,
    ExtractedField,
    ManualCorrection,
    MessageEvent,
    MessageInterpretation,
    ReportSession,
    ServiceCall,
    Technician,
    ValidationResult,
    WorkflowTemplate,
    WorkflowVersion,
)
from app.ocr.engines import list_ocr_availability
from app.schemas.contracts import (
    FieldCorrectionInput,
    IngestedFileInput,
    ReportSubmissionRequest,
    ReviewDecisionRequest,
)
from app.services.pipeline import ServiceFlowPipeline
from app.services.seed import seed_database
from app.workflows.store import (
    get_active_workflow,
    list_workflow_templates,
    publish_workflow_version,
)

DOC_LABELS = [
    "jobsheet",
    "indoor_unit",
    "outdoor_unit",
    "product_id_label",
    "serial_label",
    "idu_serial_label",
    "odu_serial_label",
    "unrelated",
    "duplicate",
    "unknown",
]

st.set_page_config(
    page_title="ServiceFlow — Sai Air Cool",
    layout="wide",
    initial_sidebar_state="expanded",
)
st.markdown(CSS, unsafe_allow_html=True)


@st.cache_resource
def get_runtime() -> tuple[Any, Database, ServiceFlowPipeline]:
    cfg = load_settings()
    cfg.ensure_dirs()
    setup_logging(cfg.log_level, cfg.logs_dir)
    db = Database(cfg.database_url)
    db.create_all()
    with db.session() as s:
        seed_database(s, cfg, include_demo_reports=True)
    return cfg, db, ServiceFlowPipeline(cfg)


settings, db, pipeline = get_runtime()


def _header(title: str, subtitle: str) -> None:
    st.markdown(
        f'<div class="sf-header"><h1 class="sf-title">{html.escape(title)}</h1>'
        f'<p class="sf-sub">{html.escape(subtitle)}</p></div>',
        unsafe_allow_html=True,
    )


def _fmt_dt(dt: Optional[datetime]) -> str:
    if dt is None:
        return "—"
    return dt.astimezone().strftime("%d %b %Y, %H:%M")


def _get_org_id() -> int:
    with db.session() as s:
        return pipeline.get_default_org(s).id


def _load_latest_fields(session, report_id: int) -> dict[str, ExtractedField]:
    rows = session.execute(
        select(ExtractedField)
        .where(ExtractedField.report_id == report_id, ExtractedField.is_current.is_(True))
        .order_by(ExtractedField.id.asc())
    ).scalars().all()
    out: dict[str, ExtractedField] = {}
    for r in rows:
        prev = out.get(r.field_key)
        if prev is None or r.source_type == "manual" or (prev.source_type != "manual" and r.confidence >= prev.confidence):
            out[r.field_key] = r
    return out


# ---------------- Sidebar ----------------
with st.sidebar:
    st.markdown(
        '<div class="sf-brand">'
        '<div class="sf-brand-name">Sai Air Cool · ServiceFlow</div>'
        '<div class="sf-brand-sub">Godrej Smartcare back-office desk</div>'
        "</div>",
        unsafe_allow_html=True,
    )

    pages = [
        "Overview",
        "Upload Report",
        "Review Queue",
        "CRM Sync",
        "Workflows",
        "Audit Log",
    ]
    if "nav_page" not in st.session_state:
        st.session_state["nav_page"] = "Overview"

    page = st.radio(
        "Workspace",
        pages,
        index=pages.index(st.session_state["nav_page"]),
        label_visibility="collapsed",
    )
    st.session_state["nav_page"] = page

    operator_name = st.text_input(
        "Operator name",
        value=st.session_state.get("operator_name", settings.default_operator_name),
        help="Recorded on every correction, approval, and CRM action.",
    ).strip() or settings.default_operator_name
    st.session_state["operator_name"] = operator_name

    ocr_avail = list_ocr_availability(settings)
    active_ocr = next(
        (k for k in ("tesseract", "paddleocr", "easyocr") if ocr_avail.get(k)),
        None,
    )
    ocr_line = (
        f"OCR engine: <strong>{active_ocr}</strong>"
        if active_ocr
        else "OCR engine: <strong>manual entry</strong> (Tesseract not installed)"
    )
    crm_line = (
        "CRM mode: <strong>Salesforce (guarded)</strong>"
        if settings.crm_adapter == "salesforce_browser"
        else "CRM mode: <strong>Mock Salesforce</strong>"
    )
    st.markdown(
        f'<div class="sf-sidebar-note">{crm_line}<br>{ocr_line}<br>'
        "Live CRM writes always require explicit approval.</div>",
        unsafe_allow_html=True,
    )


# ---------------- Page: Overview ----------------
if page == "Overview":
    _header("Operations overview", "Current intake, review backlog, and CRM update status.")
    org_id = _get_org_id()

    with db.session() as s:
        reports = list(
            s.execute(
                select(ReportSession)
                .where(ReportSession.organisation_id == org_id)
                .order_by(desc(ReportSession.received_at))
            ).scalars()
        )
        txs = list(
            s.execute(
                select(CrmTransaction).where(CrmTransaction.organisation_id == org_id)
            ).scalars()
        )
        calls = list(
            s.execute(
                select(ServiceCall).where(ServiceCall.organisation_id == org_id)
            ).scalars()
        )

    awaiting = sum(1 for r in reports if r.processing_status in {"awaiting_review", "info_requested", "escalated"})
    pending_outcomes = sum(1 for r in reports if (r.final_call_status or r.proposed_call_status) == "Pending")
    crm_failed = sum(1 for t in txs if t.state in {"failed", "requires_manual_intervention"})
    crm_verified = sum(1 for t in txs if t.state == "verified")
    open_calls = sum(1 for c in calls if c.call_status == "Open")

    st.markdown(
        f'<div class="sf-kpi-row">'
        f'<div class="sf-kpi"><div class="sf-kpi-label">Reports received</div>'
        f'<div class="sf-kpi-value">{len(reports)}</div>'
        f'<div class="sf-kpi-note">{open_calls} open CRM calls</div></div>'
        f'<div class="sf-kpi"><div class="sf-kpi-label">Awaiting review</div>'
        f'<div class="sf-kpi-value">{awaiting}</div>'
        f'<div class="sf-kpi-note">Needs operator check</div></div>'
        f'<div class="sf-kpi"><div class="sf-kpi-label">Pending visits</div>'
        f'<div class="sf-kpi-value">{pending_outcomes}</div>'
        f'<div class="sf-kpi-note">Not ready to close</div></div>'
        f'<div class="sf-kpi"><div class="sf-kpi-label">CRM verified</div>'
        f'<div class="sf-kpi-value">{crm_verified}</div>'
        f'<div class="sf-kpi-note">Updated &amp; checked</div></div>'
        f'<div class="sf-kpi"><div class="sf-kpi-label">CRM failures</div>'
        f'<div class="sf-kpi-value">{crm_failed}</div>'
        f'<div class="sf-kpi-note">Action required</div></div>'
        f'</div>',
        unsafe_allow_html=True,
    )

    col_left, col_right = st.columns([1.65, 1.0], gap="large")
    with col_left:
        st.markdown("##### Recent incoming reports")
        if reports:
            rows = []
            for r in reports[:15]:
                rows.append(
                    {
                        "Report": r.report_code,
                        "SO / Hint": r.complaint_hint or "—",
                        "Technician": r.technician_name,
                        "Category": r.job_category.upper(),
                        "Match": pretty_label(r.match_status),
                        "Outcome": r.final_call_status or r.proposed_call_status or "Unclear",
                        "Eligibility": pretty_label(r.eligibility_status),
                        "Received": _fmt_dt(r.received_at),
                    }
                )
            st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)
        else:
            st.info("No reports uploaded yet. Use 'Upload Report' to ingest the first visit.")

    with col_right:
        st.markdown("##### Open CRM complaint snapshot")
        open_rows = [
            {
                "Complaint": c.complaint_no,
                "Customer": c.customer_name,
                "Area": c.customer_area or "—",
                "Category": c.job_category.upper(),
                "Status": c.call_status,
            }
            for c in calls[:12]
        ]
        st.dataframe(pd.DataFrame(open_rows), use_container_width=True, hide_index=True)

    st.caption(
        "Demo records use synthetic names and phone numbers. Real uploaded images remain in local gitignored storage."
    )


# ---------------- Page: Upload Report ----------------
elif page == "Upload Report":
    _header(
        "Upload technician report",
        "Ingest jobsheet photos, unit photos, and raw WhatsApp text without altering originals.",
    )
    org_id = _get_org_id()
    with db.session() as s:
        techs = list(
            s.execute(
                select(Technician)
                .where(Technician.organisation_id == org_id, Technician.active.is_(True))
                .order_by(Technician.name.asc())
            ).scalars()
        )
        open_reports = list(
            s.execute(
                select(ReportSession)
                .where(
                    ReportSession.organisation_id == org_id,
                    ReportSession.processing_status.notin_(["rejected", "synced"]),
                )
                .order_by(desc(ReportSession.received_at))
                .limit(20)
            ).scalars()
        )

    with st.form("upload_report_form", clear_on_submit=False):
        c1, c2, c3 = st.columns([1.2, 1.0, 1.0])
        tech_options = [t.name for t in techs] + ["Other (type below)"]
        chosen_tech = c1.selectbox("Technician", tech_options)
        custom_tech = c1.text_input("Other technician name (if selected)", value="")
        job_category = c2.selectbox(
            "Service category",
            ["pms", "installation"],
            format_func=lambda k: "PMS (Wet/Dry Service)" if k == "pms" else "AC Installation",
        )
        complaint_hint = c3.text_input(
            "Service Order / Complaint No (optional)",
            placeholder="e.g. 700101",
        )

        message_text = st.text_area(
            "Raw technician message (paste verbatim from WhatsApp)",
            height=96,
            placeholder="e.g. 700101 ac wet service done csn 418   OR   call not pick pending",
        )

        uploaded_files = st.file_uploader(
            "Photos / jobsheet (JPEG, PNG, WEBP, PDF — max 15 MB each)",
            type=["jpg", "jpeg", "png", "webp", "pdf"],
            accept_multiple_files=True,
        )

        g1, g2 = st.columns([1.0, 1.3])
        auto_group = g1.checkbox(
            "Auto-group with recent matching report",
            value=True,
            help="Merges only on exact complaint ref or clear follow-up signals; ambiguous cases go to review.",
        )
        attach_choices = {"New / Auto": None}
        for r in open_reports:
            label = f"{r.report_code} · {r.technician_name} · {r.complaint_hint or 'no ref'}"
            attach_choices[label] = r.id
        attach_label = g2.selectbox(
            "Or force attach to an existing report",
            list(attach_choices.keys()),
        )

        submitted = st.form_submit_button("Ingest & process report", type="primary")

    if submitted:
        tech_name = (
            custom_tech.strip()
            if chosen_tech == "Other (type below)"
            else chosen_tech
        )
        if not tech_name:
            st.error("Enter a technician name.")
        elif not message_text.strip() and not uploaded_files:
            st.error("Provide at least a technician message or one uploaded photo/file.")
        else:
            file_inputs = [
                IngestedFileInput(
                    filename=f.name,
                    mime_type=f.type or "application/octet-stream",
                    content=f.getvalue(),
                )
                for f in (uploaded_files or [])
            ]
            try:
                with db.session() as s:
                    rpt = pipeline.ingest_and_process(
                        s,
                        ReportSubmissionRequest(
                            technician_name=tech_name,
                            job_category=job_category,
                            complaint_hint=complaint_hint.strip() or None,
                            message_text=message_text,
                            sent_at=datetime.now(timezone.utc),
                            force_report_id=attach_choices[attach_label],
                            auto_group=auto_group,
                            files=file_inputs,
                        ),
                        actor=operator_name,
                    )
                    rpt_id = rpt.id
                    rpt_code = rpt.report_code
                    elig = rpt.eligibility_status
                    match_st = rpt.match_status
                    grp_reason = rpt.grouping_reason

                st.session_state["selected_report_id"] = rpt_id
                st.success(
                    f"Saved as {rpt_code} — Match: {pretty_label(match_st)}, "
                    f"Eligibility: {pretty_label(elig)}. {grp_reason}"
                )
                if st.button("Open in Review Queue"):
                    st.session_state["nav_page"] = "Review Queue"
                    st.rerun()
            except Exception as exc:
                st.error(f"Could not process upload: {exc}")


# ---------------- Page: Review Queue ----------------
elif page == "Review Queue":
    _header(
        "Review queue",
        "Verify evidence, correct uncertain values, confirm the complaint match, and approve CRM updates.",
    )
    org_id = _get_org_id()

    f1, f2, f3 = st.columns([1.0, 1.0, 1.4])
    status_filter = f1.selectbox(
        "Status filter",
        ["All", "awaiting_review", "info_requested", "escalated", "approved", "synced", "crm_failed", "rejected"],
        format_func=lambda x: "All statuses" if x == "All" else pretty_label(x),
    )
    cat_filter = f2.selectbox(
        "Category",
        ["All", "pms", "installation"],
        format_func=lambda x: "All categories" if x == "All" else x.upper(),
    )
    search_q = f3.text_input("Search code, SO, or technician", value="").strip().lower()

    with db.session() as s:
        q = select(ReportSession).where(ReportSession.organisation_id == org_id)
        if status_filter != "All":
            q = q.where(ReportSession.processing_status == status_filter)
        if cat_filter != "All":
            q = q.where(ReportSession.job_category == cat_filter)
        all_reports = list(s.execute(q.order_by(desc(ReportSession.received_at))).scalars())
        if search_q:
            all_reports = [
                r
                for r in all_reports
                if search_q in r.report_code.lower()
                or search_q in (r.complaint_hint or "").lower()
                or search_q in r.technician_name.lower()
            ]

    if not all_reports:
        st.info("No reports match the current filters.")
        st.stop()

    q_col, detail_col = st.columns([0.82, 2.18], gap="large")

    with q_col:
        st.markdown(f"**Queue ({len(all_reports)})**")
        labels: dict[int, str] = {}
        for r in all_reports:
            ref = r.complaint_hint or "no ref"
            outcome = r.final_call_status or r.proposed_call_status or "Unclear"
            labels[r.id] = (
                f"{r.report_code} | {ref} | {r.technician_name} "
                f"— {outcome} ({pretty_label(r.eligibility_status)})"
            )
        ids = list(labels.keys())
        default_idx = 0
        if st.session_state.get("selected_report_id") in ids:
            default_idx = ids.index(st.session_state["selected_report_id"])

        selected_id = st.radio(
            "Select report",
            ids,
            index=default_idx,
            format_func=lambda rid: labels[rid],
            label_visibility="collapsed",
        )
        st.session_state["selected_report_id"] = selected_id

    with detail_col:
        with db.session() as s:
            rpt = s.get(ReportSession, selected_id)
            assert rpt is not None
            msgs = list(
                s.execute(
                    select(MessageEvent)
                    .where(MessageEvent.report_id == rpt.id)
                    .order_by(MessageEvent.sent_at.asc())
                ).scalars()
            )
            atts = list(
                s.execute(
                    select(Attachment)
                    .where(Attachment.report_id == rpt.id)
                    .order_by(Attachment.id.asc())
                ).scalars()
            )
            interp = s.execute(
                select(MessageInterpretation)
                .where(MessageInterpretation.report_id == rpt.id)
                .order_by(desc(MessageInterpretation.id))
            ).scalars().first()
            val_res = s.execute(
                select(ValidationResult)
                .where(ValidationResult.report_id == rpt.id)
                .order_by(desc(ValidationResult.id))
            ).scalars().first()
            wf_ver = (
                s.get(WorkflowVersion, rpt.workflow_version_id)
                if rpt.workflow_version_id
                else get_active_workflow(s, org_id, rpt.job_category)
            )
            wf_cfg = wf_ver.config_json if wf_ver else {}
            cur_fields = _load_latest_fields(s, rpt.id)
            all_calls = list(
                s.execute(
                    select(ServiceCall)
                    .where(ServiceCall.organisation_id == org_id)
                    .order_by(ServiceCall.complaint_no.asc())
                ).scalars()
            )
            corrections_hist = list(
                s.execute(
                    select(ManualCorrection)
                    .where(ManualCorrection.report_id == rpt.id)
                    .order_by(desc(ManualCorrection.id))
                    .limit(10)
                ).scalars()
            )
            matched_call = (
                s.get(ServiceCall, rpt.matched_service_call_id)
                if rpt.matched_service_call_id
                else None
            )
            # Detach plain data needed for rendering outside session
            att_data = [
                {
                    "id": a.id,
                    "filename": a.original_filename,
                    "stored_path": a.stored_path,
                    "derived_path": a.derived_path,
                    "mime_type": a.mime_type,
                    "rotation": a.rotation_applied,
                    "blur": a.blur_score,
                    "brightness": a.brightness,
                    "flags": a.quality_flags_json or [],
                    "is_dup": a.is_duplicate,
                    "ocr_engine": a.ocr_engine or "none",
                    "ocr_text": a.ocr_text or "",
                    "pred_label": a.classification.predicted_label if a.classification else "unknown",
                    "conf_label": a.classification.confirmed_label if a.classification else None,
                    "cls_conf": a.classification.confidence if a.classification else 0.0,
                    "cls_notes": a.classification.notes if a.classification else "",
                }
                for a in atts
            ]
            field_snapshot = {
                k: {
                    "val": (v.normalised_value if v.normalised_value is not None else v.raw_value) or "",
                    "conf": v.confidence,
                    "src": v.source_type,
                    "method": v.extraction_method,
                    "status": v.validation_status,
                }
                for k, v in cur_fields.items()
            }

        # Top summary bar for selected report
        wf_badge = f"wf v{wf_ver.version_number}" if wf_ver else "no wf"
        st.markdown(
            f'<div class="sf-panel">'
            f'<div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px;">'
            f'<div><strong class="mono" style="font-size:1.05rem;">{html.escape(rpt.report_code)}</strong>'
            f' &nbsp;·&nbsp; {html.escape(rpt.technician_name)}'
            f' &nbsp;·&nbsp; {html.escape(rpt.job_category.upper())}'
            f' &nbsp;·&nbsp; <span class="mono" style="font-size:0.78rem;color:#5C646B;">{wf_badge}</span></div>'
            f'<div style="display:flex;gap:6px;flex-wrap:wrap;">'
            f'{status_chip("Match: " + pretty_label(rpt.match_status), rpt.match_status)}'
            f'{status_chip(pretty_label(rpt.eligibility_status), rpt.eligibility_status)}'
            f'{status_chip(pretty_label(rpt.processing_status), rpt.processing_status)}'
            f'</div></div>'
            f'<div style="font-size:0.78rem;color:#5C646B;margin-top:0.4rem;">'
            f'Received {_fmt_dt(rpt.received_at)} &nbsp;|&nbsp; Grouping: {html.escape(rpt.grouping_status)} — {html.escape(rpt.grouping_reason)}'
            f'</div></div>',
            unsafe_allow_html=True,
        )

        # Tabs inside detail view keep scrolling clean
        tab_ev, tab_val, tab_act = st.tabs(
            ["Evidence & Messages", "Extracted Fields & Checks", "Match & CRM Decision"]
        )

        with tab_ev:
            st.markdown("###### Original technician messages (read-only)")
            if msgs:
                for m in msgs:
                    st.markdown(
                        f'<div class="sf-msg-box">'
                        f'<div class="sf-msg-meta">{html.escape(m.technician_name)} · {_fmt_dt(m.sent_at)} · {html.escape(m.source_channel)}</div>'
                        f'{html.escape(m.raw_text)}</div>',
                        unsafe_allow_html=True,
                    )
            else:
                st.caption("No text messages attached to this report.")

            if interp:
                bg = "#FBEAEA" if interp.contradiction_flag else "#FAF9F6"
                bd = "#E2B6B6" if interp.contradiction_flag else "#D9D7D0"
                summary_line = (
                    "Conflicting remarks — keep Pending for manual review."
                    if interp.contradiction_flag
                    else interp.summary
                )
                st.markdown(
                    f'<div style="background:{bg};border:1px solid {bd};padding:0.65rem 0.85rem;margin:0.5rem 0 1rem 0;font-size:0.85rem;">'
                    f'<strong>Message interpretation</strong> '
                    f'<span class="mono" style="font-size:0.75rem;color:#5C646B;">({html.escape(interp.method)}, conf {interp.confidence:.2f})</span><br>'
                    f'Outcome: <strong>{html.escape(interp.outcome.capitalize())}</strong>'
                    + (f' &nbsp;|&nbsp; Pending reason: <strong>{html.escape(interp.pending_reason)}</strong>' if interp.pending_reason else "")
                    + (f' &nbsp;|&nbsp; Spare: <strong>{html.escape(interp.required_spare)}</strong>' if interp.required_spare else "")
                    + (f'<br><span style="color:#8A2C2C;"><strong>Contradiction:</strong> {html.escape(interp.contradiction_detail)}</span>' if interp.contradiction_flag else "")
                    + f'<br><span style="color:#4E565D;">{html.escape(summary_line)}</span>'
                    f'</div>',
                    unsafe_allow_html=True,
                )

            st.markdown("###### Uploaded images / documents")
            if not att_data:
                st.caption("No photos or documents uploaded for this report.")
            for a in att_data:
                with st.container(border=True):
                    c_img, c_meta = st.columns([1.45, 1.0])
                    with c_img:
                        if a["mime_type"].startswith("image/"):
                            view_mode = st.radio(
                                f"Preview ({a['filename']})",
                                ["Oriented preview", "Original raw"],
                                horizontal=True,
                                key=f"view_{a['id']}",
                            )
                            path_to_show = (
                                a["derived_path"]
                                if view_mode == "Oriented preview" and a["derived_path"]
                                else a["stored_path"]
                            )
                            if Path(path_to_show).exists():
                                st.image(path_to_show, use_container_width=True)
                        else:
                            st.info(f"Document file: {a['filename']} ({a['mime_type']})")

                    with c_meta:
                        st.markdown(f"**`{a['filename']}`**")
                        cur_lbl = a["conf_label"] or a["pred_label"]
                        st.caption(
                            f"Predicted: **{cur_lbl}** (conf {a['cls_conf']:.2f}) · "
                            f"Rotation: {a['rotation']}° · Blur score: {a['blur']} · "
                            f"OCR: {a['ocr_engine']}"
                        )
                        if a["flags"]:
                            st.caption("Quality flags: " + ", ".join(a["flags"]))
                        if a["is_dup"]:
                            st.warning("Flagged as duplicate of an earlier uploaded image.")
                        if a["cls_notes"]:
                            st.caption(a["cls_notes"])

                        new_lbl = st.selectbox(
                            "Document type",
                            DOC_LABELS,
                            index=DOC_LABELS.index(cur_lbl) if cur_lbl in DOC_LABELS else DOC_LABELS.index("unknown"),
                            key=f"cls_{a['id']}",
                        )
                        if st.button("Update document type", key=f"save_cls_{a['id']}"):
                            with db.session() as s:
                                pipeline.override_document_label(s, a["id"], new_lbl, operator_name)
                            st.success(f"Updated to {new_lbl}.")
                            st.rerun()

                        if a["ocr_text"]:
                            with st.expander("Raw OCR text"):
                                st.code(a["ocr_text"], language=None)
                        elif a["ocr_engine"] == "none":
                            st.caption("No local OCR installed — transcribe fields in the next tab.")

        with tab_val:
            st.markdown("###### Validation checklist")
            if val_res:
                for chk in val_res.checks_json or []:
                    st_key = chk.get("status", "warn")
                    tag_cls = f"sf-tag-{st_key}"
                    st.markdown(
                        f'<div class="sf-check">'
                        f'<span class="sf-check-tag {tag_cls}">{html.escape(st_key)}</span>'
                        f'<div><strong>{html.escape(chk.get("label", ""))}</strong> — '
                        f'<span style="color:#4E565D;">{html.escape(chk.get("detail", ""))}</span></div>'
                        f'</div>',
                        unsafe_allow_html=True,
                    )
                if val_res.warnings_json:
                    st.markdown("**Warnings**")
                    for w in val_res.warnings_json:
                        st.caption(f"• {w}")

            st.markdown("###### Extracted fields (edit to correct)")
            catalog = wf_cfg.get("fields", {}).get("catalog", {})
            if not catalog:
                catalog = {k: {"label": pretty_label(k)} for k in field_snapshot.keys()}

            with st.form(f"fields_form_{rpt.id}"):
                edited_values: dict[str, str] = {}
                keys = list(catalog.keys())
                cols_pair = st.columns(2)
                for idx, fk in enumerate(keys):
                    meta = catalog[fk]
                    info = field_snapshot.get(fk, {})
                    val = info.get("val", "")
                    src_note = ""
                    if info:
                        src_note = f" [{info['src']} · {info['conf']:.2f}]"
                    with cols_pair[idx % 2]:
                        edited_values[fk] = st.text_input(
                            f"{meta.get('label', fk)}{src_note}",
                            value=val,
                            key=f"f_{rpt.id}_{fk}",
                        )
                corr_reason = st.text_input(
                    "Correction note (optional)",
                    placeholder="e.g. Read directly from handwritten jobsheet",
                    key=f"reason_{rpt.id}",
                )
                save_fields_btn = st.form_submit_button("Save field corrections & re-validate")

            if save_fields_btn:
                corrs = [
                    FieldCorrectionInput(
                        field_key=fk,
                        new_value=edited_values[fk],
                        reason=corr_reason,
                    )
                    for fk in keys
                    if (field_snapshot.get(fk, {}).get("val", "") != edited_values[fk].strip())
                ]
                with db.session() as s:
                    pipeline.apply_review_decision(
                        s,
                        rpt.id,
                        ReviewDecisionRequest(
                            decision="save_corrections",
                            reviewer=operator_name,
                            corrections=corrs,
                        ),
                    )
                st.success(f"Saved {len(corrs)} correction(s) and re-ran validation.")
                st.rerun()

            if corrections_hist:
                with st.expander(f"Correction history ({len(corrections_hist)})"):
                    st.dataframe(
                        pd.DataFrame(
                            [
                                {
                                    "Field": c.field_key,
                                    "Old": c.old_value or "—",
                                    "New": c.new_value or "—",
                                    "By": c.corrected_by,
                                    "At": _fmt_dt(c.created_at),
                                }
                                for c in corrections_hist
                            ]
                        ),
                        use_container_width=True,
                        hide_index=True,
                    )

        with tab_act:
            st.markdown("###### Linked CRM complaint")
            call_options: dict[str, Optional[int]] = {"— Keep current / auto-match —": rpt.matched_service_call_id}
            for c in all_calls:
                call_options[
                    f"{c.complaint_no} · {c.customer_name} ({c.customer_area or '—'}) · {c.call_status}"
                ] = c.id
            current_lbl = next(
                (lbl for lbl, cid in call_options.items() if cid == rpt.matched_service_call_id and lbl != "— Keep current / auto-match —"),
                "— Keep current / auto-match —",
            )
            chosen_call_lbl = st.selectbox(
                "Complaint record",
                list(call_options.keys()),
                index=list(call_options.keys()).index(current_lbl),
                key=f"call_pick_{rpt.id}",
            )
            chosen_call_id = call_options[chosen_call_lbl]

            if matched_call:
                st.caption(
                    f"Current CRM state for **{matched_call.complaint_no}**: "
                    f"Status `{matched_call.call_status}` · Area `{matched_call.customer_area or '—'}` · "
                    f"Tech `{matched_call.assigned_technician_name or '—'}` · v{matched_call.crm_version}"
                )
            elif rpt.match_candidates_json:
                st.caption("Top candidates scored by matcher:")
                st.dataframe(
                    pd.DataFrame(rpt.match_candidates_json),
                    use_container_width=True,
                    hide_index=True,
                )

            st.markdown("###### Proposed CRM update")
            status_opts = wf_cfg.get("call_statuses", ["Closed", "Pending", "On Hold", "Cancelled"])
            reason_opts = [""] + wf_cfg.get(
                "pending_reasons",
                ["Call not picked", "Customer unavailable", "Customer requested revisit", "Spare required", "Other"],
            )
            cur_status = rpt.final_call_status or rpt.proposed_call_status or "Pending"
            cur_reason = rpt.final_pending_reason or rpt.proposed_pending_reason or ""
            cur_remarks = (
                rpt.final_remarks
                if rpt.final_remarks is not None
                else (rpt.proposed_remarks or "")
            )

            d1, d2 = st.columns(2)
            sel_status = d1.selectbox(
                "Call status",
                status_opts,
                index=status_opts.index(cur_status) if cur_status in status_opts else 0,
                key=f"dec_st_{rpt.id}",
            )
            sel_reason = d2.selectbox(
                "Pending reason (ignored if Closed)",
                reason_opts,
                index=reason_opts.index(cur_reason) if cur_reason in reason_opts else 0,
                key=f"dec_rs_{rpt.id}",
                disabled=(sel_status == "Closed"),
            )
            sel_remarks = st.text_area(
                "CRM remarks",
                value=cur_remarks,
                height=80,
                key=f"dec_rm_{rpt.id}",
            )
            rev_notes = st.text_input(
                "Reviewer note (audit log)",
                value="",
                key=f"dec_note_{rpt.id}",
            )

            # Explicit diff preview before approval
            if matched_call:
                diff_rows = [
                    {
                        "Field": "Call Status",
                        "Current CRM": matched_call.call_status,
                        "Proposed": sel_status,
                    },
                    {
                        "Field": "Pending Reason",
                        "Current CRM": matched_call.pending_reason or "—",
                        "Proposed": "—" if sel_status == "Closed" else (sel_reason or "—"),
                    },
                    {
                        "Field": "Remarks",
                        "Current CRM": matched_call.crm_remarks or "—",
                        "Proposed": sel_remarks or "—",
                    },
                ]
                for opt_k in ("csn_code", "idu_serial_no", "odu_serial_no", "model_no"):
                    if field_snapshot.get(opt_k, {}).get("val"):
                        diff_rows.append(
                            {
                                "Field": pretty_label(opt_k),
                                "Current CRM": getattr(matched_call, opt_k) or "—",
                                "Proposed": field_snapshot[opt_k]["val"],
                            }
                        )
                st.dataframe(pd.DataFrame(diff_rows), use_container_width=True, hide_index=True)

            b1, b2 = st.columns(2)
            btn_approve = b1.button("Approve & queue CRM", type="primary", use_container_width=True, key=f"app_{rpt.id}")
            btn_info = b2.button("Request missing info", use_container_width=True, key=f"info_{rpt.id}")
            b3, b4 = st.columns(2)
            btn_esc = b3.button("Escalate", use_container_width=True, key=f"esc_{rpt.id}")
            btn_rej = b4.button("Reject", use_container_width=True, key=f"rej_{rpt.id}")

            action = (
                "approve" if btn_approve
                else "request_info" if btn_info
                else "escalate" if btn_esc
                else "reject" if btn_rej
                else None
            )
            if action:
                try:
                    with db.session() as s:
                        _, tx = pipeline.apply_review_decision(
                            s,
                            rpt.id,
                            ReviewDecisionRequest(
                                decision=action,  # type: ignore[arg-type]
                                reviewer=operator_name,
                                call_status=sel_status,
                                pending_reason="" if sel_status == "Closed" else sel_reason,
                                remarks=sel_remarks,
                                selected_service_call_id=chosen_call_id,
                                notes=rev_notes,
                            ),
                        )
                    if action == "approve" and tx:
                        st.success(
                            f"Approved. CRM transaction #{tx.id} queued for {tx.complaint_no}. "
                            "Submit it from 'CRM Sync'."
                        )
                    else:
                        st.success(f"Updated report status: {pretty_label(action)}.")
                    st.rerun()
                except Exception as exc:
                    st.error(str(exc))


# ---------------- Page: CRM Sync ----------------
elif page == "CRM Sync":
    _header(
        "CRM sync & transactions",
        "Approval-gated submission queue, verification checks, and safe failure simulation.",
    )
    org_id = _get_org_id()

    sf_check = SalesforceBrowserAdapter(settings).readiness_report()
    with st.expander(
        "Salesforce browser adapter readiness "
        + ("(Ready)" if sf_check["ready_for_writes"] else "(Safeguards active — blocked)")
    ):
        if sf_check["ready_for_writes"]:
            st.success("All Salesforce readiness checks passed.")
        else:
            st.caption("Live Salesforce writes stay disabled until these items are resolved:")
            for issue in sf_check["issues"]:
                st.caption(f"• {issue}")

    sim_mode = st.selectbox(
        "Mock CRM execution mode (for safe testing)",
        ["normal", "network_error", "session_expired"],
        format_func=lambda m: {
            "normal": "Normal (save + verify)",
            "network_error": "Simulate network timeout",
            "session_expired": "Simulate Salesforce session expiry",
        }[m],
        disabled=(settings.crm_adapter == "salesforce_browser"),
    )

    with db.session() as s:
        txs = list(
            s.execute(
                select(CrmTransaction)
                .where(CrmTransaction.organisation_id == org_id)
                .order_by(desc(CrmTransaction.id))
            ).scalars()
        )
        calls = list(
            s.execute(
                select(ServiceCall)
                .where(ServiceCall.organisation_id == org_id)
                .order_by(ServiceCall.complaint_no.asc())
            ).scalars()
        )

    st.markdown("##### Transaction queue")
    if not txs:
        st.info("No approved CRM transactions yet. Approve a report in the Review Queue first.")
    else:
        rows = [
            {
                "Tx #": t.id,
                "Complaint": t.complaint_no,
                "Adapter": t.adapter_name,
                "State": pretty_label(t.state),
                "Approved by": t.approved_by or "—",
                "Attempts": t.attempt_count,
                "Verified at": _fmt_dt(t.verified_at),
                "Failure": t.failure_reason or "—",
            }
            for t in txs
        ]
        st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)

        for t in txs[:10]:
            with st.container(border=True):
                c1, c2 = st.columns([2.2, 1.0])
                with c1:
                    st.markdown(
                        f"**Tx #{t.id} · `{t.complaint_no}`** &nbsp;"
                        f"{status_chip(pretty_label(t.state), t.state)}",
                        unsafe_allow_html=True,
                    )
                    st.caption(
                        f"Idempotency key: `{t.idempotency_key}` · "
                        f"Expected CRM v{t.expected_crm_version} · Attempts: {t.attempt_count}"
                    )
                    st.json({"proposed": t.proposed_changes_json, "verified": t.verification_json or None})
                    if t.failure_reason:
                        st.error(t.failure_reason)
                with c2:
                    can_run = t.state in {"approved", "failed", "requires_manual_intervention"}
                    if can_run:
                        btn_txt = "Submit to CRM" if t.state == "approved" else "Retry submission"
                        if st.button(btn_txt, key=f"exec_tx_{t.id}", type="primary"):
                            try:
                                with db.session() as s:
                                    updated = pipeline.execute_crm_transaction(
                                        s,
                                        t.id,
                                        actor=operator_name,
                                        simulate_mode=sim_mode,
                                    )
                                if updated.state == "verified":
                                    st.success(f"Tx #{updated.id} submitted and verified.")
                                else:
                                    st.warning(f"Tx #{updated.id} stopped: {updated.state}")
                                st.rerun()
                            except Exception as exc:
                                st.error(str(exc))
                    elif t.state == "verified":
                        st.caption("Verified — duplicate submission blocked.")

    st.markdown("##### Mock Salesforce complaint register")
    call_rows = [
        {
            "Complaint": c.complaint_no,
            "Customer": c.customer_name,
            "Category": c.job_category.upper(),
            "Tech": c.assigned_technician_name or "—",
            "Status": c.call_status,
            "Pending reason": c.pending_reason or "—",
            "CSN": c.csn_code or "—",
            "Remarks": c.crm_remarks or "—",
            "Version": c.crm_version,
        }
        for c in calls
    ]
    st.dataframe(pd.DataFrame(call_rows), use_container_width=True, hide_index=True)


# ---------------- Page: Workflows ----------------
elif page == "Workflows":
    _header(
        "Workflow configuration",
        "Versioned rules per service category. Publishing creates a new version; older reports keep their original version.",
    )
    org_id = _get_org_id()
    with db.session() as s:
        tpls = list_workflow_templates(s, org_id)
        cat_keys = [t.category_key for t in tpls]

    sel_cat = st.selectbox(
        "Service category",
        cat_keys,
        format_func=lambda k: "PMS" if k == "pms" else k.replace("_", " ").title(),
    )

    with db.session() as s:
        active_ver = get_active_workflow(s, org_id, sel_cat)
        tpl = s.execute(
            select(WorkflowTemplate).where(
                WorkflowTemplate.organisation_id == org_id,
                WorkflowTemplate.category_key == sel_cat,
            )
        ).scalar_one()
        history = [
            {
                "Version": f"v{v.version_number}",
                "Active": "Yes" if v.is_active else "No",
                "Changed by": v.created_by,
                "Note": v.change_note,
                "Created": _fmt_dt(v.created_at),
            }
            for v in tpl.versions
        ]
        cfg = dict(active_ver.config_json) if active_ver else {}

    st.caption(f"Editing **{tpl.display_name}** (currently active: v{active_ver.version_number if active_ver else 0})")

    docs_cfg = dict(cfg.get("documents", {}))
    fields_cfg = dict(cfg.get("fields", {}))
    rules_cfg = dict(cfg.get("rules", {}))
    catalog_keys = list(fields_cfg.get("catalog", {}).keys())

    with st.form(f"wf_edit_{sel_cat}"):
        c1, c2 = st.columns(2)
        req_docs_close = c1.multiselect(
            "Mandatory documents to close",
            DOC_LABELS,
            default=[d for d in docs_cfg.get("required_for_closure", []) if d in DOC_LABELS],
        )
        opt_docs_close = c2.multiselect(
            "Recommended (warn if missing)",
            DOC_LABELS,
            default=[d for d in docs_cfg.get("optional_recommended", []) if d in DOC_LABELS],
        )

        f1, f2 = st.columns(2)
        req_fields_close = f1.multiselect(
            "Mandatory fields to close",
            catalog_keys,
            default=[f for f in fields_cfg.get("required_for_closure", []) if f in catalog_keys],
        )
        req_fields_pend = f2.multiselect(
            "Mandatory fields to mark pending",
            catalog_keys,
            default=[f for f in fields_cfg.get("required_for_pending", []) if f in catalog_keys],
        )

        r1, r2, r3 = st.columns(3)
        req_exact = r1.checkbox(
            "Require exact complaint match",
            value=bool(rules_cfg.get("require_exact_complaint_match_for_approval", True)),
        )
        req_csn = r2.checkbox(
            "Require CSN code to close",
            value=bool(rules_cfg.get("require_csn_to_close", False)),
        )
        warn_csn = r3.checkbox(
            "Warn if CSN code missing",
            value=bool(rules_cfg.get("warn_on_missing_csn", True)),
        )

        s1, s2 = st.columns(2)
        min_conf = s1.slider(
            "Minimum field confidence",
            min_value=0.30,
            max_value=0.95,
            value=float(rules_cfg.get("min_field_confidence", 0.72)),
            step=0.02,
        )
        allow_auto = s2.checkbox(
            "Allow auto-close eligibility (pilot use only)",
            value=bool(rules_cfg.get("allow_auto_close_without_human", False)),
            help="Keep disabled until shadow-mode evaluation proves reliability.",
        )

        change_note = st.text_input(
            "Change note",
            placeholder="e.g. Made outdoor unit photo mandatory per Godrej circular",
        )
        pub_btn = st.form_submit_button("Publish new workflow version", type="primary")

    if pub_btn:
        updated_cfg = dict(cfg)
        updated_cfg["documents"] = {
            **docs_cfg,
            "required_for_closure": req_docs_close,
            "optional_recommended": opt_docs_close,
        }
        updated_cfg["fields"] = {
            **fields_cfg,
            "required_for_closure": req_fields_close,
            "required_for_pending": req_fields_pend,
        }
        updated_cfg["rules"] = {
            **rules_cfg,
            "require_exact_complaint_match_for_approval": req_exact,
            "require_csn_to_close": req_csn,
            "warn_on_missing_csn": warn_csn,
            "min_field_confidence": min_conf,
            "allow_auto_close_without_human": allow_auto,
        }
        with db.session() as s:
            ver = publish_workflow_version(
                s,
                org_id,
                sel_cat,
                updated_cfg,
                actor=operator_name,
                change_note=change_note.strip() or f"Published by {operator_name}",
            )
        st.success(f"Published {sel_cat.upper()} workflow v{ver.version_number}.")
        st.rerun()

    st.markdown("##### Version history")
    st.dataframe(pd.DataFrame(history), use_container_width=True, hide_index=True)


# ---------------- Page: Audit Log ----------------
elif page == "Audit Log":
    _header("Audit log", "Append-only record of uploads, corrections, approvals, workflow edits, and CRM syncs.")
    org_id = _get_org_id()
    with db.session() as s:
        logs = list(
            s.execute(
                select(AuditLog)
                .where(AuditLog.organisation_id == org_id)
                .order_by(desc(AuditLog.id))
                .limit(150)
            ).scalars()
        )
    if logs:
        st.dataframe(
            pd.DataFrame(
                [
                    {
                        "Time": _fmt_dt(a.created_at),
                        "Actor": a.actor,
                        "Action": a.action,
                        "Entity": f"{a.entity_type} #{a.entity_id}",
                        "Detail": str(a.detail_json),
                    }
                    for a in logs
                ]
            ),
            use_container_width=True,
            hide_index=True,
        )
    else:
        st.info("No audit entries recorded yet.")
