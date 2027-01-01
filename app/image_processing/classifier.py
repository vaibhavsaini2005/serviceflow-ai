from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Optional

import cv2
import numpy as np


@dataclass
class ClassificationResult:
    label: str
    confidence: float
    method: str
    notes: str = ""


_JOBSHEET_KEYWORDS = (
    "godrej",
    "smartcare",
    "service order",
    "sai air cool",
    "authorised service",
    "nature of complaint",
    "job desc",
    "visit date",
    "csn",
    "tcr no",
)

_SERIAL_KEYWORDS = (
    "serial",
    "s.no",
    "sr.no",
    "sr no",
    "model no",
    "indoor unit",
    "outdoor unit",
    "rated voltage",
    "wattage",
    "r32",
    "r410a",
    "cooling capacity",
)


def classify_document(
    image_path: Optional[Path],
    filename: str = "",
    ocr_text: str = "",
    is_duplicate: bool = False,
) -> ClassificationResult:
    """Lightweight local classifier combining filename cues, OCR text, and CV layout features."""
    if is_duplicate:
        return ClassificationResult(
            label="duplicate",
            confidence=0.99,
            method="sha256_or_dhash",
            notes="Matches an earlier uploaded image.",
        )

    low_name = filename.lower()
    low_text = (ocr_text or "").lower()

    # 1. OCR keyword cues (strongest when OCR text is available)
    if low_text.strip():
        job_hits = sum(1 for kw in _JOBSHEET_KEYWORDS if kw in low_text)
        if job_hits >= 2:
            conf = min(0.95, 0.72 + job_hits * 0.05)
            return ClassificationResult(
                label="jobsheet",
                confidence=round(conf, 2),
                method="ocr_keyword_v1",
                notes=f"Matched {job_hits} jobsheet markers.",
            )
        serial_hits = sum(1 for kw in _SERIAL_KEYWORDS if kw in low_text)
        if serial_hits >= 2:
            if "odu" in low_text or "outdoor" in low_text:
                return ClassificationResult(
                    label="odu_serial_label",
                    confidence=0.78,
                    method="ocr_keyword_v1",
                    notes="Matched outdoor rating/serial label cues.",
                )
            if "idu" in low_text or "indoor" in low_text:
                return ClassificationResult(
                    label="idu_serial_label",
                    confidence=0.78,
                    method="ocr_keyword_v1",
                    notes="Matched indoor rating/serial label cues.",
                )
            return ClassificationResult(
                label="serial_label",
                confidence=0.74,
                method="ocr_keyword_v1",
                notes=f"Matched {serial_hits} rating/serial label markers.",
            )

    # 2. Helpful filename hint (still kept moderate confidence)
    if any(k in low_name for k in ("jobsheet", "job_sheet", "sheet", "pms_form", "slip")):
        return ClassificationResult(
            label="jobsheet",
            confidence=0.72,
            method="filename_hint",
            notes="Inferred from filename; verify preview.",
        )
    if any(k in low_name for k in ("odu", "outdoor")):
        return ClassificationResult(
            label="odu_serial_label" if "serial" in low_name or "label" in low_name else "outdoor_unit",
            confidence=0.68,
            method="filename_hint",
            notes="Inferred from filename; verify preview.",
        )
    if any(k in low_name for k in ("idu", "indoor")):
        return ClassificationResult(
            label="idu_serial_label" if "serial" in low_name or "label" in low_name else "indoor_unit",
            confidence=0.68,
            method="filename_hint",
            notes="Inferred from filename; verify preview.",
        )
    if any(k in low_name for k in ("serial", "srno", "barcode", "label", "sticker")):
        return ClassificationResult(
            label="serial_label",
            confidence=0.66,
            method="filename_hint",
            notes="Inferred from filename; verify preview.",
        )

    # 3. Lightweight OpenCV geometry check (paper form vs natural photo)
    if image_path is not None and image_path.exists():
        img = cv2.imread(str(image_path), cv2.IMREAD_GRAYSCALE)
        if img is not None:
            h, w = img.shape[:2]
            scale = 640 / max(h, w) if max(h, w) > 640 else 1.0
            small = cv2.resize(img, (int(w * scale), int(h * scale)))
            light_ratio = float(np.mean(small > 165))
            edges = cv2.Canny(small, 60, 180)
            edge_density = float(np.mean(edges > 0))
            # Printed table/form lines typically have bright paper + moderate structured edges
            if light_ratio >= 0.48 and 0.03 <= edge_density <= 0.25:
                return ClassificationResult(
                    label="jobsheet",
                    confidence=0.62,
                    method="cv_paper_heuristic",
                    notes="Looks like a printed/written sheet (high light-paper ratio & line density). Confirm.",
                )
            if light_ratio >= 0.35 and edge_density > 0.14:
                return ClassificationResult(
                    label="serial_label",
                    confidence=0.45,
                    method="cv_paper_heuristic",
                    notes="High text/edge density on light label; confirm if serial/product ID.",
                )

    return ClassificationResult(
        label="unknown",
        confidence=0.25,
        method="heuristic_fallback",
        notes="Could not classify reliably without OCR/vision confirmation.",
    )
