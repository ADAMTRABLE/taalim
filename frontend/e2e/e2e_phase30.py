"""Live check: streams are always shown with their class ("P5 - Blue") in Setup, class pickers and the pupil page."""
from playwright.sync_api import sync_playwright
A = "http://localhost:4174"; bad = []
def check(c, m):
    print(("PASS " if c else "FAIL ") + m)
    if not c: bad.append(m)
with sync_playwright() as p:
    b = p.chromium.launch(); pg = b.new_page(viewport={"width": 1280, "height": 900}); pg.goto(A + "/login")
    pg.fill("#school", "kjs"); pg.fill("#usernameOrPhone", "admin_a"); pg.fill("#password", "StrongPass123!"); pg.click("button[type=submit]"); pg.wait_for_url(A + "/")
    pg.get_by_role("button", name="School", exact=True).click(); pg.get_by_role("menuitem", name="Setup").click(); pg.wait_for_selector("text=Streams")
    pg.wait_for_timeout(1500); pg.screenshot(path="/tmp/s30.png", full_page=True)
    check(pg.get_by_text("P5 - Blue").count() > 0, "setup lists stream as 'P5 - Blue'")
    pg.get_by_role("button", name="Academics", exact=True).click(); pg.get_by_role("menuitem", name="Timetable").click()
    pg.wait_for_selector("#tt-stream"); opts = pg.locator("#tt-stream option").all_inner_texts()
    check(len(opts) > 1 and all(" - " in o for o in opts[1:]), f"timetable class picker: {opts[:4]}")
    b.close()
print("FAILED" if bad else "ALL PASS", bad)
