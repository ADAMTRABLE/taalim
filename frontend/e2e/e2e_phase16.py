"""Live check: exam kinds + sessions, marks gated by session, AB/EX, Excel upload preview/confirm, moderation, publish gate."""
import io, os, subprocess
from openpyxl import Workbook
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
CLEAN = "from apps.assessments.models import *\nScoreHistory.objects.all().delete(); ReportCard.objects.all().delete(); TermResult.objects.all().delete(); AssessmentScore.objects.all().delete(); Assessment.objects.filter(name__startswith='E2E').delete(); Assessment.objects.filter(name__startswith='Audit').delete(); ExamSession.objects.filter(name__startswith='E2E').delete(); AssessmentType.objects.filter(name__startswith='E2E').delete()"
shell(CLEAN)
roster = shell("""
from apps.pupils.models import Enrollment
from apps.academics_structure.models import Term
t=Term.objects.get(is_current=True)
st=Enrollment.objects.filter(pupil__first_name='Amina', academic_year=t.academic_year).first().stream
print(st.name+'|'+';'.join(e.pupil.admission_number+'='+e.pupil.first_name for e in Enrollment.objects.filter(stream=st, academic_year=t.academic_year)))
""").strip().split("|", 1)
stream_name = roster[0].split()[-1] if roster else ""; pairs = dict(x.split("=") for x in roster[1].split(";")) if len(roster) > 1 else {}
print("class:", stream_name, "pupils:", pairs)
adms = list(pairs)
def sheet(rows, name="marks.xlsx"):
    wb = Workbook(); ws = wb.active; ws.append(["Admission number", "Pupil", "Mark (out of 50)"])
    for r in rows: ws.append(r)
    p = f"/tmp/{name}"; wb.save(p); return p
