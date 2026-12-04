"""Live check: bursary request/approve/end + statement PDF, and the admissions pipeline (offer, letter, admit, duplicate warning)."""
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
def login(pg, user):
    pg.goto(A + "/login"); pg.fill("#school", "kjs"); pg.fill("#usernameOrPhone", user); pg.fill("#password", "StrongPass123!"); pg.click("button[type=submit]"); pg.wait_for_url(A + "/")
def nav(pg, name): pg.get_by_role("link", name=name, exact=True).first.click()
def pick(pg, sel, text):
    pg.wait_for_function(f"[...document.querySelectorAll('{sel} option')].some(o => o.textContent.includes('{text}'))")
    pg.select_option(sel, label=[o for o in pg.locator(sel + " option").all_inner_texts() if text in o][0])
CLEAN = "from apps.fees.models import Bursary\nfrom apps.pupils.models import AdmissionApplication, Pupil\nBursary.objects.all().delete()\n"
shell(CLEAN)
try:
  with sync_playwright() as p:
    b = p.chromium.launch(); pg = b.new_page()
    # --- bursary: bursar requests, cannot approve
    login(pg, "bursar_a"); nav(pg, "Fees"); pg.get_by_role("tab", name="Bursaries & discounts").click()
    pick(pg, "#bur-pupil", "Brian"); pick(pg, "#bur-year", "2026")
    pg.select_option("#bur-mode", "percent"); pg.fill("#bur-value", "50"); pg.fill("#bur-reason", "Orphan sponsored by parish")
    pg.get_by_role("button", name="Send for approval").click()
    pg.wait_for_selector("tbody tr:has-text('Brian')")
    check(pg.locator("tbody tr:has-text('Brian')").inner_text().lower().count("awaiting approval") >= 1, "bursar sees 'Awaiting approval' and no Approve button")
    check(pg.get_by_role("button", name="Approve").count() == 0, "no Approve for bursar")
    pg.fill("#bur-value", "10"); pick(pg, "#bur-pupil", "Brian"); pg.fill("#bur-reason", "again")
    pg.get_by_role("button", name="Send for approval").click()
    pg.wait_for_selector("[role=alert]")
    check(True, "overlapping request refused: " + pg.locator("[role=alert]").first.inner_text()[:80])
    # --- head approves
    pg.context.clear_cookies(); pg2 = b.new_page(); login(pg2, "head_a"); nav(pg2, "Fees"); pg2.get_by_role("tab", name="Bursaries & discounts").click()
    pg2.get_by_role("button", name="Approve").first.click()
    pg2.wait_for_selector("tbody tr:has-text('Approved')")
    check("UGX" in pg2.locator("tbody tr:has-text('Approved')").inner_text(), "head approves; value granted shown: " + pg2.locator("tbody tr:has-text('Approved')").inner_text().replace("\n", " ")[:120])
    pg2.get_by_role("button", name="End award").first.click(); pg2.fill("[aria-label=Reason]", "Left scheme"); pg2.get_by_role("button", name="Confirm").click()
    pg2.wait_for_selector("tbody tr:has-text('Ended')"); check(True, "award ended")
    # --- statement PDF from the pupil page
    nav(pg2, "Pupils"); pg2.get_by_role("link", name="Brian").first.click()
    with pg2.expect_download() as d: pg2.get_by_text("Fee statement (PDF)").click()
    path = d.value.path(); check(open(path, "rb").read(4) == b"%PDF", "statement PDF downloaded")
    # --- admissions
    shell("from apps.academics_structure.models import ClassLevel\nClassLevel.objects.filter(name='P5').update(capacity=None)\nAdmissionApplication.objects.all().delete()".replace("AdmissionApplication", "__import__('apps.pupils.models',fromlist=['x']).AdmissionApplication"))
    pg2.get_by_role("button", name="Sign out").click() if pg2.get_by_role("button", name="Sign out").count() else None
    pg3 = b.new_page(); login(pg3, "admin_a"); pg2 = pg3; nav(pg2, "Admissions")
    pg2.fill("#ap-first", "Zawadi"); pg2.fill("#ap-last", "Nakato"); pg2.fill("#ap-gname", "Rose Nakato"); pg2.fill("#ap-gphone", "0700555666")
    pick(pg2, "#ap-class", "P5"); pick(pg2, "#ap-year", "2026"); pg2.get_by_role("button", name="Save application").click()
    try: pg2.wait_for_selector("tbody tr:has-text('Zawadi')", timeout=8000)
    except Exception:
        print('ALERT:', pg2.locator('[role=alert]').all_inner_texts()); pg2.screenshot(path='/tmp/adm.png'); raise
    check(pg2.locator("tbody tr:has-text('Zawadi')").count() == 1, "application saved: " + pg2.locator("tbody tr").first.inner_text().split("\n")[0])
    pg2.fill("#ap-first", "Nakato"); pg2.fill("#ap-last", "Zawadi"); pg2.fill("#ap-gphone", "0700555666"); pg2.fill("#ap-gname", "Rose Nakato")
    pick(pg2, "#ap-class", "P5"); pick(pg2, "#ap-year", "2026"); pg2.get_by_role("button", name="Save application").click()
    pg2.wait_for_selector("[role=alert]"); check(pg2.get_by_role("button", name="Different child — save anyway").count() == 1, "reordered-name twin flagged, with override button")
    pg2.get_by_role("button", name="Offer place").first.click(); pg2.wait_for_selector("tbody tr:has-text('Offered')")
    with pg2.expect_download() as d: pg2.get_by_role("button", name="Letter").first.click()
    check(open(d.value.path(), "rb").read(4) == b"%PDF", "offer letter downloaded")
    pg2.get_by_role("button", name="Admit", exact=True).first.click(); pg2.wait_for_selector("#ad-number")
    pg2.wait_for_function("document.querySelector('#ad-number').value.length>0")
    num = pg2.input_value("#ad-number"); check("/" in num, "admission number suggested: " + num)
    pg2.get_by_role("button", name="Admit pupil").click()
    try: pg2.wait_for_selector("tbody tr:has-text('Admitted')", timeout=8000)
    except Exception: print("ALERT:", pg2.locator("[role=alert]").all_inner_texts()); raise
    check(True, "admitted; application marked Admitted")
    b.close()
finally:
    shell(CLEAN + "AdmissionApplication.objects.all().delete()\nfrom apps.guardians.models import Guardian\nPupil.objects.filter(first_name='Zawadi').delete()\nGuardian.objects.filter(first_name__icontains='Rose').delete()")
print("\nFAILED:" if problems else "\nALL PASSED", problems or "")
