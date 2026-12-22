# UtilityHub v0.18.1 — Full Toolkit dashboard, Backblaze B2

This is the Backblaze B2 edition of the v0.17 cloud upgrade, based on v0.16 Toolkit, not a new application. Your new Atlas cluster is named essex; the application database remains utilityhub. The existing Render service and private GitHub repository are reused. This edition replaces Oracle storage configuration; it does not connect to C&H. If you have already saved any objects in an earlier v0.17 Oracle installation, stop and back them up before switching providers; changing the endpoint does not migrate file contents. Keep the **existing private Toolkit GitHub repository**. The v0.18.1 archive has not been deployed by us. The v0.16 source archive did not contain MongoDB configuration or a Dockerfile; the dedicated database chosen here is `utilityhub`. Do **not** substitute your C&H credentials or storage bucket.

## What persists and what does not

| Data | New location | Behavior |
|---|---|---|
| Admin and assistant accounts | MongoDB `utilityhub.accounts` | Salted PBKDF2 hashes; existing/migrated hashes take precedence over environment bootstrap |
| Login sessions | MongoDB `sessions` | HMAC token IDs, 8-hour expiry, revocation on logout, same SESSION_SECRET across deploys |
| Global application name | MongoDB `settings` | Admin edits; browser controls download folder in cloud mode |
| Dashboard stats, tasks, links, saved short links, remembered reminder mappings | MongoDB `preferences` | Per account role; version check prevents silent overwrite from a stale device |
| SERV records, revision and history | MongoDB `serv_records` | Shared by authorized admin/assistant; stale edits rejected |
| SERV retained attachments | Backblaze B2 private bucket | Metadata + SHA-256 in MongoDB; authenticated server download, no public links |
| Imported resident ledger | MongoDB `ledger_records`, `ledger_manifest` | Validated import; atomic snapshot switch. Original uploaded XLSX is not automatically retained |
| Community logos and files explicitly saved under Settings → Private Files | Backblaze B2 private bucket | Private to the saving account role. Supported formats, 20 MB per file; logo limit 1.5 MB |
| Lease renewal reminder tracker | Temporary memory by default | Export updated workbook or explicitly Save tracker privately; retrieve it under Settings → Private Files and upload again to resume |
| Generated notices / reports / templates | Download normally; optionally save in Private Files | No automatic retention. Approved versioned generator templates remain in the private source tree, unchanged; manually saved files do not replace the generator templates |
| Converter media | Per-job server temp directory in cloud | Authenticated download within 30 minutes; limit 100 MB, one cloud job at a time, 15-minute timeout; no cloud archive |
| Legacy C&H Invoice Generator | Archived offline source | Disabled, removed from dashboard, not migrated. Original C&H invoice SQLite data must be backed up separately |

Local mode retains the prior SQLite/JSON and browser behavior, including the local download folder, except the explicitly retired legacy C&H gadget. Temporary workbooks and signature authorizations may be lost during restarts; save your tracker before leaving. Do not store unnecessary resident data in notes. No database credentials or resident database records are included in this ZIP. Existing SERV optional AI extraction sends user-selected material to the configured AI service only when explicitly enabled; use manual entry for confidential material that is not authorized for that service.

## Step 1 — Back up your existing Toolkit BEFORE changing hosting

On your PC, stop the old Toolkit process and pause changes on the old hosted instance. Keep the current Railway deployment intact until the new service is verified. Identify the actual data locations: `ACCOUNT_DATA_DIR`, `SERV_DATA_DIR`, `LEDGER_DATA_DIR`, `CH_DATA_DIR` if configured; default local path is `private_data`, old Railway default was `/data`. The old app's `settings.json` is normally at application root. Do not assume your PC holds the newest data if the old server has been used.

From Git Bash in the **new application folder containing main.py**:

```bash
python -m pip install -r requirements.txt
python migration.py backup-local --source "/path/to/old/private_data" --settings "/path/to/old/settings.json" --dest "$HOME/Toolkit-backup-before-cloud"
```

