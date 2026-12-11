# Plivo Console & Indian Telephone Number Regulatory Guide

## 1. Indian Phone Number Availability & Regulatory Requirements (Verified)

Before purchasing or routing an Indian telephone number on Plivo, ensure your institution satisfies Department of Telecommunications (DoT) and TRAI rules:

1. **India-Registered Legal Entity**: Only organizations legally registered in India can rent Indian phone numbers and route domestic Indian voice calls on Plivo.
2. **India Data Region Organization**: Your Plivo organization **must** be created under the **India Data Region (Mumbai)** in the Plivo Console. Existing US-region organizations cannot be migrated; create a new India Data Region organization if needed.
3. **Mandatory KYC Documents** (submit one via Plivo Compliance):
   - Active **GST Certificate** (GSTN), **OR**
   - **Certificate of Incorporation (COI)** with CIN from MCA, **OR**
   - **Udyam Registration Certificate** (MSME).
   *(Note: A standalone PAN card is not accepted; the first compliance submission requires an authorized signatory signature and company seal.)*
4. **DoT Media Anchoring Mandate (Critical)**:
   - TRAI/DoT regulations require voice traffic on Indian numbers to anchor media **inside India**.
   - If your backend terminates Plivo `<Stream>` WebSockets outside India on certain Indian domestic routes, calls may fail with hangup cause `violates_media_anchoring` (code `4590`).
   - **Recommendation**: Deploy your FastAPI backend in an **India region** (e.g., Railway Singapore/Mumbai-nearest or Render/AWS Mumbai `ap-south-1` / GCP `asia-south1`) when using Indian PSTN numbers, or verify with Plivo support whether your specific virtual number route permits external WebSocket media streaming.
5. **TRAI Number Series**:
   - **Landline DIDs (e.g., `022`, `080`, `020`)**: Approved for **inbound service/enquiry** and transactional calls (ideal for a college enquiry helpline). Cold promotional calling is prohibited on these numbers.
   - **140-series**: Strictly for promotional outbound calls (requires DLT registration & consent).
   - **160-series**: Reserved exclusively for RBI/SEBI/IRDAI/PFRDA regulated BFSI entities.

## 2. Purchasing / Connecting a Voice-Enabled Number

1. Log in to the **Plivo Console** -> **Phone Numbers** -> **Buy Numbers**.
2. Filter by Country (`India` or another supported country for initial testing), Capability (`Voice`), and Type (`Local` / `Fixed`).
3. Complete KYC verification (for India numbers) before activating the number.
4. Set `PLIVO_PHONE_NUMBER` in `.env` (in E.164 format, e.g. `+9120XXXXXXXX`).

## 3. Configuring Plivo Application & Answer URL

1. In Plivo Console, open **Voice** -> **Applications** -> **Add New Application**.
2. Name it `College Enquiry AI Agent`.
3. Configure the webhook URLs (use your `ngrok` HTTPS URL locally or Railway/Render HTTPS URL in production):
   - **Answer URL**: `https://<YOUR_PUBLIC_BACKEND_HOST>/api/plivo/answer` — Method: `POST`
   - **Hangup URL**: `https://<YOUR_PUBLIC_BACKEND_HOST>/api/plivo/hangup` — Method: `POST`
   - **Fallback Answer URL** (optional): `https://<YOUR_PUBLIC_BACKEND_HOST>/api/plivo/answer` — Method: `POST`
4. Open **Phone Numbers** -> select your purchased number -> set **Application Type** to **XML Application** -> attach `College Enquiry AI Agent`.
5. Set `COLLEGE_HUMAN_TRANSFER_NUMBER` in `.env` (and/or in the Admin Dashboard Settings tab) to your college admission desk number in E.164 format.
