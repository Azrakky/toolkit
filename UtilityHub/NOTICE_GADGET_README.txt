10-Day Notices gadget

Uses original DC-CV-115 PDF as overlay; does not redraw the legal form.
Python dependencies: pip install -r requirements.txt
Start server: python main.py
Open Dashboard > 10-Day Notices. Upload .xlsx, choose report month and notice date.
Output ZIP includes individual PDFs, combined PDF, tracking XLSX, and JSON review summary.

IMPORTANT: 5% late fee calculated from Column I current-month amount. Default treats Column G as rent balance and adds fee; check the box if G already includes the fee. Confirm fee is authorized by lease and applicable law, and verify rent-only amount in ledger.
Rows with unrecognized address or no months owed are skipped and flagged in summary.
Service checkbox only marked when already posted. Signature blank.
Railway uses 0.0.0.0; local development remains loopback.
