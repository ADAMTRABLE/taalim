# Marks, assessments and exams: the flow

Backend: `apps/assessments/flow.py` (tests: `tests/test_phase36_exam_flow.py`). Screens: Exams, Marks, Result schemes, Grading.

## Decided once (Director of Studies or administrator)

1. **What counts toward a term result.** Exam sets (Beginning, Midterm, End of term) and the term's **continuous assessment** are all "components" (`ExamSetType`, `kind` = `exam` or `continuous`). Screen: Result schemes, step 1.
2. **How much each counts.** One result scheme (weighted, average or best N). **It is the only place weights are decided.** Screen: Result schemes, step 2.
3. **Grading for each class level.** A scale per class level (descriptors for lower primary, letters, PLE-style D1 to F9 as starters you can edit). A level without its own scale uses the school default. Screen: Grading. The Exams page guide shows which levels still have none.

## Every term

4. **Exam event.** Create an event (`ExamSession`), tie it to an exam set, then **Generate papers**: one paper per subject for each class level you tick (subjects come from each level's subject list). Teachers do not create exam papers. Repeating it adds nothing twice.
5. **Marks.** Subject teachers enter marks on the Marks page and add **continuous assessments** (a maximum mark only; no weight, no session to choose; they join the term's "Continuous assessment" session automatically). They then **submit** each sheet: every pupil needs a mark, absent or excused. Changing a mark takes the sheet back.
6. **Close.** An event cannot close while sheets are not submitted. The head can close anyway with a reason (recorded). Then moderate, compute results, publish. After publishing, changes go only through a re-mark request.

## Who may see and enter marks

| Person | Sees | Enters |
|---|---|---|
| Subject teacher | Only the subjects assigned to them (per class and term) | Only those. Normally, no reason. |
| Class teacher | Every subject of the class they are class teacher of | Their own subjects normally. **Any other subject of their class on behalf of the subject teacher, with a reason.** |
| Director of Studies | Every subject in the school | Their own subjects normally. **Any other subject on behalf of the subject teacher, with a reason.** |
| Head teacher, school administrator | Everything | Any sheet, as before (no reason asked) |

- The reason is kept with each mark in its history ("On behalf of the subject teacher: ...") and in the audit log. Handing in a sheet and uploading an Excel sheet on someone's behalf need a reason too.
- On the Marks page the class and subject pickers show only what the person may use; on-behalf subjects are marked "(on behalf)". A reason box appears once for the whole sheet.
- A "class teacher" is a teaching assignment flagged as class teacher for that class or stream, not only the role name.
- Streams: an exam paper is made for the whole class. A teacher assigned to one stream sees that paper and enters marks for that stream's pupils only. Choosing a stream on the Marks page lists the stream's own assessments and the class-wide papers.
- Creating an assessment needs the same right: nobody can add assessments to a subject they have no part in.

Code: `apps/assessments/entry_rules.py`; endpoint `GET /assessments/my-scope/`; each assessment carries `entry_basis` (own, on_behalf or admin). Tests: `tests/test_phase37_mark_entry_rules.py`.

## Schools that have no result scheme yet

Nothing changes for them: the old per-assessment weights (which must not add up to more than 100%) still decide results, and closing is not gated. The Marks page tells them nothing new until a scheme exists. The moment a school saves its first scheme, the rules above apply to it.

## Rules that now apply once a scheme exists

- A teacher can create only continuous assessments, and only if the scheme counts continuous assessment.
- An exam paper must belong to an event that is tied to an exam set; otherwise its marks would not count.
- `weight_percent` is optional and only relative inside one component (e.g. a project that counts double a quiz).
- A class's term results are calculated in bulk (fast) unless a scheme applies to it, in which case each pupil's set results are built from the components.

## Not done here

- Converting an existing school's old per-assessment weights into a scheme automatically.
- PLE aggregates and divisions (the D1 to F9 grades and points are there; adding the four subjects' points into an aggregate and division is not).
- A per-subject "pass" or minimum mark.
