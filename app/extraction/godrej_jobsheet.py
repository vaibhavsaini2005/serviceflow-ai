from __future__ import annotations

import re
from typing import Optional

from app.schemas.contracts import ExtractedFieldDraft

ENGINE_VERSION = "godrej_jobsheet_v1"

# Ordered label-anchored patterns grounded in the Godrej Smartcare jobsheet layout.
_PATTERNS: list[tuple[str, re.Pattern[str], float]] = [
    (
        "service_order_no",
        re.compile(
            r"(?:service\s*order\s*(?:no|num|#)?|complaint\s*(?:no|id|#)?|call\s*(?:no|id|#)?|so\s*no)\s*[:\-]?\s*([A-Z]{0,3}\d{5,12})",
            re.IGNORECASE,
        ),
        0.86,
    ),
    (
        "model_no",
        re.compile(
            r"(?:model\s*(?:no|number)?)\s*[:\-]?\s*([A-Z0-9][A-Z0-9\-/]{5,24})",
            re.IGNORECASE,
        ),
        0.78,
    ),
    (
        "idu_serial_no",
        re.compile(
            r"(?:idu\s*s\.?\s*no\.?|indoor\s*(?:sr|serial)\s*(?:no)?)\s*[:\-]?\s*([A-Z0-9][A-Z0-9\-/]{6,28})",
            re.IGNORECASE,
        ),
        0.78,
    ),
    (
        "odu_serial_no",
        re.compile(
            r"(?:odu\s*s\.?\s*no\.?|outdoor\s*(?:sr|serial)\s*(?:no)?)\s*[:\-]?\s*([A-Z0-9][A-Z0-9\-/]{6,28})",
            re.IGNORECASE,
        ),
        0.78,
    ),
    (
        "csn_code",
        re.compile(
            r"(?:csn|happy\s*code|received\s*via\s*sms)\s*[:\-]?\s*(\d{3,6})\b",
            re.IGNORECASE,
        ),
        0.82,
    ),
    (
        "warranty_date",
        re.compile(
            r"(?:warranty)\s*[:\-]?\s*(\d{1,2}[/\-.]\d{1,2}[/\-.]\d{2,4})",
            re.IGNORECASE,
        ),
        0.74,
    ),
    (
        "visit_date",
        re.compile(
            r"(?:visit\s*date)\s*[:\-]?\s*(\d{1,2}[/\-.]\d{1,2}[/\-.]\d{2,4})",
            re.IGNORECASE,
        ),
        0.80,
    ),
    (
        "customer_mobile",
        re.compile(
            r"(?:mob(?:ile)?\.?\s*(?:no)?|res\.?\s*mob\.?\s*no\.?|phone|call)\s*[:\-]?\s*(?:\+91[\s\-]?)?([6-9]\d{9})\b",
            re.IGNORECASE,
        ),
        0.84,
    ),
    (
        "customer_name",
        re.compile(
            r"(?:name\s*:\s*(?:mr/?ms\.?)?|cust(?:omer)?\s*name\s*[:\-])\s*([A-Za-z][A-Za-z .]{2,50})",
            re.IGNORECASE,
        ),
        0.65,
    ),
    (
        "technician_name",
        re.compile(
            r"(?:tech(?:nician)?\s*name)\s*[:\-]?\s*([A-Za-z][A-Za-z .]{2,40})",
            re.IGNORECASE,
        ),
        0.72,
    ),
    (
        "job_description",
        re.compile(
            r"(?:job\s*desc(?:ription)?)\s*[:\-]?\s*([^\n]{4,140})",
            re.IGNORECASE,
        ),
        0.74,
    ),
    (
        "action_code",
        re.compile(
            r"(?:action\s*code)\s*[:\-]?\s*([A-Z0-9\-]{2,16})",
            re.IGNORECASE,
        ),
        0.76,
    ),
    (
        "tcr_no",
        re.compile(
            r"(?:tcr\s*(?:no)?\.?)\s*[:\-]?\s*([A-Z0-9\-]{3,20})",
            re.IGNORECASE,
        ),
        0.76,
    ),
    (
        "amount_collected",
        re.compile(
            r"(?:paid\s*amount\s*(?:rs\.?)?|amt\.?\s*collected)\s*[:\-]?\s*(\d{2,6}(?:\.\d{1,2})?)",
            re.IGNORECASE,
        ),
        0.74,
    ),
    (
        "pincode",
        re.compile(r"(?:pin\s*(?:code)?\s*[:\-]\s*)([1-9]\d{5})\b", re.IGNORECASE),
        0.72,
    ),
]

