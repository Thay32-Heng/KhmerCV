# CV → job matches

Two command-line tools, one job catalogue:

| Tool | Input | Output |
|---|---|---|
| `model_one.py` | one folder of CV PDFs | one workbook, one `Matches` sheet |
| **`model_all.py`** | a parent folder holding **one sub-folder per volunteer** | one workbook, **one sheet per volunteer** |

Every row carries the role and the course that earned the match. No database, no login,
no website, no internet.

```
   Vol1/                     job catalogue
   ├── Hout Sokleng/         jobs.json
   │   ├── 76.Chan.pdf          │
   │   └── 79.Chhun.pdf         │
   ├── Thai Komphaknika/        │
   │   └── Chheng Sokhov.pdf    │
   └── Luom Thavanchai/         │
       └── 103.pdf              │
              │                 │
              ▼                 ▼
   ┌────────────────────────────────────────────┐
   │ 1. read text (pypdf)                       │
   │ 2. parse profile: dates, titles, courses,  │
   │    languages                               │
   │ 3. score: role 60 · training 20 ·          │
   │           years 10 · language 10           │
   │ 4. top 5 positions per CV                  │
   └──────────────────┬─────────────────────────┘
                      ▼
              one .xlsx workbook
```

## Use

```bash
pip install -r requirements.txt

# one sheet per volunteer folder  (Sheet1 = the first volunteer)
python model_all.py "/path/to/parent folder"

# one sheet per PDF instead, named after the applicant
python model_all.py "/path/to/parent folder" --per-cv

# Windows
py model_all.py "C:\Users\you\Desktop\Volunteers"

# a single folder of CVs, the old way
python model_one.py "/path/to/cvs"
```

Output: `reports/<folder>-all-volunteers.xlsx` (`model_one`: `<folder>-role-training.xlsx`).

Options for `model_all.py`:

| Flag | Meaning |
|---|---|
| `--per-cv` | one sheet per PDF, named from the applicant, instead of one per folder |
| `--summary` | put an index sheet listing every volunteer first |
| `--top N` | positions per CV, 1–50 (default 5) |
| `--jobs FILE` | your own catalogue |
| `--out DIR` | where the `.xlsx` goes (default `reports`) |
| `--name TEXT` | output file name |

## What the workbook contains

`model_all.py` — Sheet1, Sheet2, … one per volunteer folder, named after the folder:

```
┌ Hout Sokleng ─────────────────────────────────────────────────────────┐
│ 8 CVs in this folder · 58 years of work in total · 15 courses         │
│ Warnings: no certificates found; no employment dates found            │
├───────────────┬──────────────────┬─────────────────────┬──────────┬───┤
│ CV            │ ROLE ON CV       │ JOB                 │ COMPANY  │…  │
│ Chan Sokrith  │ Vehicle Repair…  │ General service…    │ Roadstar │…  │
└───────────────┴──────────────────┴─────────────────────┴──────────┴───┘
```

Then the audit sheets at the end:

| Sheet | Content |
|---|---|
| `Profiles` | what it read from every CV: roles, years, certificates, languages, education, warnings |
| `Unreadable` | PDFs with no usable text (scanned images) — always present, never silently skipped |
| `How it scores` | the weights and what each FIT label means |

A readable CV with **no** position above 0% still gets a row (`— no matching position —`),
so nobody disappears from the sheet.

## How a match is judged

| Signal | Points | Rule |
|---|---|---|
| Role | 60 | the advert's title names a trade the CV worked in (as a job title) |
| | 55 | the CV holds a trade certificate but never had that job title |
| | 50 | the trade appears in the CV's duties for 2+ years |
| | 40 | same trade, but the advert is engineer/manager level and the CV never was |
| | 35 | the trade is only in the advert's summary, or under 2 years of duties |
| Training | 20 | courses the CV holds that the advert asks for (max 2 counted) |
| Years | 10 | CV years against the years the advert asks for (an age limit is ignored) |
| Language | 10 | the language the advert requires vs the CV's languages |

| FIT | Meaning |
|---|---|
| Strong | the trade is in the CV's job title |
| Good | duties for 2+ years, or a trade certificate with no job title |
| Stretch | same trade, but the advert is a level above the CV |
| Partial | the advert's own title does not name the trade |
| No evidence | no shared trade — listed as a row, never dropped |

Positions are ordered **fit first, then percentage** — so the `Match` column is not
strictly descending. A `Partial` at 70% can sit below a `Strong` at 60%: the fit is what
the CV proves, the percentage is how much of the advert it happens to cover. Capped at 5
per CV; duplicates by title+company collapse.

## Limits worth knowing

- Two-column CV layouts come out of a PDF with their headings bunched together. The
  parser anchors on **date ranges** and reads names, courses and languages by keyword.
- `Position applied for:` is **never** treated as work experience. A CV with no dates
  keeps only real job titles and duty sentences, scores 0 years, and its duties-only rows
  cap at Partial.
- A heading below a date range ("Education") is the next section, not a label for the job
  above it — and a school name several lines above a dated job does not turn that job into
  study. School years therefore do not count as work years.
- A trade named only as a certificate ("Certificate in Electrical") still earns the
  certificate tier, and plurals/inflections count ("trucks", "defects", "scaffolding").
- Only the first level of sub-folders is read: `parent/volunteer/cv.pdf`. A deeper tree
  (`parent/2026/jan/cv.pdf`) is ignored.
- Scanned PDFs have no text layer: they appear under `Unreadable`.
- The bundled catalogue is the 219 company listings this tool was built against; pass
  `--jobs` for anything else.
- Names come from the file name first (`76.Chan_Sokrith.pdf` → Chan Sokrith), because a
  two-column CV's own heading is often scrambled.

## Tests

```bash
python -m unittest test_model.py test_model_all.py       # 57 tests
```

Run it from a normal terminal window. On Windows, a run whose output is redirected to a
file uses the machine's code page; the tool switches its own output to UTF-8 so Khmer
folder names cannot abort the run.
