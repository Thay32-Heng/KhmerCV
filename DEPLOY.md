# Hosting KhmerCV on Vercel

Two Vercel projects point at the same repository:

| Project | Root directory | What it serves |
|---|---|---|
| `khmercv-app` | repository root | the React/Vite app |
| `khmercv-api` | `backend/` | the FastAPI API |

The API needs a real Postgres database; Vercel Functions have a read-only bundle
filesystem, so the local SQLite file cannot be used there. Uploaded photos and
certificates are stored as database rows when `KHMERCV_FILE_STORAGE=db`
(the default for Postgres).

> Local-only mode still works exactly as before: SQLite file plus
> `backend/data/uploads/`. Nothing below changes that.

---

## 1. Create the database

This deployment uses **Neon** (Lakebase Postgres). The repo is already linked to
the `CV` project (`winter-cherry-27602158`, branch `production`) through `.neon`,
and `neon.ts` declares the branch policy.

```bash
neon status          # show the linked branch
neon deploy          # apply neon.ts, pull DATABASE_URL into .env.local
neon env pull        # refresh local Neon variables
```

`neon deploy` writes `DATABASE_URL` (pooled) and `DATABASE_URL_UNPOOLED` into
`.env.local`. Use the **pooled** URL for the app: Vercel Functions open many
short-lived connections, so the pooler is what keeps Neon's connection count
sane. The backend runs psycopg 3 (not the JS serverless driver, because the API
is Python).

The API also rewrites `postgres://` / `postgresql://` to
`postgresql+psycopg://`, so paste the URL unchanged.

## 2. Deploy the API (`backend/`)

1. Vercel → **Add New → Project** → import this repository.
2. **Root Directory:** `backend`
3. Framework preset: **FastAPI** (detected automatically; the entrypoint is
   `app/main.py`).
4. Environment variables (Production **and** Preview):

| Name | Value |
|---|---|
| `DATABASE_URL` | pooled Neon connection string (`neon env pull`) |
| `KHMERCV_SECRET_KEY` | `python -c "import secrets;print(secrets.token_urlsafe(48))"` |
| `KHMERCV_ADMIN_EMAIL` | the email you want to sign in with |
| `KHMERCV_ADMIN_PASSWORD` | a strong password (12+ characters) |
| `KHMERCV_ADMIN_NAME` | your display name |
| `KHMERCV_ALLOWED_ORIGINS` | `https://<your-frontend>.vercel.app` (add the custom domain too) |
| `KHMERCV_AUTH_MODE` | `local` |
| `KHMERCV_AI_PROVIDER` | `none` (default) or one of `openai`, `deepseek`, `groq`, `openrouter`, `together` |
| `KHMERCV_AI_API_KEY` | the provider's key — only needed when a provider is named |
| `KHMERCV_AI_MODEL` | e.g. `deepseek-chat` — always explicit, never defaulted |
| `KHMERCV_AI_BASE_URL` | optional override, must start with `http://` or `https://` |
| `KHMERCV_AI_TIMEOUT` | optional, 1–120 seconds, default `20` |
| `KHMERCV_AI_MAX_TOKENS` | optional output ceiling per call, default `4096` |
| `KHMERCV_AI_REASONING_EFFORT` | optional `low`/`medium`/`high`; empty sends nothing |
| `KHMERCV_AI_FALLBACK_MODEL` | optional second model used when the first answers 429/5xx |

Leave `KHMERCV_AI_PROVIDER=none` until you have a key: with `none` the API makes no
network call and serves only the documented prototype samples. After setting a
provider, `GET /api/health` shows `ai.configured = true` and the exact model, so a
wrong key is visible without spending a token on a real translation.

`GET /api/ai/status?probe=1` goes one step further and makes **one tiny real call**,
cached for two minutes per running API process. Configuration is not evidence: a
provider can be configured correctly and retired at the same time. The config-only
status is public; the live probe requires sign-in because it spends provider quota.
It answers with an actionable code — `provider_retired`, `provider_key_required`,
`auth_error`, `provider_timeout`, `provider_http_<status>` — plus a sentence saying
what to fix.

### Current provider: Google AI Studio (Gemini)

The earlier OpenAI-compatible gateway was retired without notice, so the deployment
now uses Gemini's OpenAI-compatible endpoint:

