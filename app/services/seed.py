from __future__ import annotations

import io
from datetime import datetime, timedelta, timezone

from PIL import Image, ImageDraw, ImageFont
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.models.entities import (
    Organisation,
    ReportSession,
    ServiceCall,
    Technician,
)
from app.schemas.contracts import IngestedFileInput, ReportSubmissionRequest
from app.workflows.store import ensure_default_workflows


def _get_or_create_org(session: Session, settings: Settings) -> Organisation:
    org = session.execute(
        select(Organisation).where(Organisation.slug == settings.default_org_slug)
    ).scalar_one_or_none()
    if org is None:
        org = Organisation(
            slug=settings.default_org_slug,
            name=settings.default_org_name,
            brand_label="Godrej Smartcare",
        )
        session.add(org)
        session.flush()
    return org


def generate_synthetic_jobsheet_png(
    service_order_no: str,
    customer_name: str,
    area: str,
    mobile: str,
    model_no: str,
    idu_serial: str,
    warranty_date: str,
    visit_date: str,
    tech_name: str,
    job_desc: str,
    csn_code: str = "",
    rotate_ccw_90: bool = False,
) -> bytes:
    """Create a synthetic (fake-data) Godrej-style jobsheet image for offline demos & tests."""
    img = Image.new("RGB", (1100, 760), color=(250, 250, 248))
    draw = ImageDraw.Draw(img)
    try:
        font_lg = ImageFont.truetype("arial.ttf", 26)
        font_md = ImageFont.truetype("arial.ttf", 19)
        font_sm = ImageFont.truetype("arial.ttf", 15)
    except OSError:
        font_lg = ImageFont.load_default()
        font_md = ImageFont.load_default()
        font_sm = ImageFont.load_default()

    # Outer border & header grid mimicking printed service jobsheet layout
    draw.rectangle((30, 30, 1070, 720), outline=(40, 40, 40), width=3)
    draw.line((30, 150, 1070, 150), fill=(40, 40, 40), width=2)
    draw.line((340, 30, 340, 150), fill=(40, 40, 40), width=2)
    draw.line((690, 30, 690, 150), fill=(40, 40, 40), width=2)
    draw.line((30, 330, 1070, 330), fill=(40, 40, 40), width=2)
    draw.line((30, 520, 1070, 520), fill=(40, 40, 40), width=2)

    draw.text((55, 65), "Godrej Smartcare", fill=(20, 20, 20), font=font_lg)
    draw.text((55, 105), "SYNTHETIC DEMO SHEET", fill=(110, 110, 110), font=font_sm)

    draw.text((365, 45), "AUTHORISED SERVICE PROVIDER", fill=(30, 30, 30), font=font_sm)
    draw.text((365, 68), "M/S SAI AIR COOL", fill=(20, 20, 20), font=font_md)
    draw.text((365, 102), f"Service Order No: {service_order_no}", fill=(22, 48, 120), font=font_md)

    draw.text((710, 45), f"MODEL NO.: {model_no}", fill=(22, 48, 120), font=font_sm)
    draw.text((710, 75), f"IDU S.NO.: {idu_serial}", fill=(22, 48, 120), font=font_sm)
    draw.text((710, 105), f"Warranty: {warranty_date}", fill=(22, 48, 120), font=font_sm)

    draw.text((55, 175), f"Name: MR/MS. {customer_name}", fill=(22, 48, 120), font=font_md)
    draw.text((55, 212), f"Address: {area}", fill=(22, 48, 120), font=font_md)
    draw.text((55, 250), f"Res.Mob. No.: {mobile}", fill=(22, 48, 120), font=font_md)
    draw.text((55, 288), "Nature of Complaint: PM Service / Installation", fill=(40, 40, 40), font=font_sm)

    draw.text((55, 355), f"Visit No: 1   Tech Name: {tech_name}", fill=(22, 48, 120), font=font_md)
    draw.text((640, 355), f"Visit Date: {visit_date}", fill=(22, 48, 120), font=font_md)
    draw.text((55, 405), f"Job Desc: {job_desc}", fill=(22, 48, 120), font=font_lg)
    draw.text((55, 465), "Engineers Remark & Sign: Signed", fill=(40, 40, 40), font=font_sm)

    draw.text((55, 550), "Customer Name & Sign: Signed", fill=(40, 40, 40), font=font_md)
    draw.text(
        (55, 598),
        f"Please enter the CSN you received via SMS: {csn_code or '____'}",
        fill=(22, 48, 120),
        font=font_md,
    )
    draw.text(
        (55, 660),
        "Call Center No: 1800-2095511 | Demo Fixture Only (No Real Customer Data)",
        fill=(100, 100, 100),
        font=font_sm,
    )

    if rotate_ccw_90:
        img = img.rotate(90, expand=True)

    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def generate_synthetic_unit_png(label: str, subtitle: str) -> bytes:
    """Create a simple synthetic unit/photo fixture (dark indoor background)."""
    img = Image.new("RGB", (720, 540), color=(92, 104, 114))
    draw = ImageDraw.Draw(img)
    draw.rectangle((120, 130, 600, 290), fill=(225, 228, 232), outline=(60, 65, 70), width=3)
    draw.line((135, 255, 585, 255), fill=(90, 95, 100), width=4)
    draw.rectangle((150, 165, 250, 185), fill=(40, 75, 95))
    try:
        font = ImageFont.truetype("arial.ttf", 22)
        font_sm = ImageFont.truetype("arial.ttf", 16)
    except OSError:
        font = ImageFont.load_default()
        font_sm = ImageFont.load_default()
    draw.text((130, 340), f"SYNTHETIC PHOTO: {label}", fill=(242, 242, 240), font=font)
    draw.text((130, 380), subtitle, fill=(215, 220, 224), font=font_sm)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def seed_database(session: Session, settings: Settings, include_demo_reports: bool = True) -> int:
    """Seed org, technicians, default workflows, mock complaints, and optional demo reports."""
    org = _get_or_create_org(session, settings)
    ensure_default_workflows(session, org.id)

    tech_data = [
        ("T01", "Rakesh Verma", "9810000101", "Uttam Nagar"),
        ("T02", "Imran Khan", "9810000102", "Janakpuri"),
        ("T03", "Sandeep Yadav", "9810000103", "Dwarka"),
        ("T04", "Deepak Sharma", "9810000104", "Vikaspuri"),
    ]
    tech_map: dict[str, Technician] = {}
    for code, name, phone, area in tech_data:
        tech = session.execute(
            select(Technician).where(
                Technician.organisation_id == org.id, Technician.code == code
            )
        ).scalar_one_or_none()
        if tech is None:
            tech = Technician(
                organisation_id=org.id,
                code=code,
                name=name,
                phone=phone,
                service_area=area,
                active=True,
            )
            session.add(tech)
            session.flush()
        tech_map[name] = tech

    # Synthetic mock Godrej Smartcare complaints (all fictional names/numbers)
    mock_calls = [
        {
            "complaint_no": "700101",
            "job_category": "pms",
            "customer_name": "Anil Mehta",
            "customer_mobile": "9811100101",
            "customer_area": "Uttam Nagar",
            "customer_address": "House 14, Block C, Uttam Nagar, New Delhi 110059",
            "pincode": "110059",
            "tech": "Rakesh Verma",
            "product_type": "Window AC 1.5T",
            "model_no": "22IC18UTC3-220M",
            "idu_serial_no": "230201001-2024-00101",
            "visit_category": "WAR",
            "warranty_info": "2026-05-21",
            "call_status": "Open",
            "created_date": "2027-01-01",
        },
        {
            "complaint_no": "700102",
            "job_category": "pms",
            "customer_name": "Sunita Arora",
            "customer_mobile": "9811100102",
            "customer_area": "Janakpuri",
            "customer_address": "Flat 204, Pocket B, Janakpuri, New Delhi 110058",
            "pincode": "110058",
            "tech": "Imran Khan",
            "product_type": "Split AC 1.5T",
            "model_no": "SIC18ITC5-WWA",
            "idu_serial_no": "240105002-2024-00202",
            "odu_serial_no": "240105002-ODU-00202",
            "visit_category": "PRS",
            "warranty_info": "2027-03-10",
            "call_status": "Open",
            "created_date": "2027-01-01",
        },
        {
            "complaint_no": "700103",
            "job_category": "pms",
            "customer_name": "Vikas Jain",
            "customer_mobile": "9811100103",
            "customer_area": "Dwarka Sector 7",
            "customer_address": "B-42, Sector 7, Dwarka, New Delhi 110075",
            "pincode": "110075",
            "tech": "Sandeep Yadav",
            "product_type": "Split AC 2.0T",
            "model_no": "SIC24TTC5-WWA",
            "idu_serial_no": "230808003-2023-00303",
            "visit_category": "WAR",
            "warranty_info": "2026-08-14",
            "call_status": "Open",
            "created_date": "2026-12-31",
        },
        {
            "complaint_no": "700104",
            "job_category": "pms",
            "customer_name": "Neha Kapoor",
            "customer_mobile": "9811100104",
            "customer_area": "Vikaspuri",
            "customer_address": "G-12, Vikaspuri, New Delhi 110018",
            "pincode": "110018",
            "tech": "Deepak Sharma",
            "product_type": "Split AC 1.5T",
            "model_no": "SIC18ITC3-WWA",
            "idu_serial_no": "240301004-2024-00404",
            "visit_category": "WAR",
            "warranty_info": "2027-06-01",
            "call_status": "Open",
            "created_date": "2026-12-31",
        },
        {
            "complaint_no": "700201",
            "job_category": "installation",
            "customer_name": "Manoj Tiwari",
            "customer_mobile": "9811100201",
            "customer_area": "Uttam Nagar",
            "customer_address": "Plot 8, Mohan Garden, Uttam Nagar, New Delhi 110059",
            "pincode": "110059",
            "tech": "Rakesh Verma",
            "product_type": "Split AC 1.5T Inverter",
            "model_no": "EIC18IINV5-WWA",
            "idu_serial_no": "260101001-IDU-00501",
            "odu_serial_no": "260101001-ODU-00501",
            "visit_category": "INS",
            "warranty_info": "2028-01-01",
            "call_status": "Open",
            "created_date": "2027-01-01",
        },
        {
            "complaint_no": "700202",
            "job_category": "pms",
            "customer_name": "Pooja Nair",
            "customer_mobile": "9811100202",
            "customer_area": "Janakpuri",
            "customer_address": "C-9, Janakpuri, New Delhi 110058",
            "pincode": "110058",
            "tech": "Imran Khan",
            "product_type": "Window AC 1.5T",
            "model_no": "WIC18WC3-WWA",
            "idu_serial_no": "220901009-2022-00909",
            "visit_category": "OSC",
            "warranty_info": "Expired",
            "call_status": "Open",
            "created_date": "2026-12-30",
        },
    ]

    for item in mock_calls:
        exists = session.execute(
            select(ServiceCall).where(
                ServiceCall.organisation_id == org.id,
                ServiceCall.complaint_no == item["complaint_no"],
            )
        ).scalar_one_or_none()
        if exists is None:
            t_obj = tech_map.get(item["tech"])
            session.add(
                ServiceCall(
                    organisation_id=org.id,
                    crm_source="mock",
                    external_id=f"SF-{item['complaint_no']}",
                    complaint_no=item["complaint_no"],
                    job_category=item["job_category"],
                    customer_name=item["customer_name"],
                    customer_mobile=item["customer_mobile"],
                    customer_area=item["customer_area"],
                    customer_address=item["customer_address"],
                    pincode=item["pincode"],
                    assigned_technician_id=t_obj.id if t_obj else None,
                    assigned_technician_name=item["tech"],
                    product_type=item["product_type"],
                    model_no=item["model_no"],
                    idu_serial_no=item["idu_serial_no"],
                    odu_serial_no=item.get("odu_serial_no"),
                    visit_category=item["visit_category"],
                    warranty_info=item["warranty_info"],
                    call_status=item["call_status"],
                    created_date=item["created_date"],
                )
            )
    session.flush()

    existing_reports = session.execute(
        select(ReportSession).where(ReportSession.organisation_id == org.id)
    ).scalars().all()
    if include_demo_reports and not existing_reports:
        from app.services.pipeline import ServiceFlowPipeline

        pipe = ServiceFlowPipeline(settings)
        now = datetime.now(timezone.utc)

        # Demo 1: Complete PMS wet service with rotated synthetic Godrej jobsheet
        sheet_1 = generate_synthetic_jobsheet_png(
            service_order_no="700101",
            customer_name="Anil Mehta",
            area="Uttam Nagar New Delhi 110059",
            mobile="9811100101",
            model_no="22IC18UTC3-220M",
            idu_serial="230201001-2024-00101",
            warranty_date="21-05-26",
            visit_date="01-01-27",
            tech_name="Rakesh Verma",
            job_desc="window AC wet service done",
            csn_code="418",
            rotate_ccw_90=True,
        )
        pipe.ingest_and_process(
            session,
            ReportSubmissionRequest(
                technician_name="Rakesh Verma",
                job_category="pms",
                complaint_hint="700101",
                message_text="700101 window ac wet service done csn 418",
                sent_at=now - timedelta(hours=3),
                files=[
                    IngestedFileInput(
                        filename="pms_jobsheet_700101.png",
                        mime_type="image/png",
                        content=sheet_1,
                    )
                ],
            ),
            seeded_manual_fields={
                "service_order_no": ("700101", 0.91),
                "visit_date": ("2027-01-01", 0.88),
                "job_description": ("window AC wet service done", 0.86),
                "model_no": ("22IC18UTC3-220M", 0.84),
                "idu_serial_no": ("230201001-2024-00101", 0.82),
                "csn_code": ("418", 0.87),
                "customer_name": ("Anil Mehta", 0.85),
                "customer_mobile": ("9811100101", 0.89),
            },
        )

        # Demo 2: Real-world "call not pick" pending remark (no jobsheet yet)
        pipe.ingest_and_process(
            session,
            ReportSubmissionRequest(
                technician_name="Imran Khan",
                job_category="pms",
                complaint_hint="700102",
                message_text="700102 cust not home call kiya call not pick pending",
                sent_at=now - timedelta(hours=2),
                auto_group=False,
            ),
        )

        # Demo 3: Hinglish spare required remark
        pipe.ingest_and_process(
            session,
            ReportSubmissionRequest(
                technician_name="Sandeep Yadav",
                job_category="pms",
                complaint_hint="700103",
                message_text="700103 pcb reqd customer ko bola spare ane pe ayenge",
                sent_at=now - timedelta(minutes=75),
                auto_group=False,
            ),
        )

        # Demo 4: Contradiction guard — completion + unresolved gas leak
        pipe.ingest_and_process(
            session,
            ReportSubmissionRequest(
                technician_name="Rakesh Verma",
                job_category="installation",
                complaint_hint="700201",
                message_text="700201 instal done but gas leak issue pending",
                sent_at=now - timedelta(minutes=30),
                auto_group=False,
                files=[
                    IngestedFileInput(
                        filename="indoor_unit_700201.png",
                        mime_type="image/png",
                        content=generate_synthetic_unit_png("Indoor Unit", "Split AC 1.5T - Demo"),
                    )
                ],
            ),
        )

    return org.id
