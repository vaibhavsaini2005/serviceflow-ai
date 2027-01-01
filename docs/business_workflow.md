# Business Workflow

Status: **PMS jobsheet structure verified from real Sai Air Cool photo (2027-01-01).** Customer PII is intentionally omitted from all documentation and tracked files.

## 1. General flow

1. Customer complaint / Service Order is registered in Godrej Salesforce.
2. Complaint is assigned to a technician based on location and job type.
3. Technician visits the customer site.
4. Technician posts updates in the WhatsApp group (jobsheet photo, unit/label photos, short Hinglish text like `"ac wet service done"`, `"call not pick"`, `"pending"`). Updates often arrive out of order.
5. Back-office staff read the batch, verify evidence, locate the matching complaint in Salesforce, and mark Closed / Pending / On Hold / Cancelled.

## 2. Godrej Smartcare Jobsheet layout (verified from real sample)

Printed service form headed **Godrej Smartcare — M/S SAI AIR COOL (Authorised Service Provider)** with handwritten entries (note: phone photos frequently arrive rotated 90°):

- **Order & unit header:** `Service Order No`, `Date`, `Time`, `Service Area`, `Order Type`, `Customer Type`, `Dealer Name`, `MODEL NO.`, `IDU S.NO.`, `ODU S.NO.`, `Warranty`, `Sale Dt.`, `Exp. Dt.`, `Ser Pkg`, `Visit Category (WAR/PRS/CHA/PPL/OSC)`.
- **Customer block:** `Name`, `Address`, `Pin Code`, `Res.Mob. No.`, `Nature Of Complaint (PM Service / Breakdown / Installation / Dismantle)`.
- **Parts & charges table:** `Part Code`, `Part Description`, `Def. Rec. (Y/N)`, `Rate`, `Qty.`, `Amount`, `Labour/Gas/Transportation Charges`, `Total`, compressor/oil serial numbers.
- **Visit No. 1 & Visit No. 2:** `Tech Name`, `Visit Date`, `Time In`, `Time Out`, `Job Desc` (e.g. `"window A/C wet service done"`), `Engineers Remark & Sign`, `Est/Paid Amount RS.`, `TCR No.`, `Action Code`.
- **Sign-off block:** Customer satisfaction statement, `Customer Remarks`, `Customer Name & Sign`, **`Please enter the CSN you received via SMS:`** (3–6 digit Customer Satisfaction Number; tear-off footer shows resend instruction `GADCSN <service order no>` to `9223076107`).

## 3. PMS workflow rules (current configurable defaults)

Defined in [pms.yaml](file:///c:/Users/vaibh/Downloads/ServiceFlowAI/app/workflows/defaults/pms.yaml) and editable in the **Workflows** page:

- **Closure required docs:** `jobsheet` (recommended/optional warnings: `indoor_unit`, `outdoor_unit`, `serial_label`).
- **Closure required fields:** `service_order_no`, `visit_date`, `job_description`.
- **CSN handling:** warns if missing by default; toggle **Require CSN code to close** in UI if Godrej portal enforces it.
- **Pending reasons (configurable):** `Call not picked`, `Customer unavailable`, `Customer requested revisit`, `Spare required`, `Spare unavailable`, `Technical issue`, `Customer refused`, `Other`.
- **Still pending live confirmation:** exact Godrej Salesforce picklist strings, field labels, and whether indoor/outdoor photos are strictly mandatory on the portal.

## 4. AC Installation workflow (configurable v1)

Defined in [installation.yaml](file:///c:/Users/vaibh/Downloads/ServiceFlowAI/app/workflows/defaults/installation.yaml): requires `jobsheet`, `indoor_unit`, `outdoor_unit` for closure by default, plus `model_no`, `idu_serial_no`, `service_order_no`, `visit_date`, `job_description`. Adjust in the UI once verified on a real installation ticket.
