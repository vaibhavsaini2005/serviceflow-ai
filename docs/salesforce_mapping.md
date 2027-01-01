# Salesforce Mapping & Browser Automation Safety

Status: **Unverified — awaiting live Godrej Salesforce UI inspection.**

No live Salesforce writes are enabled by default. The Playwright adapter ([salesforce_browser.py](file:///c:/Users/vaibh/Downloads/ServiceFlowAI/app/crm/salesforce_browser.py)) refuses submission unless **all four** gates are satisfied:

1. `SALESFORCE_BASE_URL` is configured.
2. An authenticated Playwright storage state file exists (`.auth/salesforce_state.json`, gitignored). No passwords stored; no MFA/CAPTCHA bypass.
3. `SALESFORCE_AUTOMATION_APPROVED=true` (after confirming browser automation is permitted under organisation/dealer access terms).
4. `SALESFORCE_FIELD_MAPPING_VERIFIED=true` (after inspecting real Godrej Salesforce screens and replacing placeholder mappings in workflow YAML).

Even after all four checks pass, final Save clicking remains intentionally disabled until verified on the real Salesforce complaint layout during Phase 9.

## Planned field mapping table

| Internal field | Godrej Salesforce field label | Verified? |
| --- | --- | --- |
| `complaint_no` | _TBD — Service Order / Case No_ | No |
| `call_status` | _TBD — Status picklist_ | No |
| `pending_reason` | _TBD — Pending Reason picklist_ | No |
| `crm_remarks` | _TBD — Engineer / Closure Remarks_ | No |
| `csn_code` | _TBD — CSN / Happy Code field_ | No |
| `idu_serial_no` | _TBD — IDU Serial No_ | No |
| `odu_serial_no` | _TBD — ODU Serial No_ | No |
