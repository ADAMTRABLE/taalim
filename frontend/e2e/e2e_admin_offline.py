import sys
from playwright.sync_api import sync_playwright, expect
BASE="http://localhost:4174"; SHOTS="/home/claude/frontend/screenshots"; problems=[]
def check(c,m):
    print(("PASS " if c else "FAIL ")+m)
    if not c: problems.append(m)
with sync_playwright() as p:
    b=p.chromium.launch(); ctx=b.new_context(viewport={"width":1100,"height":800}); page=ctx.new_page()
    bad=[]; page.on("response", lambda r: bad.append((r.status,r.url)) if r.status>=500 else None)
    page.goto(BASE+"/login")
    page.fill("#school","kjs"); page.fill("#username","teacher_a") if page.locator("#username").count() else None
    inputs=page.locator("input"); 
    ids=[i.get_attribute("id") for i in inputs.all()]
    print("inputs:",ids)
    page.fill(f"#{ids[1]}","teacher_a"); page.fill(f"#{ids[2]}","StrongPass123!")
    page.click("button[type=submit]")
    page.wait_for_url(BASE+"/", timeout=10000)
    # wait for SW to precache
    page.wait_for_function("navigator.serviceWorker.ready.then(()=>true)")
    page.wait_for_timeout(1500)
    n=page.evaluate("caches.keys().then(async ks=>{const c=await caches.open(ks[0]);return (await c.keys()).map(r=>new URL(r.url).pathname)})")
    check(any("AttendancePage" in x for x in n) and any("FeesPage" in x for x in n), f"service worker precached every screen ({len(n)} files)")
    # open register online
    page.get_by_role("link",name="Attendance").first.click(); page.wait_for_selector("#att-class")
    page.wait_for_timeout(800)
    opts=page.locator("#att-class option").all_inner_texts(); print("classes:",opts)
    page.select_option("#att-class", index=1); page.wait_for_selector("[role=radiogroup]")
    # go offline, mark one pupil, save -> queued
    ctx.set_offline(True)
    page.locator("[role=radiogroup]").first.get_by_role("radio",name="Present").click()
    page.get_by_role("button",name="Save register").click(); page.wait_for_timeout(1500)
    txt=page.inner_text("body")
    check("waiting to sync" in txt or "saved on this device" in txt, "offline mark is queued on the device")
    page.screenshot(path=f"{SHOTS}/attendance_offline_queued_p8.png")
    # navigate within app offline (lazy chunk comes from cache)
    page.get_by_role("link",name="Pupils").first.click(); page.wait_for_timeout(1000)
    check("Loading…" not in page.inner_text("body"), "navigating to another screen offline works (chunk from cache)")
    # kill the tab state: hard reload offline
    page.goto(BASE+"/login"); page.wait_for_timeout(1000)
    check("school code" in page.inner_text("body").lower(), "app shell opens offline after a reload")
    check("saved safely on this device" in page.inner_text("body"), "sign-in screen tells the teacher the register is safe")
    page.screenshot(path=f"{SHOTS}/login_offline_pending.png")
    ctx.set_offline(False)
    page.reload(); page.fill(f"#{ids[0]}","kjs"); page.fill(f"#{ids[1]}","teacher_a"); page.fill(f"#{ids[2]}","StrongPass123!")
    page.click("button[type=submit]"); page.wait_for_url(BASE+"/")
    page.get_by_role("link",name="Attendance").first.click(); page.wait_for_selector("#att-class"); page.wait_for_timeout(500)
    page.select_option("#att-class", index=1); page.wait_for_selector("[role=radiogroup]"); page.wait_for_timeout(1500)
    t=page.inner_text("body")
    check("Sync now" in t or "waiting to sync" in t or "synced" in t.lower(), "after signing in online the queued mark is still there / synced")
    check(not bad, f"no 5xx: {bad}")
    b.close()
print("FAILURES:",problems or "none"); sys.exit(1 if problems else 0)
