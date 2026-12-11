# Results reports: one engine, many printouts

The school's **result scheme is the single source of truth**. Every printed or exported figure comes from `apps/assessments/breakdown.py`, which uses `schemes.combine` (the same function that builds the stored `TermResult`). PDF and Excel only print a table built by `reports.build`; no arithmetic happens in rendering.

Code: `breakdown.py` (taking a result apart), `reports.py` (the table), `reports_render.py` (PDF, Excel, preview text), `report_layouts.py` (layouts), `pdf.py` (report card). Tests: `tests/test_phase40_results_reports.py`, `lib/__tests__/reportDesigner.test.ts`.

## What is kept apart for every exam set (a "component")
`raw` and `max` (marks and the most possible), `percentage` (the set result, 0 to 100), `weight` (what the scheme says it is worth), `contribution` (= percentage x weight / 100, weighted schemes only) and `state`. The percentage is never overwritten by the contribution.

| Component | % | Weight | Contribution |
|---|---:|---:|---:|
| Continuous assessment | 80 | 10 | 8 |
| Beginning of term | 70 | 20 | 14 |
| Midterm | 60 | 30 | 18 |
| End of term | 90 | 40 | 36 |
| **Final** | | | **76 / 100** |

Contributions are rounded to two decimals; the final result is the engine's own figure.

## States: never blurred together
- **not held**: no exam event for the set, or no paper for this subject
- **pending**: held, but marking is not finished or the event is not closed
- **missing marks**: the event is closed but this pupil has no mark on a paper
- **excused**: every paper of the set was excused for this pupil (left out, never counted as zero)
- **complete**: closed and marked. Continuous assessment counts as it stands.

## Interim (visitation day) results
Only complete sets are counted. Example: Continuous 80% (8/10) and Beginning 70% (14/20) give **22/30 marks earned, 73.33% normalised** (22 / 30 x 100). The report is labelled **INTERIM (PROVISIONAL)** (watermark on the PDF), shows the weight assessed so far, and lists every set that is not counted with its reason. The scheme's missing-set rule is respected: under *rescale* an unfinished set is left out and the rest rescaled; under *zero* it counts as zero. Unfinished sets are never silently zero otherwise. A report is FINAL only when no set it counts is pending or short of marks (a never-held set settles only when the term is closed); a layout that shows only some sets is always interim.

## Printing (Results > Results reports)
- **Exam-set results**: one pupil, a stream broadsheet, a class broadsheet, or the whole class stream by stream (consolidated: streams kept together, each stream's average, position across the class). Exam sets come from the school's configured set types, nothing is hard-coded. Optional subject filter.
- **Term and visitation day results**: the same scopes, from the sets a layout chooses. Without a layout every set of the scheme is shown with its contribution.
- Preview on screen, then **PDF** or **Excel**. Excel keeps every figure numeric. The preview, PDF and Excel come from one table (`GET /assessments/reports/?...&output=json|pdf|xlsx`).
- Class teachers can print their own class or stream; the consolidated report is for the head teacher, Director of Studies and administrators.

## Layouts (Setup > Report designer)
A layout chooses which exam sets show, which figures show (raw, max, percentage, weight, contribution, weighted total, normalised, grade, subject position, class position, average, class and head teacher comments, attendance, conduct, promotion), and the order of the column blocks. Saved, named, reusable, editable, deactivated rather than deleted; four starters (Individual Examination Report, Visitation Day Report, Term Report Card, Examination Broadsheet). Every create and edit is audit-logged. A layout never changes a calculation. "Teacher comments" is not offered: the system stores class teacher and head teacher comments only, not per-subject teacher comments.

## The report card
With a result scheme, each component column holds the **weighted contribution** with its weight in the heading ("Continuous (10)"), then "Final (100)", the grade and the subject position. A layout can show the percentage beside each contribution ("8 (80%)"). For Equal Average and Best N the card shows the sets' percentages with no weights in the headings and says plainly that the final result is an average, not a total of contributions. A school with no scheme keeps its old continuous + exam card; nothing is invented.

## Published reports are reproducible
At publication each card stores a snapshot: the printed table (every component's figures and the final), the scheme with its method, missing-set rule and weights, the grading key, the layout used and whether it was final or interim. Editing the scheme, grading bands or layout later cannot change a published card; a correction is a new version with its own snapshot. Cards published before this existed print exactly as before. Publication is audit-logged with the scheme, layout and status. The layout can be chosen when publishing.
