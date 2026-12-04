"""
Load-test data: a school `lt` with LT_PUPILS pupils (default 3000), built with bulk inserts.

    LT_PUPILS=3000 python manage.py shell < scripts/loadtest_seed.py

Creates 7 classes x 2 streams, 6 subjects, a current term, published fees per class, invoices for every pupil, a
confirmed payment for ~60 %, 20 school days of attendance, and 3 assessments per subject-stream with a mark per pupil.
Staff: admin_lt, bursar_lt, teacher_lt (assigned to P5 A).  Parents: 0771000001..0771000050 (all password LoadPass123!).
Staff password: StrongPass123!   School code: lt
"""
import datetime, os, random, uuid

from django.contrib.auth.hashers import make_password
from django.utils import timezone

from apps.academics_structure.models import AcademicYear, ClassLevel, Stream, Subject, Term
from apps.accounts.models import UserAccount
from apps.assessments.models import Assessment, AssessmentScore
from apps.attendance.models import PupilAttendance
from apps.core.db import sync_db_session_tenant
from apps.core.tenant_context import set_current_school_id
from apps.fees.models import FeeItem, FeeStructure, Invoice, InvoiceLine
from apps.guardians.models import Guardian, PupilGuardian
from apps.payments.models import Payment, PaymentAllocation
from apps.pupils.models import Enrollment, Pupil
from apps.staff.models import Staff, TeacherAssignment
from apps.tenancy.models import School

N = int(os.environ.get("LT_PUPILS", "3000"))
random.seed(7)
school, _ = School.objects.get_or_create(short_code=os.environ.get("LT_CODE", "lt"), defaults={"name": "Load Test Primary"})
set_current_school_id(str(school.id)); sync_db_session_tenant(str(school.id))
if Pupil.objects.exists():
    print("loadtest school already seeded:", Pupil.objects.count(), "pupils"); raise SystemExit
today = datetime.date.today()
S = {"school": school}
hashed = make_password("StrongPass123!"); parent_hash = make_password("LoadPass123!")

year = AcademicYear.objects.create(name="LT 2026", start_date=today - datetime.timedelta(days=120), end_date=today + datetime.timedelta(days=200), is_current=True, **S)
term = Term.objects.create(academic_year=year, name="Term 1", sequence=1, start_date=today - datetime.timedelta(days=60), end_date=today + datetime.timedelta(days=50), is_current=True, **S)
levels = [ClassLevel.objects.create(name=f"P{i}", sequence=i, **S) for i in range(1, 8)]
streams = [Stream.objects.create(class_level=l, academic_year=year, name=n, **S) for l in levels for n in ("A", "B")]
subjects = [Subject.objects.create(name=n, code=n[:3].upper(), **S) for n in ("Mathematics", "English", "Science", "Social Studies", "Religious Education", "Luganda")]
fee_by_level = {}
for l in levels:
    fs = FeeStructure.objects.create(academic_year=year, term=term, class_level=l, name=f"{l.name} Term 1", status="published", **S)
    items = [FeeItem.objects.create(fee_structure=fs, name=n, amount_minor_units=a, **S) for n, a in (("Tuition", 450000), ("Lunch", 120000), ("Exam fee", 30000))]
    fee_by_level[l.id] = (fs, items)

for u, role in (("admin_lt", "school_admin"), ("bursar_lt", "bursar"), ("teacher_lt", "teacher")):
    acct = UserAccount.objects.create(username_or_phone=u, school=school, role=role, password=hashed)
    Staff.objects.create(user_account=acct, staff_number=u, first_name=u.split("_")[0].title(), last_name="Test", **S)
teacher = Staff.objects.get(staff_number="teacher_lt")
p5a = next(s for s in streams if s.class_level.name == "P5" and s.name == "A")
TeacherAssignment.objects.create(staff=teacher, subject=subjects[0], stream=p5a, term=term, is_class_teacher=True, **S)

