# Streams in the bulk marks sheet and the bulk pupil import

A stream is part of where a pupil sits (`Enrollment.class_level` + `Enrollment.stream`, per academic year). Both spreadsheets now carry it.

## Bulk marks upload (`apps/assessments/marks_import.py`)
- **Template columns:** Admission number | Pupil name | Class | Stream | Mark (out of N). Class and Stream are filled from each pupil's enrolment; for a stream's own assessment that is the assessment's stream, for a class-wide paper each pupil's own stream, and a class without streams shows **No Stream**. Existing marks are filled in.
- **Checks on upload** (a row that fails is an error and, as before, nothing at all is saved while any error exists):
  - a pupil of another stream or class: "Pupil belongs to P5 Green, but this assessment is for P5 Blue." (or "...belongs to P6, but this assessment is for P5 Blue.")
  - the Stream cell must match: "Uploaded stream Green does not match the assessment stream Blue." (on a class-wide paper it must be the pupil's own stream)
  - the Class cell must match the assessment's class
  - an admission number nobody has is still "not in this class"
- The Stream cell may be "Blue", "P5 - Blue", any case. The Stream and Class columns are a check only: they never change the assessment's stream.
- An older three-column sheet (no Class/Stream) is still accepted, and a pupil from another stream is still caught.
- The preview shows Class and Stream for each row. Excel and CSV, AB / EX, max-mark and duplicate checks, and audit history are unchanged.

## Bulk pupil import (`apps/imports/services.py`)
- **Template:** `admission_number,first_name,last_name,other_names,date_of_birth,sex,class_level,stream,admission_date`.
- **Streams are checked against an academic year.** The Import page has a "Check streams for academic year" choice (current year by default); the review step lets you pick the enrolment year again and re-checks the streams against it, leaving out (not guessing) any row that no longer fits.
- **Row results** (each names the row and the field, and the real streams of that class):
  - class and stream both exist for the year: valid
  - stream not under that class: `no_matching_stream`
  - another class's stream, e.g. "P4 East" for P5: `stream_belongs_to_other_class`
  - class has no streams and the stream is empty: valid; a stream given anyway: `no_streams_for_class`
  - class has streams and the stream is empty: `stream_required` (never an arbitrary stream)
- The stream may be written "East", "P1 East" or "P1 - East".
- Commit uses `admit_pupil(class_level, stream)`, so the first enrolment has the right class and stream. Still two steps (check, then confirm); invalid rows are never imported.
- Manual admission already offered a stream list; it now shows only the streams of the chosen class **and** academic year, and clears the stream when either changes.

Also fixed: a pupil committed into a streamed class without a stream used to fail the whole commit; it is now flagged at the check step instead.