```
KHMERCV_AI_PROVIDER=openai
KHMERCV_AI_BASE_URL=https://generativelanguage.googleapis.com/v1beta/openai
KHMERCV_AI_MODEL=gemini-3.5-flash-lite
KHMERCV_AI_FALLBACK_MODEL=gemini-3.1-flash-lite
KHMERCV_AI_REASONING_EFFORT=low
KHMERCV_AI_MAX_TOKENS=3000
KHMERCV_AI_TIMEOUT=45
```

Three settings are not optional on Gemini:

- **`KHMERCV_AI_REASONING_EFFORT=low`.** Without it, "return one JSON object"
  produces a page of reasoning prose, which the importer rejects as malformed.
- **`KHMERCV_AI_MAX_TOKENS` around 3000.** A 4096 ceiling let the model think past
  the 45-second provider limit, and the import failed as a timeout.
- **`KHMERCV_AI_FALLBACK_MODEL`.** Free-tier Gemini answers `503 high demand` at
  random, on any model. One named second model turns a dead request into a slower
  one, but both attempts share the same 45-second total timeout budget. A bad key
  or a retired gateway is never retried on the fallback.


`KHMERCV_AUTH_MODE=supabase` exists in the API but is **not wired into the
client yet** — keep `local`.

`backend/vercel.json` pins the function to `sin1` (Singapore) because the Neon
branch lives in `ap-southeast-1`. Deploy the function in the same region as the
database: with the default `iad1` every query crossed the Pacific, and listing 70
CVs took longer than the 30-second function limit.

`KHMERCV_ADMIN_*` is only read when the database has no administrator yet. Change
the password afterwards from **Users → New password**.

### Lost the administrator password?

Set `KHMERCV_ADMIN_PASSWORD` to the new value **and** `KHMERCV_ADMIN_RESET=1`,
redeploy, sign in, then **remove `KHMERCV_ADMIN_RESET`** and redeploy again.
It runs on every cold start while it is set, and each run signs that admin out.
If only the password value changes, nothing happens until the reset flag is set.

5. Deploy, then check `https://<api>.vercel.app/api/health` — it should report
   `"database": "ready"`.

## 3. Deploy the app (repository root)

1. Vercel → **Add New → Project** → same repository.
2. **Root Directory:** repository root. Framework preset: **Vite**.
3. Environment variable:

| Name | Value |
|---|---|
| `VITE_API_BASE_URL` | `https://<api>.vercel.app` |
| `VITE_STORAGE_MODE` | `server` |

4. Deploy. Open the site: it shows the sign-in screen, not the dashboard.

`vercel.json` already sets the SPA rewrite and `dist` output.
`VITE_STORAGE_MODE=server` is what makes a fresh browser open the sign-in screen
instead of the browser-only library — do not skip it.

## 4. First sign-in and accounts

1. Sign in with `KHMERCV_ADMIN_EMAIL` / `KHMERCV_ADMIN_PASSWORD`.
2. The seeded fictional demo CV belongs to that administrator.
3. **Users → New account** creates a volunteer: email, name, role, temporary
   password. Hand the password over directly; it is stored only as a scrypt hash.
4. A volunteer sees only their own CVs and the shared demo job listings.
   Administrators see every record and can disable accounts or reset passwords.

There is **no public sign-up** endpoint. Do not add one for a deployment that
holds candidate data.

## 5. Local development after these changes

```bash
cd backend
KHMERCV_ADMIN_EMAIL=romeo@khmercv.local \
KHMERCV_ADMIN_PASSWORD=admin12345 \
.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000
```

The administrator is created on first start; later starts reuse it. The app asks
for a sign-in before it lists any CV.

## Security notes

- Never put `KHMERCV_SECRET_KEY`, `DATABASE_URL`, or an admin password in
  `VITE_*` variables — those are compiled into the browser bundle.
- `KHMERCV_AUTH_MODE=off` disables authentication entirely. Use it only on a
  throwaway local database.
- Rotating `KHMERCV_SECRET_KEY` signs every session out.
- Back up the Postgres database the same way you would any candidate-data store.
- The demo listings and SOKHA CHAN CV are fictional and clearly labelled.
- The AI key lives only in the API environment. It is never returned by
  `/api/health` or `/api/ai/status`, never logged, and never sent to the browser.

## 6. Backup and restore (Neon)

Candidate CVs are the only irreplaceable data here; the demo jobs can be reseeded.
Take a dump before every schema change and once a week in normal use.