Adapt the paths to your PC (Git Bash accepts paths like `/e/Code Snippets/Toolkit/UtilityHub/private_data`). If the old sources use different directories, separately make read-only SQLite backups in their original environment and consolidate those backup copies into a single private directory with the expected names: accounts.sqlite3, serv.sqlite3, resident_ledgers.json, settings.json. Include ch_invoices.sqlite3 only as an offline archive. Never copy a live SQLite database without its committed WAL; the backup command uses SQLite's backup API. If old data exists only on Railway, export/copy a consistent backup from the old volume using your existing authenticated access **before** switching off that service. Do not delete the old volume. If you cannot access it, stop and recover the old data first.

Keep snapshots on encrypted, access-controlled local storage **outside** the repository. Securely save the old environment configuration separately; credentials are not included in backup exports. Do not upload backups to GitHub or paste them in chat.

### Browser-only settings (old origin)

Before switching URLs, open your OLD Toolkit site in the same browser used to save notes/logos/links. In the browser developer tools Console, run this short export command on the old Toolkit origin only (do not paste the resulting resident/private information anywhere):

```js
const keys=['utilityhub.overview.v1','utilityhub.savedShortLinks.v1','utilityhub.communityLogos.v1','uh-reminder-column-numbers']; const data=Object.fromEntries(keys.map(k=>[k,localStorage.getItem(k)])); const a=document.createElement('a'); a.href=URL.createObjectURL(new Blob([JSON.stringify(data)],{type:'application/json'})); a.download='Toolkit-browser-backup.json'; a.click();
```

Keep the JSON privately, never commit it. After logging in to the new site, Settings → Private Files → Import old browser preferences. It imports only missing cloud preference groups and logos; it does not overwrite existing cloud values. Repeat for the assistant account if needed. The new site cannot read another domain's localStorage.

## Step 2 — Prepare GitHub source

Extract this full ZIP: `main.py`, Dockerfile, frontend/ and other folders are at the ZIP root. For recovery from the wrong C&H landing page, copy the **contents** into a new `toolkit-app/` folder inside the existing private Toolkit repository (not a new repo). Confirm that `toolkit-app/main.py`, `toolkit-app/Dockerfile` and `toolkit-app/frontend/index.html` are present. Do not overwrite existing code/data or delete older directories yet. Render will build only this folder, leaving the old code outside its build context. The former C&H source is archived in `legacy_ch_invoice`, never served. Leave all private data on the old server/home backup. Do not commit extracted ZIPs or credentials.

In your existing repository, check first:

```bash
git status --short
git remote -v
git ls-files | grep -E '(^|/)(\.env($|\.)|private_data/|settings\.json$|resident_ledgers\.json$|.*\.sqlite3($|-)|.*Donaldson.*\.xlsx$)' || true
```

Check any output. The public-example `.env.example` is safe; real `.env` is not. If a secret or resident file was already committed, stop, remove it from tracking with `git rm --cached` (use exact path), rotate credentials and remediate repository history. Verify repository visibility is Private. Review `git diff` and `git status` before staging.

```bash
git add -- toolkit-app/
git diff --cached --stat
git status --short
git commit -m "Toolkit v0.18.1 full dashboard and Backblaze storage"
git push
```

Do not push until you validate that only source, intended approved blank generator templates and documentation are staged. No real resident data or secret should be in GitHub.

## Step 3 — Set up MongoDB Atlas

1. Open your new Atlas account and the Toolkit project containing the essex cluster. Use a distinct database on that cluster, with a database-specific role.
2. Under Database & Network Access → Database Users, create or select a database user named `utilityhub` in the new account. Grant `readWrite` on database `utilityhub` only (Specific Privileges). Remove broad roles only after verifying they are not relied on elsewhere. Do not change the C&H user. Restrict access to the intended cluster where available.
3. **No database exists until first write.** Name it `utilityhub` (lowercase). The app explicitly uses this database, not the connection string's default database. Do not use `admin`, `test`, or C&H.
4. Select Connect → Drivers → Python. Copy the MongoDB Atlas connection string, substitute the Toolkit database user's password locally in Render. URL-encode reserved password characters. Use the Atlas-generated TLS string. Do not disable TLS/SSL or certificate checks.
5. Render outbound IPs: create the web service in Step 5 (initial startup can fail until the IP list is ready). Open the service → **Connect → Outbound** and copy every actual CIDR range shown for that service/region. In Atlas → Database & Network Access → IP Access List, add exactly those ranges with comments such as Toolkit Render. Do not use `0.0.0.0/0`; do not remove C&H entries. If both apps share an Atlas project, the network list is project-wide, so database roles are essential. For local migration only, temporarily add your PC public IP using Atlas's Add Current IP; remove the temporary rule when done.