_ADDR_PIN_RE = re.compile(r"(?:delhi|mumbai|pune|noida|gurgaon|gurugram|nagar|puri|dwarka|colony|block|sector|road|gali)[^0-9\n]{0,25}([1-9]\d{5})\b", re.IGNORECASE)

_BARE_MOBILE_RE = re.compile(r"\b([6-9]\d{9})\b")
_BARE_SO_HINT_RE = re.compile(r"\b(?:SO|SR|CMP|CALL)?[\s\-]?(\d{6,10})\b", re.IGNORECASE)
_GODREJ_MODEL_RE = re.compile(r"\b(\d{2}[A-Z]{2}\d{2}[A-Z0-9]{2,6}-[A-Z0-9]{3,8})\b")
_SERVICE_PHRASE_RE = re.compile(
    r"((?:window|split)?\s*a/?c\s*(?:wet|dry|pm|pms|install(?:ation)?|service|servicing)[^\n,.]{0,50})",
    re.IGNORECASE,
)


def _clean_value(key: str, raw: str) -> str:
    val = re.sub(r"\s+", " ", raw).strip(" :-.,;")
    if key in {"model_no", "idu_serial_no", "odu_serial_no", "action_code", "tcr_no"}:
        val = val.upper().replace(" ", "")
    if key == "service_order_no":
        val = val.upper().replace(" ", "")
    return val


def _normalize_date(raw: str) -> str:
    parts = re.split(r"[/\-.]", raw.strip())
    if len(parts) != 3:
        return raw.strip()
    d, m, y = parts
    if len(y) == 2:
        y = f"20{y}"
    return f"{y.zfill(4)}-{m.zfill(2)}-{d.zfill(2)}"


def _normalize_field(key: str, raw: str) -> str:
    cleaned = _clean_value(key, raw)
    if key in {"visit_date", "warranty_date", "sale_date"}:
        return _normalize_date(cleaned)
    return cleaned


def _validate_extracted(key: str, norm: str) -> str:
    if not norm:
        return "empty"
    if key == "customer_mobile" and not re.fullmatch(r"[6-9]\d{9}", norm):
        return "suspicious"
    if key == "pincode" and not re.fullmatch(r"[1-9]\d{5}", norm):
        return "suspicious"
    if key == "csn_code" and not re.fullmatch(r"\d{3,6}", norm):
        return "suspicious"
    if key == "service_order_no" and len(norm) < 5:
        return "suspicious"
    if key in {"idu_serial_no", "odu_serial_no"} and len(norm) < 8:
        return "suspicious"
    return "ok"


