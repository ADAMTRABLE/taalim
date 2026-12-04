"""
Frontend Phase 11 demo data (run AFTER seed_dev.py):  python manage.py shell < scripts/seed_phase11_demo.py
Adds: a second class (P6) with one pupil, teacher_a as P5 Blue's CLASS teacher, and three staff logins:
nurse_a (other_staff), lib_a (librarian), store_a (store officer). Password StrongPass123! for all.
"""
from rest_framework.test import APIClient
from apps.tenancy.models import School
from apps.core.tenant_context import set_current_school_id
from apps.core.db import sync_db_session_tenant
from apps.staff.models import TeacherAssignment

school = School.objects.get(short_code="kjs")
set_current_school_id(str(school.id)); sync_db_session_tenant(str(school.id))

c = APIClient(HTTP_HOST="localhost")
r = c.post("/api/v1/auth/login/", {"school": "kjs", "username_or_phone": "admin_a", "password": "StrongPass123!"}, format="json")
c.credentials(HTTP_AUTHORIZATION="Bearer " + r.json()["access"])
def get(url): return c.get(url).json()
def post(url, body):
    r = c.post(url, body, format="json"); print(url, r.status_code, str(r.content[:100])); return r.json() if r.content else {}

# every API request clears the tenant context, so set it again before touching the ORM
set_current_school_id(str(school.id)); sync_db_session_tenant(str(school.id))
for a in TeacherAssignment.objects.select_related("staff__user_account"):
    if a.staff.user_account.username_or_phone == "teacher_a" and not a.is_class_teacher:
        a.is_class_teacher = True
        a.save(update_fields=["is_class_teacher", "updated_at"])
print("class-teacher flags:", list(TeacherAssignment.objects.values_list("staff__user_account__username_or_phone", "is_class_teacher")))

year = get("/api/v1/academics/academic-years/")["results"][0]
if not any(l["name"] == "P6" for l in get("/api/v1/academics/class-levels/")["results"]):
    p6 = post("/api/v1/academics/class-levels/", {"name": "P6", "sequence": 6})
    st6 = post("/api/v1/academics/streams/", {"class_level": p6["id"], "academic_year": year["id"], "name": "P6 Red"})
    post("/api/v1/pupils/admit/", {"admission_number": "KJS/26/101", "first_name": "Esther", "last_name": "Kiggundu",
                                   "academic_year": year["id"], "stream": st6["id"], "class_level": p6["id"]})
from apps.accounts.models import UserAccount
for user, role, no, first, last in [("nurse_a", "other_staff", "N001", "Ann", "Nabirye"), ("lib_a", "librarian", "L001", "Lydia", "Namuli"), ("store_a", "store_officer", "S001", "Sam", "Opio")]:
    set_current_school_id(str(school.id)); sync_db_session_tenant(str(school.id))
    if UserAccount.objects.filter(username_or_phone=user).exists():
        continue
    post("/api/v1/staff/", {"username_or_phone": user, "password": "StrongPass123!", "role": role, "staff_number": no, "first_name": first, "last_name": last})