Official: https://www.mongodb.com/docs/atlas/security-add-mongodb-users/  
https://www.mongodb.com/docs/atlas/security/ip-access-list/  
https://render.com/docs/outbound-ip-addresses

## Step 4 — Configure your private Backblaze B2 bucket

1. Sign in to Backblaze B2. The created bucket is **ToolkitPrivateFiles** (exact capitalization as displayed), with Private visibility, SSE-B2 default encryption enabled and Object Lock disabled. Confirm those settings on the Buckets page. The app checks the bucket ACL at startup and writes objects encrypted with SSE-B2. Do not create a public bucket.
2. Under Application Keys → Add a New Application Key, create ToolkitKey. Restrict it to ToolkitPrivateFiles, choose Read and Write, enable Allow List All Bucket Names for S3 compatibility, leave file prefix and expiration blank. Do not use a master key. Securely copy keyID and applicationKey directly into Render; never place them in GitHub or chat.
3. Copy the bucket's S3 endpoint from its Buckets page. Enter only the hostname or HTTPS URL, e.g. `s3.us-east-005.backblazeb2.com` (example, not your actual value). Do not add the bucket name, path, or credentials. The app derives the actual region from this host, uses S3 path-style plus Signature V4 and verifies TLS.
4. B2 keeps earlier file versions by default. In Lifecycle Settings for this newly created dedicated bucket, choose **Keep only the last version of the file**, if consistent with your employer's approved records retention policy. This keeps current files and removes superseded/hidden versions after a day. A deletion through Toolkit can hide a file before its storage service permanently removes it. Do NOT set a rule that expires all current documents by age. Keep a secure offline backup of anything that must be retained.
5. B2 offers the first 10 GB of storage free; downloads also have limits. Check Caps & Alerts and set available storage/download/transaction spending caps to the lowest no-cost option. Keep usage under the free quotas, monitor usage and alerts, and do not add billing details without approval. Confirm the actual cap settings your account permits. No guaranteed unlimited free egress. If a quota/cap is reached, the app must report a failure rather than falsely report a saved file.

Official: https://www.backblaze.com/docs/cloud-storage-call-the-s3-compatible-api  
https://www.backblaze.com/docs/cloud-storage-s3-compatible-app-keys  
https://www.backblaze.com/docs/cloud-storage-lifecycle-rules  
https://www.backblaze.com/docs/cloud-storage-data-caps-and-alerts

## Step 5 — Render Free deployment (you perform this)

1. Open the **already-created Toolkit web service** in Render. Confirm it uses your existing private Toolkit GitHub repo and correct branch, Free plan and Docker runtime. If it was created in the wrong runtime, check the service settings for switching to Docker; do not delete the working service or create another repository.
2. For the recommended recovery layout, set Root Directory to `toolkit-app` (relative to repo root), Dockerfile Path to `./Dockerfile`, Docker Build Context to `.` and leave Docker Command blank. The Dockerfile starts `python /app/main.py`. Do not set the root to a frontend, C&H gadget, or archived directory. If you use the supplied render.yaml at the app root as a blueprint, it is intended for app-at-repo-root layout; for this recovery, manually configure the EXISTING service rather than create a new blueprint. See START_HERE.md.
3. Health check path `/api/health`. Render injects `PORT`; do not hardcode it or set an unrelated port. Dockerfile runs the existing Python HTTP backend as non-root, installs ffmpeg and dependencies. Public health only reports app liveness. Startup verifies cloud configuration, database authentication, and bucket read permission and private owner-only ACL. Authenticated Connection Test verifies database and bucket access.
4. Temporarily disable Auto-Deploy before pushing the upgrade, then enable Auto-Deploy on Commit after successful verification. Keep the upgrade deployment on hold until secrets and Atlas IP allowlist are set. Copy actual Render outbound ranges as described in Step 3.
5. Set Environment variables individually (do not commit actual values):

