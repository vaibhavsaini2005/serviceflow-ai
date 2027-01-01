from __future__ import annotations

import re
from typing import Optional

from app.schemas.contracts import MessageInterpretationResult

PARSER_VERSION = "hinglish_rule_v1"

# Normalisation replacements for common technician shorthand / typos.
_SHORTHAND_MAP: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\bcust\b", re.IGNORECASE), "customer"),
    (re.compile(r"\binstal+\b", re.IGNORECASE), "install"),
    (re.compile(r"\binstld?\b", re.IGNORECASE), "installed"),
    (re.compile(r"\breqd?\b", re.IGNORECASE), "required"),
    (re.compile(r"\bnot\s+rec\b", re.IGNORECASE), "not received"),
    (re.compile(r"\bno\s+ans(?:wer)?\b", re.IGNORECASE), "no answer"),
    (re.compile(r"\bcall\s+not\s+pick(?:ed|ing)?\b", re.IGNORECASE), "call not picked"),
    (re.compile(r"\bnot\s+pick(?:ed|ing)?\s+call\b", re.IGNORECASE), "call not picked"),
    (re.compile(r"\bphone\s+not\s+pick(?:ed|ing)?\b", re.IGNORECASE), "call not picked"),
    (re.compile(r"\bswitch(?:ed)?\s*off\b", re.IGNORECASE), "phone switched off"),
    (re.compile(r"\btom+\b", re.IGNORECASE), "tomorrow"),
    (re.compile(r"\bkl\b", re.IGNORECASE), "kal"),
    (re.compile(r"\bsrvc\b", re.IGNORECASE), "service"),
    (re.compile(r"\bsrvc\s*done\b", re.IGNORECASE), "service done"),
    (re.compile(r"\bcomp\b", re.IGNORECASE), "complete"),
]

_COMPLETION_PATTERNS = [
    r"\bwet\s+service\s+done\b",
    r"\bdry\s+service\s+done\b",
    r"\bpms\s+done\b",
    r"\bservice\s+done\b",
    r"\bservicing\s+done\b",
    r"\binstall(?:ation|ed)?\s+done\b",
    r"\bac\s+installed\b",
    r"\bwork\s+done\b",
    r"\bjob\s+done\b",
    r"\bcall\s+close(?:d)?\b",
    r"\bdone\s+customer\s+ok\b",
    r"\bcompleted\b",
    r"\bho\s+gaya\b",
    r"\bdone\b",
]

_PENDING_WORDS = re.compile(
    r"\b(pending|hold|on\s*hold|revisit|dobara|phir\s+jayenge|next\s+visit|incomplete)\b",
    re.IGNORECASE,
)

_CANCEL_PATTERNS = re.compile(
    r"\b(cancel(?:led|ed)?|not\s+needed|nahi\s+karwana|nahi\s+chahiye|customer\s+refused|refuse(?:d)?)\b",
    re.IGNORECASE,
)

_ISSUE_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\bgas\s*leak(?:age)?\b", re.IGNORECASE), "gas leak"),
    (re.compile(r"\bwater\s*leak(?:age)?\b", re.IGNORECASE), "water leak"),
    (re.compile(r"\bnot\s+cooling\b|\bno\s+cooling\b|\bcooling\s+nahi\b", re.IGNORECASE), "cooling issue"),
    (re.compile(r"\bpcb\b.*\b(?:fault|kharab|issue|required|problem|dead)\b|\b(?:required|kharab)\b.*\bpcb\b", re.IGNORECASE), "PCB issue"),
    (re.compile(r"\bcompressor\b.*\b(?:fault|dead|not\s+working|required)\b", re.IGNORECASE), "compressor issue"),
    (re.compile(r"\bissue\b|\bproblem\b|\bfault\b|\bdefect\b", re.IGNORECASE), "reported technical issue"),
]

_SPARE_NAMES = [
    "pcb",
    "capacitor",
    "sensor",
    "fan motor",
    "motor",
    "compressor",
    "remote",
    "drain pipe",
    "copper pipe",
    "relay",
    "contactor",
    "blade",
    "blower",
    "gas",
    "coil",
    "display",
]

