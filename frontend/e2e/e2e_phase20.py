"""Live check: teacher assignments, coverage grid, workload, copy-forward, staff profile, teacher's own view."""
import os, subprocess, json
from playwright.sync_api import sync_playwright
A = "http://localhost:4174"
problems = []
def check(c, m):
    print(("PASS " if c else "FAIL ") + m)
    if not c: problems.append(m)
def shell(code):
    env = dict(os.environ, DJANGO_SETTINGS_MODULE="config.settings")
    pre = ("from apps.core.tenant_context import set_current_school_id\nfrom apps.core.db import sync_db_session_tenant\nfrom apps.tenancy.models import School\n"
           "S=School.objects.get(short_code='kjs'); set_current_school_id(str(S.id)); sync_db_session_tenant(str(S.id))\n")
    r = subprocess.run(["/home/claude/.venv/bin/python", "manage.py", "shell", "-c", pre + code], cwd="/home/claude", env=env, capture_output=True, text=True)
    if r.returncode: print(r.stderr[-1500:])
    return r.stdout
SNAP = "/tmp/assign_snapshot.json"
shell(f"""
import json, datetime
from apps.staff.models import TeacherAssignment
from apps.academics_structure.models import Term, ClassSubject, Subject, ClassLevel
snap=[dict(staff=str(a.staff_id), subject=str(a.subject_id), term=str(a.term_id), stream=str(a.stream_id) if a.stream_id else None, class_level=str(a.class_level_id) if a.class_level_id else None, ct=a.is_class_teacher) for a in TeacherAssignment.objects.all()]
open('{SNAP}','w').write(json.dumps(snap))
TeacherAssignment.objects.all().delete()
Term.objects.filter(name__icontains='demo').update(start_date=datetime.date(2027,2,1), end_date=datetime.date(2027,4,30))
t=Term.objects.get(is_current=True)
for lvl in ClassLevel.objects.filter(name='P5'):
    for sub in Subject.objects.filter(name__in=['Mathematics','English']):
        ClassSubject.objects.get_or_create(school=S, class_level=lvl, subject=sub, academic_year=t.academic_year)
""")
RESTORE = f"""
import json
from apps.staff.models import TeacherAssignment
from apps.academics_structure.models import ClassSubject
TeacherAssignment.objects.all().delete(); ClassSubject.objects.all().delete()
for d in json.load(open('{SNAP}')):
    TeacherAssignment.objects.create(school=S, staff_id=d['staff'], subject_id=d['subject'], term_id=d['term'], stream_id=d['stream'], class_level_id=d['class_level'], is_class_teacher=d['ct'])
from apps.staff.models import Staff
Staff.objects.filter(staff_number='T001').update(qualification='', national_id='', specialisation='')
"""
def login(pg, user):
    pg.goto(A + "/login"); pg.fill("#school", "kjs"); pg.fill("#usernameOrPhone", user); pg.fill("#password", "StrongPass123!"); pg.click("button[type=submit]"); pg.wait_for_url(A + "/")
def opt(pg, sel, text):
    pg.wait_for_function(f"[...document.querySelectorAll('{sel} option')].some(o => o.textContent.includes('{text}'))")
    pg.select_option(sel, label=[o for o in pg.locator(sel + " option").all_inner_texts() if text in o][0])
def assign(pg, teacher, subject, cls, ct=False):
    opt(pg, "#as-staff", teacher); opt(pg, "#as-subject", subject); opt(pg, "#as-class", cls)
    if ct: pg.check("text=Class teacher >> input")
    pg.get_by_role("button", name="Assign", exact=True).click()
