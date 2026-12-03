# Hout Sokleng folder — top 5 job matches per CV

Source CVs: `Projects/PPNJ-CV/Job Description/Test/Version1/Hout Sokleng` (8 PDFs).
Listings: 219 active company listings (219 with requirement rows, all review-approved).
Scored: 2026-12-02.

## Method

- `Match` is the app's own `calculateJobMatch` (`src/jobScoring.ts`, the code the
  Review dialog renders), not a lookalike: Work experience & hard skills 60,
  Languages 20, Education 15, Soft skills 5.
- Each CV was transcribed from its PDF into the `Candidate` shape the scorer reads
  (work history with dates, skills, education, certificates, languages). Nothing was
  invented; a CV that names no target position keeps an empty `positionEn`.
- A listing scores 0% when it carries no requirement rows, so those are excluded.
- Listings with the same normalized title + company are collapsed to the higher score.
- Nothing was written to the CV database.

## Result

| CV | JOB | COMPANY | Match |
|---|---|---|---|
| SRIN LUNDY | Air-Conditioner Installation Technician | R&A Solutions (MVAC Specialist) | 96% |
| SRIN LUNDY | គ្រូបង្រៀនភាសាកូរ៉េ (Korean Language Teacher) | MEGUMI VOCATIONAL EDUCATION SCHOOL | 94% |
| SRIN LUNDY | គ្រូបង្រៀនភាសាអង់គ្លេស (English Language Teacher) | MEGUMI VOCATIONAL EDUCATION SCHOOL | 94% |
| SRIN LUNDY | គ្រូបណ្តុះបណ្តាលជំនាញក្នុងវិស័យកសិកម្ម (Agriculture Skills Trainer) | MEGUMI VOCATIONAL EDUCATION SCHOOL | 80% |
| SRIN LUNDY | គ្រូបណ្តុះបណ្តាលជំនាញក្នុងវិស័យសំណង់ (Construction Skills Trainer) | MEGUMI VOCATIONAL EDUCATION SCHOOL | 80% |
| CHAN SOKRITH | Air-Conditioner Installation Technician | R&A Solutions (MVAC Specialist) | 97% |
| CHAN SOKRITH | គ្រូបង្រៀនភាសាកូរ៉េ (Korean Language Teacher) | MEGUMI VOCATIONAL EDUCATION SCHOOL | 97% |
| CHAN SOKRITH | គ្រូបង្រៀនភាសាអង់គ្លេស (English Language Teacher) | MEGUMI VOCATIONAL EDUCATION SCHOOL | 97% |
| CHAN SOKRITH | គ្រូបណ្តុះបណ្តាលជំនាញក្នុងវិស័យកសិកម្ម (Agriculture Skills Trainer) | MEGUMI VOCATIONAL EDUCATION SCHOOL | 83% |
| CHAN SOKRITH | គ្រូបណ្តុះបណ្តាលជំនាញក្នុងវិស័យសំណង់ (Construction Skills Trainer) | MEGUMI VOCATIONAL EDUCATION SCHOOL | 83% |
| CHHUN MAKRA | Customer Service Officer (Import & Export) (បុគ្គលិកផ្នែកសេវាកម្មអតិថិជន នាំចេញ/នាំចូល) | RSL GLOBAL LOGISTICS CO., LTD | 63% |
| CHHUN MAKRA | Electrical Engineer | VERYWORDS | 59% |
| CHHUN MAKRA | RS job requirement | R&S STEEL (CAMBODIA) CO., LTD | 59% |
| CHHUN MAKRA | Tuk Tuk Driver | DPNV | 59% |
| CHHUN MAKRA | Cashier | SAISONS BROTHER HOLDING CO.,LTD | 52% |
| SIM SOVAN | Air-Conditioner Installation Technician | R&A Solutions (MVAC Specialist) | 94% |
| SIM SOVAN | គ្រូបង្រៀនភាសាកូរ៉េ (Korean Language Teacher) | MEGUMI VOCATIONAL EDUCATION SCHOOL | 94% |
| SIM SOVAN | គ្រូបង្រៀនភាសាអង់គ្លេស (English Language Teacher) | MEGUMI VOCATIONAL EDUCATION SCHOOL | 94% |
| SIM SOVAN | Administration Officer | Prime MF Microfinace Plc, | 80% |
| SIM SOVAN | គ្រូបណ្តុះបណ្តាលជំនាញក្នុងវិស័យកសិកម្ម (Agriculture Skills Trainer) | MEGUMI VOCATIONAL EDUCATION SCHOOL | 80% |
| OUCH PHAKDEY | Air-Conditioner Installation Technician | R&A Solutions (MVAC Specialist) | 99% |
| OUCH PHAKDEY | គ្រូបង្រៀនភាសាអង់គ្លេស (English Language Teacher) | MEGUMI VOCATIONAL EDUCATION SCHOOL | 97% |
| OUCH PHAKDEY | Waiter / waitress | High​ Ground | 80% |
| OUCH PHAKDEY | គ្រូបណ្តុះបណ្តាលជំនាញក្នុងវិស័យកសិកម្ម (Agriculture Skills Trainer) | MEGUMI VOCATIONAL EDUCATION SCHOOL | 80% |
| OUCH PHAKDEY | គ្រូបណ្តុះបណ្តាលជំនាញក្នុងវិស័យសំណង់ (Construction Skills Trainer) | MEGUMI VOCATIONAL EDUCATION SCHOOL | 80% |
| SEANG SOKHA | គ្រូបង្រៀនភាសាកូរ៉េ (Korean Language Teacher) | MEGUMI VOCATIONAL EDUCATION SCHOOL | 97% |
| SEANG SOKHA | Air-Conditioner Installation Technician | R&A Solutions (MVAC Specialist) | 74% |
| SEANG SOKHA | គ្រូបង្រៀនភាសាអង់គ្លេស (English Language Teacher) | MEGUMI VOCATIONAL EDUCATION SCHOOL | 74% |
| SEANG SOKHA | គ្រូបណ្តុះបណ្តាលជំនាញក្នុងវិស័យកសិកម្ម (Agriculture Skills Trainer) | MEGUMI VOCATIONAL EDUCATION SCHOOL | 70% |
| SEANG SOKHA | គ្រូបណ្តុះបណ្តាលជំនាញក្នុងវិស័យសំណង់ (Construction Skills Trainer) | MEGUMI VOCATIONAL EDUCATION SCHOOL | 70% |
| CHIM RA | Air-Conditioner Installation Technician | R&A Solutions (MVAC Specialist) | 97% |
| CHIM RA | គ្រូបង្រៀនភាសាកូរ៉េ (Korean Language Teacher) | MEGUMI VOCATIONAL EDUCATION SCHOOL | 97% |
| CHIM RA | គ្រូបង្រៀនភាសាអង់គ្លេស (English Language Teacher) | MEGUMI VOCATIONAL EDUCATION SCHOOL | 97% |
| CHIM RA | គ្រូបណ្តុះបណ្តាលជំនាញក្នុងវិស័យកសិកម្ម (Agriculture Skills Trainer) | MEGUMI VOCATIONAL EDUCATION SCHOOL | 80% |
| CHIM RA | គ្រូបណ្តុះបណ្តាលជំនាញក្នុងវិស័យសំណង់ (Construction Skills Trainer) | MEGUMI VOCATIONAL EDUCATION SCHOOL | 80% |
| OEUR SIDET | Air-Conditioner Installation Technician | R&A Solutions (MVAC Specialist) | 97% |
| OEUR SIDET | គ្រូបង្រៀនភាសាកូរ៉េ (Korean Language Teacher) | MEGUMI VOCATIONAL EDUCATION SCHOOL | 97% |
| OEUR SIDET | គ្រូបង្រៀនភាសាអង់គ្លេស (English Language Teacher) | MEGUMI VOCATIONAL EDUCATION SCHOOL | 97% |
| OEUR SIDET | គ្រូបណ្តុះបណ្តាលជំនាញក្នុងវិស័យកសិកម្ម (Agriculture Skills Trainer) | MEGUMI VOCATIONAL EDUCATION SCHOOL | 95% |
| OEUR SIDET | គ្រូបណ្តុះបណ្តាលជំនាញក្នុងវិស័យសំណង់ (Construction Skills Trainer) | MEGUMI VOCATIONAL EDUCATION SCHOOL | 95% |