| Key | Value |
|---|---|
| STORAGE_MODE | cloud |
| COOKIE_SECURE | 1 |
| MONGODB_DATABASE | utilityhub |
| MONGODB_URI | Toolkit user Atlas string |
| B2_KEY_ID | Toolkit restricted keyID |
| B2_APPLICATION_KEY | Toolkit applicationKey (secret) |
| B2_BUCKET | ToolkitPrivateFiles |
| B2_ENDPOINT | https://s3.us-east-005.backblazeb2.com |
| ADMIN_USERNAME | existing Toolkit administrator username |
| ADMIN_PASSWORD | strong password 16–256 chars (initial bootstrap only) |
| SESSION_SECRET | persistent random 32+ char secret |
| UTILITYHUB_ASSISTANT_USERNAME / PASSWORD | optional initial assistant credentials; create through Settings instead if preferred |
| NOTICE_SIGNATURE_BASE64 | existing saved signature if used; private env secret only |
| UTILITYHUB_ASSISTANT_CAN_SIGN | no unless explicitly authorized |
| OPENAI_API_KEY / OPENAI_VISION_MODEL | optional existing SERV AI extraction integration, otherwise manual extraction |

Remove obsolete OCI_* variables from Toolkit only after confirming you no longer need the prior Oracle-backed configuration. Never edit the separate C&H service. Generate a persistent secret locally in Git Bash:
```bash
python -c "import secrets; print(secrets.token_urlsafe(48))"
```
Keep secret private and unchanged across restarts. Existing `UTILITYHUB_USERNAME` and `UTILITYHUB_PASSWORD` are supported aliases; do not set conflicting values. Cloud admin self-registration is intentionally disabled; migrated or bootstrapped account hashes win. Changing environment password will NOT silently reset an existing account.

**If migrating existing account hashes, do Step 6 BEFORE first successful server startup** to avoid conflicts with newly bootstrapped accounts. For first install with no old records, simply start and verify admin sign-in. Render free spins down after idle and local filesystem is ephemeral; do not rely on server disks. Converter may fail for hosted media providers or large files because of resource/provider restrictions; no bypass is supplied.

Official: https://render.com/docs/free  
https://render.com/docs/blueprint-spec  
https://render.com/docs/health-checks

## Step 6 — Deliberately migrate old data (before switching traffic)

Confirm the old data source has been stopped/paused and backup is safe. Run from your PC with the new app code, not from the old deployment.

Copy .env.example to .env privately, fill the SAME Toolkit cloud values used on Render (`STORAGE_MODE=cloud`, `COOKIE_SECURE=1`), and add your current temporary local IP in Atlas. The migration command does not start a web server or contact C&H. It reads the backed-up stores only. With passwords containing special characters use dotenv quoting; never add .env to Git.

```bash
cp .env.example .env
# Edit .env in VS Code; do not commit.
python migration.py migrate --source "$HOME/Toolkit-backup-before-cloud"
```

Default is a **local dry run**, no cloud writes; review counts and any missing data. Then, only if correct:

```bash
python migration.py migrate --source "$HOME/Toolkit-backup-before-cloud" --apply
python migration.py audit
```

The migrator imports existing account hashes, SERV records/revisions/history, verifies retained attachment hashes, validated ledger records, and display name. It never imports old C&H invoices, passwords as plaintext, session tokens, arbitrary uploads, or local converter paths. It refuses conflicting existing target records; does not overwrite or delete the source. A partially successful import can be repeated with the exact same backup, after resolving the reported issue; idempotent records are verified. If you already bootstrapped new accounts that conflict with old ones, **do not delete either**: stop and decide which accounts to preserve or use a fresh dedicated Toolkit database. Do not switch production until counts and spot checks match. Legacy unreferenced SERV files remain in the backup; only linked attachments are imported. Individual retained files not tracked by SERV should be selectively uploaded in Settings → Private Files after sign-in; no bulk auto-upload.
 