firsts = ["Amina", "Brian", "Carol", "David", "Esther", "Faith", "Gloria", "Henry", "Irene", "Joel", "Kevin", "Lydia", "Moses", "Nancy", "Owen", "Peace"]
lasts = ["Namuli", "Ssemwogerere", "Atim", "Mugisha", "Nakato", "Okello", "Kato", "Namatovu", "Odong", "Tumusiime"]
pupils, enrolls, invoices, lines, payments, allocs, att, assess, scores = [], [], [], [], [], [], [], [], []
now = timezone.now()
per_stream = -(-N // len(streams))
school_days = [today - datetime.timedelta(days=i) for i in range(1, 40) if (today - datetime.timedelta(days=i)).weekday() < 5][:20]
assessments = {}
for st in streams:
    for sub in subjects:
        for k in range(3):
            a = Assessment(term=term, subject=sub, class_level=None, stream=st, name=f"{sub.name} test {k + 1}", assessment_type="test", max_score=100, weight_percent=(34 if k == 2 else 33), date=school_days[k], **S)
            assessments[(st.id, sub.id, k)] = a; assess.append(a)
i = 0
for st in streams:
    fs, items = fee_by_level[st.class_level_id]
    total = sum(x.amount_minor_units for x in items)
    for _ in range(per_stream):
        if i >= N: break
        i += 1
        p = Pupil(admission_number=f"LT/{i:05d}", first_name=random.choice(firsts), last_name=random.choice(lasts), sex=random.choice("MF"), status="active", admission_date=year.start_date, **S)
        pupils.append(p)
        e = Enrollment(pupil=p, academic_year=year, class_level=st.class_level, stream=st, enrollment_type="new", start_date=year.start_date, status="active", **S)
        enrolls.append(e)
        inv = Invoice(pupil=p, term=term, total_amount_minor_units=total, status="open", generated_from_fee_structure=fs, **S)
        invoices.append(inv)
        pl = [InvoiceLine(invoice=inv, fee_item=x, description=x.name, amount_minor_units=x.amount_minor_units, line_type="fee_item", **S) for x in items]
        lines += pl
        if random.random() < 0.6:
            amt = total if random.random() < 0.5 else total // 2
            pay = Payment(pupil=p, amount_minor_units=amt, method="cash", status="confirmed", paid_at=now, **S)
            payments.append(pay)
            left = amt
            for ln in pl:
                part = min(left, ln.amount_minor_units)
                if part > 0: allocs.append(PaymentAllocation(payment=pay, invoice_line=ln, amount_minor_units=part, **S))
                left -= part
        for d in school_days:
            att.append((p, e, d, random.choices(["present", "absent", "late"], [90, 6, 4])[0]))
        for sub in subjects:
            for k in range(3):
                scores.append(AssessmentScore(assessment=assessments[(st.id, sub.id, k)], pupil=p, score=random.randint(25, 98), status="present", entered_at=now, **S))
B = 2000
Pupil.objects.bulk_create(pupils, batch_size=B); Enrollment.objects.bulk_create(enrolls, batch_size=B)
Invoice.objects.bulk_create(invoices, batch_size=B); InvoiceLine.objects.bulk_create(lines, batch_size=B)
Payment.objects.bulk_create(payments, batch_size=B); PaymentAllocation.objects.bulk_create(allocs, batch_size=B)
PupilAttendance.objects.bulk_create([PupilAttendance(pupil=p, enrollment=e, date=d, status=s, **S) for p, e, d, s in att], batch_size=B)
Assessment.objects.bulk_create(assess); AssessmentScore.objects.bulk_create(scores, batch_size=B)
for n in range(1, 51):
    g = Guardian.objects.create(first_name="Parent", last_name=str(n), phone=f"0771{n:06d}", **S)
    acct = UserAccount.objects.create(username_or_phone=g.phone, school=school, role="parent", password=parent_hash)
    g.user_account = acct; g.save()
    for p in pupils[(n - 1) * 3:(n - 1) * 3 + 2]:
        PupilGuardian.objects.create(pupil=p, guardian=g, relationship_type="mother", permission_level="view_only", **S)
print("seeded", len(pupils), "pupils,", len(invoices), "invoices,", len(att), "attendance rows,", len(scores), "marks")
