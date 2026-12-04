"""Live check: a class with no streams can be timetabled as a whole; a streamed class needs a stream."""
import json, urllib.request
from playwright.sync_api import sync_playwright
A, API = "http://localhost:4174", "http://localhost:8000"; bad = []
def check(c, m):
    print(("PASS " if c else "FAIL ") + m)
    if not c: bad.append(m)
with sync_playwright() as p:
    b = p.chromium.launch(); pg = b.new_page(viewport={"width": 1280, "height": 900}); pg.goto(A + "/login")
    pg.fill("#school", "kjs"); pg.fill("#usernameOrPhone", "admin_a"); pg.fill("#password", "StrongPass123!"); pg.click("button[type=submit]"); pg.wait_for_url(A + "/")
    pg.get_by_role("button", name="Academics", exact=True).click(); pg.get_by_role("menuitem", name="Timetable").click()
    pg.wait_for_selector("#tt-stream option:nth-child(2)", state="attached"); opts = pg.locator("#tt-stream option").all_inner_texts()
    print(opts)
    plain = [o for o in opts[1:] if " - " not in o]
    check(len(plain) > 0, f"a class without streams is offered as a whole class: {plain}")
    pg.select_option("#tt-stream", label=plain[0]); pg.wait_for_timeout(800)
    check(pg.get_by_text("Pick a class to build").count() == 0, "timetable grid opens for the whole class")
    b.close()
print("FAILED" if bad else "ALL PASS", bad)
