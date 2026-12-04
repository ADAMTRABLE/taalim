"""Live check: year-end rules, annual calculation, ranking, promotion suggestion and decision."""
import os, subprocess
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
CLEAN = "from apps.assessments.models import *\nPromotionDecision.objects.all().delete(); AnnualResult.objects.all().delete(); ResultPolicy.objects.all().delete(); TermResult.objects.filter(subject__name__startswith='E2E').delete(); from apps.academics_structure.models import Subject; Subject.objects.filter(name__startswith='E2E').delete()"
shell(CLEAN)
shell("""
from decimal import Decimal
from apps.academics_structure.models import Term, Subject, AcademicYear
from apps.assessments.models import TermResult
from apps.pupils.models import Enrollment
y=AcademicYear.objects.get(name='2026')
terms=list(Term.objects.filter(academic_year=y).order_by('sequence'))
subj=Subject.objects.create(school=S, name='E2E Maths')
es=list(Enrollment.objects.filter(academic_year=y, stream__name__icontains='Blue'))
for i,e in enumerate(es):
    for t in terms[:2]:
        TermResult.objects.create(school=S, pupil=e.pupil, subject=subj, term=t, final_score=Decimal(90-i*25))
print(len(es), [t.name for t in terms])
""")
with sync_playwright() as p:
    b = p.chromium.launch(); pg = b.new_page(viewport={"width": 1400, "height": 1100})
    errs = []; pg.on("response", lambda r: errs.append((r.status, r.url)) if r.status >= 500 else None)
    pg.on("response", lambda r: print("   400:", r.url[-35:], r.text()[:250]) if r.status == 400 else None)
    pg.goto(A + "/login"); pg.fill("#school", "kjs"); pg.fill("#usernameOrPhone", "admin_a"); pg.fill("#password", "StrongPass123!"); pg.click("button[type=submit]")
    pg.wait_for_url(A + "/"); pg.click("nav a:has-text('Year-end results')"); pg.wait_for_selector("h1:has-text('Year-end results')")
    # weighted must total 100
    pg.select_option("#po-method", "weighted"); pg.wait_for_selector("text=Weight of each term")
    pg.get_by_role("button", name="Save rules").click(); pg.wait_for_selector("[role=alert]")
    check(len(pg.inner_text("[role=alert]")) > 5, "incomplete term weights are refused: " + pg.inner_text("[role=alert]")[:70])
    pg.select_option("#po-method", "average"); pg.fill("#po-avg", "50"); pg.fill("#po-sub", "40")
    pg.get_by_role("checkbox", name="E2E Maths").check()
    pg.get_by_role("button", name="Save rules").click(); pg.wait_for_selector("text=Saved ✓")
    check(True, "rules saved (average of terms, pass mark 50, Maths required)")
    pg.select_option("#an-year", label="2026"); pg.select_option("#an-level", label="P5")
    pg.get_by_role("button", name="Calculate annual results").click(); pg.wait_for_selector("text=Annual results calculated")
    pg.wait_for_selector("tbody tr:has-text('Amina')")
    amina = pg.locator("tbody tr:has-text('Amina')"); last = pg.locator("tbody tr").last
    check("90" in amina.inner_text() and "Promote" in amina.inner_text(), "top pupil: average 90, suggestion Promote")
    txt = pg.inner_text("tbody")
    check("Needs a look" in txt and "below the required 50" in txt, "a weak pupil is flagged with the reason")
    check(amina.locator("td").first.inner_text().strip() == "1", "ranked first")
    # decision
    amina.get_by_role("button", name="Save decision").click(); amina.locator("text=Decided: Promoted").wait_for()
    weak = pg.locator("tbody tr:has-text('Needs a look')").first
    weak.get_by_label("Decision for", exact=False).select_option("repeat")
    weak.get_by_role("button", name="Save decision").click(); weak.locator("[role=alert]").wait_for()
    check("reason" in weak.locator("[role=alert]").inner_text().lower(), "'to repeat' needs a reason")
    weak.locator("input[placeholder=Reason]").fill("Below pass mark in Maths"); weak.get_by_role("button", name="Save decision").click(); weak.locator("text=Decided: To repeat").wait_for()
    check(True, "repeat decision saved with its reason")
    pg.screenshot(path="/home/claude/frontend/screenshots/phase17_annual.png")
    check(not errs, f"no 5xx responses {errs}")
    b.close()
shell(CLEAN)
print("FAILURES:", problems or "none")
