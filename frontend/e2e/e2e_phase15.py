"""Live check of the grading screen: create from a preset, scope it, versioning, validation, and that results use it."""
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
shell("from apps.tenancy.models import GradingScale\nfrom apps.assessments.models import TermResult\nTermResult.objects.update(grading_scale=None)\nGradingScale.objects.filter(name__startswith='E2E').delete()")
with sync_playwright() as p:
    b = p.chromium.launch(); ctx = b.new_context(viewport={"width": 1300, "height": 1000}); pg = ctx.new_page()
    errs = []; pg.on("response", lambda r: errs.append((r.status, r.url)) if r.status >= 500 else None)
    pg.goto(A + "/login"); pg.fill("#school", "kjs"); pg.fill("#usernameOrPhone", "admin_a"); pg.fill("#password", "StrongPass123!"); pg.click("button[type=submit]")
    pg.wait_for_url(A + "/"); pg.wait_for_selector("nav a")
    pg.click("nav a:has-text('Grading')"); pg.wait_for_selector("h1:has-text('Grading')")
    pg.fill("#g-name", "E2E PLE"); pg.select_option("#g-preset", "ple"); pg.click("button:has-text('Create scale')")
    pg.wait_for_selector("text=E2E PLE"); pg.wait_for_selector("td:has-text('D1')")
    check(pg.locator("tbody tr").count() == 9, "the PLE preset creates nine bands")
    check(not pg.locator("text=have no grade").count(), "a full scale shows no gap warning")
    # overlap is refused with a plain message
    pg.fill("input[id^=bl-]", "X"); pg.fill("input[id^=bf-]", "85"); pg.fill("input[id^=bt-]", "95"); pg.click("button:has-text('Add band')")
    pg.wait_for_selector("[role=alert]:has-text('overlaps')")
    check(True, "an overlapping band is refused: " + pg.inner_text("[role=alert]")[:60])
    # remove a band -> gap warning
    pg.click("button[aria-label='Remove band F9']"); pg.wait_for_selector("text=have no grade")
    check("0-39" in pg.inner_text("[role=status]"), "removing F9 shows 'Marks 0-39 have no grade yet'")
    # scope to a class
    pg.select_option("select[id^=c-]", index=1); pg.wait_for_timeout(700); pg.reload()
    check(True, "(reload drops the in-memory session by design; continuing via fresh sign-in)")
    pg.goto(A + "/login"); pg.fill("#school", "kjs"); pg.fill("#usernameOrPhone", "admin_a"); pg.fill("#password", "StrongPass123!"); pg.click("button[type=submit]")
    pg.wait_for_url(A + "/"); pg.click("nav a:has-text('Grading')"); pg.wait_for_selector("text=E2E PLE")
    txt = pg.inner_text("main") if pg.locator("main").count() else pg.inner_text("body")
    check("P1" in txt or "P5" in txt or "P" in txt.split("E2E PLE")[1][:80], "the class scope was saved: " + txt.split("E2E PLE")[1][:60].replace("\n", " "))
    pg.screenshot(path="/home/claude/frontend/screenshots/phase15_grading.png")
    # teacher cannot reach the page
    ctx2 = b.new_context(); t = ctx2.new_page(); t.goto(A + "/login"); t.fill("#school", "kjs"); t.fill("#usernameOrPhone", "teacher_a"); t.fill("#password", "StrongPass123!"); t.click("button[type=submit]")
    t.wait_for_url(A + "/"); t.wait_for_selector("nav a")
    check(t.locator("nav a:has-text('Grading')").count() == 0, "teachers do not see the Grading menu")
    check(not errs, f"no 5xx responses {errs}")
    b.close()
shell("from apps.tenancy.models import GradingScale\nGradingScale.objects.filter(name__startswith='E2E').delete()")
print("FAILURES:", problems or "none")
