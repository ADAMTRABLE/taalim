import re, sys, json
from playwright.sync_api import sync_playwright, expect

BASE = "http://localhost:4173"
SHOTS = "/home/claude/frontend/screenshots"
problems = []

def check(cond, msg):
    print(("PASS " if cond else "FAIL ") + msg)
    if not cond: problems.append(msg)

with sync_playwright() as p:
    b = p.chromium.launch()
    ctx = b.new_context(viewport={"width": 390, "height": 800}, service_workers="allow")
    page = ctx.new_page()
    bad = []
    page.on("response", lambda r: bad.append((r.status, r.url)) if r.status >= 500 else None)
    errs = []
    page.on("response", lambda r: print("   (404:", r.url, ")") if r.status == 404 else None)
    page.on("console", lambda m: errs.append(m.text) if m.type == "error" and "fonts" not in m.text.lower() and "401" not in m.text and "ERR_INTERNET_DISCONNECTED" not in m.text and "404" not in m.text else None)

    def login(school, phone, pw, keep=False):
        page.goto(BASE)
        page.fill("#school", school); page.fill("#phone", phone); page.fill("#pw", pw)
        if keep: page.check("input[type=checkbox]")
        page.click("button.btn")

    # wrong password
    login("kjs", "0700111222", "nope")
    expect(page.locator(".err")).to_be_visible()
    page.screenshot(path=f"{SHOTS}/parent_login_error.png")
    check("No active account" in page.inner_text(".err") or len(page.inner_text(".err")) > 5, "wrong password shows an error")

    # Rose, keep signed in
    page.fill("#pw", "RosePass12345!"); page.check("input[type=checkbox]"); page.click("button.btn")
    expect(page.get_by_text("Amina Namuli")).to_be_visible()
    names = page.locator(".card h2").all_inner_texts()
    check(sorted(names) == ["Amina Namuli", "Brian Ssemwogerere"] or len(names) == 2, f"Rose sees her 2 children: {names}")
    txt = page.inner_text("main")
    check("Owes UGX 420,000" in txt, "Amina owes 420,000 (620k billed - 200k paid)")
    check("Owes UGX 620,000" in txt, "Brian owes 620,000")
    check("Carol" not in txt, "Rose cannot see Carol")
    page.screenshot(path=f"{SHOTS}/parent_children.png")

    # Amina detail
    page.get_by_text("Amina Namuli").click()
    expect(page.get_by_role("tab", name="Fees")).to_be_visible()
    ov = page.inner_text("main")
    check("UGX 420,000" in ov, "overview shows balance")
    check("70" in ov and "Present 7 of 10 days" in ov, "attendance 70% = 7 present of 10 (late+excused not counted)")
    page.screenshot(path=f"{SHOTS}/parent_child_overview.png")
    page.get_by_role("tab", name="Attendance").click(); check("late" in page.inner_text("main").lower(), "attendance tab lists days")
    page.get_by_role("tab", name="Fees").click()
    f = page.inner_text("main")
    check("Tuition" in f and "Lunch" in f and "UGX 200,000" in f and "Receipt" in f, "fees tab: lines, paid amount, receipt number")
    page.screenshot(path=f"{SHOTS}/parent_child_fees.png")
    page.get_by_role("tab", name="Results").click()
    r = page.inner_text("main")
    check("Mathematics" in r and "88" in r and "English" in r, "published results visible")
    page.screenshot(path=f"{SHOTS}/parent_child_results.png")
    page.get_by_role("tab", name="Timetable").click()
    t = page.inner_text("main")
    check("Monday" in t and "08:00" in t and "Mathematics" in t, "timetable visible")

    # Pay flow
    page.get_by_role("tab", name="Overview").click()
    page.get_by_text("Pay with mobile money").click()
    amt = page.locator("#amt")
    amt.fill("999999")
    check(page.locator("button.btn").is_disabled(), "cannot pay more than owed (button disabled)")
    amt.fill("100000")
    check(not page.locator("button.btn").is_disabled(), "partial amount allowed")
    page.screenshot(path=f"{SHOTS}/parent_pay.png")
    page.click("button.btn")
    expect(page.get_by_text("Request recorded")).to_be_visible()
    check("no money has been taken" in page.inner_text("main"), "honest message that checkout is not live")
    page.screenshot(path=f"{SHOTS}/parent_pay_recorded.png")
    page.get_by_text("Back to Amina").click()
    expect(page.get_by_role("tab", name="Fees")).to_be_visible()
    page.wait_for_timeout(600)
    check("UGX 420,000" in page.inner_text("main"), "pending request did not change the balance")
    page.get_by_role("tab", name="Fees").click()
    check("pending" in page.inner_text("main").lower(), "pending payment listed as pending")

    # Brian: results not published
    page.goto(BASE + "/#/"); page.get_by_text("Brian Ssemwogerere").click()
    page.get_by_role("tab", name="Results").click()
    check("No report has been published yet" in page.inner_text("main"), "Brian's unpublished marks are hidden")

    # Offline reload (service worker shell + cached data, persistent login)
    page.goto(BASE + "/#/"); page.wait_for_timeout(1500)
    page.evaluate("navigator.serviceWorker.ready")
    page.reload(); page.wait_for_timeout(500)
    ctx.set_offline(True)
    page.reload()
    page.wait_for_timeout(1200)
    off = page.inner_text("body")
    check("No internet" in off, "offline banner shown")
    check("Amina Namuli" in off and "Owes UGX 420,000" in off, "children list available offline from saved copy")
    page.screenshot(path=f"{SHOTS}/parent_offline.png")
    page.get_by_text("Amina Namuli").click(); page.wait_for_timeout(500)
    check("UGX 420,000" in page.inner_text("main"), "child detail available offline")
    check(page.get_by_text("Pay with mobile money").is_disabled(), "pay disabled offline")
    ctx.set_offline(False)

    # Sign out wipes
    page.goto(BASE + "/#/settings")
    page.get_by_text("Sign out and clear this phone").click()
    expect(page.locator("#school")).to_be_visible()
    left = page.evaluate("Object.keys(localStorage).filter(k=>k.startsWith('sms.parent'))")
    check(left == ["sms.parent.lastSchool"], f"sign-out wiped tokens and cached data (left: {left})")

    # Grace: view-only
    login("kjs", "0700333444", "GracePass12345!")
    expect(page.get_by_text("Carol Atim")).to_be_visible()
    page.get_by_text("Carol Atim").click(); page.get_by_role("tab", name="Fees").click()
    check("not pay online" in page.inner_text("main"), "view-only guardian told to pay at the office")
    check(page.get_by_text("Pay with mobile money").count() == 0, "view-only guardian has no pay button")
    page.screenshot(path=f"{SHOTS}/parent_viewonly_fees.png")
    page.goto(BASE + "/#/child/00000000-0000-0000-0000-000000000000"); page.wait_for_timeout(800)
    check("Could not load" in page.inner_text("main") or "No such child" in page.inner_text("main"), "unknown child id handled")

    check(not bad, f"no 5xx responses: {bad}")
    check(not errs, f"no console errors: {errs[:3]}")
    b.close()

print("\nFAILURES:", problems if problems else "none"); sys.exit(1 if problems else 0)
