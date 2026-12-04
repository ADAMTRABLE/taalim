# Subjects per class (Setup, section 6)

Which subjects each class takes in an academic year: the existing `ClassSubject` table (class level x subject x year, unique). Exam paper generation, the Marks page's class teacher scope and results read it, so it is set once here, in bulk. No new table.

Code: `apps/academics_structure/class_subjects.py`; API under `/api/v1/academics/class-subjects/`; screen `pages/setup/SubjectsPerClassSection.tsx`; tests `tests/test_phase38_subjects_per_class.py` and `lib/__tests__/subjectAssignment.test.ts`.

## The screen
Setup > Subjects per class (also reached from the Exams page, which links here when a class has no subjects).

- **Academic year** selector (current year by default). A closed year is shown read-only: its subjects are history.
- **Summary**: classes, subjects, assignments, classes without subjects, subjects taken by no class, and one row per class (`n of total`, status Not set up / Configured / All subjects, **Manage**).
- **Bulk assignment**: Assign or Remove, in four ways: one subject to all classes, all subjects to one class, all subjects to all classes, or chosen subjects x chosen classes. Every run shows a **preview first** ("Will add 12 assignments; 3 already exist and stay as they are") and needs **Confirm**; "all to all" says it can create many.
- **Class and subject grid**: classes as rows, subjects as columns, tick to toggle; "all" / "clear" on each row and column.
- **Manage a class**: assigned subjects (remove each) and available subjects (add each), with add-all and remove-all.

## Rules (all enforced by the server)
- Adding only adds what is missing and never removes anything. Repeating a request changes nothing (idempotent; duplicates are impossible, and a race between two requests cannot duplicate).
- Removing touches only the pairs named. Assessments and marks already made for them are kept (the preview says how many).
- "All" is sent as a flag, not a list, so a class or subject added later is included next time.
- The year must exist in this school and be open. Subjects and classes of another school are refused ("does not exist"); the database's row-level security is the backstop.
- Permissions follow the Academic structure module: viewing the summary needs view, assigning needs create, removing needs delete. Teachers get 403.

## Exam papers
`generate_papers` reads these rows for the event's term's academic year. A class with none is reported by name and the Exams page links to this screen; each class in the paper picker shows how many subjects it has ("no subjects" in red).
