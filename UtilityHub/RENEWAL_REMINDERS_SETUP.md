# UtilityHub 0.16 — Lease Renewal Reminders

This complete source package is based on v0.15 (including SERV Generator). Existing gadgets and account authentication are unchanged. It does not configure MongoDB or deploy anything.

## Local use
1. Extract the ZIP and open `toolkit/UtilityHub`.
2. Install the existing dependencies: `python -m pip install -r requirements.txt`.
3. Start `python main.py` (or existing Start Toolkit.bat). Local default port: 3000.
4. Sign in using the existing account setup. On the dashboard open **Lease Renewal Reminders**.

## Using the tracker
- Upload an XLSX (15 MB maximum, up to 5,000 resident rows, 150 columns; select the correct worksheet if needed).
- Confirm the required columns (unit, tenant, expiration and actual current rent). Use the mapping panel for additional renewal tracking fields; remembered column numbers contain no resident information.
- When tracking fields are absent, residents are put into Manual Review; the gadget does not infer that everyone is overdue.
- Review the statuses and selection. Set issue date/effective date. An approved resident-specific date takes precedence when enabled. Acknowledge any date, address or rent discrepancies before generating.
- Default combined PDF can be printed immediately without LibreOffice. Combined Word is editable using the original approved Word master (Calibri), with the address block and spacing adapted for folds. The standalone PDF embeds the metric-compatible, freely licensed Carlito font and uses exactly the same original logo images. Preview and physically test print/fold the first page at actual size; Word may paginate differently depending on the installed fonts/printer.
- Individual PDF and Word documents are available as ZIP files. Maximum 500 notices per generation batch.
- Multiple records with the same unit are merged only when they are exact duplicates or share a confirmed Lease Agreement ID; conflicts are marked Manual Review. Review unconfirmed co-leaseholders and correct the spreadsheet first. A confirmed fully completed or excluded resident cannot be overridden.
- If the approved MTM difference is not $200, the standard warning references the original proposal without an amount. No proposed rent is newly quoted on the reminder. Management must confirm the wording, dates and applicable notice requirements before distributing.
- Generating a notice records its generation date and effective date in separate tracking columns; it does not increment reminder counts. Mark actual delivery separately. Same-day duplicate confirmations and repeat clicks do not increase the count. Export an updated tracker before resetting or leaving the gadget; the original workbook is never overwritten. The tracker retains standard workbook sheets, cells, formulas and styles via openpyxl; advanced unsupported Excel objects may not round-trip. Keep the original copy.
- Private tracker sessions are held in memory for one hour of inactivity and associated with the current login session. They are cleared on reset/expiration/server restart; they are not a shared persistent database. Do not leave unsaved tracking work in the gadget. Mapping numbers can be remembered locally, not resident records.

## Hosting
The existing Python backend uses `PORT` supplied by the host, otherwise 8080 on Railway or 3000 locally. Use the existing authentication setup and private data storage for the other gadgets. No new secrets, external APIs, or server-side LibreOffice installation are required for the reminders. HTTPS is recommended/required for hosted resident data. Render/MongoDB migration is a separate upcoming step.

## Test
From UtilityHub: `python -m unittest discover -s tests -v`.
The included tests use only fabricated resident fixtures (no real resident data). They verify the tracker/status rules, approved rent calculations, address mapping, merged leaseholders, PDFs, DOCX and ZIPs, tracker preservation, delivery count and session isolation, and the existing SERV tests.
