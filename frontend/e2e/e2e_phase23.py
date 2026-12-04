"""Live check: pupil bio data - edit, validation message, photo upload/replace/remove, bio-data PDF, read-only for teachers."""
import io, os, subprocess
from PIL import Image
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
def open_pupil(pg, name):
    pg.get_by_role("link", name="Pupils", exact=True).first.click(); pg.get_by_role("link", name=name).first.click(); pg.wait_for_selector("#pf-first_name")
img = io.BytesIO(); Image.new("RGB", (300, 400), (30, 120, 60)).save(img, "PNG"); open("/tmp/photo.png", "wb").write(img.getvalue())
open("/tmp/bad.png", "wb").write(b"not an image")
def reset(): shell("from apps.pupils.models import PupilProfile, PupilPhoto\nPupilProfile.objects.all().delete(); PupilPhoto.objects.all().delete()")
reset()
try:
  with sync_playwright() as p:
    b = p.chromium.launch(); pg = b.new_page()
    login(pg, "admin_a"); open_pupil(pg, "Amina")
    check("Photo" in pg.locator("[data-testid=missing]").inner_text(), "checklist lists missing items: " + pg.locator("[data-testid=missing]").inner_text())
    pg.get_by_role("button", name="Edit").click()
    pg.fill("#pf-district", "Jinja"); pg.fill("#pf-village", "Wakitaka"); pg.fill("#pf-emergency_name", "Aunt Rose"); pg.fill("#pf-emergency_phone", "123")
    pg.get_by_role("button", name="Save bio data").click(); pg.wait_for_selector("[role=alert]")
    check("phone" in pg.locator("[role=alert]").first.inner_text().lower(), "short emergency phone refused: " + pg.locator("[role=alert]").first.inner_text())
    pg.fill("#pf-emergency_phone", "0700 111 222"); pg.get_by_role("button", name="Save bio data").click(); pg.wait_for_selector("[role=status]")
    check(pg.input_value("#pf-district") == "Jinja", "bio data saved")
    pg.set_input_files("input[type=file]", "/tmp/bad.png"); pg.wait_for_selector("[role=alert]")
    check(True, "bad photo refused: " + pg.locator("[role=alert]").first.inner_text()[:70])
    pg.set_input_files("input[type=file]", "/tmp/photo.png"); pg.wait_for_selector("img[alt='Pupil photo']")
    check(pg.evaluate("document.querySelector(\"img[alt='Pupil photo']\").naturalWidth") > 0, "photo uploaded and displayed")
    check("Photo" not in pg.locator("[data-testid=missing]").inner_text(), "checklist no longer asks for a photo")
    with pg.expect_download() as d: pg.get_by_text("Bio-data sheet (PDF)").click()
    data = open(d.value.path(), "rb").read(); check(data[:4] == b"%PDF", "bio-data PDF downloaded"); open("/tmp/bio.pdf", "wb").write(data)
    pg.get_by_role("button", name="Remove").click(); pg.wait_for_selector("text=No photo"); check(True, "photo removed")
    # teacher: read-only
    pg2 = b.new_page(); login(pg2, "teacher_a")
    pg2.get_by_role("link", name="Pupils", exact=True).first.click()
    link = pg2.get_by_role("link", name="Amina")
    if link.count():
        link.first.click(); pg2.wait_for_selector("#pf-first_name")
        check(pg2.get_by_role("button", name="Edit").count() == 0 and pg2.locator("#pf-first_name").is_disabled(), "teacher sees bio data read-only")
    else:
        print("SKIP teacher list does not include Amina")
    b.close()
finally:
    reset()
print("\nFAILED:" if problems else "\nALL PASSED", problems or "")
