# Assumptions and Open Questions

Everything listed here is **unverified**. Do not hardcode any of these into the workflow engine or Salesforce adapter until confirmed with real evidence from Sai Air Cool.

## Verified facts (as of 2027-01-01)

- Sai Air Cool is an authorised Godrej AC and home-appliance service centre using Salesforce CRM via normal browser login.
- Technicians currently report completed/pending visits in WhatsApp groups with photos (jobsheets, unit photos, product ID / serial labels) and short informal/Hinglish text.
- No Salesforce API credentials, integration credentials, API confirmation, or sandbox are available today.
- Development workspace `C:\Users\vaibh\Downloads\ServiceFlowAI` started empty.
- Dev machine has Windows, Git 2.51.0, Python 3.13.5 (Anaconda) and Python 3.14.5, 15.33 GB RAM (~4.6 GB free during inspection), 168.9 GB free disk, no Tesseract binary installed yet.

## Unverified assumptions to resolve in Phase 1 (PMS)

| ID | Topic | Assumption / Question | How to verify |
| --- | --- | --- | --- |
| A-001 | Salesforce policy | Is browser automation (Playwright) permitted under our Godrej/Salesforce access terms? | Confirm with service-centre owner / Godrej dealer support before any live testing. |
| A-002 | PMS mandatory photos | Exactly which photos are mandatory to close a PMS call (jobsheet only, indoor, outdoor, serial label, customer signature)? | Inspect 1+ real closed PMS call and Godrej checklist / back-office SOP. |
| A-003 | PMS jobsheet layout | Is the Godrej PMS jobsheet a standardised printed form with handwritten entries, a carbon copy, or free-form? | Collect 1 clear real photo (and later 20–30 varied ones) with PII masked. |
| A-004 | PMS required Salesforce fields | Which exact Salesforce fields must be filled/updated when closing vs marking pending? | Walk through one PMS update in Salesforce with owner (screenshots or live inspection, read-only). |
| A-005 | Call statuses & pending reasons | What are the exact dropdown labels for call status and pending reason in Godrej Salesforce? | Copy exact picklist values from the Salesforce screen. |
| A-006 | Complaint number format | What format does a Godrej complaint/case ID follow (digits, prefix, length)? Does the technician usually include it in WhatsApp? | Check 5–10 real complaint records and matching WhatsApp threads. |
| A-007 | Serial / model rules | Are indoor & outdoor serial numbers required for PMS, or mainly for installation / warranty calls? | Confirm with back-office staff. |
| A-008 | Technician roster & message style | Roughly how many technicians report daily, and how many calls per day in peak season? | Ask owner; informs session grouping timeouts and upload batching. |
| A-009 | Customer data / cloud AI policy | Is Sai Air Cool allowed to send masked or unmasked jobsheet photos to an external cloud vision API if local OCR struggles with handwriting? | Written confirmation from owner before adding any paid/cloud OCR dependency. |
| A-010 | Installation requirements | Mandatory docs, photos, and Salesforce fields for AC Installation. | Deferred to Phase 2 after PMS is documented. |
| A-011 | Office PC specs | Will the pilot dashboard run on the dev laptop or a separate ~8 GB RAM office PC? | Ask owner before Phase 3/12 deployment choices. |
| A-012 | Salesforce login & MFA | Does Salesforce require MFA/OTP on login, and how often does the session expire? | Check during Phase 9 UI inspection. |