_SPARE_REQ_RE = re.compile(
    r"\b(spare\s*(?:required|needed|not\s+available|unavailable|nahi\s+hai|aane\s+pe|ane\s+pe)|"
    r"part\s*(?:required|needed|not\s+available)|"
    r"(?:pcb|capacitor|sensor|motor|compressor|remote|relay|coil|display)\s+(?:required|needed|not\s+available|nahi\s+hai|kharab))\b",
    re.IGNORECASE,
)

_CALL_NOT_PICK_RE = re.compile(
    r"\b(call\s+not\s+picked|not\s+received\s+call|no\s+answer|phone\s+switched\s+off|ring\s+ja\s+rahi|call\s+kiya\s+no\s+answer|not\s+picking|unanswered|no\s+response)\b",
    re.IGNORECASE,
)

_CUST_UNAVAILABLE_RE = re.compile(
    r"\b(customer\s+not\s+(?:at\s+)?home|not\s+at\s+home|house\s+lock(?:ed)?|ghar\s+pe\s+nahi|bahar\s+gaye|unavailable|not\s+available\s+at\s+home|shop\s+closed|door\s+locked)\b",
    re.IGNORECASE,
)

_REVISIT_RE = re.compile(
    r"\b(come\s+(?:tomorrow|later|next|on\s+\w+)|call\s+tomorrow|kal\s+(?:aana|ayenge|bulaya|bola)|revisit|reschedule|after\s+\d|customer\s+said\s+come|shift(?:ed)?\s+to)\b",
    re.IGNORECASE,
)

_NEGATED_DONE_RE = re.compile(r"\b(not\s+done|nahi\s+hua|nhi\s+hua|pending)\b", re.IGNORECASE)
_CUST_INFORMED_RE = re.compile(
    r"\b(customer\s+ko\s+bola|informed\s+customer|cust(?:omer)?\s+informed|bataya|bata\s+diya)\b",
    re.IGNORECASE,
)


def normalize_technician_text(text: str) -> str:
    cleaned = re.sub(r"\s+", " ", (text or "").strip())
    for pat, repl in _SHORTHAND_MAP:
        cleaned = pat.sub(repl, cleaned)
    return cleaned


def _detect_spare(low: str) -> Optional[str]:
    for name in _SPARE_NAMES:
        if re.search(rf"\b{re.escape(name)}\b", low):
            return name.upper() if name == "pcb" else name.title()
    return None


