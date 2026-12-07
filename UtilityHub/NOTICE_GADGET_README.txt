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

Signature: opt in per batch. The private PNG is included for local use and ignored by Git. Do not commit it. For a private, access-controlled Railway deployment, configure NOTICE_SIGNATURE_BASE64 with the base64 of the PNG as a secret variable. Do not enable signing on a publicly accessible deployment. Signature date remains blank. Review before service.

Approved signature update: private PNG is an exact crop of the approved PDF, including the fixed printed line and label. Do not substitute older signature images. Signed pages are rasterized at 288 dpi; unsigned pages remain unchanged. Railway signing additionally requires NOTICE_SIGNING_PRIVATE_DEPLOYMENT=1 only after access controls are in place. Never commit the private PNG. A visible signature can still be copied.
