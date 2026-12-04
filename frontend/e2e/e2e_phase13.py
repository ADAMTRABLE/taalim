"""Live check: school branding on receipts and report cards. Needs seed_dev + seed_parent_demo."""
import os, subprocess, sys, tempfile
from PIL import Image, ImageDraw
from playwright.sync_api import sync_playwright
A, P = "http://localhost:4174", "http://localhost:4173"
problems = []
def check(c, m):
    print(("PASS " if c else "FAIL ") + m)
    if not c: problems.append(m)
def shell(code, file=None):
    env = dict(os.environ, DJANGO_SETTINGS_MODULE="config.settings")
    pre = ("from apps.core.tenant_context import set_current_school_id\nfrom apps.core.db import sync_db_session_tenant\nfrom apps.tenancy.models import School\n"
           "S=School.objects.get(short_code='kjs'); set_current_school_id(str(S.id)); sync_db_session_tenant(str(S.id))\n")
    r = subprocess.run(["/home/claude/.venv/bin/python", "manage.py", "shell", "-c", pre + code], cwd="/home/claude", env=env, capture_output=True, text=True)
    if r.returncode: print(r.stderr[-1200:])
def pdf_text(path): return subprocess.run(["pdftotext", "-layout", path, "-"], capture_output=True, text=True).stdout
def n_images(path):  # pictures, not their transparency masks
    rows = subprocess.run(["pdfimages", "-list", path], capture_output=True, text=True).stdout.strip().splitlines()[2:]
    return sum(1 for r in rows if r.split()[2] == "image")
out = tempfile.mkdtemp()
# clean slate: no branding, no payments
shell("from apps.branding.models import SchoolBranding\nfrom apps.payments.models import Payment\nSchoolBranding.all_objects.all().delete(); Payment.objects.all().delete()")
shell("""
from apps.accounts.models import UserAccount
if not UserAccount.objects.filter(username_or_phone='teacher_a').exists(): print('no teacher_a')
""")
# test pictures
logo = os.path.join(out, "logo.png"); im = Image.new("RGBA", (400, 400), (0, 0, 0, 0)); d = ImageDraw.Draw(im); d.ellipse((10, 10, 390, 390), fill=(122, 31, 43, 255)); d.rectangle((150, 120, 250, 300), fill=(255, 255, 255, 255)); im.save(logo)
banner = os.path.join(out, "banner.png"); im = Image.new("RGB", (1600, 220), (245, 238, 225)); d = ImageDraw.Draw(im); d.rectangle((0, 190, 1600, 220), fill=(122, 31, 43)); d.text((60, 80), "KAMPALA JUNIOR SCHOOL  -  Excellence in Learning   P.O. Box 1, Kampala", fill=(80, 20, 30)); im.save(banner)
fake = os.path.join(out, "notanimage.png"); open(fake, "w").write("hello, I am just text")

