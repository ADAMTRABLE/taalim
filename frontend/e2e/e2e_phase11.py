"""Frontend Phase 11 live check: welfare need-to-know, documents, optional modules (switch, nav, roles)."""
import sys, random
from playwright.sync_api import sync_playwright
A = "http://localhost:4174"; problems = []
def check(c, m):
    print(("PASS " if c else "FAIL ") + m)
    if not c: problems.append(m)
run = str(random.randint(1000, 9999))
with sync_playwright() as p:
    b = p.chromium.launch()
    def login(user):
        ctx = b.new_context(viewport={"width": 1300, "height": 900}); pg = ctx.new_page()
        errs = []; pg.on("response", lambda r: errs.append((r.status, r.url)) if r.status >= 500 else None)
        pg.goto(A + "/login"); pg.fill("#school", "kjs"); pg.fill("#usernameOrPhone", user); pg.fill("#password", "StrongPass123!")
        pg.click("button[type=submit]"); pg.wait_for_url(A + "/"); pg.wait_for_selector("nav a"); pg.wait_for_timeout(700); pg.errs = errs; return pg
    def spa(pg, path): pg.evaluate("p => { history.pushState({}, '', p); dispatchEvent(new PopStateEvent('popstate')); }", path)
    def nav(pg, name): return pg.get_by_role("navigation").get_by_role("link", name=name, exact=True).count()
    def go(pg, label):
        pg.get_by_role("navigation").get_by_role("link", name=label, exact=True).click(); pg.wait_for_timeout(400)
    def pick(pg, pid, text):
        pg.fill(f"#{pid}", "") if False else None
        pg.get_by_label("Filter pupils").first.fill(text); pg.wait_for_timeout(200)
        sel = pg.locator(f"#{pid}"); sel.select_option(index=1)

    # ---------- admin ----------
    pg = login("admin_a")
    check(nav(pg, "Welfare") == 1 and nav(pg, "Documents") == 1 and nav(pg, "Modules") == 1, "admin sees Welfare, Documents, Modules")
    check(nav(pg, "Library") == 0 and nav(pg, "Transport") == 0 and nav(pg, "Inventory") == 0, "optional modules are NOT in the nav while switched off")
    spa(pg, "/library"); pg.wait_for_selector("text=Library is switched off")
    check(pg.get_by_role("link", name="Modules").count() >= 1, "switched-off screen points the admin to Modules")
    go(pg, "Modules")
    for m in ("Transport", "Library", "Inventory"):
        pg.get_by_role("switch", name=f"{m} module").click(); pg.wait_for_timeout(600)
    check(nav(pg, "Library") == 1 and nav(pg, "Transport") == 1 and nav(pg, "Inventory") == 1, "switching modules on adds them to the nav")

    # welfare: incident
    go(pg, "Welfare")
    pg.get_by_label("Filter pupils").fill("Amina"); pg.wait_for_timeout(200)
    pg.locator("#inc-pupil").select_option(index=1)
    pg.fill("#inc-desc", f"Fighting at break {run}"); pg.fill("#inc-action", "Spoke to both pupils")
    pg.get_by_role("button", name="Record incident").click(); pg.wait_for_selector("text=Incident recorded")
    check(f"Fighting at break {run}" in pg.inner_text("main") and "Amina" in pg.inner_text("main"), "incident appears in the list with the pupil's name")
    pg.get_by_label("Filter pupils").fill("Esther"); pg.wait_for_timeout(200); pg.locator("#inc-pupil").select_option(index=1)
    pg.fill("#inc-desc", f"Esther incident {run}"); pg.get_by_role("button", name="Record incident").click(); pg.locator("main li", has_text=f"Esther incident {run}").wait_for()
    check(pg.locator("main li").count() >= 2, "admin sees incidents for both classes")
    check(pg.locator("#inc-date").get_attribute("max") is not None, "incident date cannot be set in the future")
    # welfare: medical + grant nurse
    pg.get_by_role("tab", name="Medical").click(); pg.get_by_role("button", name="New record").click()
    pg.get_by_label("Filter pupils").fill("Amina"); pg.wait_for_timeout(200); pg.locator("#med-pupil").select_option(index=1)
    pg.fill("#med-allergy", f"Peanuts{run}"); pg.fill("#med-cond", "Asthma, inhaler in bag")
    pg.fill("#med-contact", "Mrs Namuli"); pg.fill("#med-phone", "+256700111222")
    pg.get_by_role("button", name="Create record").click(); pg.wait_for_selector("text=Also visible to")
    check("Nobody else." in pg.inner_text("main"), "new record starts with nobody else on the access list")
    pg.select_option("#med-grant", label="Ann Nabirye"); pg.get_by_role("button", name="Add", exact=True).click(); pg.wait_for_timeout(600)
    check("Ann Nabirye" in pg.locator("ul").last.inner_text() or "Ann Nabirye" in pg.inner_text("main"), "nurse is listed as having access")
    # empty form is refused by server
    pg.get_by_role("button", name="New record").click()
    pg.get_by_label("Filter pupils").fill("Brian"); pg.wait_for_timeout(200); pg.locator("#med-pupil").select_option(index=1)
    pg.get_by_role("button", name="Create record").click(); pg.wait_for_selector("[role=alert]")
    check("at least one detail" in pg.locator("[role=alert]").first.inner_text(), "empty medical form is refused with a clear message")

    pg.screenshot(path="frontend/screenshots/p11_welfare_medical.png")
    # documents
    go(pg, "Documents")
    pg.get_by_label("Filter pupils").fill("Carol"); pg.wait_for_timeout(200); pg.locator("#doc-pupil").select_option(index=1)
    pg.fill("#doc-url", f"https://drive.example.org/birth-{run}.pdf"); pg.get_by_role("button", name="Add document").click(); pg.wait_for_selector("text=Document added")
    link = pg.get_by_role("link", name="Open file").first
    check("Carol" in pg.inner_text("main") and link.get_attribute("target") == "_blank" and "noopener" in (link.get_attribute("rel") or ""), "document lists owner name; link opens safely in a new tab")
    pg.fill("#doc-url", "not a link"); pg.get_by_role("button", name="Add document").click()
    check(pg.eval_on_selector("#doc-url", "e => !e.validity.valid"), "a non-link is rejected by the form")

    # library
    go(pg, "Library")
    pg.fill("#book-title", f"Weep Not Child {run}"); pg.fill("#book-author", "Ngugi"); pg.get_by_role("button", name="Add book").click(); pg.wait_for_selector(f"text=Weep Not Child {run}")
    check("1 of 1 on the shelf" in pg.inner_text("main"), "new book shows 1 of 1 on the shelf")
    pg.get_by_role("button", name="Lend", exact=True).first.click()
    pg.get_by_label("Filter pupils").last.fill("David"); pg.wait_for_timeout(200); pg.locator("[id^=lend-pupil]").select_option(index=1)
    pg.locator("[id^=lend-from]").fill("2026-01-05"); pg.locator("[id^=lend-due]").fill("2026-01-12")
    pg.get_by_role("button", name="Lend book").click(); pg.wait_for_selector("text=0 of 1 on the shelf")
    check(pg.get_by_role("button", name="Lend", exact=True).first.is_disabled(), "Lend is disabled when no copy is on the shelf")
    pg.get_by_role("tab", name="Loans").click(); pg.wait_for_selector(f"text=Weep Not Child {run}")
    pg.select_option("#loan-status", "overdue"); pg.wait_for_timeout(500)
    check("Overdue" in pg.inner_text("main") and "David" in pg.inner_text("main"), "past-due loan shows as Overdue")
    pg.get_by_role("button", name="Mark returned today").click(); pg.wait_for_timeout(600)
    pg.get_by_role("tab", name="Books").click(); pg.wait_for_selector("text=1 of 1 on the shelf")
    check(True, "return puts the copy back on the shelf")

    pg.screenshot(path="frontend/screenshots/p11_library.png")
    # inventory
    go(pg, "Inventory")
    pg.fill("#item-name", f"Chalk {run}"); pg.fill("#item-unit", "boxes"); pg.get_by_role("button", name="Add item").click(); pg.wait_for_selector(f"text=Chalk {run}")
    check("0 boxes" in pg.inner_text("main") and "none left" in pg.inner_text("main"), "new item starts at zero")
    pg.get_by_role("button", name="Stock in / out").first.click(); pg.fill("[id^=mv-qty]", "10"); pg.get_by_role("button", name="Record", exact=True).click(); pg.wait_for_selector("text=10 boxes")
    pg.get_by_role("button", name="Stock in / out").first.click(); pg.select_option("[id^=mv-kind]", "out"); pg.fill("[id^=mv-qty]", "3"); pg.get_by_role("button", name="Record", exact=True).click(); pg.wait_for_selector("text=7 boxes")
    check(True, "stock in 10 then out 3 gives 7")
    pg.get_by_role("button", name="Stock in / out").first.click(); pg.select_option("[id^=mv-kind]", "out")
    pg.eval_on_selector("[id^=mv-qty]", "e => e.removeAttribute('max')"); pg.fill("[id^=mv-qty]", "50"); pg.get_by_role("button", name="Record", exact=True).click(); pg.wait_for_selector("[role=alert]")
    check("more than" in pg.locator("[role=alert]").first.inner_text().lower(), "taking out more than is on hand is refused in plain words")
    pg.get_by_role("tab", name="Movements").click(); pg.wait_for_timeout(500)
    check("+10" in pg.inner_text("main") and "3" in pg.inner_text("main"), "movement history lists stock in and out")

    # transport
    go(pg, "Transport")
    pg.fill("#route-name", f"Entebbe Road {run}"); pg.fill("#route-vehicle", "UBD 123X"); pg.get_by_role("button", name="Add route").click(); pg.wait_for_selector(f"text=Entebbe Road {run}")
    pg.get_by_role("button", name="Pupils", exact=True).first.click()
    pg.get_by_label("Filter pupils").last.fill("Amina"); pg.wait_for_timeout(200); pg.locator("[id^=route-pupil]").select_option(index=1)
    pg.get_by_role("button", name="Add to route").click(); pg.wait_for_selector("text=1 pupil")
    check("Amina" in pg.inner_text("main"), "pupil added to the route; count updates")
    check(not pg.errs, f"no server errors during admin run {pg.errs}")

    go(pg, "Modules"); pg.screenshot(path="frontend/screenshots/p11_modules.png")
    # ---------- nurse: only what was shared ----------
    pg = login("nurse_a")
    check(nav(pg, "Welfare") == 1 and nav(pg, "Documents") == 0 and nav(pg, "Library") == 0, "nurse sees Welfare only")
    go(pg, "Welfare"); pg.get_by_role("tab", name="Medical").click(); pg.wait_for_selector("text=Amina")
    pg.get_by_role("button", name="Amina Namuli").click() if pg.get_by_role("button", name="Amina Namuli").count() else pg.locator("li button").first.click()
    pg.wait_for_selector("text=You can read this record but not change it")
    txt = pg.inner_text("main")
    check(f"Peanuts{run}" in txt and "Asthma" in txt, "nurse can read the shared medical record")
    check(pg.locator("#med-allergy").count() == 0 and "Also visible to" not in txt, "nurse gets no edit form and no access list")
    check(pg.get_by_role("link", name="+256700111222").count() == 1, "emergency phone is a tap-to-call link")
    pg.get_by_role("tab", name="Discipline").click(); pg.wait_for_timeout(500)
    check("No incidents recorded" in pg.inner_text("main"), "nurse sees no discipline records")
    check(not pg.errs, "no server errors (nurse)")

    # ---------- class teacher: own class only ----------
    pg = login("teacher_a"); go(pg, "Welfare")
    pg.wait_for_timeout(700); t = " ".join(pg.locator("main li").all_inner_texts())
    check("Amina" in t and "Esther" not in t, "class teacher sees own-class incident, not other classes")
    check(nav(pg, "Documents") == 0 and nav(pg, "Modules") == 0 and nav(pg, "Library") == 0, "class teacher has no Documents/Modules/Library")
    pg.get_by_label("Filter pupils").fill("Esther"); pg.wait_for_timeout(200); pg.locator("#inc-pupil").select_option(index=1)
    pg.fill("#inc-desc", "should be refused"); pg.get_by_role("button", name="Record incident").click(); pg.wait_for_selector("[role=alert]")
    check("do not have access" in pg.locator("[role=alert]").first.inner_text().lower(), "class teacher cannot record for another class (clear message)")

    # ---------- librarian / store officer ----------
    pg = login("lib_a")
    check(nav(pg, "Library") == 1 and nav(pg, "Inventory") == 0 and nav(pg, "Transport") == 0 and nav(pg, "Modules") == 0, "librarian sees Library only")
    go(pg, "Library"); pg.wait_for_selector(f"text=Weep Not Child {run}")
    check(pg.get_by_role("button", name="Delete").count() == 0, "librarian cannot delete books")
    check(not pg.errs, "no server errors (librarian)")
    pg = login("store_a")
    check(nav(pg, "Inventory") == 1 and nav(pg, "Library") == 0, "store officer sees Inventory only")
    go(pg, "Inventory"); pg.wait_for_selector(f"text=Chalk {run}")
    check(pg.get_by_role("button", name="Delete").count() == 0, "store officer cannot delete items")

    # ---------- switch off hides but keeps ----------
    pg = login("admin_a"); go(pg, "Modules"); pg.get_by_role("switch", name="Transport module").click(); pg.wait_for_timeout(700)
    check(nav(pg, "Transport") == 0, "switching a module off removes it from the nav")
    pg.get_by_role("switch", name="Transport module").click(); pg.wait_for_timeout(700); go(pg, "Transport"); pg.wait_for_selector(f"text=Entebbe Road {run}")
    check(True, "its records are still there when switched back on")
    b.close()
print("FAILURES:", problems or "none"); sys.exit(1 if problems else 0)
