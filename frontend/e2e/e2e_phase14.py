"""Live check of the audit fixes: sign-in lockout, double-click payment, publish with missing marks."""
import os, subprocess, sys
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
shell("from apps.payments.models import Payment\nfrom apps.assessments.models import *\nPayment.objects.all().delete(); ReportCard.objects.all().delete(); TermResult.objects.all().delete(); AssessmentScore.objects.all().delete(); Assessment.objects.filter(name__startswith='Audit').delete()\nfrom apps.accounts.models import LoginFailure\nLoginFailure.objects.all().delete()")

with sync_playwright() as p:
    b = p.chromium.launch()
    def login(user, pw="StrongPass123!"):
        ctx = b.new_context(viewport={"width": 1300, "height": 900}); pg = ctx.new_page()
        pg.errs = []; pg.on("response", lambda r: pg.errs.append((r.status, r.url)) if r.status >= 500 else None)
        pg.goto(A + "/login"); pg.fill("#school", "kjs"); pg.fill("#usernameOrPhone", user); pg.fill("#password", pw); pg.click("button[type=submit]"); return pg

    # ---- lockout ----
    for i in range(5):
        pg = login("teacher_b", "wrong-password"); pg.wait_for_selector("text=doesn't match"); pg.close()
    pg = login("teacher_b")  # the CORRECT password, but the account is locked
    pg.wait_for_selector("text=Too many failed", timeout=8000)
    body = pg.inner_text("body")
    check("Too many failed sign-in attempts" in body and "minute" in body and pg.url.endswith("/login"), "after 5 wrong passwords even the right one is refused with a clear 'try again in N minutes'")
    pg.close()
    pg = login("teacher_a"); pg.wait_for_url(A + "/", timeout=8000)
    check(True, "a different account is unaffected")
    shell("from apps.accounts.models import LoginFailure\nLoginFailure.objects.all().delete()")
    pg.close(); pg = login("teacher_b"); pg.wait_for_url(A + "/", timeout=8000)
    check(True, "after the lockout clears, the account signs in normally"); pg.close()

    # ---- double click ----
    pg = login("admin_a"); pg.wait_for_url(A + "/"); pg.wait_for_selector("nav a"); pg.wait_for_timeout(500)
    def link(name): pg.get_by_role("navigation").get_by_role("link", name=name, exact=True).click(); pg.wait_for_timeout(500)
    link("Fees"); pg.get_by_role("tab", name="Payments").click()
    pg.get_by_label("Filter pupils").first.fill("Amina"); pg.wait_for_timeout(250); pg.locator("#pay-pupil").select_option(index=1)
    pg.wait_for_selector("text=Outstanding balance"); pg.fill("#pay-amount", "10,000")
    pg.get_by_role("button", name="Record payment").dblclick()
    pg.wait_for_selector("text=Recorded"); pg.wait_for_timeout(1500)
    n = shell("from apps.payments.models import Payment\nprint('COUNT', Payment.objects.count())")
    check("COUNT 1" in n, f"double-clicking Record payment stores one payment ({n.strip()})")
    # a deliberate second payment of the same amount is still allowed (a new form is a new submission)
    pg.fill("#pay-amount", "10,000"); pg.get_by_role("button", name="Record payment").click(); pg.wait_for_timeout(1500)
    n = shell("from apps.payments.models import Payment\nprint('COUNT', Payment.objects.count())")
    check("COUNT 2" in n, f"a genuine second payment is still recorded ({n.strip()})")

    # ---- missing marks ----
    out = shell("""
from decimal import Decimal
from apps.academics_structure.models import Term, Subject
from apps.assessments.models import Assessment
from apps.assessments.services import compute_term_results_for_group, enter_scores
from apps.pupils.models import Pupil, Enrollment
from apps.accounts.models import UserAccount
t=Term.objects.get(is_current=True); amina=Pupil.objects.get(first_name='Amina')
e=Enrollment.objects.filter(pupil=amina).order_by('-created_at').first(); st=e.stream
subj,_=Subject.objects.get_or_create(school=S, name='Audit Math')
ca=Assessment.objects.create(school=S, term=t, subject=subj, stream=st, name='Audit CA', assessment_type='continuous', max_score=100, weight_percent=40)
ex=Assessment.objects.create(school=S, term=t, subject=subj, stream=st, name='Audit Exam', assessment_type='exam', max_score=100, weight_percent=60)
adm=UserAccount.objects.get(username_or_phone='admin_a')
pupils=[x.pupil for x in Enrollment.objects.filter(stream=st, academic_year=t.academic_year)]
for pp in pupils: enter_scores(assessment=ca, pupil=pp, score=Decimal(70), actor=adm)
enter_scores(assessment=ex, pupil=amina, score=Decimal(90), actor=adm)   # everyone else has no exam mark
compute_term_results_for_group(term=t, subject_id=str(subj.id), stream=st)
print('POOL', len(pupils), st.name)
""")
    print(out.strip())
    link("Report cards")
    opts = pg.locator("#rc-class option").all_inner_texts(); blue = [o for o in opts if "Blue" in o][0]
    pg.select_option("#rc-class", label=blue); pg.wait_for_selector("text=Amina Namuli")
    dialogs = []
    def handle(d):
        dialogs.append(d.message); d.accept()
    pg.on("dialog", handle)
    pg.get_by_role("button", name="Publish report cards").click(); pg.wait_for_timeout(2500)
    multi = len(dialogs) >= 2
    check(multi and "missing marks" in dialogs[1] and "Publish anyway" in dialogs[1], f"with a missing exam mark, the first publish is refused and the school is asked 'Publish anyway?' ({len(dialogs)} prompts)")
    pg.wait_for_selector("text=Published ", timeout=8000)
    check("report card" in pg.inner_text("main").lower(), "after confirming, the cards are published")
    pg.screenshot(path="frontend/screenshots/p14_publish_anyway.png")
    check(not pg.errs, f"no server errors {pg.errs}")
    b.close()
print("FAILURES:", problems or "none"); sys.exit(1 if problems else 0)
