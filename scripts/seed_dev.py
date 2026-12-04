"""Dev seed: run via `python manage.py shell < scripts/seed_dev.py`. Idempotent-ish; builds a small school through the real API."""
from rest_framework.test import APIClient
from apps.tenancy.models import School
from apps.accounts.models import UserAccount
from apps.core.tenant_context import set_current_school_id
from django.db import connection

school, _ = School.objects.get_or_create(short_code="kjs", defaults={"name": "Kampala Junior School"})
set_current_school_id(str(school.id))
from apps.core.db import sync_db_session_tenant
sync_db_session_tenant(str(school.id))
if not UserAccount.objects.filter(username_or_phone="admin_a").exists():
    UserAccount.objects.create_user(username_or_phone="admin_a", password="StrongPass123!", school=school, role="school_admin")

c = APIClient(HTTP_HOST="localhost")
r = c.post("/api/v1/auth/login/", {"school": "kjs", "username_or_phone": "admin_a", "password": "StrongPass123!"}, format="json")
assert r.status_code == 200, r.content
c.credentials(HTTP_AUTHORIZATION="Bearer " + r.json()["access"])
def post(url, body):
    r = c.post(url, body, format="json"); print(url, r.status_code, str(r.content[:120])); return r.json()
yr = post("/api/v1/academics/academic-years/", {"name": "2026", "start_date": "2026-02-01", "end_date": "2026-12-05", "is_current": True})
term = post("/api/v1/academics/terms/", {"academic_year": yr["id"], "name": "Term 1", "sequence": 1, "start_date": "2026-02-01", "end_date": "2026-05-01", "is_current": True})
cl = post("/api/v1/academics/class-levels/", {"name": "P5", "sequence": 5})
st = post("/api/v1/academics/streams/", {"class_level": cl["id"], "academic_year": yr["id"], "name": "P5 Blue"})
sub1 = post("/api/v1/academics/subjects/", {"name": "Mathematics", "code": "MTC"})
sub2 = post("/api/v1/academics/subjects/", {"name": "English", "code": "ENG"})
t1 = post("/api/v1/staff/", {"username_or_phone": "teacher_a", "password": "StrongPass123!", "role": "teacher", "staff_number": "T001", "first_name": "Grace", "last_name": "Nakato"})
t2 = post("/api/v1/staff/", {"username_or_phone": "teacher_b", "password": "StrongPass123!", "role": "teacher", "staff_number": "T002", "first_name": "John", "last_name": "Okello"})
post("/api/v1/staff/teacher-assignments/", {"staff": t1["id"], "subject": sub1["id"], "stream": st["id"], "term": term["id"]})
post("/api/v1/staff/teacher-assignments/", {"staff": t2["id"], "subject": sub2["id"], "stream": st["id"], "term": term["id"]})
for i, (f, l) in enumerate([("Amina", "Namuli"), ("Brian", "Ssemwogerere"), ("Carol", "Atim"), ("David", "Mugisha")], 1):
    post("/api/v1/pupils/admit/", {"admission_number": f"KJS/26/{i:03d}", "first_name": f, "last_name": l, "academic_year": yr["id"], "stream": st["id"], "class_level": cl["id"]})