with sync_playwright() as p:
    b = p.chromium.launch()
    def login(user):
        ctx = b.new_context(viewport={"width": 1300, "height": 900}, accept_downloads=True); pg = ctx.new_page()
        pg.errs = []; pg.on("response", lambda r: pg.errs.append((r.status, r.url)) if r.status >= 500 else None)
        pg.goto(A + "/login"); pg.fill("#school", "kjs"); pg.fill("#usernameOrPhone", user); pg.fill("#password", "StrongPass123!")
        pg.click("button[type=submit]"); pg.wait_for_url(A + "/"); pg.wait_for_selector("nav a"); pg.wait_for_timeout(500); return pg
    def link(pg, name): pg.get_by_role("navigation").get_by_role("link", name=name, exact=True).click(); pg.wait_for_timeout(500)
    def sample(pg, label, name):
        with pg.expect_download() as dl: pg.get_by_role("button", name=label).click()
        path = os.path.join(out, name); dl.value.save_as(path); return path

    pg = login("admin_a"); link(pg, "Letterhead")
    pg.wait_for_selector("text=None uploaded")
    # before: default look
    s0 = sample(pg, "Sample receipt", "s0.pdf"); t0 = pdf_text(s0)
    check("SAMPLE" in t0 and "Sample Pupil" in t0 and "Received by" in t0 and n_images(s0) == 0, "default sample receipt: watermarked, pretend pupil, no picture")

    # fake image refused with a plain message
    pg.set_input_files("#logo-file", fake); pg.wait_for_selector("[role=alert]")
    check("not a picture" in pg.inner_text("main").lower() or "png or jpeg" in pg.inner_text("main").lower(), "a text file renamed .png is refused with a plain message")
    check(pg.get_by_text("None uploaded").count() == 2, "nothing was stored after the refusal")

    # real logo
    pg.set_input_files("#logo-file", logo); pg.wait_for_selector("img[alt='Current logo']")
    check(True, "logo uploaded and previewed")
    # colour too light is refused by the server
    pg.fill("#b-accent", "#ffee00"); pg.get_by_role("button", name="Save changes").click(); pg.wait_for_selector("text=too light")
    check(True, "a colour too light for white text is refused")
    pg.fill("#b-accent", "#7a1f2b"); pg.fill("#b-rnote", "Fees are not refundable."); pg.fill("#b-cnote", "Next term opens on 1 June.")
    pg.fill("#b-rsig", "Bursar"); pg.fill("#b-lsig", "Form teacher"); pg.fill("#b-rsig2", "Headmistress")
    pg.get_by_role("button", name="Save changes").click(); pg.wait_for_selector("text=Saved.")
    s1 = sample(pg, "Sample receipt", "s1.pdf"); t1 = pdf_text(s1)
    check(n_images(s1) == 1 and "Fees are not refundable." in t1 and "Bursar:" in t1 and "Received by" not in t1, "sample receipt now has the logo, footer note and the 'Bursar' line")
    s2 = sample(pg, "Sample report card", "s2.pdf"); t2 = pdf_text(s2)
    check(all(x in t2 for x in ["Next term opens on 1 June.", "Form teacher:", "Headmistress:", "Sample Pupil"]), "sample report card has the note and the custom signature labels")
    os.system(f"pdftoppm -r 60 -png -f 1 -l 1 {s1} {out}/s1; pdftoppm -r 60 -png -f 1 -l 1 {s2} {out}/s2")

    # letterhead banner
    pg.set_input_files("#letterhead-file", banner); pg.wait_for_selector("img[alt='Current letterhead']")
    s3 = sample(pg, "Sample receipt", "s3.pdf")
    check(n_images(s3) == 1 and "Kampala Junior School" not in pdf_text(s3).split("OFFICIAL RECEIPT")[0], "with a letterhead uploaded, the banner replaces the logo and printed name")
    os.system(f"pdftoppm -r 60 -png -f 1 -l 1 {s3} {out}/s3")
    pg.screenshot(path="frontend/screenshots/p13_branding.png")

    # real receipt picks it up
    link(pg, "Fees"); pg.get_by_role("tab", name="Payments").click()
    pg.get_by_label("Filter pupils").first.fill("Amina"); pg.wait_for_timeout(250); pg.locator("#pay-pupil").select_option(index=1)
    pg.wait_for_selector("text=Outstanding balance"); pg.fill("#pay-amount", "100000"); pg.get_by_role("button", name="Record payment").click(); pg.wait_for_selector("text=Recorded")
    with pg.expect_download() as dl: pg.locator("button[aria-label^='Download receipt']").first.click()
    rp = os.path.join(out, "real.pdf"); dl.value.save_as(rp)
    check(n_images(rp) >= 1 and "Amina Namuli" in pdf_text(rp) and "Fees are not refundable." in pdf_text(rp) and "SAMPLE" not in pdf_text(rp), "a real receipt uses the branding, with real details and no SAMPLE mark")

    # parent copy
    pctx = b.new_context(viewport={"width": 390, "height": 800}, accept_downloads=True); pp = pctx.new_page()
    pp.errs = []; pp.on("response", lambda r: pp.errs.append((r.status, r.url)) if r.status >= 500 else None)
    pp.goto(P); pp.fill("#school", "kjs"); pp.fill("#phone", "0700111222"); pp.fill("#pw", "RosePass12345!"); pp.click("button.btn")
    pp.get_by_text("Amina Namuli").click(); pp.get_by_role("tab", name="Fees").click()
    with pp.expect_download() as dl2: pp.locator("button[aria-label^='Download receipt']").first.click()
    rp2 = os.path.join(out, "parent.pdf"); dl2.value.save_as(rp2)
    check(n_images(rp2) >= 1 and "Fees are not refundable." in pdf_text(rp2), "the parent's copy of the receipt has the same branding")

    # remove logo
    pg.get_by_role("navigation").get_by_role("link", name="Letterhead", exact=True).click(); pg.wait_for_selector("img[alt='Current logo']")
    pg.once("dialog", lambda dlg: dlg.accept()); pg.get_by_role("button", name="Remove").first.click(); pg.wait_for_selector("img[alt='Current logo']", state="detached")
    check(True, "logo can be removed")

    # others
    tp = login("teacher_a")
    check(tp.get_by_role("navigation").get_by_role("link", name="Letterhead", exact=True).count() == 0, "teacher has no Letterhead link")
    check(not pg.errs and not pp.errs and not tp.errs, f"no server errors {pg.errs} {pp.errs} {tp.errs}")
    b.close()
print("FILES", out); print("FAILURES:", problems or "none"); sys.exit(1 if problems else 0)
