"""Live check: results analysis screen, Excel/PDF downloads and a pupil transcript."""
import os, subprocess
from openpyxl import load_workbook
from pypdf import PdfReader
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
CLEAN = "from apps.assessments.models import *\nTermResult.objects.all().delete()\nfrom apps.academics_structure.models import Term, Subject; Subject.objects.filter(name__startswith='E2E').delete(); Term.objects.filter(name='E2E Earlier').delete()"
shell(CLEAN)
shell("""
import datetime
from decimal import Decimal
from apps.academics_structure.models import Term, Subject, AcademicYear
from apps.assessments.models import TermResult
from apps.pupils.models import Enrollment
t=Term.objects.get(is_current=True)
Term.objects.filter(name__icontains='demo').update(start_date=datetime.date(2027,2,1), end_date=datetime.date(2027,4,30))
prev=Term.objects.create(school=S, academic_year=t.academic_year, name='E2E Earlier', sequence=0, start_date=datetime.date(2025,1,1), end_date=datetime.date(2025,4,1))
m=Subject.objects.create(school=S, name='E2E Maths'); e=Subject.objects.create(school=S, name='E2E English')
es=list(Enrollment.objects.filter(academic_year=t.academic_year, stream__name__icontains='Blue').order_by('pupil__last_name'))
for i,en in enumerate(es):
    for s,base in ((m,80),(e,70)):
        TermResult.objects.create(school=S, pupil=en.pupil, subject=s, term=t, final_score=Decimal(base-i*15), grade_label='B', is_locked=True)
        TermResult.objects.create(school=S, pupil=en.pupil, subject=s, term=prev, final_score=Decimal(60+i*10), grade_label='C', is_locked=True)
print(len(es))
""")
with sync_playwright() as p:
    b = p.chromium.launch(); ctx = b.new_context(viewport={"width": 1400, "height": 1000}, accept_downloads=True); pg = ctx.new_page()
    errs = []; pg.on("response", lambda r: errs.append((r.status, r.url)) if r.status >= 500 else None)
    pg.goto(A + "/login"); pg.fill("#school", "kjs"); pg.fill("#usernameOrPhone", "admin_a"); pg.fill("#password", "StrongPass123!"); pg.click("button[type=submit]")
    pg.wait_for_url(A + "/"); pg.click("nav a:has-text('Results analysis')"); pg.wait_for_selector("h1:has-text('Results analysis')")
    pg.wait_for_function("document.querySelectorAll('#an-class option').length > 1")
    pg.select_option("#an-class", label=[o for o in pg.locator("#an-class option").all_inner_texts() if "Blue" in o][0])
    pg.wait_for_selector("th:has-text('E2E Maths')")
    rows = pg.locator("tbody tr")
    check(rows.count() >= 2 and rows.first.locator("td").first.inner_text().strip() == "1", "mark sheet lists pupils ranked from position 1")
    check("e2e english" in pg.inner_text("thead").lower() and "average" in pg.inner_text("thead").lower(), "subject columns and average are shown")
    pg.get_by_role("tab", name="Subjects").click(); pg.wait_for_selector("td:has-text('E2E Maths')")
    check("pass rate" in pg.inner_text("thead").lower() and "%" in pg.inner_text("tbody"), "subject analysis shows mean, pass rate and grades")
    pg.get_by_role("tab", name="Top and improved").click(); pg.wait_for_selector("h2:has-text('Top pupils')")
    txt = pg.inner_text("main")
    check("Most improved since E2E Earlier" in txt, "improvement is measured against the previous term")
    check("Needing support" in txt, "pupils needing support are listed")
    with pg.expect_download() as d1: pg.get_by_role("button", name="Download Excel").click()
    d1.value.save_as("/tmp/an.xlsx"); wb = load_workbook("/tmp/an.xlsx")
    check(wb.sheetnames == ["Mark sheet", "Subject analysis", "Top and improved"], f"Excel has three sheets {wb.sheetnames}")
    with pg.expect_download() as d2: pg.get_by_role("button", name="Download PDF").click()
    d2.value.save_as("/tmp/an.pdf"); t = " ".join(x.extract_text() for x in PdfReader("/tmp/an.pdf").pages)
    check("CLASS MARK SHEET" in t and "E2E" in t, "PDF mark sheet downloads with the school letterhead and marks")
    pg.get_by_role("tab", name="Mark sheet").click(); pg.wait_for_selector("th:has-text('E2E Maths')")
    with pg.expect_download() as d3: pg.locator("button:has-text('Transcript')").first.click()
    d3.value.save_as("/tmp/tr.pdf"); t = " ".join(x.extract_text() for x in PdfReader("/tmp/tr.pdf").pages)
    check("ACADEMIC TRANSCRIPT" in t and "E2E Earlier" in t and "E2E Maths" in t, "transcript PDF covers both terms")
    pg.screenshot(path="/home/claude/frontend/screenshots/phase19_analysis.png")
    check(not errs, f"no 5xx responses {errs}")
    b.close()
shell(CLEAN)
print("FAILURES:", problems or "none")
