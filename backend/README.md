# KhmerCV — backend

Backend for the HRCC volunteer CV tool. Locally it binds to `127.0.0.1`, stores
data in SQLite, and never contacts an AI provider. It can also run on Vercel with
a Postgres database for a hosted, account-based deployment (`../DEPLOY.md`).

The React app in the project root talks to this API when **Settings → Data source**
is set to the local server. The Streamlit app in `streamlit_app/` is an optional
local console; it is not part of the hosted deployment.

## Prerequisites

| Tool | Version used here | Notes |
|---|---|---|
| Python | 3.14 (3.12+ works) | `python3 --version` |
| Node | 22 (`.mise.toml`) | only for the existing Vite app |
| pnpm | 10.34.3 | only for the existing Vite app |

No Node dependency is needed to run the backend or the Streamlit console.

## First-time setup

```bash
cd backend
python3 -m venv .venv
.venv/bin/pip install -r requirements-streamlit.txt
cp .env.example .env          # optional; defaults work as-is
.venv/bin/python seed.py      # creates the schema + fictional demo data
```

`seed.py` writes only fictional demo records. It is safe to re-run; it never
duplicates or overwrites existing rows.

## Run it (two terminals)

Backend, loopback only:

```bash
cd backend
.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Streamlit console:

```bash
cd backend
.venv/bin/streamlit run streamlit_app/app.py \
  --server.address 127.0.0.1 --server.port 8501
```

Open <http://127.0.0.1:8501>. API docs: <http://127.0.0.1:8000/api/docs>.

Start the backend **before** the console; the console shows a clear
"backend not reachable" message otherwise.

## Existing Vite frontend (unchanged)

```bash
pnpm install
pnpm dev        # http://localhost:8443
```

It continues to use browser `localStorage` (`khmercv-records-v1`,
`khmercv-jobs-v1`, `khmercv-settings-v1`) exactly as before. Nothing is imported
into the database automatically, and the backend never reads browser storage.

## Accounts

Every API call except `/api/health`, `/api/auth/config` and `/api/auth/login`
requires a signed-in account.

- The first start creates one administrator from `KHMERCV_ADMIN_EMAIL` /
  `KHMERCV_ADMIN_PASSWORD`. Without those variables a local database falls back
  to `admin@khmercv.local` / `local-admin`; a hosted (Postgres) deployment
  refuses to start instead.
- Administrators create volunteer accounts in **Users** and can disable
  accounts or set a new password. There is no public sign-up.
- A volunteer sees only their own CVs and the shared fictional demo listings.
  Administrators see every CV, with the owner shown on each card.
- Sessions are HMAC-signed tokens valid for 7 days; passwords are scrypt hashes.
  Rotating `KHMERCV_SECRET_KEY` signs everyone out.

`KHMERCV_AUTH_MODE=off` disables all checks — only for a throwaway local
database.

## Hosting

See `../DEPLOY.md`. The short version: React on Vercel, FastAPI on Vercel with a
Postgres `DATABASE_URL`, and `KHMERCV_FILE_STORAGE=db` so uploads live in the
database instead of the read-only bundle filesystem.

## Using the React app with the local server

The Vite app is unchanged by default and keeps using localStorage. To point it at
this backend:

1. Start the backend (above).
2. Open the app, go to **Settings → Data source → Connect to local server**.
3. The dashboard, My CVs, builder, uploads, and job matching then read and write
   the SQLite database. The design is unchanged.

What changes in server mode:

- Saving is explicit: **Save draft** (plus step changes, which are stored as you
  move). Autosave applies to browser mode only.
- Photos and certificate scans are uploaded to `backend/data/uploads/`; only the
  original photo and the confirmed crop are stored.
- The delete action becomes **Archive** (recoverable). Archived CVs appear in
  **My CVs → Archived CVs** with a **Restore** button, so the Streamlit console is
  optional.
- Job listings come from the database, including the four fictional demo listings.

What does **not** change:

- Browser records are never imported, migrated, or cleared. Switching back
  restores the browser library exactly as it was.
- `VITE_API_BASE_URL` (default `http://127.0.0.1:8000`) controls the API address.
- CORS must include the exact dev origin; the default allows
  `http://localhost:8443` and `http://127.0.0.1:8443`. If you serve the frontend
  on another port, add it to `KHMERCV_ALLOWED_ORIGINS`.

## Configuration

Copy `backend/.env.example` to `backend/.env`. Relative paths resolve from
`backend/`.