## What the numbers show

The top five is dominated by a handful of very thin listings, which is a defect in the
job data, not a ranking preference:

| Listing | Requirement rows it actually carries |
|---|---|
| Air-Conditioner Installation Technician — R&A Solutions (MVAC Specialist) | 5: Teamwork, Problem-Solving, Leadership, "1-2 Years' Experience", English — **nothing about air conditioners** |
| Korean / English Language Teacher — MEGUMI VOCATIONAL EDUCATION SCHOOL | 3–4: "1 Year's Experience", Korean or English, two soft skills — **nothing about teaching** |
| Agriculture / Construction / Service Skills Trainer — MEGUMI | 6: Communication, "2 Years' Experience", Khmer, English, "High School / Vocational", education field |

Consequences seen in the table:

1. A CV with any work history plus English or Korean reaches 94–97% on those listings,
   because 80 of the 100 points are decided by a single years-line and one language.
2. 41 of 219 listings carry five requirement rows or fewer; 96 of 219 never mention
   their own trade words in their requirements.
3. All 2,614 requirement rows are priority `preferred` — nothing is marked
   essential — so priority cannot separate a must-have from a nice-to-have.
4. The richest field on most listings, `responsibilities` (198 of 219 have it), is
   never scored. 150 of 201 catalogue records lack `duty_keywords`, and the matcher
   reads no duties at all.

Fixes worth making before this ranking is shown to a volunteer:

- derive `duty_keywords` from `responsibilities`/`summary` when a listing has none
  (the datasheet already stores the text; the scorer ignores it);
- treat a category with a single generic row as low-confidence instead of as 100% of
  its weight;
- mark the real must-haves `essential` during requirement review, and let essential
  rows gate the score;
- hide or re-rank listings below a minimum requirement count.

## Reproduce

```bash
# 1. bundle the scorer (it is a plain module, no React)
vite build --config /tmp/opencode/vite.scoring.config.mjs
# 2. score every CV against listings.json (exported read-only from Postgres)
node /tmp/opencode/report.mjs
```
