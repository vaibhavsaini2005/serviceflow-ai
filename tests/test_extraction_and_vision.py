from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np

from app.extraction.godrej_jobsheet import extract_fields_from_text
from app.image_processing.classifier import classify_document
from app.image_processing.pipeline import hamming_distance_hex, preprocess_image
from app.services.seed import generate_synthetic_jobsheet_png, generate_synthetic_unit_png


def test_extract_godrej_jobsheet_fields():
    sample_text = """
    Godrej Smartcare
    M/S SAI AIR COOL
    Service Order No: 700101
    MODEL NO.: 22IC18UTC3-220M
    IDU S.NO.: 230201001-2024-00101
    Warranty: 21-05-26
    Name: MR/MS. Anil Mehta
    Res.Mob. No.: 9811100101
    Visit Date: 01-01-27
    Tech Name: Rakesh Verma
    Job Desc: window A/C wet service done
    Please enter the CSN you received via SMS: 418
    """
    fields = {f.field_key: f for f in extract_fields_from_text(sample_text)}
    assert fields["service_order_no"].normalised_value == "700101"
    assert fields["model_no"].normalised_value == "22IC18UTC3-220M"
    assert fields["idu_serial_no"].normalised_value == "230201001-2024-00101"
    assert fields["customer_mobile"].normalised_value == "9811100101"
    assert fields["visit_date"].normalised_value == "2027-01-01"
    assert fields["csn_code"].normalised_value == "418"
    assert "wet service" in fields["job_description"].normalised_value.lower()


def test_extractor_never_invents_missing_fields():
    fields = extract_fields_from_text("hello good morning")
    assert fields == []


def test_message_service_order_not_mistaken_for_pincode():
    fields = {
        f.field_key: f.normalised_value
        for f in extract_fields_from_text(
            "700101 window ac wet service done csn 418",
            source_type="message",
        )
    }
    assert fields.get("service_order_no") == "700101"
    assert "pincode" not in fields


def test_rotation_correction_on_rotated_jobsheet(tmp_path: Path):
    raw_bytes = generate_synthetic_jobsheet_png(
        service_order_no="700199",
        customer_name="Demo User",
        area="Uttam Nagar",
        mobile="9811100199",
        model_no="22IC18UTC3-220M",
        idu_serial="230201001-2024-00199",
        warranty_date="21-05-26",
        visit_date="01-01-27",
        tech_name="Rakesh Verma",
        job_desc="window AC wet service done",
        csn_code="512",
        rotate_ccw_90=True,
    )
    src = tmp_path / "rotated.png"
    src.write_bytes(raw_bytes)
    res = preprocess_image(src, tmp_path / "derived", "test_rot")
    assert res.rotation_applied == 90
    assert res.width > res.height
    assert res.derived_path is not None and res.derived_path.exists()
    # Original image must remain untouched
    orig = cv2.imread(str(src))
    assert orig.shape[0] > orig.shape[1]


def test_blur_detection_flags_blurry_image(tmp_path: Path):
    raw = generate_synthetic_unit_png("Indoor Unit", "Sharp")
    sharp_path = tmp_path / "sharp.png"
    sharp_path.write_bytes(raw)
    img = cv2.imread(str(sharp_path))
    blurred = cv2.GaussianBlur(img, (35, 35), 10)
    blur_path = tmp_path / "blur.png"
    cv2.imwrite(str(blur_path), blurred)

    res_blur = preprocess_image(blur_path, tmp_path / "derived", "blur", min_blur_score=45.0)
    assert "blurry_image" in res_blur.quality_flags
    assert res_blur.blur_score < 45.0


def test_dhash_duplicate_detection(tmp_path: Path):
    raw = generate_synthetic_unit_png("Indoor Unit", "Dup Check")
    p1 = tmp_path / "a.png"
    p2 = tmp_path / "b.png"
    p1.write_bytes(raw)
    # Slight brightness tweak -> still near duplicate
    arr = np.clip(cv2.imread(str(p1)).astype(np.int16) + 5, 0, 255).astype(np.uint8)
    cv2.imwrite(str(p2), arr)

    r1 = preprocess_image(p1, tmp_path / "d1", "a")
    r2 = preprocess_image(p2, tmp_path / "d2", "b")
    assert hamming_distance_hex(r1.perceptual_hash, r2.perceptual_hash) <= 4


def test_classifier_distinguishes_jobsheet_vs_duplicate(tmp_path: Path):
    raw = generate_synthetic_jobsheet_png(
        "700101", "Demo", "Delhi", "9811100101", "M1", "S1", "01-01-27", "01-01-27", "Tech", "wet service"
    )
    p = tmp_path / "form.png"
    p.write_bytes(raw)
    cls_doc = classify_document(p, filename="scan001.png", ocr_text="Godrej Smartcare Service Order No 700101 Job Desc")
    assert cls_doc.label == "jobsheet"
    cls_dup = classify_document(p, filename="scan001.png", is_duplicate=True)
    assert cls_dup.label == "duplicate"
