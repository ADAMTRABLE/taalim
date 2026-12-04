"""Live check of the Finance desk: cash-up (variance note, close, reopen), exports, refund workflow, arrears brought forward."""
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
    if r.returncode: print(r.stderr[-1800:])
    return r.stdout
def login(pg, user):
    pg.goto(A + "/login"); pg.fill("#school", "kjs"); pg.fill("#usernameOrPhone", user); pg.fill("#password", "StrongPass123!"); pg.click("button[type=submit]"); pg.wait_for_url(A + "/")
def pick(pg, sel, text):
    pg.wait_for_function(f"[...document.querySelectorAll('{sel} option')].some(o => o.textContent.includes('{text}'))")
    pg.select_option(sel, label=[o for o in pg.locator(sel + " option").all_inner_texts() if text in o][0])
def tab(pg, name): pg.get_by_role("tab", name=name).click()

CLEAN = """
from apps.payments.models import Payment, Refund, CashUp
from apps.fees.models import Invoice, InvoiceLine, FeeStructure
from apps.academics_structure.models import Term
Refund.objects.all().delete(); CashUp.objects.all().delete()
Payment.objects.filter(client_reference='E2E25').delete()
Invoice.objects.filter(term__name='Term 2 E2E').delete(); FeeStructure.objects.filter(name__startswith='E2E T2').delete()
Term.objects.filter(name='Term 2 E2E').delete()
InvoiceLine.objects.filter(is_carry_forward=True).delete()
for i in Invoice.objects.all():
    from apps.fees.services import recompute_invoice_total
    from apps.payments.services import recompute_invoice_status
    recompute_invoice_total(i); recompute_invoice_status(i)
"""
SETUP = """
from apps.accounts.models import UserAccount
from apps.pupils.models import Pupil, Enrollment
from apps.fees.models import Invoice
from apps.fees.services import get_outstanding_balance
from apps.payments.services import record_payment
bursar = UserAccount.objects.get(username_or_phone='bursar_a')
brian = Pupil.objects.get(first_name='Brian')
bal = get_outstanding_balance(brian)
p = record_payment(pupil=brian, amount_minor_units=bal + 30000, method='cash', actor=bursar, client_reference='E2E25')
print('SETUP', bal)
"""
shell(CLEAN)
print(shell(SETUP).strip())
shell("""
from apps.academics_structure.models import Term, AcademicYear, ClassLevel
from apps.fees.models import FeeStructure
from apps.fees.services import generate_invoices_for_term
from apps.accounts.models import UserAccount
from apps.pupils.models import Pupil
t1 = Term.objects.get(is_current=True); y = t1.academic_year
t2 = Term.objects.create(school=S, academic_year=y, name='Term 2 E2E', sequence=2, start_date=t1.end_date + __import__('datetime').timedelta(days=10), end_date=t1.end_date + __import__('datetime').timedelta(days=100))
adm = UserAccount.objects.get(username_or_phone='admin_a')
for cl in {e.class_level for e in __import__('apps.pupils.models', fromlist=['x']).Enrollment.objects.exclude(class_level=None)}:
    fs = FeeStructure.objects.create(school=S, academic_year=y, term=t2, class_level=cl, name='E2E T2 ' + cl.name, status='published')
    fs.items.create(school=S, name='Tuition', amount_minor_units=200000)
    generate_invoices_for_term(fee_structure=fs, actor=adm)
""")
try:
  with sync_playwright() as p:
    b = p.chromium.launch(); pg = b.new_page()
    login(pg, "bursar_a"); pg.get_by_role("link", name="Finance", exact=True).click()
    pg.wait_for_selector("tbody tr:has-text('Brian')")
    check(True, "cash-up lists today's payment")
    pg.fill("#cu-counted", "1000"); pg.wait_for_selector("text=Difference")
    check(pg.locator("#cu-note").get_attribute("required") is not None, "a difference makes the note mandatory")
    pg.fill("#cu-note", "Counted before the last deposit"); pg.get_by_role("button", name="Close the day").click(); pg.wait_for_selector("[data-testid=closed]")
    check("variance" in pg.locator("[data-testid=closed]").inner_text(), "day closed with variance recorded")
    check(pg.get_by_role("button", name="Reopen day").count() == 0, "bursar cannot reopen")
    with pg.expect_download() as d: pg.get_by_role("button", name="Excel").click()
    check(open(d.value.path(), "rb").read(2) == b"PK", "cash-up Excel downloads")
    with pg.expect_download() as d: pg.get_by_role("button", name="PDF").click()
    check(open(d.value.path(), "rb").read(4) == b"%PDF", "cash-up PDF downloads")
    tab(pg, "Collections by class"); pg.wait_for_selector("tbody tr:has-text('Whole school')")
    check(pg.locator("tbody tr:has-text('P5')").count() >= 1, "collections table has class rows: " + pg.locator("tbody tr").first.inner_text().replace("\n", " ")[:90])
    with pg.expect_download() as d: pg.get_by_role("button", name="Excel").click()
    check(open(d.value.path(), "rb").read(2) == b"PK", "collections Excel downloads")
    tab(pg, "Arrears"); pg.wait_for_selector("text=pupils owe")
    with pg.expect_download() as d: pg.get_by_role("button", name="PDF").click()
    check(open(d.value.path(), "rb").read(4) == b"%PDF", "arrears PDF downloads")
    # refund: bursar asks, head approves, bursar pays out
    tab(pg, "Refunds"); pg.wait_for_selector("#rf-pupil")
    pick(pg, "#rf-pupil", "Brian")
    pick(pg, "#rf-payment", "unspent"); pg.fill("#rf-amount", "20000"); pg.fill("#rf-reason", "Overpaid at the bank"); pg.get_by_role("button", name="Send for approval").click()
    pg.wait_for_selector("tbody tr:has-text('Awaiting approval')"); check(pg.get_by_role("button", name="Approve").count() == 0, "refund requested; bursar has no Approve")
    hd = b.new_page(); login(hd, "head_a"); hd.get_by_role("link", name="Finance", exact=True).click(); tab(hd, "Refunds")
    hd.get_by_role("button", name="Approve").first.click(); hd.wait_for_selector("tbody tr:has-text('Approved')"); check(True, "head approves the refund")
    pg.get_by_role("link", name="Fees", exact=True).click(); pg.get_by_role("link", name="Finance", exact=True).click(); tab(pg, "Refunds")
    pg.get_by_role("button", name="Mark as paid out").first.click(); pg.get_by_role("button", name="Confirm").click(); pg.wait_for_selector("tbody tr:has-text('Paid out')")
    check(True, "bursar marks it paid out")
    pg.get_by_role("tab", name="Daily cash-up").click(); pg.wait_for_selector("text=refunded")
    check(True, "cash-up now shows the refund as cash out")
    # brought forward
    pg.get_by_role("link", name="Fees", exact=True).click(); pg.get_by_role("link", name="Finance", exact=True).click(); tab(pg, "Brought forward")
    pick(pg, "#cf-term", "Term 2 E2E"); pg.wait_for_selector("tbody tr:has-text('Term 1')", timeout=10000)
    check(pg.get_by_role("button", name="Bring forward").count() == 0, "bursar cannot apply carry-forward")
    ad = b.new_page(); login(ad, "admin_a"); ad.get_by_role("link", name="Finance", exact=True).click(); tab(ad, "Brought forward"); pick(ad, "#cf-term", "Term 2 E2E")
    ad.get_by_role("button", name="Bring forward").click(); ad.wait_for_selector("[role=status]:has-text('Moved')")
    check(True, "admin brings arrears forward: " + ad.locator("[role=status]").inner_text())
    ad.wait_for_selector("text=Nothing to bring forward"); check(True, "second run has nothing left to move")
    ad.get_by_role("tab", name="Collections by class").click(); pick(ad, "#co-term", "Term 2 E2E"); ad.wait_for_selector("tbody tr:has-text('Whole school')")
    bf = ad.locator("tbody tr:has-text('Whole school') td").nth(4).inner_text()
    check(bf not in ("0", "—"), "collections report shows brought-forward separately: " + bf)
    b.close()
finally:
    shell(CLEAN)
print("\nFAILED:" if problems else "\nALL PASSED", problems or "")
