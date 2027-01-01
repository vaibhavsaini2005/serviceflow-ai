# Architecture

Status: **Baseline (Phase 1)** — no code implemented yet.

## Design goals

1. **Preserve source data.** Original messages and photos are stored untouched. AI outputs, human edits, and final CRM payloads live in separate records.
2. **Separate interpretation from rules.** OCR and message parsing produce structured values with confidence and source references. Deterministic Python rules decide completeness, conflicts, and whether a case can proceed.
3. **Keep CRM and channel edges replaceable.** Ingestion and CRM updates sit behind small adapter interfaces so manual upload and the mock CRM can later swap to approved channels and either Playwright or an authorised API.
4. **Human approval by default.** Every CRM write requires explicit reviewer approval until shadow-mode metrics justify selective automation.
5. **Versioned workflows.** Each processed report records the exact workflow template version used, so rule changes never rewrite history.

## High-level pipeline

```text
Manual Upload (Channel Adapter)
        |
        v
Raw Storage (original images + text + metadata, immutable)
        |
        v
Report Grouping / Session Engine  ---> low confidence ---> Human Review Queue
        |
        v
Image Preprocessing + Doc Classification + OCR + Field Extraction
Message Intelligence (text -> structured outcome / pending reason / remarks)
        |
        v
Complaint Matcher (via CRM read adapter) ---> ambiguous/missing ---> Human Review Queue
        |
        v
Workflow Validation & Eligibility Engine (versioned YAML/DB rules)
        |
        v
Streamlit Review Dashboard (correct, reject, request info, approve)
        |
        v
CRM Transaction State Machine (Draft -> Awaiting Approval -> Approved
                               -> Submitting -> Submitted -> Verified
                               | Failed | Requires Manual Intervention)
        |
        v
Audit Log & Transaction Record
```

## Module boundaries

| Layer | Responsibility | Must NOT do |
| --- | --- | --- |
| `ingestion/` | Accept files & messages, validate MIME/size, save immutable originals | Parse text or talk to CRM |
| `grouping/` | Bundle related messages/photos into a report session, flag duplicates | Guess across ambiguous jobs |
| `image_processing/` | Resize, deskew, blur check, contrast tuning on derived copies | Overwrite original images |
| `ocr/` | Plug-in interface for Tesseract / EasyOCR / PaddleOCR / approved cloud OCR | Decide business statuses |
| `extraction/` | Turn OCR + text into typed fields with source file & confidence | Invent unreadable values |
| `message_intelligence/` | Interpret Hinglish, typos, abbreviations, contradictions | Directly close a ticket |
| `matching/` | Match report to CRM complaints using exact IDs first, fuzzy signals second | Auto-pick among multiple plausible matches |
| `workflows/` & `validation/` | Load versioned workflow rules; check docs, fields, conflicts | Call Playwright or LLM APIs |
| `crm/` | `base.py` interface, `mock_crm.py`, `salesforce_browser.py` | Contain OCR or workflow logic |
| `dashboard/` | Streamlit UI for ops team: queue, evidence preview, edits, approvals | Run unapproved live CRM writes |

## Data & deployment target

- MVP database: SQLite via SQLAlchemy 2.x with strict foreign keys and clean repository helpers so PostgreSQL is a connection-string change plus migrations.
- Memory budget: design for an **8 GB RAM** office PC (process images sequentially, downscale working copies for preview/classification, keep original full-res only on disk).
- Browser automation: isolated Playwright module using an authenticated session; never stores passwords, never bypasses MFA/CAPTCHA.

## UI philosophy

The dashboard is an internal back-office tool used all day during peak AC season. Prioritise dense, readable tables, clear evidence-to-field linkage, visible uncertainty, keyboard-friendly navigation, and plain operational language over decorative cards or marketing styling.