To create a consistent cloud backup, pause app writes, then:
```bash
python migration.py backup-cloud --dest "$HOME/Toolkit-cloud-backup-2027-01"
python migration.py audit
```
Use a new destination each time. The export includes Mongo metadata and referenced Backblaze B2 object bytes with verified SHA-256. Account hashes and resident data are sensitive: encrypt and keep offline outside Git. It intentionally excludes session tokens, rate-limits and temporary workbooks. Audit is read-only and reports missing/unreferenced objects and incomplete/stale ledger snapshots. Do not automatically remove unreferenced objects after an uncertain write; reconcile against backup first. For disaster recovery, restore to a **fresh isolated Toolkit database/bucket** with administrator assistance and verify manifests/digests before repointing Render; no automatic destructive restore is included. Keep the old deployment and backup until verification.

## Step 7 — Verify after deployment

Use fictional test data first. Open your Render URL plus /api/health: it should report version 0.18.1-backblaze-full and gadget_count 13. At the site root, unauthenticated visitors must be redirected to the actual Toolkit login. After HTTPS sign-in, run dashboard Connection Test. It must report both storage services ready. Confirm dashboard still has the original three columns, including welcome letters, SERV, Lease Renewal Reminders and final Converter/Connection Test row, with no C&H card.
 
1. Create a fictional SERV draft, attach a small test document/image, open/download it and edit the draft. Record ID/revision. On a second device sign in, confirm draft/attachment/history persisted; stale revisions should prompt a reload.
2. Save a harmless PDF/TXT in Settings → Private Files, reload, download and compare bytes, sign out and verify its URL no longer opens. Test the other role cannot access that saved file by URL.
3. Save management dashboard stats, a test note, and settings; on another device using the same role verify they match. Use assistant separately; preferences and private files are role-scoped. Delete fictional records/files through normal actions where supported.
4. Import a fabricated resident ledger archive and verify search persists. Generate a fictional renewal reminder/welcome letter. Use the explicit Save tracker privately button or download/then upload files you choose to keep. Confirm no temporary upload is archived automatically.
5. Redeploy the same commit manually from Render, then repeat sign-in, settings, file download, ledger search and SERV checks. Let service idle beyond 15 minutes, then wake it and repeat. Do not assume initial cold-start delay is a crash. After a successful migration, remove temporary local Atlas allowlist rules.
6. Check logs for errors only (never expose connection strings, keys or private resident payloads). Verify the Backblaze B2 bucket still says Private and the Toolkit Mongo user is scoped to its database. Keep all access private.
7. Establish a regular offline backup interval. Before any future upgrade, save the latest tracker and perform the backup above.

## Local automated tests
```bash
python -m pip install -r requirements-dev.txt
python -m unittest discover -s tests -v
```
The test suite uses fake records and mock MongoDB / fake S3 storage, not your live accounts. Local tests cover prior reminder/SERV logic, cloud tests cover account/session persistence and access control, revision conflicts, file integrity, ledger snapshot switching, preferences, migration and isolation. A live Render/Atlas/B2 smoke test is still required. Render free service resources may limit particularly large batches/video conversions; process smaller batches.

## Troubleshooting

- **Mongo connection:** use correct Atlas username/password URL encoding, verify dedicated readWrite role, actual Render outbound CIDRs and TLS, exact database name. No insecure TLS.
- **NoSuchBucket:** exact B2 endpoint and bucket spelling, keyID/applicationKey order, a non-master key scoped to this bucket, Read and Write and Allow List All Bucket Names. Verify the bucket remains private. Never disable TLS or make it public.
- **Startup fails:** inspect Render logs; the app stops rather than silently writing to ephemeral local storage.
- **Cannot sign in:** confirm migrated or bootstrapped credentials. Existing account hashes override changing env values; do not wipe the database. Cloud cookies need HTTPS. A persistent same SESSION_SECRET keeps existing sessions across restarts.
- **Cloud file storage full:** check Atlas/B2 quotas; use private backup and carefully remove expired/unneeded data through authenticated features. Free plan quotas and charges can change; review dashboard usage limits before deploying.
