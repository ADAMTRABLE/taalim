"""Live check: setup warning banner and checklist; teachers never see the banner."""
from playwright.sync_api import sync_playwright
A = "http://localhost:4174"; bad = []
def check(c, m):
    print(("PASS " if c else "FAIL ") + m)
    if not c: bad.append(m)
def login(b, u):
    pg = b.new_page(viewport={"width": 1280, "height": 900}); pg.goto(A + "/login")
    pg.fill("#school", "kjs"); pg.fill("#usernameOrPhone", u); pg.fill("#password", "StrongPass123!"); pg.click("button[type=submit]"); pg.wait_for_url(A + "/")
    return pg
with sync_playwright() as p:
    b = p.chromium.launch()
    pg = login(b, "admin_a"); pg.wait_for_timeout(1500)
    banner = pg.get_by_role("alert", name="Setup incomplete")
    check(banner.count() == 1, "admin sees the setup warning: " + (banner.inner_text().replace("\n", " ")[:140] if banner.count() else ""))
    pg.get_by_role("link", name="See the checklist").click(); pg.wait_for_selector("text=Setup checklist")
    pg.wait_for_selector("[data-level]"); pg.screenshot(path="/tmp/s31.png", full_page=True)
    check(pg.locator("[data-done=false][data-level=required]").count() > 0, "checklist lists required steps still to do")
    check(pg.locator("[data-done=true]").count() > 0, "checklist shows completed steps")
    t = login(b, "teacher_a"); t.wait_for_timeout(1500)
    check(t.get_by_role("alert", name="Setup incomplete").count() == 0, "teacher does not see the setup warning")
    b.close()
print("FAILED" if bad else "ALL PASS", bad)
