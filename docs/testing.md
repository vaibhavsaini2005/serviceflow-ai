# Testing & Evaluation

Run the automated test suite with:

```powershell
.\.venv\Scripts\python.exe -m pytest -v
```

## Latest verified run (2027-01-01)

- **26 passed, 0 failed** (1 third-party Starlette deprecation warning from `TestClient`).
- **Real Godrej Smartcare jobsheet check** (read-only, privacy-safe metrics only, image kept in gitignored `sample_data/private/`):
  - Input: sideways landscape phone photo (1280×717, rotated 90° CCW).
  - Output: `rotation_applied=90`, upright `717×1280`, `blur_score=1801.38`, `brightness=151.79`, `classified_as=jobsheet` (method: `cv_paper_heuristic`, conf `0.62`).

## Coverage summary

| Module / Risk | Tests |
| --- | --- |
| Hinglish message parsing & contradiction blocking | Wet service done, call not pick, cust not home no ans, PCB required, `ac installed but gas leak` contradiction, revisit, negated done, unclear |
| Godrej jobsheet extraction & vision | Label extraction, no fabrication on blank text, SO# not mistaken for pincode, 90° rotation correction (original untouched), blur detection, perceptual dHash duplicate detection, doc vs duplicate classification |
| Grouping & complaint matching | Exact ref merge, different ref split, competing completion split to review, exact/conflict/missing/no_match/multiple candidate handling |
| Pipeline, validation & CRM safety | End-to-end PMS approval + simulated timeout + retry + duplicate block, stale CRM version guard, installation missing photos guard, seeded `700101` ready-for-approval check, Salesforce Playwright unapproved-write refusal |
| Workflow versioning & REST API | `v1` -> `v2` publish preserves old report version, FastAPI `/health`, `/calls`, `/workflows` smoke test |

## Bugs caught during live UI verification & fixed

1. **Streamlit import shadowing (`app/dashboard/app.py` shadowed `app/` package):** renamed to `app/dashboard/dashboard.py` and updated `app/main.py` and `run_dashboard.bat`.
2. **Unflushed ORM rows before validation (`autoflush=False`):** newly created `DocumentClassification` and `ExtractedField` rows were missed during the same-transaction validation pass in `ingest_and_process()`. Added `session.flush()` + `session.expire_all()`.
3. **Service Order No misclassified as Pin Code:** bare 6-digit number in technician text matched optional `pincode` regex. Fixed regex to require label/address context and skip `message` source unless explicitly labeled.
4. **Duplicate contradiction sentence & cramped header/buttons:** deduplicated contradiction summary line, fixed `h1.sf-title` sizing, tightened sidebar width, enforced `[data-testid="stMainBlockContainer"]` wide width, and switched 4 cramped buttons to a clean 2×2 grid.