```bash
# 1. Read the connection string from the API project (Vercel → Settings → Environment Variables).
export DATABASE_URL='postgresql://...'

# 2. Dump: plain SQL keeps the file readable, and `-Fc` compresses for storage.
pg_dump "$DATABASE_URL" --no-owner --no-privileges -Fc -f khmercv-$(date +%F).dump

# 3. Verify the dump before trusting it. A restore into a scratch branch is the
#    only proof that the file is complete.
createdb khmercv_restore_check
pg_restore --no-owner --no-privileges -d khmercv_restore_check khmercv-$(date +%F).dump
psql -d khmercv_restore_check -c 'select count(*) from cvs;'
dropdb khmercv_restore_check
```

Restoring over production is destructive. Prefer Neon's **branch restore**:
create a branch from the point in time you want, check it, then promote it.

Store dumps somewhere that is not the laptop that also holds the only copy of
the app: an encrypted drive plus one cloud object (Drive or S3) is enough.

## 7. Turn on AI translation (optional)

Three variables on the API project (`khmercv-volunteer-api`) are all it takes. The
frontend already calls `POST /api/cvs/{id}/translations/{field}/generate` for every
Khmer field, so nothing else changes.

| Name | Value |
|---|---|
| `KHMERCV_AI_PROVIDER` | `openai` (or `deepseek`, `groq`, `openrouter`, `together`) |
| `KHMERCV_AI_API_KEY` | the provider key — never committed, never returned by the API |
| `KHMERCV_AI_MODEL` | `gpt-4o-mini` for OpenAI, otherwise the provider's exact model id |

`GET /api/ai/status` then reports `configured: true`. Without them the app keeps
working exactly as before: it says no provider is configured and never invents text.

The candidate name is the only field where a personal name may be written: the model
romanises the Khmer spelling, the guard rejects anything longer than six words or
containing digits, and the volunteer still confirms the spelling before the CV can
be completed.

### Import a row from the intake sheet

`POST /api/cvs/import` takes `{ "row": "<pasted sheet text>", "default_reference": {...} }`
and creates a draft CV in one provider call. The row may include the header line; the
model maps columns by label, so the sheet's unusual order (12, then 13, 11, 10) and
short rows cannot shift fields.

- **Nothing is approved.** Every generated field is a review binding; the CV cannot be
  completed until the volunteer confirms the name, position and each experience.
- **Two values are added by the application, not the model**: `Khmer — Native` is put
  first in the language list, and the default reference (Settings → Default reference,
  default `Seang Mengsang / HRCC / 092 499 747`) is placed before the volunteer's own.
- **Soft skills are recommendations** when the sheet's cell is empty, and the review
  step labels them as such.
- A row is capped at 12,000 characters; the call needs `KHMERCV_AI_TIMEOUT=45` because
  a full row is a bigger request than one field (the function's `maxDuration` is 60 s).

## 9. Canva (optional — the bridge is built, it needs credentials)

The app already exposes the whole flow; only the Canva integration is missing,
because it must be created inside Romeo's Canva account:

1. https://www.canva.com/developers → **Create integration**.
2. Redirect URL: `https://khmercv-volunteer-api.vercel.app/api/canva/callback`
3. Scopes: `design:content:write`, `asset:write`
4. Copy the **client ID** and **secret** into the API project and redeploy:

| Name | Value |
|---|---|
| `CANVA_CLIENT_ID` | the integration's client id |
| `CANVA_CLIENT_SECRET` | the integration's secret |
| `CANVA_REDIRECT_URI` | optional override of the URL above |

Then: Export CV → **Edit in Canva** → the first press opens Canva's sign-in, the
second imports the CV as an editable design and opens the editor.

How it works: the API renders the same `.pptx` it offers as a download, posts it
to Canva's Design Import API (`POST /v1/imports`), polls the job, and returns the
design's `edit_url`. Tokens are stored per account in `canva_auth` and refreshed
before each import. Design Import is not a paid-plan feature, so volunteers on
free Canva accounts can use it; only Brand Template autofill requires Pro.

## 10. What to run before every deploy

```bash
cd backend && .venv/bin/python -m pytest -q        # 41 tests
cd .. && ./node_modules/.bin/tsc --noEmit          # frontend types
pnpm build                                         # the build Vercel will run
```

The suite points itself at a temporary SQLite file and clears `DATABASE_URL`, so
running it can never touch the hosted Neon database.
