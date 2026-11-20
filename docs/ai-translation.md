# Step 3 — AI translation seam

Status: implemented, provider disabled by default.
Last updated: 2026-11-18

## What changed

| File | Purpose |
|---|---|
| `backend/app/ai/prompts.py` | Master Rules sent to every provider (no invented employers, numbers preserved, names refused, JSON-only output) |
| `backend/app/ai/provider.py` | One-method `Translator` interface, inert default, OpenAI-compatible HTTP client (stdlib only) |
| `backend/app/ai/guards.py` | Post-checks: leftover Khmer, markdown, invented/dropped numbers, runaway length |
| `backend/app/translation.py` | `generate_translation()` — provider, or an explicit opt-in sample, or `unavailable` |
| `backend/app/routers/translation.py` | `POST /api/cvs/{id}/translations/{field}/generate` |
| `backend/app/routers/ai.py` | `GET /api/ai/status` — configuration health, never the key |
| `backend/tests/` | 41 tests covering the seam, guards, routes, key leakage, provenance across a save, and one realistic end-to-end CV |
| `src/api.ts`, `src/types.ts` | Keep `result_type: "ai"` when a CV is read and saved, so AI text is never relabelled "manual" |

## Guarantees

1. **Nothing leaves the machine unless `KHMERCV_AI_PROVIDER` is set.** Default is `none`.
2. **No failed or rejected generation writes a CV field.** The route returns
   `available: false` with the reason. The only write from `/generate` is an AI result
   that passed every guard, or a prototype sample when the caller explicitly passes
   `?allow_sample=true` (the separate `/prototype-sample` route still exists unchanged).
3. **Every result stays `needs-review`.** Approval remains a volunteer action.
4. **Numbers are compared as values, not substrings.** `1,000` ≡ `1000`, `05` ≡ `5`,
   and a source `5` is *not* satisfied by an English `15`, `2020`, or `five hundred`.
   Words up to ninety-nine and scale words (`five hundred thousand`) are parsed, and a
   5000-digit runaway number cannot crash the check.
5. **Names are romanised, never invented.** The candidate's name is the one field where
   a personal name may be produced (Latin spelling, same sounds and order). The result
   is length- and digit-guarded and still needs the volunteer's confirmation; every
   other field must not contain a name at all.
6. **No key in responses or logs.** `GET /api/ai/status` reports provider, model, and a
   configuration code only.
7. **A broken base URL cannot 500 a request.** A schemeless `KHMERCV_AI_BASE_URL`
   degrades to "not configured" and says so in the status endpoint.

## Turning a provider on

```bash
# backend/.env
KHMERCV_AI_PROVIDER=openai            # openai | deepseek | groq | openrouter | together
KHMERCV_AI_API_KEY=sk-...
KHMERCV_AI_MODEL=gpt-4o-mini
# KHMERCV_AI_BASE_URL=https://api.openai.com/v1   # optional override, must be http(s)
# KHMERCV_AI_TIMEOUT=20
```

`GET /api/ai/status` is behind the normal session check (`KHMERCV_AUTH_MODE=local`
answers `401 not_signed_in` to an anonymous `curl`). With auth off, or with a session
cookie:

```bash
curl -s http://127.0.0.1:8000/api/ai/status
# {"provider":"deepseek","configured":true,"model":"deepseek-chat",...}
```

Generate for one field:

```bash
# AI provider configured
curl -X POST "http://127.0.0.1:8000/api/cvs/<cv_id>/translations/experience:<id>/generate?mode=Professional"

# Offline demo: explicitly allow the documented sample
curl -X POST "http://127.0.0.1:8000/api/cvs/<cv_id>/translations/contact-position/generate?allow_sample=true"
```

## Step 4 — the wizard now uses the seam

The React wizard calls `POST /api/cvs/{id}/translations/{field}/generate` and no longer
decides anything itself:

| Piece | Rule |
|---|---|
| `src/api.ts` `api.generateTranslation` | `allow_sample=true`, so the backend owns the sample table |
| `Wizard.tsx` `requestEnglish` | `ok` → use the text; `refused` → show the backend message; `offline` (no reachable backend) → local sample table, still labelled a sample |
| `resultType` | required on every binding; an AI result is never relabelled "manual" by a save, an approval, or a review-screen commit |
| Hand-typed English | sets `resultType: "manual"` — typing really does replace the provenance |
| Old browser records | `normalizeProvenance` derives `resultType` from the old `isDemoOutput` flag on read |

## Print view

`backend/app/print_view.py` renders the same reference layout as the React `modern`
template: tinted card with photo / contact / languages / references on the left, name
and "Position applied for" over a navy rule on the right, navy chips on section
headers.

Rules it enforces, all matching the preview:

| Rule | Why |
|---|---|
| Experience English prints only while `source_snapshot == description_km` | A stale result was written for different Khmer text |
| No Khmer body copy, job titles, or addresses | An English CV with untranslated fields is not finished, and a Khmer paragraph is not a translation |
| The Khmer name and position still print as fallbacks | Identity fields: a name is a name, and the header must never be blank on a one-page CV. The preview does the same |
| Skills print from `skills_en` only | The preview shows English skills; Khmer chips mean nothing to an employer |
| A red "DRAFT · some English still needs volunteer review" strip when any printed result is generated but unapproved | Printing must never make model text look verified. Covers experiences, and the position/address bindings written by the wizard |

The demo banner and the draft strip sit above the sheet, not inside it: as a third
child of the two-column grid they were auto-placed into the 58 mm sidebar column.

## Known limitation

A brand-new experience has no server row until the CV is saved, so `/generate` would
answer `field_not_found`. The wizard now saves the draft silently (`onPersist`) before
every generation, which closes that race; if the save itself fails (offline, 409), the
client still treats `field_not_found` as "not saved yet" and falls back to the local
sample table, labelled as a sample. Every other server answer (401, 403, 409, 422) is
shown as-is and never replaced by a local guess.

If the backend ever renames a child id (`_safe_child_id`, a collision across CVs), the
client keeps the old id until the record is reloaded. Saving reconciles the CV, but a
generation attempted in that window reports `field_not_found` and falls back locally.

## Not done yet (deliberately)

- The client-side PDF (`src/pdf.ts`) still rasterises the DOM. Server-side PDF with
  embedded Noto Sans Khmer is a separate step; it needs a font in the bundle.
- No prompt caching, retry/backoff, or per-user rate limit.
- Certificate text extraction and the outfit preview remain prototype-only and are
  still listed as such by `/api/health`.

## Tests

```bash
cd backend
.venv/bin/python -m pytest -q          # 41 passed
pyright --pythonpath .venv/bin/python app/ai app/translation.py tests
```

`tests/conftest.py` clears `DATABASE_URL` before importing the app, so the suite can
never touch the hosted Neon database configured in `backend/.env`.
