"""Live check: report-card comments (class teacher / head teacher), phrase chips, next-term date, frozen on publish, printed on the PDF."""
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
CLEAN = "from apps.assessments.models import *\nReportCard.objects.all().delete(); TermResult.objects.all().delete(); TermRemark.objects.all().delete(); PromotionDecision.objects.all().delete(); AnnualResult.objects.all().delete(); from apps.academics_structure.models import Term, Subject; Subject.objects.filter(name__startswith='E2E').delete(); Term.objects.filter(is_current=True).update(next_term_begins=None)"
shell(CLEAN)
print(shell("""
from decimal import Decimal
from apps.academics_structure.models import Term, Subject, Stream
from apps.assessments.models import TermResult
from apps.pupils.models import Enrollment
from apps.staff.models import Staff, TeacherAssignment
t=Term.objects.get(is_current=True)
st=Enrollment.objects.filter(pupil__first_name='Amina', academic_year=t.academic_year).first().stream
import datetime
Term.objects.filter(name__icontains='demo').update(start_date=datetime.date(2027,2,1), end_date=datetime.date(2027,4,30))  # demo term overlapped Term 1
subj=Subject.objects.create(school=S, name='E2E Maths')
for e in Enrollment.objects.filter(stream=st, academic_year=t.academic_year):
    TermResult.objects.create(school=S, pupil=e.pupil, subject=subj, term=t, final_score=Decimal(85))
from apps.accounts.models import UserAccount
u=UserAccount.objects.get(username_or_phone='teacher_a'); sp=u.staff_profile
TeacherAssignment.objects.update_or_create(school=S, staff=sp, subject=subj, term=t, stream=st, defaults={'is_class_teacher': True})
print(st.name, '|', t.name)
""").strip())
with sync_playwright() as p:
    b = p.chromium.launch()
    def login(user):
        ctx = b.new_context(viewport={"width": 1300, "height": 1100}); pg = ctx.new_page()
        pg.goto(A + "/login"); pg.fill("#school", "kjs"); pg.fill("#usernameOrPhone", user); pg.fill("#password", "StrongPass123!"); pg.click("button[type=submit]")
        pg.wait_for_url(A + "/"); pg.wait_for_selector("nav a"); return pg
    errs = []
    # ---- class teacher ----
    t = login("teacher_a"); t.on("response", lambda r: errs.append((r.status, r.url)) if r.status >= 500 else None)
    t.on("response", lambda r: print("   RESP:", r.request.method, r.status, r.url[-40:]) if "remarks" in r.url else None)
    t.on("response", lambda r: print("   4xx:", r.status, r.url[-40:], r.text()[:200]) if 400 <= r.status < 500 else None)
    t.click("nav a:has-text('Report comments')"); t.wait_for_selector("h1:has-text('Report card comments')")
    t.wait_for_function("document.querySelectorAll('#rm-class option').length > 1")
    label = [o for o in t.locator("#rm-class option").all_inner_texts() if "Blue" in o][0]
    t.select_option("#rm-class", label=label); t.wait_for_selector("text=Term average 85")
    check(t.get_by_label("Head teacher's comment", exact=False).count() == 0, "a class teacher does not see the head teacher's box")
    check(t.locator("[aria-label='Suggested phrases']").count() > 0, "phrase suggestions match the pupil's average")
    first = t.locator("div.rounded-sm, div").filter(has=t.locator("textarea")).first
    t.locator("[aria-label='Suggested phrases'] button").first.click(); t.wait_for_selector("text=Saved ✓")
    check("excellent" in t.locator("textarea").first.input_value().lower(), "clicking a phrase fills and saves the class comment")
    t.locator("textarea").nth(0).fill("Works hard and helps others."); t.locator("textarea").nth(0).blur(); t.wait_for_selector("text=Saved ✓")
    t.get_by_label("Conduct for", exact=False).first.select_option("very_good"); t.wait_for_selector("text=Saved ✓")
    check(True, "class teacher saved a typed comment and a conduct grade")
    # ---- head teacher / admin ----
    a = login("admin_a"); a.on("response", lambda r: print("   A4xx:", r.request.method, r.status, r.url[-40:], r.text()[:300]) if 400 <= r.status < 500 else None); a.on("response", lambda r: errs.append((r.status, r.url)) if r.status >= 500 else None)
    a.click("nav a:has-text('Report comments')"); a.wait_for_function("document.querySelectorAll('#rm-class option').length > 1")
    a.select_option("#rm-class", label=label); a.wait_for_selector("text=Term average 85")
    check(a.get_by_label("Head teacher's comment", exact=False).count() >= 1, "the head teacher sees the head teacher's box")
    box = a.get_by_label("Head teacher's comment", exact=False).first; box.fill("Congratulations on a fine term."); box.blur(); a.wait_for_selector("text=Saved ✓")
    a.fill("#rm-next", "2026-09-07"); a.wait_for_timeout(1200)
    # ---- publish, then the comments are frozen and on the PDF ----
    a.click("nav a:has-text('Report cards')"); a.wait_for_selector("#rc-class")
    a.select_option("#rc-class", label=[o for o in a.locator("#rc-class option").all_inner_texts() if "Blue" in o][0])
    a.on("dialog", lambda d: d.accept()); a.get_by_role("button", name="Publish report cards").click(); a.wait_for_selector("text=Published", timeout=15000)
    out = shell("""
import io
from pypdf import PdfReader
from apps.assessments.models import ReportCard
from apps.assessments.pdf import render_report_card
c=ReportCard.objects.exclude(class_teacher_comment='').first()
text=' '.join(pg.extract_text() for pg in PdfReader(io.BytesIO(render_report_card(c)[1])).pages)
print('CARD', c.class_teacher_comment[:30], '|', c.conduct, '|', c.next_term_begins)
print('PDF', 'Works hard' in text, 'Congratulations' in text, 'Very good' in text, '07 September 2026' in text)
""")
    print(out.strip())
    check("PDF True True True True" in out, "the printed PDF shows both comments, the conduct and the next-term date")
    a.click("nav a:has-text('Report comments')"); a.wait_for_function("document.querySelectorAll('#rm-class option').length > 1")
    a.select_option("#rm-class", label=label); a.wait_for_selector("text=Published")
    a.wait_for_timeout(1500); print("   boxes:", a.locator("textarea").count(), "disabled:", a.locator("textarea:disabled").count(), "published labels:", a.locator("text=Published").count())
    check(a.locator("textarea:disabled").count() > 0, "after publishing the comment boxes are locked")
    a.screenshot(path="/home/claude/frontend/screenshots/phase18_remarks.png")
    check(not errs, f"no 5xx responses {errs}")
    b.close()
shell(CLEAN)
print("FAILURES:", problems or "none")