def extract_fields_from_text(
    text: str,
    source_type: str = "attachment",
    source_id: Optional[int] = None,
    base_confidence: float = 0.85,
    method: str = "godrej_label_regex",
) -> list[ExtractedFieldDraft]:
    """Extract structured jobsheet fields from OCR text or message text.

    Strictly returns only fields supported by the input text. Never fabricates values.
    """
    if not text or not text.strip():
        return []

    found: dict[str, ExtractedFieldDraft] = {}
    scale = max(0.35, min(1.0, base_confidence))

    for field_key, pattern, weight in _PATTERNS:
        m = pattern.search(text)
        if not m:
            continue
        raw = m.group(1).strip()
        if not raw or raw.lower() in {"na", "n/a", "nil", "none", "rs"}:
            continue
        # Avoid capturing next form header accidentally inside job description / name
        if field_key == "customer_name":
            raw = re.split(r"\b(?:address|pin|mob|nature)\b", raw, flags=re.IGNORECASE)[0].strip()
            if len(raw) < 3:
                continue
        if field_key == "technician_name":
            raw = re.split(r"\b(?:visit|date|time|job)\b", raw, flags=re.IGNORECASE)[0].strip()
            if len(raw) < 2:
                continue
        if field_key == "pincode":
            # Avoid mistaking a 6-digit Service Order No as a pincode
            so_val = found.get("service_order_no")
            if so_val and so_val.normalised_value == raw:
                continue

        norm = _normalize_field(field_key, raw)
        conf = round(min(0.96, weight * scale), 2)
        status = _validate_extracted(field_key, norm)
        found[field_key] = ExtractedFieldDraft(
            field_key=field_key,
            raw_value=raw,
            normalised_value=norm,
            confidence=conf if status == "ok" else round(conf * 0.65, 2),
            source_type=source_type,  # type: ignore[arg-type]
            source_id=source_id,
            extraction_method=method,
            engine_version=ENGINE_VERSION,
            validation_status=status,
        )

    # Secondary safe hints when labels are smudged/missing
    if "model_no" not in found:
        m = _GODREJ_MODEL_RE.search(text.upper())
        if m:
            val = m.group(1)
            found["model_no"] = ExtractedFieldDraft(
                field_key="model_no",
                raw_value=val,
                normalised_value=val,
                confidence=round(0.68 * scale, 2),
                source_type=source_type,  # type: ignore[arg-type]
                source_id=source_id,
                extraction_method=f"{method}_pattern",
                engine_version=ENGINE_VERSION,
                validation_status="ok",
            )

    if "customer_mobile" not in found:
        m = _BARE_MOBILE_RE.search(text)
        if m:
            val = m.group(1)
            found["customer_mobile"] = ExtractedFieldDraft(
                field_key="customer_mobile",
                raw_value=val,
                normalised_value=val,
                confidence=round(0.62 * scale, 2),
                source_type=source_type,  # type: ignore[arg-type]
                source_id=source_id,
                extraction_method=f"{method}_bare_phone",
                engine_version=ENGINE_VERSION,
                validation_status="ok",
            )

    if "job_description" not in found:
        m = _SERVICE_PHRASE_RE.search(text)
        if m:
            raw = m.group(1).strip()
            found["job_description"] = ExtractedFieldDraft(
                field_key="job_description",
                raw_value=raw,
                normalised_value=_clean_value("job_description", raw),
                confidence=round(0.64 * scale, 2),
                source_type=source_type,  # type: ignore[arg-type]
                source_id=source_id,
                extraction_method=f"{method}_phrase",
                engine_version=ENGINE_VERSION,
                validation_status="ok",
            )

    if source_type == "message" and "service_order_no" not in found:
        m = _BARE_SO_HINT_RE.search(text)
        if m:
            cand = m.group(1)
            # Exclude 10-digit Indian mobile numbers starting with 6-9
            if not (len(cand) == 10 and cand[0] in "6789"):
                found["service_order_no"] = ExtractedFieldDraft(
                    field_key="service_order_no",
                    raw_value=cand,
                    normalised_value=cand,
                    confidence=0.66,
                    source_type="message",
                    source_id=source_id,
                    extraction_method="message_number_hint",
                    engine_version=ENGINE_VERSION,
                    validation_status="needs_verification",
                )

    if "pincode" not in found and source_type != "message":
        m = _ADDR_PIN_RE.search(text)
        if m:
            cand = m.group(1)
            so_val = found.get("service_order_no")
            if not (so_val and so_val.normalised_value == cand):
                found["pincode"] = ExtractedFieldDraft(
                    field_key="pincode",
                    raw_value=cand,
                    normalised_value=cand,
                    confidence=0.65,
                    source_type=source_type,  # type: ignore[arg-type]
                    source_id=source_id,
                    extraction_method=f"{method}_addr_pin",
                    engine_version=ENGINE_VERSION,
                    validation_status="ok",
                )

    return list(found.values())


def extract_complaint_reference(text: str) -> Optional[str]:
    """Quick helper used by grouping and matching to pull a likely complaint/SO ID."""
    if not text:
        return None
    for pat in (_PATTERNS[0][1], _BARE_SO_HINT_RE):
        m = pat.search(text)
        if m:
            cand = m.group(1).upper().replace(" ", "")
            if len(cand) == 10 and cand[0] in "6789":
                continue
            return cand
    return None
