UTILITYHUB — COMPLETE CARD DASHBOARD

This archive contains toolkit/UtilityHub (Python backend, frontend HTML/CSS/JS, converter page, Payment Plan, Rent Roll, scripts).

1. BACK UP your existing toolkit/UtilityHub folder first.
2. Extract ZIP into the directory CONTAINING toolkit, and merge the existing toolkit/UtilityHub folder. Do not create nested toolkit/toolkit folders.
3. Keep any existing settings.json and any newer local code not present in this package.
4. Stop existing port-3000 server; run toolkit/UtilityHub/Start Toolkit.bat or cd toolkit/UtilityHub then python -u main.py.
5. Visit http://127.0.0.1:3000/ and hard refresh (Ctrl+Shift+R).
6. The sidebar has Dashboard and Settings only. Dashboard cards lead to separate pages; gadget pages have a Dashboard return link.

SOURCE LIMITATION: This is a complete build from the available project source, not a merge of unshared edits on your PC.
VALIDATION: Local HTTP routes and JS syntax can be tested; actual conversion, Excel processing and print workflows need user testing.

Combined renewal PDF: install LibreOffice on the machine running UtilityHub (not merely the browser PC). On Windows the standard install is detected; alternatively set LIBREOFFICE_PATH to soffice.exe. On Railway install libreoffice-writer and appropriate fonts in the deployment image. ZIP generation does not require LibreOffice. PDF generation stops if resident rows were skipped; review the ZIP report first.

QR Code & URL Shortener: uses is.gd over HTTPS through the Python backend. Internet access required; aliases are subject to availability and service limits. Saved links are browser-local; removing a saved entry does not delete the public redirect. Only submit public URLs. QR generation remains local.
