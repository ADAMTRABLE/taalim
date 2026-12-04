"""
What a school still has to configure before the system can be used properly.

Each check is `required` (the system cannot do its job without it) or `recommended`. A check is "done" or "todo"
and says where to fix it. The list is computed live from the data, so it clears itself as soon as the work is done.
"""
from django.db.models import Count

from apps.academics_structure.models import AcademicYear, ClassLevel, ClassSubject, Stream, Subject, Term
from apps.accounts.models import UserAccount
from apps.assessments.models import Assessment, AssessmentType, ExamSession
from apps.branding.models import SchoolBranding
from apps.fees.models import FeeStructure, Invoice
from apps.pupils.models import Enrollment
from apps.staff.models import TeacherAssignment
from apps.tenancy.models import GradingBand, GradingScale, School
from apps.timetable.models import Period

REQUIRED, RECOMMENDED = "required", "recommended"


def _check(key, group, title, ok, *, level=REQUIRED, done="", todo="", to="/setup", who="School administrator"):
    return {"key": key, "group": group, "title": title, "level": level, "done": bool(ok),
            "detail": done if ok else todo, "to": to, "who": who}


def build(school_id) -> dict:
    school = School.objects.get(id=school_id)
    year = AcademicYear.objects.filter(is_current=True).first()
    term = Term.objects.filter(is_current=True).first()
    levels = list(ClassLevel.objects.all().order_by("sequence"))
    checks = []
    c = checks.append

    # --- School --------------------------------------------------------------------------------
    c(_check("profile", "School", "School profile (address and phone)", school.address and school.phone,
             done="Contact details are filled in.", todo="Add the school's address and phone so they print on receipts and letters.", to="/branding"))
    branding = SchoolBranding.objects.first()
    c(_check("branding", "School", "Logo for receipts and report cards", branding and branding.logo_data, level=RECOMMENDED,
             done="Logo uploaded.", todo="Upload the school logo.", to="/branding"))

    # --- Academic structure -------------------------------------------------------------------
    c(_check("year", "Academic structure", "Current academic year", year, done=f"Current year: {year.name}." if year else "",
             todo="Create the academic year and mark it as current."))
    terms_in_year = Term.objects.filter(academic_year=year).count() if year else 0
    c(_check("terms", "Academic structure", "Terms for the year", terms_in_year > 0, done=f"{terms_in_year} term(s) set up.",
             todo="Add the terms (usually three) with their dates."))
    c(_check("current_term", "Academic structure", "A current term", term, done=f"Current term: {term.name}." if term else "",
             todo="Mark the term that is running now as current. Attendance, marks and fees depend on it."))
    c(_check("classes", "Academic structure", "Classes (P1 to P7)", levels, done=f"{len(levels)} class(es) set up.", todo="Add the class levels the school teaches."))
    streamed = Stream.objects.filter(academic_year=year).values("class_level").distinct().count() if year else 0
    c(_check("streams", "Academic structure", "Streams (only if the school splits classes)", True, level=RECOMMENDED,
             done=f"{streamed} class(es) are split into streams." if streamed else "No streams: every class is taught as one group."))
    subjects = Subject.objects.count()
    c(_check("subjects", "Academic structure", "Subjects", subjects > 0, done=f"{subjects} subject(s).", todo="Add the subjects taught."))
    if year and levels:
        with_subjects = ClassSubject.objects.filter(academic_year=year).values("class_level").distinct().count()
        c(_check("class_subjects", "Academic structure", "Subjects offered in each class", with_subjects >= len(levels),
                 done="Every class has its subjects.", todo=f"{len(levels) - with_subjects} class(es) have no subjects chosen yet.", level=RECOMMENDED))
    c(_check("periods", "Academic structure", "Daily periods (bell schedule)", Period.objects.exists(), level=RECOMMENDED,
             done="Periods are set.", todo="Add the daily periods and breaks so the timetable cannot clash."))

    # --- Key personnel ------------------------------------------------------------------------
    active = UserAccount.objects.filter(school_id=school_id, is_active=True)
    holders = {r: active.filter(role=r).count() for r in ("school_admin", "head_teacher", "bursar", "registrar", "deputy_head_teacher")}
    c(_check("head", "Key personnel", "Head teacher account", holders["head_teacher"], done="A head teacher can sign in.",
             todo="Create the head teacher's account. Approvals (bursaries, refunds, re-marks, closing terms) need this person.", to="/admin", who="School administrator"))
    c(_check("bursar", "Key personnel", "Bursar account", holders["bursar"], done="A bursar can sign in.",
             todo="Create the bursar's account. Fee structures, invoices and payments are the bursar's work.", to="/admin"))
    c(_check("registrar", "Key personnel", "Registrar (admissions) account", holders["registrar"], level=RECOMMENDED,
             done="A registrar can sign in.", todo="Create a registrar, or the administrator will handle admissions.", to="/admin"))
    c(_check("deputy", "Key personnel", "Deputy head teacher", holders["deputy_head_teacher"], level=RECOMMENDED,
             done="A deputy is set up.", todo="Add a deputy head teacher so approvals continue when the head is away.", to="/admin"))

    # --- Teaching -----------------------------------------------------------------------------
    if term:
        ta = TeacherAssignment.objects.filter(term=term)
        c(_check("assignments", "Teaching", "Teachers assigned to classes and subjects", ta.exists(),
                 done=f"{ta.count()} assignment(s) this term.", todo="Assign teachers to classes and subjects. Teachers see only what is assigned to them.", to="/teaching"))
        streams = list(Stream.objects.filter(academic_year=term.academic_year).select_related("class_level"))
        streamed_ids = {st.class_level_id for st in streams}
        have = set(ta.filter(is_class_teacher=True).values_list("stream_id", "class_level_id"))
        covers_class = {cl for sid, cl in have if sid is None}
        covers_stream = {sid for sid, _ in have if sid}
        placements = [(st.label, st.id in covers_stream or st.class_level_id in covers_class) for st in streams]
        placements += [(l.name, l.id in covers_class) for l in levels if l.id not in streamed_ids]
        missing = [lbl for lbl, ok in placements if not ok]
        c(_check("class_teachers", "Teaching", "A class teacher for every class", placements and not missing,
                 done="Every class has a class teacher.", todo="No class teacher for: " + ", ".join(missing[:8]) + ("…" if len(missing) > 8 else ""), to="/teaching"))

    # --- Fees ---------------------------------------------------------------------------------
    if term and levels:
        fs = FeeStructure.objects.filter(term=term, status="published")
        wide = fs.filter(class_level__isnull=True).exists()
        covered = set(fs.exclude(class_level__isnull=True).values_list("class_level_id", flat=True))
        lacking = [l.name for l in levels if not wide and l.id not in covered]
        c(_check("fees", "Fees", f"Published fee structure for every class ({term.name})", not lacking,
                 done="Every class has a published fee structure.", todo="No published fees for: " + ", ".join(lacking), to="/fees", who="Bursar"))
        if fs.exists():
            c(_check("invoices", "Fees", "Invoices generated for the term", Invoice.objects.filter(term=term).exists(), level=RECOMMENDED,
                     done="Invoices exist for this term.", todo="Fee structures are published but no invoices were generated yet.", to="/fees", who="Bursar"))

    # --- Assessment and exams -----------------------------------------------------------------
    kinds = AssessmentType.objects.filter(is_active=True).count()
    c(_check("kinds", "Assessment and exams", "Kinds of assessment (Activity, Test, Exam…)", kinds > 0, done=f"{kinds} kind(s).",
             todo="Add the kinds of assessment first; exam sessions and marks depend on them.", to="/exams", who="Head teacher"))
    bands = GradingBand.objects.count()
    c(_check("grading", "Assessment and exams", "Grading scale", bands > 0, done="Grading bands are set.",
             todo="Set the grading bands (marks to grades) so report cards can be computed.", to="/grading", who="Head teacher"))
    if term:
        sess = ExamSession.objects.filter(term=term).count()
        c(_check("sessions", "Assessment and exams", f"Exam session for {term.name}", sess > 0, done=f"{sess} session(s).",
                 todo="Create the exam session(s) for the term (for example Mid term, End of term).", to="/exams", who="Head teacher"))
        c(_check("assessments", "Assessment and exams", "Assessments created for the term", Assessment.objects.filter(term=term).exists(), level=RECOMMENDED,
                 done="Teachers have created assessments.", todo="No assessments yet: teachers add them on the Marks page.", to="/marks", who="Teachers"))

    # --- Pupils -------------------------------------------------------------------------------
    pupils = Enrollment.objects.filter(status="active").count()
    c(_check("pupils", "Pupils", "Pupils enrolled", pupils > 0, level=RECOMMENDED, done=f"{pupils} pupil(s) enrolled.",
             todo="Admit or import the pupils.", to="/pupils", who="Registrar"))

    req = [x for x in checks if x["level"] == REQUIRED]
    rec = [x for x in checks if x["level"] == RECOMMENDED]
    return {
        "checks": checks,
        "required_open": sum(1 for x in req if not x["done"]),
        "recommended_open": sum(1 for x in rec if not x["done"]),
        "total": len(checks), "done": sum(1 for x in checks if x["done"]),
        "ready": all(x["done"] for x in req),
    }