| Variable | Default | Purpose |
|---|---|---|
| `KHMERCV_DB_PATH` | `data/khmercv.sqlite3` | SQLite file |
| `KHMERCV_UPLOAD_DIR` | `data/uploads` | private photo/certificate folder |
| `KHMERCV_ALLOWED_ORIGINS` | `http://localhost:8443,http://127.0.0.1:8443` | exact CORS origins |
| `KHMERCV_PORT` | `8000` | documented default port |
| `KHMERCV_API_URL` | `http://127.0.0.1:8000` | console → API base URL |

The bind address is fixed at `127.0.0.1` in `app/config.py` and is deliberately
not configurable to `0.0.0.0`.

## Where data lives

```
backend/data/
  khmercv.sqlite3          # all CVs, listings, translation bindings
  uploads/photo/           # original photos only (600 permissions)
  uploads/certificate/     # certificate scans
```

Both paths are git-ignored. Files are served only through
`/api/cvs/{cv_id}/...` routes that check ownership; the API never returns a
filesystem path.

## What is real and what is a prototype

- **Real:** SQLite storage, draft/finish rules, archive/restore, private uploads,
  weighted job matching, print/PDF view.
- **Prototype:** translation (only documented Khmer samples; no service), the
  outfit/blazer overlay (browser-only visual demo, never saved or printed), and
  certificate text extraction (not implemented at all).
- **Not present:** accounts, cloud storage, external AI, image-editing services,
  deployment.

## Backup before changing anything

```bash
cd backend
mkdir -p backups
cp data/khmercv.sqlite3 "backups/khmercv-$(date +%Y%m%d-%H%M).sqlite3"
tar -czf "backups/uploads-$(date +%Y%m%d-%H%M).tar.gz" data/uploads
```

Restore by stopping both processes, replacing `data/khmercv.sqlite3` and
`data/uploads/`, then restarting. Keep backups local or on an encrypted drive.

## API routes

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/health` | status, no paths or candidate data |
| GET | `/api/cvs` | list (`include_archived=true` optional) |
| POST | `/api/cvs` | create a blank Draft |
| GET | `/api/cvs/{id}` | read one CV |
| PUT | `/api/cvs/{id}` | update content (step-only changes keep `Completed`) |
| POST | `/api/cvs/{id}/save-draft` | always stores `Draft` + `saved_at` |
| POST | `/api/cvs/{id}/finish` | validates, then sets `Completed` + `completed_at` |
| GET | `/api/cvs/{id}/validation` | completion issues for the UI |
| POST | `/api/cvs/{id}/archive` \| `/restore` | recoverable archive |
| POST | `/api/cvs/{id}/duplicate` | draft copy incl. private files |
| GET | `/api/cvs/{id}/print` | A4 print/PDF view |
| POST | `/api/cvs/{id}/photo` | upload/replace photo (1 MB, JPG/PNG/WebP) |
| GET/DELETE | `/api/cvs/{id}/photo` | read/remove photo |
| GET | `/api/cvs/{id}/files` | list attachments (no paths) |
| POST | `/api/cvs/{id}/files?certificate_id=…` | upload certificate (8 MB, +PDF) |
| GET/DELETE | `/api/cvs/{id}/files/{file_id}` | download/remove one attachment |
| GET/POST | `/api/jobs` | list / add volunteer listing |
| PUT | `/api/jobs/{id}` | edit volunteer listing (demo listings are read-only) |
| POST | `/api/jobs/{id}/archive` \| `/restore` | archive listing |
| GET | `/api/cvs/{id}/matches` | weighted, explainable matches |
| POST | `/api/cvs/{id}/suggestions/{job_id}` | toggle a suggestion |
| GET | `/api/cvs/{id}/translations` | bindings + approval state |
| PUT | `/api/cvs/{id}/translations/{field}` | write/rebind English |
| POST | `/api/cvs/{id}/translations/{field}/approve` | approve exact binding |
| POST | `/api/cvs/{id}/translations/{field}/unlink` | unlink, keep English |
| POST | `/api/cvs/{id}/translations/{field}/prototype-sample` | sample or honest "unavailable" |

Errors always look like:

```json
{ "error": { "code": "validation_failed", "message": "…", "details": { "issues": [] } } }
```

## Rules enforced by the API

- Saving a draft always yields `Draft` with an absolute timestamp.
- Finishing validates the same contract as the browser app and changes nothing on failure.
- Changing only `wizard_step` never changes a `Completed` CV; changing content returns it to `Draft`.
- Writes are version-checked (`If-Match: <version>`); a stale wizard gets `409`.
- Editing Khmer text unlinks the English result but never deletes it.
- Names are never auto-translated.
- Matching uses skills 40 / work experience 30 / languages 20 / education 10 and
  never reads name, contact details, address, date of birth, gender, or photo.
