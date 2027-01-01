# Project Diary

Log of completed work, tests run, issues hit, and next concrete steps.

---

## 2027-01-01 — Phase 1: Workspace Inspection & Baseline Docs

- **Milestone:** Inspect existing workspace and environment; establish baseline documentation.
- **Work completed:** Audited empty workspace, Python 3.13/3.14, Git, OCR binaries, RAM/disk; created `.gitignore` and initial docs.
- **Next step:** Collect first real PMS jobsheet sample and build the working project.

---

## 2027-01-01 — Full MVP Build & Verification (Phases 3–8, 10–11)

- **Milestone:** Build working end-to-end ServiceFlow AI application grounded in the real Godrej Smartcare jobsheet layout (`M/S SAI AIR COOL`), ready for local use and future GitHub push.
- **Work completed:**
  - Copied real uploaded Godrej jobsheet safely to gitignored `sample_data/private/godrej_pms_sample_01.jpg` (zero PII in code/docs/fixtures).
  - Created Python 3.13 `.venv` (`--system-site-packages`) and installed `fastapi`, `uvicorn`, `python-multipart`, `playwright`, `pytesseract`.
  - Implemented database layer (`app/database/`, `app/models/entities.py`), Pydantic contracts (`app/schemas/`), YAML + DB-versioned workflows (`app/workflows/`), immutable ingestion (`app/ingestion/`), OpenCV preprocessing/rotation/blur/dhash + classifier (`app/image_processing/`), pluggable OCR (`app/ocr/`), Godrej jobsheet extractor (`app/extraction/`), Hinglish message parser with contradiction blocking (`app/message_intelligence/`), conservative grouping (`app/grouping/`), strict complaint matching (`app/matching/`), deterministic validation (`app/validation/`), mock + guarded Playwright Salesforce CRM adapters (`app/crm/`), shared pipeline + synthetic seeder (`app/services/`), thin FastAPI layer (`app/api/`), and 6-page Streamlit back-office console (`app/dashboard/`).
  - Added `run_dashboard.bat`, `app/main.py`, `.env.example`, `.streamlit/config.toml`, `requirements.txt`, and updated all docs (`README.md`, `business_workflow.md`, `database_design.md`, `ai_pipeline.md`, `salesforce_mapping.md`, `workflow_specification.md`, `testing.md`).
- **Tests executed:**
  - `pytest -v`: **26 passed, 0 failed**.
  - Read-only OpenCV check on real Godrej Smartcare photo: detected `90°` sideways rotation, produced upright `717×1280` preview, `blur_score=1801.38`, classified as `jobsheet` (`0.62`, `cv_paper_heuristic`).
  - Live browser verification of running Streamlit dashboard across all 6 pages.
- **Errors found & fixed:**
  - Fixed `app/dashboard/app.py` shadowing root `app` package (renamed to `dashboard.py`).
  - Fixed `autoflush=False` stale relation/query reads inside `ingest_and_process()` and `override_document_label()`.
  - Fixed bare 6-digit Service Order No matching optional `pincode` regex.
  - Deduplicated contradiction detail text on contradiction alert card.
  - Polished Streamlit header sizing (`h1.sf-title`), compact sidebar width, wide container CSS, 5-column KPI row, and 2×2 action button grid.
- **Pending work (external dependencies / Phase 9 & 12):**
  - Install Tesseract locally (optional) and benchmark OCR on 20–30 masked historical PMS jobsheets (and decide whether cloud vision is warranted/permitted for handwriting).
  - Inspect live Godrej Salesforce UI with owner, confirm browser automation policy, and verify exact field labels & picklist values before enabling Phase 9 live writes.
  - Push to GitHub when requested (`git init` intentionally deferred until user says so).