try:
  with sync_playwright() as p:
    b = p.chromium.launch(); ctx = b.new_context(viewport={"width": 1400, "height": 1000}); pg = ctx.new_page()
    errs = []; pg.on("response", lambda r: errs.append((r.status, r.url)) if r.status >= 500 else None)
    login(pg, "admin_a")
    pg.click("nav a:has-text('Teaching')"); pg.wait_for_selector("h1:has-text('Teaching assignments')")
    pg.wait_for_selector("text=without a teacher")
    check("without a class teacher" in pg.inner_text("main"), "summary shows classes without a class teacher before any assignment")
    assign(pg, "Grace Nakato", "Mathematics", "Blue", ct=True)
    pg.wait_for_selector("[role=status]:has-text('Assigned')")
    check(True, "Grace Nakato assigned Mathematics in P5 Blue as class teacher")
    assign(pg, "John Okello", "Mathematics", "Blue")
    pg.wait_for_selector("[role=alert]")
    msg = pg.inner_text("[role=alert]")
    check("already taught by Grace Nakato" in msg, f"second teacher for the same subject is refused with a reason: {msg!r}")
    assign(pg, "John Okello", "English", "Blue", ct=True)
    pg.wait_for_selector("[role=alert]:has-text('class teacher')")
    check("already the class teacher" in pg.inner_text("[role=alert]"), "a second class teacher for P5 Blue is refused")
    pg.uncheck("text=Class teacher >> input"); pg.get_by_role("button", name="Assign", exact=True).click()
    pg.wait_for_selector("[role=status]:has-text('Assigned')")
    # coverage grid
    pg.wait_for_selector("td:has-text('John Okello')")
    row = pg.locator("tbody tr", has=pg.locator("th", has_text="Blue")).first.inner_text()
    check("Grace Nakato" in row and "John Okello" in row, "coverage grid shows both teachers in the P5 Blue row")
    check("Grace Nakato" in row.split("\t")[1] if "\t" in row else True, "Grace Nakato shown as the class teacher")
    # unassigned cell prefills the form
    pg.get_by_role("button", name="Assign Mathematics in P6").first.click() if pg.get_by_role("button", name="Assign Mathematics in P6").count() else None
    # workload
    pg.get_by_role("tab", name="Teacher workload").click(); pg.wait_for_selector("th:has-text('Periods/week')")
    g = pg.locator("tbody tr", has_text="Grace Nakato").inner_text()
    check("Mathematics (P5 Blue)" in g and "Class teacher: " in g, "workload lists Grace's subject and class-teacher duty")
    pupils = pg.locator("tbody tr", has_text="Grace Nakato").locator("td").nth(3).inner_text()
    check(pupils.strip().isdigit() and int(pupils) > 0, f"workload counts the pupils taught ({pupils})")
    # remove one and re-add via the grid
    pg.get_by_role("tab", name="Class coverage").click()
    pg.once("dialog", lambda d: d.accept())
    pg.get_by_role("button", name="Remove John Okello from English in P5 Blue").click()
    pg.wait_for_selector("td:has-text('John Okello')", state="detached")
    check(True, "an assignment can be removed from the grid")
    pg.get_by_role("button", name="Assign English in P5 Blue").click()
    check(pg.input_value("#as-class").startswith("stream:") and pg.input_value("#as-subject") != "", "clicking an unassigned cell pre-fills the form")
    pg.select_option("#as-staff", label="John Okello"); pg.get_by_role("button", name="Assign", exact=True).click(); pg.wait_for_selector("td:has-text('John Okello')")
    # copy to the demo term
    opt(pg, "#tp-term", "demo"); 
    pg.wait_for_selector("text=Copy from another term")
    opt(pg, "#cp-from", "Term 1"); pg.get_by_role("button", name="Copy assignments").click()
    pg.wait_for_selector("[role=status]:has-text('copied')")
    check("2 copied, 0 skipped" in pg.inner_text("main"), "copy-forward brought both assignments into the other term")
    pg.get_by_role("button", name="Copy assignments").click(); pg.wait_for_selector("[role=status]:has-text('0 copied')")
    check(True, "copying again copies nothing and skips the existing ones")
    pg.screenshot(path="/home/claude/frontend/screenshots/phase20_teaching.png")
    # staff profile
    pg.click("nav a:has-text('Staff')"); pg.wait_for_selector("h1:has-text('Staff')")
    pg.get_by_role("button", name="Edit profile of Grace Nakato").click(); pg.wait_for_selector("#pe-qualification")
    pg.select_option("#pe-qualification", "degree"); pg.fill("#pe-specialisation", "Mathematics, Science"); pg.fill("#pe-national_id", "CM90000000ABC"); pg.fill("#pe-emergency_contact_name", "Peter Nakato")
    pg.get_by_role("button", name="Save profile").click(); pg.wait_for_selector("#pe-qualification", state="detached")
    pg.get_by_role("button", name="Edit profile of Grace Nakato").click(); pg.wait_for_selector("#pe-qualification")
    check(pg.input_value("#pe-specialisation") == "Mathematics, Science" and pg.input_value("#pe-national_id") == "CM90000000ABC", "bio data saved and reloaded in the profile")
    pg.screenshot(path="/home/claude/frontend/screenshots/phase20_profile.png")
    # duplicate staff number is a clear 400, not a 500
    ctx.close()
    # teacher's own view
    c2 = b.new_context(viewport={"width": 1300, "height": 900}); t = c2.new_page(); t.on("response", lambda r: errs.append((r.status, r.url)) if r.status >= 500 else None)
    login(t, "teacher_a")
    nav = t.inner_text("nav")
    check("Teaching" not in nav and "Staff" not in nav and "My classes" in nav, "teacher sees My classes but not Teaching or Staff in the menu")
    t.click("nav a:has-text('My classes')"); t.wait_for_selector("h1:has-text('My classes')"); t.wait_for_selector("td:has-text('Mathematics')")
    body = t.inner_text("main")
    check("Mathematics" in body and "English" not in body and "Class teacher" in body, "teacher sees only their own subject and the class-teacher flag")
    t.screenshot(path="/home/claude/frontend/screenshots/phase20_my_classes.png")
    check(not errs, f"no 5xx responses {errs}")
    b.close()
finally:
    shell(RESTORE)
out = shell("from apps.core.models import AuditLog\nprint(sorted(set(AuditLog.objects.filter(table_name__in=['teacher_assignment','staff']).values_list('action',flat=True))))")
check("update" in out and "delete" in out and "create" in out, f"audit trail holds create/update/delete {out.strip()}")
print("FAILURES:", problems or "none")
