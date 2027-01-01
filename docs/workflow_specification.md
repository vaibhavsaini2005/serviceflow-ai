# Workflow Specification

Workflow rules live in YAML defaults under `app/workflows/defaults/` and are seeded as version `v1` in the `workflow_versions` SQL table. Editing rules in the **Workflows** dashboard tab creates a new immutable version (`v2`, `v3`, ...) while existing reports stay linked to the exact version under which they were processed.

## Eligibility classification

Every report is classified deterministically into one of five states:

1. `ready_for_approval` — matched cleanly, required docs & fields present with acceptable confidence, no conflicts.
2. `missing_information` — missing mandatory document(s) or mandatory field(s) for the proposed status.
3. `needs_clarification` — technician remarks did not produce a clear outcome.
4. `manual_review` — conflict, contradiction, multiple plausible CRM matches, borderline grouping, or low-confidence required fields.
5. `eligible_for_automation` — reserved for pilot use only (disabled by default via `allow_auto_close_without_human: false`).

## Active MVP workflows

- **PMS (`pms`):** see [pms.yaml](file:///c:/Users/vaibh/Downloads/ServiceFlowAI/app/workflows/defaults/pms.yaml)
- **AC Installation (`installation`):** see [installation.yaml](file:///c:/Users/vaibh/Downloads/ServiceFlowAI/app/workflows/defaults/installation.yaml)
