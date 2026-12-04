"""
Demo data for the parent portal. Run AFTER seed_dev.py:
    python manage.py shell < scripts/seed_parent_demo.py

Creates, for school `kjs`:
  - fee structure (Tuition 500,000 + Lunch 120,000) and invoices for P5
  - a 200,000 cash payment for Amina
  - 10 recent school days of attendance for Amina (mixed statuses)
  - a published report card with marks for Amina (Brian's marks are NOT published)
  - a timetable for P5 Blue
  - guardian Rose (0700111222 / RosePass12345!) — mother of Amina and Brian, may pay
  - guardian Grace (0700333444 / GracePass12345!) — mother of Carol, view-only
"""
import datetime

from apps.academics_structure.models import Stream, Subject, Term
from apps.accounts.models import UserAccount
from apps.assessments.models import ReportCard, TermResult
from apps.attendance.models import PupilAttendance
from apps.core.db import sync_db_session_tenant
from apps.core.tenant_context import set_current_school_id
from apps.fees.models import FeeItem, FeeStructure
from apps.fees.services import generate_invoices_for_term
from apps.guardians.models import Guardian
from apps.guardians.services import link_guardian_to_pupil
from apps.parent_portal.services import create_portal_account
from apps.payments.services import record_payment
from apps.pupils.models import Enrollment, Pupil
from apps.staff.models import Staff
from apps.tenancy.models import School
from apps.timetable.models import TimetableSlot

school = School.objects.get(short_code="kjs")
set_current_school_id(str(school.id)); sync_db_session_tenant(str(school.id))
admin = UserAccount.objects.get(school=school, username_or_phone="admin_a")

today = datetime.date.today()
term = Term.objects.get(name="Term 1")
term.start_date = today - datetime.timedelta(days=60); term.end_date = today + datetime.timedelta(days=50); term.is_current = True; term.save()
stream = Stream.objects.get(name="P5 Blue")
p5 = stream.class_level
math, eng = Subject.objects.get(name="Mathematics"), Subject.objects.get(name="English")
pupils = {p.first_name: p for p in Pupil.objects.all()}

fs, _ = FeeStructure.objects.get_or_create(school=school, academic_year=term.academic_year, term=term, class_level=p5, name="P5 Term 1", defaults={"status": "published"})
if not fs.items.exists():
    FeeItem.objects.create(school=school, fee_structure=fs, name="Tuition", amount_minor_units=500000)
    FeeItem.objects.create(school=school, fee_structure=fs, name="Lunch", amount_minor_units=120000)
if fs.status != "published":
    fs.status = "published"; fs.save()
try:
    generate_invoices_for_term(fee_structure=fs, actor=admin)
except Exception as e:
    print("invoices:", e)
try:
    record_payment(pupil=pupils["Amina"], amount_minor_units=200000, method="cash", actor=admin)
except Exception as e:
    print("payment:", e)

enr = Enrollment.objects.get(pupil=pupils["Amina"], status="active")
statuses = ["present", "present", "late", "present", "absent", "present", "present", "excused", "present", "present"]
d, i = today, 0
while i < 10:
    d -= datetime.timedelta(days=1)
    if d.weekday() < 5:
        PupilAttendance.objects.get_or_create(school=school, pupil=pupils["Amina"], date=d, defaults={"enrollment": enr, "status": statuses[i]})
        i += 1

for who, (m, e) in {"Amina": (88, 76), "Brian": (64, 71)}.items():
    for subj, score, grade, pos in ((math, m, "A" if m >= 80 else "C", 1 if m > 80 else 3), (eng, e, "B" if e >= 70 else "C", 2)):
        TermResult.objects.get_or_create(school=school, pupil=pupils[who], subject=subj, term=term,
                                         defaults={"final_score": score, "grade_label": grade, "class_position": pos})
ReportCard.objects.get_or_create(school=school, pupil=pupils["Amina"], term=term, version=1, defaults={"attendance_percent_snapshot": 80})

teacher = Staff.objects.get(staff_number="T001")
for day in range(1, 6):
    for period, (subj, start, end) in enumerate(((math, "08:00", "08:40"), (eng, "08:40", "09:20")), start=1):
        TimetableSlot.objects.get_or_create(
            school=school, stream=stream, term=term, day_of_week=day, period_number=period,
            defaults={"subject": subj, "staff": teacher, "start_time": start, "end_time": end, "room": "P5B"},
        )

def guardian(first, last, phone, password, pupil_names, level):
    g, created = Guardian.objects.get_or_create(school=school, phone=phone, defaults={"first_name": first, "last_name": last})
    for n in pupil_names:
        try:
            link_guardian_to_pupil(pupil=pupils[n], guardian=g, actor=admin, relationship_type="mother", permission_level=level)
        except Exception as e:
            print("link:", n, e)
    if not g.user_account_id:
        create_portal_account(guardian=g, actor=admin, password=password)

guardian("Rose", "Namuli", "0700111222", "RosePass12345!", ["Amina", "Brian"], "full")
guardian("Grace", "Atim", "0700333444", "GracePass12345!", ["Carol"], "view_only")
print("parent demo seeded")
