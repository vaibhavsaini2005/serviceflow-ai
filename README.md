# ServiceFlow AI

Back-office workflow automation for authorised AC and home-appliance service centres. Built first around **Sai Air Cool** (authorised Godrej Smartcare service centre) and its real jobsheet layout, with versioned configurable rules so other service centres, categories, and CRM adapters can be added without rewriting core code.

## Quick start (Windows)

```powershell
# 1. Start the back-office dashboard (uses .venv automatically)
.\run_dashboard.bat

# Or manually:
.\.venv\Scripts\python.exe -m streamlit run app\dashboard\dashboard.py

# 2. Optional REST API backend (http://127.0.0.1:8000/docs)
.\.venv\Scripts\python.exe -m app.main api

# 3. Run automated tests
.\.venv\Scripts\python.exe -m pytest -v
```

First launch automatically creates `data/serviceflow.db` (SQLite, WAL mode) and seeds synthetic Godrej Smartcare complaints, default `pms` & `installation` workflows, and 4 demo reports (zero real customer PII).

## What works today

- **Immutable intake (`app/ingestion/`):** multi-image + verbatim WhatsApp text upload with MIME magic-byte validation, SHA-256 and perceptual `dhash` duplicate detection, and original files kept untouched on disk.
- **OpenCV preprocessing & classification (`app/image_processing/`):** EXIF fix, automatic 90° rotation correction (verified on a real sideways Godrej Smartcare jobsheet), Laplacian blur check, lighting check, CLAHE contrast copy for OCR, and local document classification.
- **Pluggable OCR (`app/ocr/`):** supports `tesseract`, `paddleocr`, `easyocr`, and honest `none` manual-entry fallback (never invents text). Cloud vision stays disabled unless `ALLOW_CLOUD_OCR=true` and an API key are explicitly set.
- **Godrej jobsheet extractor (`app/extraction/`):** label-anchored regex extraction matching the real Smartcare form (`Service Order No`, `Model No`, `IDU/ODU Serial`, `Warranty`, `Visit Date`, `Mobile`, `Job Desc`, `CSN`, `Action Code`, `TCR No`).
- **Hinglish technician message parser (`app/message_intelligence/`):** handles abbreviations and Hinglish (`ac wet service done`, `call not pick`, `pcb reqd customer ko bola spare ane pe ayenge`, `cust not home call kiya no ans`, `instal done cust ok`), separates `Call Status` from `Pending Reason`, and blocks auto-closure on contradictions (`ac installed but gas leak`).
- **Grouping & complaint matching (`app/grouping/`, `app/matching/`):** conservative multi-signal session grouping and strict CRM matching (`exact`, `probable`, `multiple`, `conflict`, `missing_reference`, `no_match`).
- **Versioned workflows (`app/workflows/`, `app/validation/`):** edit mandatory documents, fields, CSN rules, and confidence thresholds right from the UI. Publishing creates an immutable new version (`v2`, `v3`, ...); older reports stay linked to their original version.
- **Back-office console (`app/dashboard/dashboard.py`):** 6-page Streamlit workbench (`Overview`, `Upload Report`, `Review Queue`, `CRM Sync`, `Workflows`, `Audit Log`) designed for day-to-day desk work.
- **CRM adapters (`app/crm/`):** `MockCRMAdapter` (with simulated network timeout & session-expiry modes, optimistic locking, post-write verification, and idempotency duplicate guard) plus a guarded Playwright `SalesforceBrowserAdapter` that refuses unapproved live writes.
- **REST API (`app/api/main.py`):** thin FastAPI layer sharing the exact same service pipeline.

## Repository layout

```text
ServiceFlowAI/
  app/
    core/                  # config (.env), logging
    database/              # SQLAlchemy engine & sessions (SQLite -> Postgres)
    models/                # ORM entities (multi-tenant ready via organisation_id)
    schemas/               # Pydantic contracts
    ingestion/             # channel adapter, file validation, immutable storage
    grouping/              # report-session grouping
    matching/              # complaint matcher with ambiguity blocking
    image_processing/      # OpenCV rotation/blur/dhash + doc classifier
    ocr/                   # pluggable OCR registry
    extraction/            # Godrej Smartcare label extractor
    message_intelligence/  # Hinglish parser & contradiction detection
    workflows/             # YAML defaults + immutable DB versioning
    validation/            # deterministic rules & eligibility classifier
    crm/                   # BaseCRMAdapter, MockCRMAdapter, SalesforceBrowserAdapter
    services/              # shared pipeline & synthetic demo seeder
    api/                   # FastAPI REST endpoints
    dashboard/             # Streamlit operations console
  tests/                   # 26 pytest tests
  docs/                    # architecture, workflow, DB, pipeline, testing, diary
  run_dashboard.bat
  requirements.txt
  .env.example
```

## Security & privacy notes

- Copy `.env.example` to `.env` for local overrides; never commit `.env` or `.auth/`.
- Raw/private customer samples live only under gitignored `sample_data/private/` and `data/uploads/`.
- Before enabling live Salesforce browser automation in Phase 9, verify organisation access terms, authenticate manually into `.auth/salesforce_state.json`, and verify the exact Godrej Salesforce field labels with the owner.

## Optional: enable local Tesseract OCR on Windows

The app runs honestly in manual-transcription mode when Tesseract is absent. To enable local printed-text OCR:

1. Install Tesseract OCR for Windows (`C:\Program Files\Tesseract-OCR\tesseract.exe`).
2. Leave `OCR_BACKEND=auto` in `.env` (or set `TESSERACT_CMD` if installed elsewhere) and restart the dashboard.
3. For difficult handwriting, benchmark EasyOCR/PaddleOCR or obtain written privacy approval before enabling any cloud vision model.

## Documentation

- [Architecture](docs/architecture.md)
- [Business workflow](docs/business_workflow.md)
- [Workflow specification](docs/workflow_specification.md)
- [Database design](docs/database_design.md)
- [AI & vision pipeline](docs/ai_pipeline.md)
- [Salesforce mapping & safety](docs/salesforce_mapping.md)
- [Testing & evaluation](docs/testing.md)
- [Decision log](docs/decision_log.md)
- [Assumptions & open questions](docs/assumptions.md)
- [Project diary](docs/project_diary.md)
