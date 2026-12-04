"""Live check: administration — accounts, custom roles, audit log, school settings."""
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
CLEAN = """
from apps.accounts.models import UserAccount
from apps.core.models import CustomRole
from apps.tenancy.models import School, SchoolConfig
UserAccount.objects.filter(school=S, username_or_phone='e2e_tmp').delete()
CustomRole.objects.filter(school=S, name__startswith='E2E').delete()
"""
shell(CLEAN)
shell("""
from apps.accounts.models import UserAccount
UserAccount.objects.create_user(username_or_phone='e2e_tmp', password='StrongPass123!', school=S, role='teacher')
""")
def login(b, user):
    pg = b.new_page(viewport={"width": 1280, "height": 900}); pg.goto(A + "/login")
    pg.fill("#school", "kjs"); pg.fill("#usernameOrPhone", user); pg.fill("#password", "StrongPass123!"); pg.click("button[type=submit]"); pg.wait_for_url(A + "/")
    return pg
try:
  with sync_playwright() as p:
    b = p.chromium.launch()
    pg = login(b, "admin_a")
    pg.get_by_role("link", name="Administration", exact=True).click()
    pg.wait_for_selector("tr:has-text('e2e_tmp')")
    row = lambda: pg.locator("tr:has-text('e2e_tmp')")
    check(pg.get_by_role("tab").count() == 4, "admin sees four tabs")
    # people: change role, switch off/on, reset password
    pg.select_option("select[aria-label='Role for e2e_tmp']", label="Bursar / Finance Officer"); pg.wait_for_selector("text=Role changed for e2e_tmp")
    check(True, "role changed to bursar")
    row().get_by_role("button", name="Switch off").click(); pg.wait_for_selector("tr:has-text('e2e_tmp'):has-text('Switched off')")
    out = subprocess.run(["curl", "-s", "-o", "/dev/null", "-w", "%{http_code}", "-X", "POST", "localhost:8000/api/v1/auth/login/", "-H", "Content-Type: application/json", "-d", '{"school":"kjs","username_or_phone":"e2e_tmp","password":"StrongPass123!"}'], capture_output=True, text=True).stdout
    check(out == "401", f"switched-off account cannot sign in (HTTP {out})")
    row().get_by_role("button", name="Switch on").click(); pg.wait_for_selector("tr:has-text('e2e_tmp'):has-text('Active')")
    row().get_by_role("button", name="Reset password").click(); pg.wait_for_selector("[data-testid=temp-pw]")
    temp = pg.locator("[data-testid=temp-pw]").inner_text()
    out = subprocess.run(["curl", "-s", "-o", "/dev/null", "-w", "%{http_code}", "-X", "POST", "localhost:8000/api/v1/auth/login/", "-H", "Content-Type: application/json", "-d", '{"school":"kjs","username_or_phone":"e2e_tmp","password":"%s"}' % temp], capture_output=True, text=True).stdout
    check(out == "200", f"temporary password works (HTTP {out})")
    # cannot switch off yourself
    pg.locator("tr:has-text('admin_a')").first.get_by_role("button", name="Switch off").click(); pg.wait_for_selector("[role=alert]")
    check("yourself" in pg.locator("[role=alert]").inner_text(), "cannot switch off own account: " + pg.locator("[role=alert]").inner_text()[:60])
    # roles
    pg.get_by_role("tab", name="Roles").click(); pg.get_by_role("button", name="New role").click()
    pg.fill("[aria-label='Role name']", "E2E Sports"); pg.check("[aria-label='attendance.view']"); pg.check("[aria-label='pupils.view']")
    pg.get_by_role("button", name="Save role").click(); pg.wait_for_selector("li:has-text('E2E Sports')")
    check("2 permissions" in pg.locator("li:has-text('E2E Sports')").inner_text(), "custom role saved with 2 permissions")
    check(pg.locator("td:has-text('Bursar / Finance Officer')").count() >= 1, "standard roles matrix shown")
    pg.get_by_role("tab", name="People & access").click(); pg.wait_for_selector("tr:has-text('e2e_tmp')")
    pg.select_option("select[aria-label='Custom role for e2e_tmp']", label="E2E Sports"); pg.wait_for_selector("text=Extra role updated for e2e_tmp")
    pg.get_by_role("tab", name="Roles").click(); pg.wait_for_selector("li:has-text('E2E Sports')")
    pg.locator("li:has-text('E2E Sports')").get_by_role("button", name="Delete").click(); pg.wait_for_selector("[role=alert]")
    check("still use" in pg.locator("[role=alert]").inner_text(), "role in use cannot be deleted: " + pg.locator("[role=alert]").inner_text()[:70])
    # audit
    pg.get_by_role("tab", name="Audit log").click(); pg.wait_for_selector("tbody tr")
    pg.select_option("[aria-label='Area']", "user_account"); pg.wait_for_timeout(600)
    check(pg.locator("tbody tr:has-text('user_account')").count() >= 3, "audit log shows the account changes")
    pg.get_by_role("button", name="Details").first.click(); pg.wait_for_selector("text=Before")
    check(pg.locator("pre").count() == 2, "details show before and after")
    with pg.expect_download() as d: pg.get_by_role("button", name="Excel").click()
    check(d.value.suggested_filename == "audit-log.xlsx", "audit log Excel downloads")
    # settings
    pg.get_by_role("tab", name="School settings").click(); pg.wait_for_selector("text=Motto")
    old = pg.locator("label:has-text('Motto') input").input_value()
    pg.fill("label:has-text('Motto') input", "E2E motto"); pg.get_by_role("button", name="Save settings").click(); pg.wait_for_selector("[role=status]:has-text('Settings saved')")
    pg.fill("label:has-text('Terms per year') input", "9"); pg.get_by_role("button", name="Save settings").click(); pg.wait_for_selector("[role=alert]")
    check(True, "invalid terms-per-year rejected")
    pg.fill("label:has-text('Terms per year') input", "3"); pg.fill("label:has-text('Motto') input", old); pg.get_by_role("button", name="Save settings").click(); pg.wait_for_selector("[role=status]:has-text('Settings saved')")
    # head teacher: audit only
    hp = login(b, "head_a"); hp.get_by_role("link", name="Administration", exact=True).click(); hp.wait_for_selector("[role=tab]")
    check(hp.get_by_role("tab").count() == 1 and hp.get_by_role("tab", name="Audit log").count() == 1, "head teacher sees the audit log only")
    # bursar has no menu entry
    bp = login(b, "bursar_a"); check(bp.get_by_role("link", name="Administration", exact=True).count() == 0, "bursar has no Administration link")
    b.close()
finally:
    shell(CLEAN)
print("ALL PASSED" if not problems else f"FAILED: {problems}")
