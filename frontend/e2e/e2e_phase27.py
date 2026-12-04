"""Live check: term lifecycle, periods table, re-mark requests page, grouped menus, portal lockout at staff login."""
from playwright.sync_api import sync_playwright
A = "http://localhost:4174"
problems = []
def check(c, m):
    print(("PASS " if c else "FAIL ") + m)
    if not c: problems.append(m)
def login(b, user, school="kjs", pw="StrongPass123!"):
    pg = b.new_page(viewport={"width": 1280, "height": 900}); pg.goto(A + "/login")
    pg.fill("#school", school); pg.fill("#usernameOrPhone", user); pg.fill("#password", pw); pg.click("button[type=submit]")
    return pg
def menu(pg, group, item):
    pg.get_by_role("button", name=group, exact=True).click(); pg.get_by_role("menuitem", name=item, exact=True).click()
with sync_playwright() as p:
    b = p.chromium.launch()
    # parent cannot use the staff app
    pg = login(b, "0700111222", pw="RosePass12345!"); pg.wait_for_timeout(1500)
    check("/login" in pg.url and pg.get_by_text("school staff").count() > 0, "parent refused at staff sign-in")
    pg.close()
    pg = login(b, "admin_a"); pg.wait_for_url(A + "/")
    menu(pg, "School", "Setup"); pg.wait_for_selector("text=Daily periods")
    check(pg.get_by_text("Close term").count() + pg.get_by_text("Reopen").count() > 0, "terms show close action")
    pg.fill("[aria-label='Period number']", "91"); pg.fill("[aria-label='Period label']", "E2E period")
    pg.fill("[aria-label='Period start']", "18:00"); pg.fill("[aria-label='Period end']", "18:40")
    pg.get_by_role("button", name="Add period").click(); pg.wait_for_selector("li:has-text('E2E period')")
    check(True, "period added")
    pg.fill("[aria-label='Period number']", "92"); pg.fill("[aria-label='Period start']", "18:20"); pg.fill("[aria-label='Period end']", "18:50")
    pg.get_by_role("button", name="Add period").click(); pg.wait_for_selector("[role=alert]")
    check("overlap" in pg.locator("[role=alert]").first.inner_text().lower() or "already" in pg.locator("[role=alert]").first.inner_text().lower(), "overlapping period refused: " + pg.locator("[role=alert]").first.inner_text())
    pg.locator("li:has-text('E2E period') >> text=Remove").click(); pg.wait_for_timeout(800)
    check(pg.locator("li:has-text('E2E period')").count() == 0, "period removed")
    menu(pg, "Academics", "Re-mark requests"); pg.wait_for_selector("text=Marks of a closed term")
    check(True, "re-mark requests page opens")
    b.close()
print("FAILED" if problems else "ALL PASS", problems)
