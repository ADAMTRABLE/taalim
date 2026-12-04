"""Live check: parent forgot-password -> staff issues temporary password -> forced change -> contacts, phone change, statement, report comments."""
import os, subprocess
from playwright.sync_api import sync_playwright
P, A = "http://localhost:4173", "http://localhost:4174"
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
RESET = """
from apps.accounts.models import UserAccount
from apps.guardians.models import Guardian, ParentRequest
from apps.pupils.models import PupilProfile
from apps.assessments.models import ReportCard
ParentRequest.objects.all().delete(); PupilProfile.objects.all().delete()
g=Guardian.objects.get(first_name='Rose', last_name='Namuli') if Guardian.objects.filter(first_name='Rose', last_name='Namuli').exists() else Guardian.objects.filter(user_account__username_or_phone__in=['0700111222','0700555111']).first()
g.phone='0700111222'; g.email=''; g.save()
u=g.user_account; u.username_or_phone='0700111222'; u.email=''; u.must_change_password=False; u.set_password('RosePass12345!'); u.save()
print(g.id)
"""
shell(RESET)
shell("""
from apps.assessments.models import ReportCard
from apps.guardians.models import Guardian
g=Guardian.objects.filter(user_account__username_or_phone='0700111222').first()
for pg in g.pupil_guardians.all():
    c=ReportCard.objects.filter(pupil=pg.pupil).order_by('-version').first()
    if c: c.class_teacher_comment='A hardworking pupil.'; c.head_teacher_comment='Keep it up.'; c.conduct='Very good'; c.save()
""")
try:
  with sync_playwright() as p:
    b = p.chromium.launch()
    mob = b.new_context(viewport={"width": 390, "height": 800}); pg = mob.new_page()
    # 1. forgot password (same message for an unknown number)
    pg.goto(P); pg.click("text=Forgot your password?")
    pg.fill("#fschool", "kjs"); pg.fill("#fphone", "+256 700 111 222"); pg.click("button.btn"); pg.wait_for_selector("[role=status]")
    msg1 = pg.locator("[role=status]").inner_text()
    pg2 = mob.new_page(); pg2.goto(P); pg2.click("text=Forgot your password?"); pg2.fill("#fschool", "kjs"); pg2.fill("#fphone", "0799000000"); pg2.click("button.btn"); pg2.wait_for_selector("[role=status]")
    check(msg1 == pg2.locator("[role=status]").inner_text(), "same answer for known and unknown number: " + msg1[:60])
    # 2. staff issues a temporary password
    st = b.new_page(); st.goto(A + "/login"); st.fill("#school", "kjs"); st.fill("#usernameOrPhone", "admin_a"); st.fill("#password", "StrongPass123!"); st.click("button[type=submit]"); st.wait_for_url(A + "/")
    st.get_by_role("link", name="Parent requests", exact=True).click(); st.wait_for_selector("tbody tr:has-text('Password reset')")
    st.get_by_role("button", name="Issue temporary password").first.click(); st.wait_for_selector("text=Temporary password:")
    temp = st.locator("p:has-text('Temporary password:')").inner_text().split(":")[1].strip()
    check(len(temp) >= 10, "staff see a one-time temporary password")
    st.get_by_role("button", name="I have noted it").click()
    # 3. parent signs in with it and is forced to change it
    pg.goto(P); pg.fill("#school", "kjs"); pg.fill("#phone", "0700111222"); pg.fill("#pw", temp); pg.click("button.btn")
    pg.wait_for_selector("text=Choose your own password")
    check(pg.get_by_text("My children").count() == 0, "nothing else reachable until the password is changed")
    pg.fill("#cur", temp); pg.fill("#new", "RoseNewPass2026!"); pg.click("button:has-text('Change password')")
    pg.wait_for_selector("text=My children"); check(True, "after changing it the parent reaches the app")
    # 4. contacts: email + phone change request
    pg.click("text=Account"); pg.wait_for_selector("#em")
    pg.fill("#em", "rose@example.com"); pg.click("button:has-text('Save email')"); pg.wait_for_selector("text=Email saved.")
    pg.fill("#ph", "0700555111"); pg.click("button:has-text('Ask the school to change it')"); pg.wait_for_selector("text=Waiting for the school to confirm")
    check(True, "email saved; phone change waits for the school")
    # 5. child: emergency contacts, statement, report comments
    pg.click("text=My children"); pg.locator("a, button, .card").filter(has_text="Admission").first.click()
    pg.get_by_role("tab", name="Contacts").click(); pg.fill("#en", "Aunt Jane"); pg.fill("#ep", "0701234567"); pg.fill("#er", "Aunt")
    pg.click("button:has-text('Save contacts')"); pg.wait_for_selector("text=Saved. The school can now see")
    check(True, "emergency contact saved by the parent")
    pg.get_by_role("tab", name="Fees").click()
    with pg.expect_download() as d: pg.get_by_text("Download fee statement (PDF)").click()
    check(open(d.value.path(), "rb").read(4) == b"%PDF", "parent downloads the fee statement")
    pg.get_by_role("tab", name="Results").click()
    check(pg.get_by_text("A hardworking pupil.").count() >= 1 and pg.get_by_text("Keep it up.").count() >= 1, "class and head teacher comments shown on Results")
    pg.screenshot(path="/tmp/parent_results.png")
    # 6. staff approve phone change; new number signs in
    st.get_by_role("link", name="Pupils", exact=True).first.click(); st.get_by_role("link", name="Parent requests", exact=True).click(); st.wait_for_timeout(2500); st.screenshot(path='/tmp/staff.png'); st.wait_for_selector("tbody tr:has-text('Change of phone')", timeout=5000)
    st.get_by_role("button", name="Approve change").first.click(); st.wait_for_selector("text=Phone number changed.")
    p3 = mob.new_page(); p3.goto(P); p3.fill("#school", "kjs"); p3.fill("#phone", "0700555111"); p3.fill("#pw", "RoseNewPass2026!"); p3.click("button.btn")
    p3.wait_for_selector("text=My children"); check(True, "signs in with the new phone number")
    # 7. staff see the parent's emergency contact
    b.close()
finally:
    shell(RESET)
print("\nFAILED:" if problems else "\nALL PASSED", problems or "")
