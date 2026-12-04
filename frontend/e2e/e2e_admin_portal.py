import sys
from playwright.sync_api import sync_playwright, expect
A="http://localhost:4174"; P="http://localhost:4173"; SHOTS="/home/claude/frontend/screenshots"; problems=[]
def check(c,m):
    print(("PASS " if c else "FAIL ")+m)
    if not c: problems.append(m)
with sync_playwright() as p:
    b=p.chromium.launch()
    ctx=b.new_context(viewport={"width":1100,"height":900}); page=ctx.new_page()
    bad=[]; page.on("response", lambda r: bad.append((r.status,r.url)) if r.status>=500 else None)
    page.goto(A+"/login"); page.fill("#school","kjs"); page.fill("#usernameOrPhone","admin_a"); page.fill("#password","StrongPass123!")
    page.click("button[type=submit]"); page.wait_for_url(A+"/")
    page.get_by_role("link",name="Pupils").first.click()
    page.get_by_role("link",name="David Mugisha").click()
    page.get_by_role("button",name="New guardian").click()
    page.fill("#new-guardian-first","Peter"); page.fill("#new-guardian-last","Mugisha"); page.fill("#new-guardian-phone","0700555666")
    page.select_option("#new-guardian-relationship","father"); page.get_by_role("button",name="Add and link guardian").click()
    expect(page.get_by_text("Peter Mugisha")).to_be_visible()
    page.get_by_role("button",name="Create parent portal login").click()
    box=page.get_by_role("status").filter(has_text="Password:"); expect(box).to_be_visible()
    pw=box.inner_text().split("Password:")[1].split("\n")[0].strip()
    check(len(pw)>=8, f"one-time password shown ({len(pw)} chars)")
    page.screenshot(path=f"{SHOTS}/admin_portal_login_issued.png")
    page.get_by_role("button",name="I have noted it").click()
    check("Parent portal login active" in page.inner_text("body"), "after dismissing, row shows 'login active' and no password")
    check(pw not in page.inner_text("body"), "password is no longer on the page")
    # the parent can sign in with it
    pg=ctx.new_page(); pg.set_viewport_size({"width":390,"height":800})
    pg.goto(P); pg.fill("#school","kjs"); pg.fill("#phone","0700555666"); pg.fill("#pw",pw); pg.click("button.btn")
    expect(pg.get_by_text("David Mugisha")).to_be_visible()
    check("Carol" not in pg.inner_text("main") and "Amina" not in pg.inner_text("main"), "new parent sees only David")
    check(not bad, f"no 5xx: {bad}")
    b.close()
print("FAILURES:",problems or "none"); sys.exit(1 if problems else 0)
