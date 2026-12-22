# Toolkit v0.18.1 — Correct the Render landing page

This ZIP is the complete existing Toolkit, not C&H. It contains all 13 active dashboard gadgets; the retired C&H source is archived outside the served frontend. No actual passwords or API keys are included.

## 1. Before changing the working app
- Keep the original private Toolkit repository and the existing Render service. Do not create a new project or repository.
- Back up any old Toolkit local/hosted databases, files, settings and browser-only preferences. Use CLOUD_DEPLOYMENT.md for the backup/migration instructions. Do not delete the old hosting service or data.
- In the existing Render service Settings, disable Auto-Deploy temporarily. This avoids launching the old source or an incomplete upload. The Atlas network ranges you configured must be active.

## 2. Upload the full source to the existing private repository
Extract the ZIP. Its root contains main.py, Dockerfile, frontend/, requirements.txt and the other app modules. In the existing local GitHub repository, create a folder named toolkit-app. Copy every extracted file and folder into it, including hidden files (.gitignore, .dockerignore and .env.example). Do not copy a ZIP file or nest another directory inside toolkit-app. Do not replace the old code/data. Keep any private backup outside GitHub.

Expected GitHub layout:
```
Toolkit/
  toolkit-app/
    main.py
    Dockerfile
    requirements.txt
    .gitignore
    .dockerignore
    .env.example
    frontend/
      index.html
      login.html
      gadgets/
    legacy_ch_invoice/
    ... other application files
```

Run these in Git Bash at the existing repository root, after copying:
```bash
git status --short
git add -- toolkit-app/
git diff --cached --stat
git status --short
```
Confirm the staged changes are only the source package and contain no real resident files, keys or passwords. If there were unrelated staged changes, stop and resolve them before committing.
```bash
git commit -m "Toolkit v0.18.1 full dashboard and Backblaze storage"
git push
```

## 3. Point the existing Render service to the correct app
Once GitHub contains toolkit-app/main.py, open the existing Toolkit service. In Settings → Build & Deploy, confirm:

| Setting | Value |
|---|---|
| Repository | Existing private Toolkit GitHub repository |
| Branch | Your actual pushed branch |
| Runtime | Docker |
| Root Directory | toolkit-app |
| Dockerfile Path | ./Dockerfile |
| Docker Build Context | . |
| Docker Command | Leave blank (Dockerfile starts python /app/main.py) |
| Health Check Path | /api/health |
| Instance | Free |
| Auto-Deploy | Off until verified |

If the Runtime is not Docker, open Settings → Build → Source → Edit. Select the same repo and branch, then Docker. Changing runtime may immediately trigger a deploy. Do it only AFTER pushing the source and setting all credentials. Do not create a second service or Blueprint.

Environment variables already entered in Render can remain. Exact non-secret values:
```
STORAGE_MODE=cloud
COOKIE_SECURE=1
MONGODB_DATABASE=utilityhub
B2_BUCKET=ToolkitPrivateFiles
B2_ENDPOINT=https://s3.us-east-005.backblazeb2.com
```
Keep your existing ADMIN_USERNAME, ADMIN_PASSWORD, MONGODB_URI, B2_KEY_ID, B2_APPLICATION_KEY and SESSION_SECRET unchanged. Atlas cluster name: essex. The Toolkit database is utilityhub. Do not use C&H keys or data. Backblaze must remain private with encryption enabled. If old account hashes/records exist, follow the migration instructions before bootstrapping new accounts.

## 4. Verify the correct deployment
Manual Deploy → Deploy latest commit, if a runtime change has not already triggered it. The Render log should contain:
```
UtilityHub 0.18.1-backblaze-full running at http://localhost:10000 — 13 gadgets loaded
```
The port number depends on Render's PORT. Open the current site URL with /api/health appended. Expected JSON:
```json
{"ok": true, "app": "UtilityHub", "version": "0.18.1-backblaze-full", "gadget_count": 13}
```
Open the normal site root. It must show the Toolkit login if not signed in. Sign in; you should see the complete three-column Toolkit dashboard, not the C&H screen. Run Connection Test. Save a harmless test file and check it again after a redeploy, following CLOUD_DEPLOYMENT.md. Turn Auto-Deploy back on only after everything has been verified.

If Render still shows the C&H page, verify the deploy commit/branch and root directory. Do not use a static site, redirect to an old index.html or set the Docker Command to an old app. Do not upload sensitive resident data until login and storage checks pass.

Official Render docs: https://render.com/docs/native-runtimes (changing runtimes), https://render.com/docs/docker, https://render.com/docs/blueprint-spec.
