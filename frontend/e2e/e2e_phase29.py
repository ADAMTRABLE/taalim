"""Live check: parent comment on fees -> bursar replies -> parent sees reply; parent app is wide on desktop."""
from playwright.sync_api import sync_playwright
P, A = "http://localhost:4173", "http://localhost:4174"
bad = []
def check(c, m):
    print(("PASS " if c else "FAIL ") + m)
    if not c: bad.append(m)
with sync_playwright() as p:
    b = p.chromium.launch()
    pg = b.new_page(viewport={"width": 1280, "height": 900}); pg.goto(P)
    pg.fill("#school", "kjs"); pg.fill("#phone", "0700111222"); pg.fill("#pw", "RosePass12345!"); pg.get_by_role("button", name="Sign in").click()
    pg.wait_for_selector("text=My children"); pg.wait_for_timeout(800)
    w = pg.evaluate("document.querySelector('.wrap').getBoundingClientRect().width")
    check(w > 700, f"parent app uses desktop width ({w:.0f}px)")
    pg.locator(".card").first.click(); pg.get_by_role("tab", name="Fees").click()
    msg = "E2E: please confirm my last payment"
    pg.fill("#fb-fees", msg); pg.get_by_role("button", name="Send to school").click(); pg.wait_for_selector("text=Waiting for a reply")
    check(True, "parent comment sent")
    s = b.new_page(viewport={"width": 1280, "height": 900}); s.goto(A + "/login")
    s.fill("#school", "kjs"); s.fill("#usernameOrPhone", "bursar_a"); s.fill("#password", "StrongPass123!"); s.click("button[type=submit]"); s.wait_for_url(A + "/")
    s.get_by_role("button", name="Messages", exact=True).click(); s.get_by_role("menuitem", name="Parent comments").click()
    s.wait_for_timeout(2000); s.screenshot(path="/tmp/s.png")
    s.wait_for_selector(f"text={msg}")
    s.locator("input[aria-label^='Reply to']").first.fill("Confirmed, thank you"); s.get_by_role("button", name="Reply").first.click()
    s.wait_for_selector("text=Confirmed, thank you"); check(True, "bursar replied")
    pg.get_by_role("button", name="My children").first.click(); pg.wait_for_selector("text=Admission no."); pg.locator(".card").first.click(); pg.get_by_role("tab", name="Fees").click()
    pg.wait_for_selector("text=School reply: Confirmed, thank you"); check(True, "parent sees reply")
    b.close()
print("FAILED" if bad else "ALL PASS", bad)