with sync_playwright() as p:
    b = p.chromium.launch(); ctx = b.new_context(viewport={"width": 1300, "height": 1100}, accept_downloads=True); pg = ctx.new_page()
    errs = []; pg.on("response", lambda r: errs.append((r.status, r.url)) if r.status >= 500 else None)
    pg.on("response", lambda r: print("   400:", r.url[-40:], r.text()[:300]) if r.status == 400 else None)
    pg.goto(A + "/login"); pg.fill("#school", "kjs"); pg.fill("#usernameOrPhone", "admin_a"); pg.fill("#password", "StrongPass123!"); pg.click("button[type=submit]")
    pg.wait_for_url(A + "/"); pg.wait_for_selector("nav a")
    link = lambda t: pg.click(f"nav a:has-text('{t}')")
    # ---- exam setup ----
    link("Exam setup"); pg.wait_for_selector("h1:has-text('Exam setup')")
    pg.fill("#ty-name", "E2E Test"); pg.click("button:has-text('Add kind')"); pg.wait_for_selector("li:has-text('E2E Test')")
    pg.fill("#ty-name", "E2E Test"); pg.click("button:has-text('Add kind')"); pg.wait_for_selector("[role=alert]:has-text('already have')")
    check(True, "a duplicate kind is refused in plain words")
    pg.fill("#se-name", "E2E Mid term"); pg.click("button:has-text('Create session')"); pg.wait_for_selector("text=E2E Mid term")
    check(pg.locator("[data-testid=session-status]").first.inner_text().lower() == "draft", "a new session starts as Draft")
    # ---- create assessment in the session from the Marks page ----
    link("Marks"); pg.wait_for_selector("#marks-class")
    pg.wait_for_function("document.querySelectorAll('#marks-class option').length > 1")
    opts = pg.locator("#marks-class option").all_inner_texts(); mine = [o for o in opts if stream_name in o][0]
    pg.select_option("#marks-class", label=mine); pg.select_option("#marks-subject", index=1)
    pg.get_by_role("button", name="New assessment").click()
    pg.fill("#as-name", "E2E Quiz"); pg.select_option("#as-type", label="E2E Test"); pg.select_option("#as-session", index=1)
    pg.fill("#as-max", "50"); pg.fill("#as-weight", "100"); pg.get_by_role("button", name="Create assessment").click()
    try:
        pg.wait_for_selector("text=Upload marks from Excel or CSV", timeout=8000)
    except Exception:
        pg.screenshot(path="/tmp/dbg.png"); print(pg.inner_text("main")[:900]); raise
    check(pg.locator("text=Marks not open yet").count() > 0, "marks are blocked while the session is a draft")
    # open marks
    link("Exam setup"); pg.get_by_role("button", name="Open marks").first.click(); pg.wait_for_selector("[data-testid=session-status]:has-text('Marks open')")
    check(True, "head teacher opens marks")
    link("Marks"); pg.select_option("#marks-class", label=mine); pg.select_option("#marks-subject", index=1)
    pg.get_by_role("tab", name="E2E Quiz").click(); pg.wait_for_selector("text=Upload marks from Excel or CSV")
    # ---- AB / EX by hand ----
    first = pg.locator("tbody tr").first; second = pg.locator("tbody tr").nth(1)
    first.locator("input[type=number]").fill("40"); first.locator("input[type=number]").blur(); first.locator("text=Saved").wait_for()
    second.locator("select").select_option("absent"); second.locator("text=Saved").wait_for()
    check(second.locator("input[type=number]").count() == 0, "marking a pupil absent saves immediately and hides the mark box")
    # ---- template download ----
    with pg.expect_download() as dl:
        pg.get_by_role("button", name="Download class sheet").click()
    check(dl.value.suggested_filename.endswith(".xlsx"), f"class sheet downloads ({dl.value.suggested_filename})")
    # ---- upload with errors, then clean ----
    bad = sheet([[adms[0], "", 45], ["NOPE-1", "", 10], [adms[1], "", 99]], "bad.xlsx")
    pg.set_input_files("input[aria-label='Marks file']", bad); pg.get_by_role("button", name="Check file").click()
    pg.wait_for_selector("text=Nothing is saved until the file is clean")
    txt = pg.inner_text("main")
    check("not in this class" in txt and "between 0 and 50" in txt, "bad rows are explained row by row")
    check(pg.get_by_role("button", name="Save").count() == 0, "no save button while there are errors")
    good = sheet([[adms[0], "", 45], [adms[1], "", "EX"]] + [[a, "", 30] for a in adms[2:]], "good.xlsx")
    pg.set_input_files("input[aria-label='Marks file']", good); pg.get_by_role("button", name="Check file").click()
    pg.wait_for_selector("text=Ready to save"); pg.get_by_role("button", name=lambda n: n.startswith("Save ") if False else False) if False else None
    pg.locator("button:has-text('Save '):has-text('marks')").click(); pg.wait_for_selector("text=Saved:")
    check(True, "a clean file is saved after confirmation")
    pg.wait_for_timeout(2000)
    print("   grid inputs:", [i.input_value() for i in pg.locator("tbody input[type=number]").all()], "page rows:", pg.locator("tbody tr").count())
    check(pg.locator("tbody tr:has-text('Amina')").locator("input[type=number]").input_value() == "45", "the grid shows the uploaded mark for Amina (45)")
    pg.locator("button:has-text('Show change history')").click(); pg.wait_for_selector("th:has-text('Reason')"); pg.wait_for_timeout(2000)
    hist = pg.inner_text("main"); print("   HIST:", hist[hist.find("WHEN"):][:500].replace("\n"," | "))
    check("Carol Atim\t40\t30" in hist and "David Mugisha\tAB\t30" in hist, "change history shows the hand-entered 40 replaced by the upload")
    # ---- moderation + publish gate ----
    shell("""
from apps.assessments.models import *
from apps.assessments.services import compute_term_results_for_group
from apps.academics_structure.models import Term
from apps.pupils.models import Enrollment
t=Term.objects.get(is_current=True); a=Assessment.objects.get(name='E2E Quiz')
compute_term_results_for_group(term=t, subject_id=str(a.subject_id), stream=a.stream)
""")
    link("Exam setup"); pg.get_by_role("button", name="Close marking").first.click(); pg.wait_for_selector("[data-testid=session-status]:has-text('Marking closed')")
    pg.locator("button[aria-expanded]:has-text('E2E Mid term')").click(); pg.wait_for_selector("text=Checks before moderating"); pg.wait_for_selector("text=/entered/", timeout=10000)
    check("entered" in pg.inner_text("main") and "excused" in pg.inner_text("main"), "moderation shows entered/absent/excused counts")
    link("Report cards"); pg.wait_for_selector("#rc-class")
    pg.select_option("#rc-class", label=[o for o in pg.locator("#rc-class option").all_inner_texts() if stream_name in o][0])
    seen = []
    pg.on("dialog", lambda d: (seen.append(d.message), d.accept()))
    pg.get_by_role("button", name="Publish report cards").click(); pg.wait_for_timeout(2000)
    check("not moderated" in pg.inner_text("main") or any("not moderated" in m for m in seen), "publishing is refused until the session is moderated")
    link("Exam setup"); pg.get_by_role("button", name="Mark as moderated").first.click(); pg.wait_for_selector("[data-testid=session-status]:has-text('Moderated')")
    check(True, "session moved to Moderated")
    pg.screenshot(path="/home/claude/frontend/screenshots/phase16_exams.png")
    # ---- teacher cannot see Exam setup ----
    c2 = b.new_context(); t = c2.new_page(); t.goto(A + "/login"); t.fill("#school", "kjs"); t.fill("#usernameOrPhone", "teacher_a"); t.fill("#password", "StrongPass123!"); t.click("button[type=submit]")
    t.wait_for_url(A + "/"); t.wait_for_selector("nav a")
    check(t.locator("nav a:has-text('Exam setup')").count() == 0, "teachers do not see Exam setup")
    check(not errs, f"no 5xx responses {errs}")
    b.close()
shell(CLEAN)
print("FAILURES:", problems or "none")