def interpret_messages(messages: list[str]) -> MessageInterpretationResult:
    """Parse one or more raw technician messages into a structured interpretation.

    Flags contradictions (e.g. 'install done' + 'gas leak' or 'done' + 'pending')
    so the workflow never auto-closes a disputed or incomplete visit.
    """
    raw_joined = " | ".join(m.strip() for m in messages if m and m.strip())
    if not raw_joined:
        return MessageInterpretationResult(
            outcome="unclear",
            summary="No technician text message provided.",
            signals={"empty": True},
            confidence=0.0,
            method=PARSER_VERSION,
        )

    norm = normalize_technician_text(raw_joined)
    low = norm.lower()

    negated_done = bool(_NEGATED_DONE_RE.search(low))
    completion_hits = [
        p for p in _COMPLETION_PATTERNS if re.search(p, low, flags=re.IGNORECASE)
    ]
    # Remove bare 'done' hit if explicitly negated ("not done")
    has_completion = bool(completion_hits) and not (
        negated_done and all(p in {r"\bdone\b", r"\bcompleted\b"} for p in completion_hits)
    )
    if re.search(r"\bnot\s+done\b", low):
        has_completion = False

    has_pending_word = bool(_PENDING_WORDS.search(low))
    has_cancel = bool(_CANCEL_PATTERNS.search(low))
    has_call_not_pick = bool(_CALL_NOT_PICK_RE.search(low))
    has_cust_unavail = bool(_CUST_UNAVAILABLE_RE.search(low))
    has_revisit = bool(_REVISIT_RE.search(low))
    has_spare_req = bool(_SPARE_REQ_RE.search(low)) or (
        "spare" in low and ("req" in raw_joined.lower() or "nahi" in low or "wait" in low)
    )
    issues = [label for pat, label in _ISSUE_PATTERNS if pat.search(low)]
    spare_name = _detect_spare(low) if (has_spare_req or issues) else None
    cust_informed = True if _CUST_INFORMED_RE.search(low) else None
    contact_attempted = has_call_not_pick or ("call kiya" in low) or ("called" in low)

    pending_reason: Optional[str] = None
    if has_spare_req:
        pending_reason = (
            "Spare unavailable"
            if re.search(r"not\s+available|unavailable|nahi\s+hai", low)
            else "Spare required"
        )
    elif has_call_not_pick:
        pending_reason = "Call not picked"
    elif has_cust_unavail:
        pending_reason = "Customer unavailable"
    elif has_revisit:
        pending_reason = "Customer requested revisit"
    elif issues:
        pending_reason = "Technical issue"
    elif has_pending_word:
        pending_reason = "Other"

    contradiction = False
    contradiction_detail = ""
    if has_completion and (issues or has_spare_req):
        contradiction = True
        conflict_items = issues or ([f"spare required ({spare_name})"] if spare_name else ["spare required"])
        contradiction_detail = (
            f"Message mentions completion alongside unresolved issue(s): {', '.join(conflict_items)}."
        )
    elif has_completion and (has_call_not_pick or has_cust_unavail or has_pending_word):
        contradiction = True
        contradiction_detail = (
            "Message mixes completion phrasing with pending/unavailable remarks."
        )
    elif has_completion and has_cancel:
        contradiction = True
        contradiction_detail = "Message contains both completion and cancellation cues."

    # Determine conservative outcome (never close on contradiction!)
    if contradiction:
        outcome = "pending"
        confidence = 0.52
        summary = f"Conflicting remarks — keep Pending for review. {contradiction_detail}"
    elif has_cancel:
        outcome = "cancelled"
        pending_reason = "Customer refused" if "refuse" in low else None
        confidence = 0.78
        summary = "Cancellation or customer refusal mentioned."
    elif pending_reason is not None:
        outcome = "on_hold" if "on hold" in low else "pending"
        parts = [f"Pending ({pending_reason})"]
        if spare_name:
            parts.append(f"spare: {spare_name}")
        if contact_attempted:
            parts.append("contact attempt reported")
        if cust_informed:
            parts.append("customer informed")
        confidence = 0.84 if (has_call_not_pick or has_cust_unavail or has_spare_req) else 0.74
        summary = "; ".join(parts) + "."
    elif has_completion:
        outcome = "closed"
        confidence = 0.86 if any(k in low for k in ("wet service done", "dry service done", "pms done", "install done", "ac installed")) else 0.76
        if "wet service" in low:
            summary = "AC wet service reported done."
        elif "install" in low:
            summary = "AC installation reported done."
        else:
            summary = "Work reported completed."
    else:
        outcome = "unclear"
        confidence = 0.30
        summary = "Could not confidently determine call outcome from technician text."

    signals = {
        "normalized_text": norm,
        "completion_detected": has_completion,
        "pending_word_detected": has_pending_word,
        "cancel_detected": has_cancel,
        "call_not_picked": has_call_not_pick,
        "customer_unavailable": has_cust_unavail,
        "revisit_requested": has_revisit,
        "spare_required": has_spare_req,
        "technical_issues": issues,
        "negated_done": negated_done,
    }

    return MessageInterpretationResult(
        outcome=outcome,  # type: ignore[arg-type]
        pending_reason=pending_reason,
        required_spare=spare_name,
        customer_informed=cust_informed,
        contact_attempted=contact_attempted,
        contradiction_flag=contradiction,
        contradiction_detail=contradiction_detail,
        summary=summary,
        signals=signals,
        confidence=round(confidence, 2),
        method=PARSER_VERSION,
    )
