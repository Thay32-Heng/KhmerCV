<div align="center">

# KhmerCV AI

**A bilingual CV workspace for volunteer centres: Khmer in, reviewed English out.**

![Backend tests](https://img.shields.io/badge/backend%20tests-144%20passing-1f6f3f?style=flat-square)
![Python](https://img.shields.io/badge/Python-3.11%2B-3776ab?style=flat-square&logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-0.115-009688?style=flat-square&logo=fastapi&logoColor=white)
![React](https://img.shields.io/badge/React-19-61dafb?style=flat-square&logo=react&logoColor=black)
![TypeScript](https://img.shields.io/badge/TypeScript-5.7-3178c6?style=flat-square&logo=typescript&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-Neon-336791?style=flat-square&logo=postgresql&logoColor=white)

[Live application](https://khmercv-volunteer-app.vercel.app) · [API health](https://khmercv-volunteer-api.vercel.app/api/health) · [Screenshots](#screenshots) · [Architecture](#how-it-works)

</div>

---

## The problem

HRCC's volunteer programme collects candidate details in a bilingual spreadsheet:
13 columns, written mostly in Khmer, by hand, one row per person. Turning a row into
a presentable English CV is slow, repetitive, and easy to get wrong. Machine
translation of a whole row is also the wrong tool: names, job titles and school
names need a human decision, and an NGO cannot ship a CV with a guessed spelling
on it.

KhmerCV AI splits that job in a way a volunteer co-ordinator can trust:

- the **repetitive** part (layout, translation drafting, formatting, export) is automated;
- the **irreversible** part (a name, a job title, a claim on a CV) is never automated —
  every English field is confirmed by the volunteer before it reaches a document.

The output is one A4 page of English, print-ready, in a template the centre chooses.

---

## Screenshots

| Dashboard | Guided CV builder |
|---|---|
| ![Dashboard](docs/screenshots/dashboard.png) | ![CV builder](docs/screenshots/cv-builder.png) |

| Templates and export | Matching, by position |
|---|---|
| ![Templates](docs/screenshots/templates.png) | ![Matching](docs/screenshots/matching.png) |

The builder keeps the Khmer source beside the English draft, flags a translation that
has not been confirmed (`Needs review`), and never invents a romanised name.

---

## What it does

| Area | Behaviour |
|---|---|
| **Import** | Paste one spreadsheet row and the row is parsed into a CV with AI assistance. Very long rows are trimmed to the newest 12 job lines and the interface names what was dropped. |
| **Translate** | Field-level Khmer to English: name, position, profile, work history, education, skills, references. The Khmer original is stored as a snapshot and can be restored. |
| **Review** | Nothing is exported until the required fields are confirmed. The final validation panel lists every outstanding item. |
| **Templates** | Modern Blue, Navy Circle, Blue Ribbon, HRCC Form Sheet, Classic Gray, Executive Slate, Minimal Purple, Slate Rail. Template choice never changes the content. |
| **Export** | One A4 page per CV as PDF or print, an editable PowerPoint, or an editable Canva design. Certificate images are cropped in the browser and added as an appendix. |
| **Matching** | Rank every CV against one opening, or one CV against every opening. Import one company per spreadsheet row into separate position listings, keep headcount per role, and review every draft. Rule-based, explainable, and blind to age, gender, photo and address. |
| **Accounts** | Volunteer accounts see only their own CVs; the administrator sees the deployment. Removing a CV archives it first; permanent deletion is only possible from the archive. |

---

## How it works

```mermaid
flowchart LR
    A[Spreadsheet row<br/>Khmer] -->|paste| B[Import service<br/>trim + prompt]
    B -->|structured JSON| C[CV record<br/>Postgres / SQLite]
    C --> D[Guided builder<br/>bilingual fields]
    D -->|confirm| E{All required<br/>fields approved?}
    E -- no --> D
    E -- yes --> F[Renderers]
    F --> G[Print / PDF<br/>A4 HTML]
    F --> H[PowerPoint<br/>python-pptx]
    F --> I[Canva design<br/>Design Import API]
    C --> J[Matching engine<br/>weighted requirement coverage]
    J --> K[Ranked CVs per opening]
```

Three renderers must stay visually identical — a browser print stylesheet, a
`python-pptx` slide builder, and the Canva import that consumes that PPTX. The test
suite asserts the same content and ordering in all three.

---

## The matching score

Matching is deliberately simple enough to explain to a candidate across a desk. Each
requirement in a listing belongs to a weighted category; the score is the weighted
fraction of requirements the CV actually evidences.

| Category | Weight | What is read |
|---|---|---|
| Skills | 40 | English skill list |
| Work experience | 30 | Job titles and descriptions (Khmer and English) |
| Languages | 20 | Declared languages |
| Education | 10 | Institution, field and level |

```
percentage = round( Σ (weight × matched / requirements) / Σ weight )   over categories that list requirements
```

Design choices that matter more than the number:

- **Category weights are renormalised** over the categories the opening actually lists,
  so an opening with no language requirement is not penalised for it.
- **The engine never reads age, gender, date of birth, photo, address or contact
  details.** They are not in the search input at all, which is why a protected
  characteristic cannot leak into a ranking.
- **The score is a conversation aid, not a hiring decision.** The interface says so on
  every screen that shows a percentage, and a human must mark a candidate as suggested.

---

## The AI layer, and its budget

The AI service is treated as an unreliable external dependency with a hard wall clock,
not as a function call. Three separate timeouts apply: 45 s at the provider, 60 s at the
serverless function, 60 s in the browser.

### Why the provider moved, and what had to change

The first deployment pointed at an OpenAI-compatible gateway. It was retired without
notice: every request answered `HTTP 503 {"error":"gateway_retired"}` while
`/api/health` still reported `configured: true`. The application was correct and the
supplier was gone — a distinction the code could not express, so every failure read
"the AI provider rejected the request (HTTP 503)".

The deployment now uses Gemini through its OpenAI-compatible endpoint, and the failure
layer was rebuilt around what was learned:

| Change | Reason |
|---|---|
| Provider JSON bodies are parsed for a reason (`gateway_retired`, `proxy key required`, `invalid_api_key`) | A status code alone sent everyone hunting for an app bug |
| `GET /api/ai/status?probe=1` makes one tiny real call, cached 2 minutes | Configuration is not evidence; a provider can be configured and dead |
| `reasoning_effort=low` is sent to Gemini | Otherwise a "return one JSON object" task comes back as a page of prose and is rejected as malformed |
| Output ceiling lowered to 3,000 tokens | At 4,096 the model thought past the 45 s provider limit and the import died as a timeout |
| A named fallback model is tried on 429/5xx only, within the same 45 s total timeout | Free tiers answer `503 high demand` at random; a bad key or retired host fails identically on any model, so it is never retried |

Measured wall clock for a realistic eight-field row (three jobs, two schools), calling
the provider directly:

| Model | Wall clock | Outcome |
|---|---|---|
| `gemini-3.5-flash-lite` + `reasoning_effort=low` | 3.3 s | valid JSON |
| `gemini-3.1-flash-lite` (fallback) | 4.9 s | valid JSON |
| `gemini-3.5-flash`, no `reasoning_effort` | 7.9 s | prose, rejected as malformed |
| `gemini-3.5-flash`, 4,096-token ceiling | >100 s | timed out |

End to end through `POST /api/cvs/import` on the same row: **HTTP 201 in 4.2 s**, with the
Khmer name preserved, `Seng Hour` drafted, three jobs and two schools parsed.

Historical measurement on the retired gateway, kept because it set the row budget:

| Job lines in the row | Wall clock |
|---|---|
| 5 | 13.7 s |
| 16 | 34.6 s |
| 70 (8,400 characters) | 121.8 s — **timed out** |

That measurement is why the import keeps the **newest 12 job lines** by start year and
reports the omission, rather than silently producing a truncated CV. Every request also
carries an explicit output-token budget, and a slow provider is reported as
`provider_timeout` instead of being mistaken for an outage.

Translation and import share one rule: the model may propose, a volunteer must confirm.


---

## Data

- 13 spreadsheet columns in, 11 used; `gender` and `recommendation` are intentionally dropped.
- Certificates are stored as images for the appendix **and** as text "Short courses" lines.
- One reference line by default: `Position / organisation / relationship`, editable in Settings.
- Passwords are scrypt hashes. Sessions are signed tokens. There is no public sign-up, no
  public CV page and no sharing link.
- What leaves the server: the Khmer text of a field being translated, the generated PPTX
  when the user chooses Canva, and nothing else. No analytics or tracking script.

The full data-handling statement is published with the app:
[privacy](https://khmercv-volunteer-app.vercel.app/privacy.html) ·
[terms](https://khmercv-volunteer-app.vercel.app/terms.html).

---

## Tech stack

| Layer | Choice | Why |
|---|---|---|
| Frontend | React 19, Vite 8, TypeScript 5.7, Tailwind 4 | Fast iteration, strict types, one bundle for print and screen |
| Backend | FastAPI, SQLAlchemy 2, Pydantic 2 | Typed request/response models and a test client that runs the real app |
| Database | PostgreSQL (Neon) in production, SQLite locally | Same code path; `DATABASE_URL` decides |
| Documents | Browser print stylesheet, `python-pptx` | One design, three outputs, asserted by tests |
| AI | Gemini via an OpenAI-compatible endpoint | Swappable provider behind one interface; one call, one budget, one timeout |
| Hosting | Vercel (app + API) | Static frontend, serverless API, one region |
| Quality | pytest, pyright, tsc, eslint | 144 tests; zero type errors |

---

## Repository layout

```
.
├── src/                     React application
│   ├── components/          Wizard, preview, matching, dialogs
│   ├── templates.ts         Template registry and renderer capabilities
│   └── index.css            Screen, print and template styles
├── backend/
│   ├── app/
│   │   ├── routers/         cvs, import, translate, enrich, files, jobs, canva, auth
│   │   ├── import_cv.py     Row trimming and the import prompt
│   │   ├── print_view.py    A4 HTML renderer
│   │   ├── pptx_view.py     PowerPoint renderer (Modern Blue, Navy Circle)
│   │   └── canva.py         OAuth, Design Import, credential diagnostics
│   └── tests/               144 tests, including the three-renderer parity checks
├── docs/
│   ├── screenshots/         Images used in this README
│   ├── adding-a-template.md How to add a template without touching the renderers' guts
│   ├── ai-translation.md    Translation contract and snapshot behaviour
│   └── canva-listing.md     Canva app submission notes
├── canva-app/               Minimal in-editor Canva panel (App SDK, built bundle)
├── public/                  Static pages: privacy, terms, support, icons
└── DEPLOY.md                Two-project Vercel deployment
```

---

## Running locally

```bash
# backend
cd backend
python -m venv .venv && .venv/bin/pip install -r requirements.txt
DATABASE_URL="" KHMERCV_DB_PATH=./data/local.sqlite3 \
KHMERCV_AUTH_MODE=local KHMERCV_SECRET_KEY=dev-only \
KHMERCV_ADMIN_EMAIL=admin@example.org KHMERCV_ADMIN_PASSWORD=change-me \
.venv/bin/uvicorn app.main:app --reload --port 8000
```

```bash
# frontend
npm install
VITE_API_BASE_URL=http://127.0.0.1:8000 VITE_STORAGE_MODE=server npm run dev
```

The frontend also runs in a browser-only mode (IndexedDB) with `VITE_STORAGE_MODE=browser`,
which is how the app behaves when no API is reachable.

To start both halves on the ports they expect (API `8000`, app `8443`) in one command:

```bash
npm run dev:local
```

The script refuses to start if either port is already taken by something else, waits for
`/api/health` before opening the app, and stops the API when you exit. Use it instead of
starting uvicorn on an arbitrary port: the app only talks to `8000`, and a backend on any
other port shows as "not connected".

---

## Quality gates

```bash
backend/.venv/bin/python -m pytest backend/tests -q     # 159 passed
pyright --pythonpath backend/.venv/bin/python backend/app/  # 0 errors
npx tsc --noEmit                                        # 0 errors
npm run test:job-import                                 # 4 importer tests
npm run build                                           # production bundle
```

The suite covers the parts that hurt when they break: PDF/PPTX parity, certificate
cropping, translation snapshots, import trimming, company-row-to-position splitting,
idempotent job creation, the Canva credential diagnostics, bulk archive/delete rules,
and partial updates.

---

## Limitations and what I would do next

- **Matching is lexical, not semantic.** A CV that says "classroom assistant" does not
  match a listing that asks for "teaching support" unless the words overlap. The next
  step is embedding-based similarity with the current score kept as an explanation layer,
  which also makes the model measurable against a labelled set.
- **Company-sheet import does not open Google Drive uploads.** The response row can
  create position drafts and retain pasted text, but attached job descriptions require
  a separate authorized file-import path. Volunteers must enter and review structured
  requirements before treating a score as useful; recruiter contact fields are not
  copied into candidate-facing listings.
- **No evaluation set yet.** The scoring weights (40/30/20/10) are a judgement call, not
  a fitted parameter. A small labelled sample of placements would let the weights be
  validated instead of asserted.
- **Translation quality is unmeasured.** Field-level snapshots make human review easy,
  but nothing yet measures how often a volunteer edits the draft.
- **Canva needs a published app** for volunteers to connect their own accounts; until
  then the deployment uses one shared connection or the PowerPoint upload path.

---

## Author

**Seng Thay** — third-year Data Science and Engineering, Royal University of Phnom Penh.
Built for the HRCC volunteer programme.

- GitHub: [@Thay32-Heng](https://github.com/Thay32-Heng)
- Questions and data requests: sengthay32@gmail.com
