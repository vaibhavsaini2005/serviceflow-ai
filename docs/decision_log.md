# Decision Log

Record meaningful technical and product decisions as they are made, including what was rejected and why.

| ID | Date | Decision | Rationale | Status |
| --- | --- | --- | --- | --- |
| D-001 | 2027-01-01 | Start with **PMS** end-to-end before adding **AC Installation** | Smaller evidence surface; validates the full pipeline before branching out. | Accepted |
| D-002 | 2027-01-01 | Use **manual upload** instead of WhatsApp Web scraping | Official WhatsApp Business API does not cover ordinary groups, and unofficial scraping is fragile and risky for production. | Accepted |
| D-003 | 2027-01-01 | Use **mock CRM first**, then **approval-gated Playwright adapter** (no Salesforce API dependency) | Godrej has not issued API credentials or sandbox access. Adapter boundary keeps future API migration clean. | Accepted |
| D-004 | 2027-01-01 | Target **Python 3.13** in an isolated `.venv` rather than default Python 3.14 | Better prebuilt wheel coverage for OCR, OpenCV, Playwright, and scientific packages. | Accepted |
| D-005 | 2027-01-01 | **SQLite + SQLAlchemy 2.x** for local MVP | Zero infra overhead on Windows/office PC; clean upgrade path to PostgreSQL for SaaS phase. | Accepted |
| D-006 | 2027-01-01 | **Deterministic Python workflow engine** (no LangGraph / agent framework) | Closure decisions must be auditable and repeatable. AI stays in extraction and message interpretation. | Accepted |
| D-007 | 2027-01-01 | **Streamlit** for MVP back-office dashboard | Fastest way to put a real review queue in front of Sai Air Cool staff; keep UI thin over service layer so React/Next.js can replace it later. | Accepted |
| D-008 | 2027-01-01 | Design runtime for **~8 GB RAM** even though dev laptop has 15.3 GB | Matches likely service-centre office hardware and forces lightweight choices from day one. | Accepted |
| D-009 | 2027-01-01 | **OCR engine selection deferred** until benchmarked on real masked PMS jobsheets | Cannot choose between Tesseract, EasyOCR, PaddleOCR, or cloud vision honestly without handwriting samples. | Open |
