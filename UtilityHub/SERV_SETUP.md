# UtilityHub v0.15 — SERV Generator

Added to the December 14 v0.14.4 archive. Existing site login and dashboard are retained. Start with the existing instructions (install requirements and run main.py). On Railway, mount the persistent volume at /data or set SERV_DATA_DIR to a persistent mounted directory. SERV data, attachments and history are in serv.sqlite3; back up the database. A single service instance with a shared volume supports multiple browser devices; do not use ephemeral storage or scale this SQLite implementation to multiple independent replicas. Existing authentication is used (both admin and assistant can manage shared SERVs). Nothing is emailed, approved or paid automatically.

Optional: configure OPENAI_API_KEY and OPENAI_SERV_MODEL (default gpt-4.1-mini) for AI extraction. Without the API key, manually edit fields or use local PDF/DOCX/XLSX/TXT extraction. The user explicitly confirms before attached source materials are sent to AI. Scanned PDFs and photos require AI for automated extraction. Images are preserved in the database and resized only in report copies. Export attachments are originals. Maximum 12 MB per file, 100 MB per case, and 100 attachments. Video files are attached in the ZIP, not analyzed or embedded in documents.

Optional letterhead: place approved PNG files named essex.png, stork.png and housing.png under serv_generator/logos (or set SERV_LOGO_DIR). Without approved logo files the document uses property/company text, not invented logos. PDF uses Helvetica; Word uses Arial.

The 810s example is loaded only on demand, as an unsaved draft. No private photos or vendor proposal are bundled into the application source. Upload the original files using the gadget. The Aqua verbal estimate is unverified and is not used as confirmed savings. Unknown costs remain pending; enter 0 only for confirmed excluded/non-applicable items. Vendor selection and all recommendation wording require manager review. Sequential payment entries are tracking records, not actual payments.

Tests: python -m unittest discover -s tests -p 'test_serv.py'
