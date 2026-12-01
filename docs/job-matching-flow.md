# Job Matching — Behind the Scenes

Status: scoring-row consistency fix implemented; the job-review workflow below is the proposed next design, not yet implemented.
Last updated: 2026-12-01

## Purpose

Job Matching compares job-relevant CV evidence with reviewed job requirements. It supports a volunteer's decision; it does not automatically reject or select a worker.

## Proposed workflow

```mermaid
flowchart TD
  JD["Company job description"] --> P["Prepare distinct, job-relevant requirements"]
  P --> L["Place requirements in 4 layers"]
  L --> W["Work Experience 60%<br/>roles/tasks, hard skills, training"]
  L --> LA["Language 20%"]
  L --> ED["Education 15%"]
  L --> SS["Soft Skills 5%"]
  W --> R["Label each requirement Essential or Preferred"]
  LA --> R
  ED --> R
  SS --> R
  R --> A{"Volunteer/admin reviews and approves job profile"}
  A -- "Edit" --> P
  A -- "Approved" --> M["Compare with eligible CV evidence"]
  CV["Completed candidate CV"] --> E["Read job-relevant fields only"]
  E --> M
  M --> S["Score each layer; group duplicates<br/>so long descriptions get no extra weight"]
  S --> X["Show result and source evidence<br/>Direct · Transferable · Not shown<br/>· Does not meet explicit minimum"]
  X --> H["Volunteer reviews; no automatic rejection"]
```

## Four scoring layers

The current nominal weights are:

| Layer | Weight | Included evidence |
|---|---:|---|
| Work Experience | 60% | Relevant roles and duties, hard skills, and training/courses |
| Language | 20% | Languages and proficiency stated in the CV |
| Education | 15% | Education level and relevant field |
| Soft Skills | 5% | Job-relevant soft skills and supporting work examples |

The weights are a starting baseline, not calibrated from the 12-CV sample. Do not increase a layer's influence just because a job description contains more lines. Similar duties should be grouped, and duplicate requirements should count once.

## Evidence labels

- **Direct:** The CV explicitly shows the requested qualification or a close equivalent.
- **Transferable:** The CV shows related tasks or skills, but not the exact requested role or qualification.
- **Not shown in this CV:** No supporting evidence was found. This does not prove the worker lacks the skill.
- **Does not meet explicit minimum:** The CV evidence conflicts with a clearly stated minimum. Use only for a real, reviewed requirement.

An in-progress course is not a completed certificate. A course may count as learning evidence, but must not satisfy a completed-certification requirement.

## Example: Operation Coordinator

For a long job description, group related duties into distinct competencies instead of counting every sentence separately:

| Competency group | Example duties |
|---|---|
| Operations monitoring and records | Check readiness, collect operating data, maintain logs, prepare KPI summaries |
| Coordination and follow-up | Coordinate with teams, escalate issues, track corrective actions |
| Safety and quality | Check safety practices, SOP deviations, and service quality |
| Scheduling and dispatch | Track duty rosters, attendance, and technician dispatch |

For the sample CV previously discussed, packaging quality checks and working with QA/supervisors are relevant evidence for quality and some coordination. KPI reporting, station dispatch, and duty-roster management are not shown. The result should explain that distinction and leave the final decision to a volunteer.

## Current implementation versus proposed design

| Area | Current implementation | Proposed behavior |
|---|---|---|
| Four layers | Uses the 60/20/15/5 nominal weights | Keep the four layers; review weights only after validation |
| Requirements | Scores experience, hard skills, duty keywords, languages, education, and soft skills | Review, categorize, deduplicate, and group requirements before matching |
| Missing layer | Renormalizes the score over layers that have requirements | Show which layer weights were applicable so a partial job profile is transparent |
| Requirement priority | No Essential/Preferred field yet | Require human review of Essential versus Preferred |
| Match result | Binary matched/missing using keyword and synonym rules | Explain direct, transferable, not shown, and explicit-minimum outcomes with evidence |
| Course status | Training/certificates can contribute to Work Experience evidence | Distinguish in-progress learning from completed qualifications |
| Review | The result is a recommendation for volunteer review | Keep human review; do not auto-reject |
| Breakdown display | The UI now renders the exact evaluated requirements used for its count | Keep the score, count, and visible rows on one canonical evaluated list |

The frontend and backend currently contain separate matching calculations. Keep their behavior covered by parity tests or consolidate them before changing the scoring policy.

## Validation before using the larger CV set

1. Verify the requirement groups and Essential/Preferred choices on one reviewed job.
2. Compare the worked example with the CV evidence and confirm the labels are fair.
3. Test varied CV layouts with a small, representative sample; do not treat missing sections as proof that a worker lacks a qualification.
4. Show the score calculation, evidence, and applicable layer weights before expanding to the full collection.
5. The initial structural scan covered one representative PDF from each of the 12 non-excluded volunteer folders. It did not read or score all 132 PDFs and did not train a model.
