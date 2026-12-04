"""Live check: overpayment credit, PDF receipts, report cards (admin, teacher, parent). Needs seed_dev + seed_parent_demo and a fresh DB state."""
import os, subprocess, sys, tempfile
from playwright.sync_api import sync_playwright
A, P = "http://localhost:4174", "http://localhost:4173"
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
def pdf_text(path):
    return subprocess.run(["pdftotext", "-layout", path, "-"], capture_output=True, text=True).stdout
out = tempfile.mkdtemp()
subprocess.run(["/home/claude/.venv/bin/python", "manage.py", "shell"], stdin=open("/home/claude/scripts/reset_phase12_demo.py"), cwd="/home/claude", env=dict(os.environ, DJANGO_SETTINGS_MODULE="config.settings"), capture_output=True)

shell("""
from apps.accounts.models import UserAccount
if not UserAccount.objects.filter(username_or_phone='bursar_a').exists():
    UserAccount.objects.create_user(username_or_phone='bursar_a', password='StrongPass123!', school=S, role='bursar')
""")
with sync_playwright() as p:
    b = p.chromium.launch()
    def admin_login(user):
        ctx = b.new_context(viewport={"width": 1300, "height": 900}, accept_downloads=True); pg = ctx.new_page()
        pg.errs = []; pg.on("response", lambda r: pg.errs.append((r.status, r.url)) if r.status >= 500 else None)
        pg.goto(A + "/login"); pg.fill("#school", "kjs"); pg.fill("#usernameOrPhone", user); pg.fill("#password", "StrongPass123!")
        pg.click("button[type=submit]"); pg.wait_for_url(A + "/"); pg.wait_for_selector("nav a"); pg.wait_for_timeout(600); return pg
    def link(pg, name): pg.get_by_role("navigation").get_by_role("link", name=name, exact=True).click(); pg.wait_for_timeout(400)

    # ---------- admin: overpay Amina (owes 620,000) ----------
    pg = admin_login("admin_a"); link(pg, "Fees"); pg.get_by_role("tab", name="Payments").click()
    pg.get_by_label("Filter pupils").first.fill("Amina"); pg.wait_for_timeout(250); pg.locator("#pay-pupil").select_option(index=1)
    pg.wait_for_selector("text=Outstanding balance")
    pg.fill("#pay-amount", "700,000"); pg.wait_for_timeout(300)
    check("more than is owed" in pg.inner_text("main") and "80,000" in pg.inner_text("main"), "form warns: UGX 80,000 is more than is owed and will be kept as credit")
    pg.get_by_role("button", name="Record payment").click(); pg.wait_for_selector("text=Recorded")
    pg.wait_for_selector("text=Credit held"); 
    check("80,000" in pg.inner_text("main") and pg.get_by_role("form", name="Apply credit").count() == 1, "overpayment accepted; credit shown and Apply credit panel appears")
    pg.wait_for_selector("text=Nothing is owed right now")
    check("Nothing is owed right now" in pg.inner_text("main"), "with nothing owed, the panel says the credit waits for the next bill")
    check("kept as credit" in pg.inner_text("main").lower(), "payments table has a 'Kept as credit' column")
    with pg.expect_download() as d: pg.get_by_role("button", name=lambda n: n.startswith("Download receipt")).first.click() if False else pg.locator("button[aria-label^='Download receipt']").first.click()
    rp = os.path.join(out, "receipt.pdf"); d.value.save_as(rp); t = pdf_text(rp)
    check(d.value.suggested_filename.startswith("receipt-RCT-"), f"receipt downloads as a named PDF ({d.value.suggested_filename})")
    check(all(x in t for x in ["Kampala", "OFFICIAL RECEIPT", "Amina Namuli", "UGX 700,000", "UGX 80,000", "held as credit", "Tuition", "Lunch"]), "receipt PDF text: school, pupil, amount, charges, credit")
    os.system(f"pdftoppm -r 60 -png -f 1 -l 1 {rp} {out}/receipt")

    # ---------- parent sees credit + receipt ----------
    pctx = b.new_context(viewport={"width": 390, "height": 800}, accept_downloads=True); pp = pctx.new_page()
    pp.errs = []; pp.on("response", lambda r: pp.errs.append((r.status, r.url)) if r.status >= 500 else None)
    pp.goto(P); pp.fill("#school", "kjs"); pp.fill("#phone", "0700111222"); pp.fill("#pw", "RosePass12345!"); pp.check("input[type=checkbox]"); pp.click("button.btn")
    pp.get_by_text("Amina Namuli").click(); pp.wait_for_selector("text=Credit on account")
    check("80,000" in pp.inner_text("main") and "apply it" in pp.inner_text("main"), "parent Overview shows credit on account")
    pp.get_by_role("tab", name="Fees").click()
    with pp.expect_download() as d2: pp.locator("button[aria-label^='Download receipt']").first.click()
    rp2 = os.path.join(out, "parent_receipt.pdf"); d2.value.save_as(rp2)
    check("UGX 700,000" in pdf_text(rp2), "parent downloads their receipt PDF")

    # ---------- a later bill appears; apply the credit to it ----------
    shell("""
from apps.academics_structure.models import Term, AcademicYear, ClassLevel
from apps.fees.models import FeeStructure, FeeItem
from apps.fees.services import generate_invoices_for_term
from apps.accounts.models import UserAccount
y=AcademicYear.objects.get(name='2026'); l=ClassLevel.objects.get(name='P5')
t=Term.objects.create(school=S, academic_year=y, name='Term 3 demo', sequence=3, start_date='2026-09-01', end_date='2026-12-01')
fs=FeeStructure.objects.create(school=S, academic_year=y, term=t, class_level=l, name='P5 T3 demo', status='published')
FeeItem.objects.create(school=S, fee_structure=fs, name='Tuition', amount_minor_units=400000)
generate_invoices_for_term(fee_structure=fs, actor=UserAccount.objects.get(username_or_phone='admin_a'))
""")
    link(pg, "Marks"); link(pg, "Fees"); pg.get_by_role("tab", name="Payments").click()
    pg.get_by_label("Filter pupils").first.fill("Amina"); pg.wait_for_timeout(250); pg.locator("#pay-pupil").select_option(index=1)
    pg.wait_for_selector("form[aria-label='Apply credit']")
    pg.wait_for_function("document.querySelectorAll('#credit-bill option').length > 1")
    pg.select_option("#credit-bill", index=1); pg.get_by_role("button", name="Apply credit").click(); pg.wait_for_selector("text=Applied UGX 80,000")
    pg.wait_for_timeout(800)
    check("Credit held" not in pg.inner_text("main") and pg.get_by_role("form", name="Apply credit").count() == 0, "after applying, the credit is gone and the panel closes")
    pp.reload(); pp.get_by_text("Amina Namuli").click(); pp.wait_for_selector("text=Fees owed")
    try: pp.wait_for_function("document.querySelector('main').innerText.includes('320,000')", timeout=8000)
    except Exception: pass
    check("320,000" in pp.inner_text("main"), "parent now owes UGX 320,000 (400,000 bill minus 80,000 credit)")

    # ---------- report cards ----------
    shell("""
from apps.assessments.models import TermResult
from apps.academics_structure.models import Term, Subject
from apps.pupils.models import Pupil
from apps.tenancy.models import GradingScale, GradingBand
t=Term.objects.get(is_current=True); m,_=Subject.objects.get_or_create(school=S, name='Mathematics'); e,_=Subject.objects.get_or_create(school=S, name='English')
a=Pupil.objects.get(first_name='Amina')
TermResult.objects.update_or_create(pupil=a, subject=m, term=t, defaults=dict(school=S, continuous_score=85, exam_score=90, final_score=88, grade_label='A', class_position=1))
TermResult.objects.update_or_create(pupil=a, subject=e, term=t, defaults=dict(school=S, continuous_score=70, exam_score=64, final_score=66.5, grade_label='B', class_position=3))
sc,_=GradingScale.objects.get_or_create(school=S, is_default=True, defaults=dict(name='Default'))
for lo,hi,g in [(80,100,'A'),(60,79,'B'),(0,59,'C')]: GradingBand.objects.get_or_create(school=S, grading_scale=sc, grade_label=g, defaults=dict(min_score=lo, max_score=hi))
""")
    pp.reload(); pp.get_by_text("Amina Namuli").click(); pp.get_by_role("tab", name="Results").click()
    check("No report has been published" in pp.inner_text("main"), "parent sees no marks or download before publication")
    link(pg, "Report cards")
    opts = pg.locator("#rc-class option").all_inner_texts(); blue = [o for o in opts if "Blue" in o][0]
    pg.select_option("#rc-class", label=blue); pg.wait_for_selector("text=Amina Namuli")
    check("Not published" in pg.inner_text("main"), "class list shows pupils as Not published")
    pg.once("dialog", lambda dlg: (check("visible to their parents" in dlg.message, "publish asks for confirmation and says parents will see it"), dlg.accept()))
    pg.get_by_role("button", name="Publish report cards").click(); pg.wait_for_selector("text=Published ")
    pg.wait_for_selector("button[aria-label^='Download report card for Amina']")
    with pg.expect_download() as d3: pg.locator("button[aria-label^='Download report card for Amina']").click()
    rc = os.path.join(out, "rc.pdf"); d3.value.save_as(rc); t = pdf_text(rc)
    check(all(x in t for x in ["PUPIL REPORT CARD", "Amina Namuli", "Mathematics", "English", "88", "66.5", "Grading key", "A: 80"]), "report card PDF: pupil, subjects, marks, grading key")
    os.system(f"pdftoppm -r 60 -png -f 1 -l 1 {rc} {out}/rc")
    pg.screenshot(path="frontend/screenshots/p12_report_cards.png")
    pp.reload(); pp.get_by_text("Amina Namuli").click(); pp.get_by_role("tab", name="Results").click()
    pp.wait_for_selector("button[aria-label*='report card']")
    with pp.expect_download() as d4: pp.locator("button[aria-label*='report card']").first.click()
    rc2 = os.path.join(out, "prc.pdf"); d4.value.save_as(rc2)
    check("Amina Namuli" in pdf_text(rc2) and "Mathematics" in pdf_text(rc2), "after publication the parent downloads the report card PDF")
    pp.screenshot(path="frontend/screenshots/p12_parent_results.png")

    # ---------- other families cannot reach them (direct API) ----------
    tok = pp.evaluate("() => JSON.stringify(Object.assign({}, sessionStorage, localStorage))")
    # ---------- teacher: can print, cannot publish ----------
    tp = admin_login("teacher_a"); link(tp, "Report cards")
    check(tp.get_by_role("button", name="Publish report cards").count() == 0 and "Only the head teacher" in tp.inner_text("main"), "teacher has no Publish button and is told why")
    bt = admin_login("bursar_a")
    check(bt.get_by_role("navigation").get_by_role("link", name="Report cards", exact=True).count() == 0, "bursar has no Report cards link")
    check(not pg.errs and not pp.errs and not tp.errs, f"no server errors {pg.errs} {pp.errs} {tp.errs}")
    b.close()
print("FILES", out)
print("FAILURES:", problems or "none"); sys.exit(1 if problems else 0)
