# Step 1 - Examination and Results Engine: scope

Informed by Ugandan context (PLE aggregates/divisions, proposed move to letter grades and a revised primary curriculum, competency-based lower primary) and by features common in exam modules (exam sessions, grade scales, moderation, bulk import, analytics, transcripts).

## A. Configuration (school admin, no developer)
1. Grading schemes: named, versioned, effective-dated; scope = school default, or per class level / subject. Each result records the scheme version used.
2. Grade styles: marks-to-letter (A-E), PLE style (D1-F9 with 1-9 points), and descriptors for competency (e.g. Exceeding / Meeting / Approaching / Beginning). Per-class-level choice, so P1-P3 can be competency-based and P4-P7 marks-based.
3. Result summaries: PLE-style aggregate and division (configurable bands), total, average, or none.
4. Assessment types: configurable (Activity, Test, Project, Beginning/Mid/End of term, Mock...), each with weight, max mark, and whether it counts.
5. Exam sessions: a named group of assessments in a term with dates and a status flow Draft -> Marks open -> Marking closed -> Moderated -> Published.
6. Calculation policy per term: weighted, average, best-of-N, drop lowest; ranking policy (dense / standard, tie-break); how absent and excused pupils are treated.
7. Annual / cumulative results: average of terms (default), weighted terms, or total; can be disabled.
8. Promotion rules: minimum average, required subjects, with manual override and reason.

## B. Marks entry (teachers)
9. Marks only for subjects and classes the teacher is assigned.
10. Entry grid (existing) plus bulk upload: download a template for a class/subject/assessment, upload Excel/CSV, preview with row-level errors, then confirm. Idempotent re-upload.
11. Absent (AB), excused (EX), and not-yet-entered kept distinct from zero.
12. Marks lock when marking closes; reopening needs a reason and is audited.

## C. Moderation and approval
13. Head of department / head teacher review: see anomalies (outliers, all-zero, class mean far from past), adjust with reason, approve.
14. Every change to a mark after entry keeps history (who, when, old, new, reason).
15. Publish is the single approval step; published results are immutable (already built); corrections by an audited re-issue.

## D. Reports
16. Report card: marks, grade, descriptor, position (class and stream), subject teacher initials, class teacher and head teacher comments, conduct, next-term date, fee clearance note, promotion decision, attendance. Comment bank with quick phrases.
17. Class mark sheet, subject analysis (mean, pass rate, grade distribution), top/bottom performers, most improved, pupil term-on-term trend, class and stream comparison, teacher-subject performance.
18. Pupil transcript across terms and years.
19. Export to Excel and PDF; parent view of the same.

## E. Corrections and extras
20. Re-mark / correction requests with audit.
21. Hall tickets / exam timetable (later, after the core above).

## Build order
1. Grading schemes + screen (A1-A3), recorded per result.
2. Assessment types and weights screen, exam sessions, approval flow (A4, A5, C).
3. Bulk marks upload and AB/EX handling (B).
4. Annual accumulation and promotion rules (A6-A8).
5. Report-card comments, conduct, promotion, new layout (D16).
6. Analysis reports and Excel/PDF exports (D17-D19).

## Notes and assumptions
- PLE grading D1-F9, aggregates 4-36 and divisions are from my own knowledge, not confirmed by the sources found. Make bands configurable and confirm with the school.
- UNEB has said it wants to replace aggregates with other reporting, and NCDC proposes letter grades and a revised primary curriculum from 2028 (proposals, not final). So nothing is hard-coded.
