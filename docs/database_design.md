# Database Design

Implemented with **SQLAlchemy 2.x** in [entities.py](file:///c:/Users/vaibh/Downloads/ServiceFlowAI/app/models/entities.py). Uses SQLite locally (`PRAGMA foreign_keys=ON`, WAL mode) with PostgreSQL-compatible column types so switching databases later requires only `DATABASE_URL` and migrations.

## Core tables

| Table | Purpose |
| --- | --- |
| `organisations` | Multi-tenant root (`sai-air-cool` seeded by default). |
| `technicians` | Service-centre technicians scoped to an organisation. |
| `workflow_templates` | One record per service category (`pms`, `installation`). |
| `workflow_versions` | Immutable versioned JSON rules; only one active version per template. |
| `service_calls` | CRM complaint records (mock Salesforce or synced cache) with `crm_version` optimistic lock. |
| `report_sessions` | Grouped service-visit report linking messages, photos, workflow version, match state, and final outcome. |
| `message_events` | Immutable raw technician messages with SHA-256 hash. |
| `attachments` | Immutable uploaded file metadata, SHA-256, perceptual `dhash`, OpenCV quality metrics, and OCR output. |
| `document_classifications` | Predicted vs human-confirmed document label per attachment. |
| `extracted_fields` | Structured field values with confidence, provenance (`attachment`/`message`/`manual`), and version. |
| `manual_corrections` | Every human edit to an extracted field (`old_value`, `new_value`, `corrected_by`, `reason`). |
| `message_interpretations` | Structured Hinglish parser output kept separate from raw `message_events`. |
| `validation_results` | Deterministic check results, missing docs/fields, conflicts, warnings, eligibility bucket. |
| `review_tasks` | Reviewer queue state, priority, decision, and notes. |
| `crm_transactions` | Explicit approval-gated write state machine with unique `idempotency_key` and `expected_crm_version`. |
| `audit_logs` | Append-only record of uploads, corrections, approvals, workflow publishes, and CRM attempts. |
