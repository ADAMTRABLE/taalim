import sys, random, os, csv, io
from playwright.sync_api import sync_playwright, expect
A="http://localhost:4174"; SHOTS="/home/claude/frontend/screenshots"; problems=[]
def check(c,m):
    print(("PASS " if c else "FAIL ")+m)
    if not c: problems.append(m)
run=str(random.randint(1000,9999)); T="/tmp/imp_"+run; os.makedirs(T,exist_ok=True)
def w(name, text):
    p=f"{T}/{name}"; open(p,"w",encoding="utf-8").write(text); return p
adm1,adm2,adm3=f"IMP{run}A",f"IMP{run}B",f"IMP{run}C"
ph_new=f"07{run}001"; ph_bad=f"+2567{run}009"
pupils=w("pupils.csv","admission_number,first_name,last_name,other_names,date_of_birth,sex,class_level,admission_date\n"
  f"{adm1},Esther,Nakato,,2015-04-02,F,P5,\n{adm2},Joel,Nakato,,14/05/2016,m,P5,\n{adm3},Ivan,Okello,,2016-01-01,male,P5,\n"
  f"IMP{run}X,Bad,Class,,,F,P9,\nKJS/26/001,Dup,Licate,,,F,P5,\nIMP{run}Y,Bad,Date,,not-a-date,F,P5,\n")
guardians=w("guardians.csv","first_name,last_name,phone,email,national_id,linked_pupil_admission_number,relationship_type\n"
  f"Esther,Mother,{ph_new},,,{adm1},mother\nEsther,Mother,{ph_new},,,{adm2},mother\nRose,Namuli,0700111222,,,{adm3},mother\n"
  f"Someone,Else,0700111222,,,{adm3},father\nUnc,Le,{ph_bad},,,{adm3},uncle\n")
balances=w("balances.csv",f"pupil_admission_number,opening_balance_minor_units\n{adm1},150000\n{adm2},\"75,000\"\nNOPE{run},1000\n")
with sync_playwright() as p:
    b=p.chromium.launch(); ctx=b.new_context(viewport={"width":1200,"height":1100},accept_downloads=True); page=ctx.new_page()
    bad=[]; page.on("response", lambda r: bad.append((r.status,r.url)) if r.status>=500 else None)
    def login(pg,user):
        pg.goto(A+"/login"); pg.fill("#school","kjs"); pg.fill("#usernameOrPhone",user); pg.fill("#password","StrongPass123!")
        pg.click("button[type=submit]"); pg.wait_for_url(A+"/")
    login(page,"admin_a")
    page.get_by_role("link",name="Import").first.click(); expect(page.get_by_role("heading",name="Import data")).to_be_visible()
    # --- pupils
    with page.expect_download() as d: page.get_by_role("button",name="Download blank template").click()
    check(d.value.suggested_filename=="pupils_import_template.csv", "template downloads")
    page.set_input_files("#import-file", pupils); expect(page.get_by_text("6 rows found")).to_be_visible()
    page.get_by_role("button",name="Check file").click()
    expect(page.get_by_role("heading",name=lambda n: "Pupils" in n)).to_be_visible() if False else None
    page.wait_for_selector("text=Rows in file"); t=page.inner_text("main")
    tiles=page.locator('[aria-label="Summary"]').inner_text().split()
    check("6" in tiles and "3" in tiles, f"summary tiles: {' '.join(tiles)}")
    check("does not match any class level" in t and "already exists in the system" in t and "not a date we can read" in t, "problems explained in plain words")
    check("Esther Nakato" not in t, "only problem rows shown by default")
    page.screenshot(path=f"{SHOTS}/import_p10_pupils_review.png")
    with page.expect_download() as d: page.get_by_role("button",name="Download problem rows to fix").click()
    prob=open(d.value.path(),encoding="utf-8-sig").read(); check("what_to_fix" in prob and "P9" in prob, "problem-rows file has the originals and what to fix")
    page.get_by_role("button",name=lambda n: n.startswith("Import 3 row")).click() if False else page.get_by_role("button",name="Import 3 rows…").click() if page.get_by_role("button",name="Import 3 rows…").is_enabled() else None
    check(page.get_by_role("button",name="Import 3 rows…").is_disabled(), "cannot import until an academic year is chosen")
    page.select_option("#imp-year", index=1); page.get_by_role("button",name="Import 3 rows…").click()
    check("cannot be undone" in page.inner_text("main"), "confirmation step before saving")
    page.get_by_role("button",name="Yes, import now").click(); expect(page.get_by_text("Done.")).to_be_visible()
    check("3 rows were imported" in page.inner_text("main") and "not</b>" not in "", "pupils: 3 imported")
    page.screenshot(path=f"{SHOTS}/import_p10_pupils_done.png")
    page.get_by_role("button",name="← Back to imports").click()
    # --- guardians (siblings)
    page.get_by_text("Guardians",exact=True).first.click(); page.set_input_files("#import-file", guardians); page.get_by_role("button",name="Check file").click()
    page.wait_for_selector("text=Rows in file"); t=page.inner_text("main")
    tiles=page.locator('[aria-label="Summary"]').inner_text().split()
    check("5" in tiles and "3" in tiles and "2" in tiles, f"guardian tiles (3 ready incl. sibling + existing parent, 2 problems): {' '.join(tiles)}")
    check("different name" in t and "mother, father, guardian or other" in t, "new guardian problems explained")
    with page.expect_download() as d: page.get_by_role("button",name="Download problem rows to fix").click()
    prob=open(d.value.path(),encoding="utf-8-sig").read()
    check(ph_bad in prob and "'"+ph_bad not in prob, "phone number survives the problem-rows download unchanged")
    page.get_by_role("button",name="Import 3 rows…").click(); page.get_by_role("button",name="Yes, import now").click(); expect(page.get_by_text("Done.")).to_be_visible()
    page.get_by_role("button",name="← Back to imports").click()
    # --- opening balances
    page.get_by_text("Opening balances",exact=True).first.click(); page.set_input_files("#import-file", balances); page.get_by_role("button",name="Check file").click()
    page.wait_for_selector("text=Rows in file"); t=page.inner_text("main")
    check("does not match any pupil" in t, "unknown pupil flagged")
    page.select_option("#imp-term", index=1); page.get_by_role("button",name="Import 2 rows…").click(); page.get_by_role("button",name="Yes, import now").click()
    expect(page.get_by_text("Done.")).to_be_visible(); page.screenshot(path=f"{SHOTS}/import_p10_balances_done.png")
    page.get_by_role("button",name="← Back to imports").click()
    # same file again -> commit must be refused with a clear message
    page.get_by_text("Opening balances",exact=True).first.click(); page.set_input_files("#import-file", balances); page.get_by_role("button",name="Check file").click()
    page.wait_for_selector("text=Rows in file"); page.select_option("#imp-term", index=1)
    page.get_by_role("button",name="Import 2 rows…").click(); page.get_by_role("button",name="Yes, import now").click()
    expect(page.get_by_role("alert").filter(has_text="already have an opening balance")).to_be_visible(); check(True,"importing the same balances twice is refused with a clear message")
    page.get_by_role("button",name="← Back to imports").click()
    t=page.inner_text("main"); check(t.count("imported")>=3 and "Past imports" in t, "past imports lists the batches")
    page.screenshot(path=f"{SHOTS}/import_p10_history.png")
    # --- registrar: can upload, cannot approve
    ctx2=b.new_context(viewport={"width":1200,"height":900}); pg=ctx2.new_page(); login(pg,"reg_a")
    pg.get_by_role("link",name="Import").first.click()
    one=w("one.csv","admission_number,first_name,last_name,class_level\n"+f"REG{run},Reg,Pupil,P5\n")
    pg.set_input_files("#import-file", one); pg.get_by_role("button",name="Check file").click(); pg.wait_for_selector("text=Rows in file")
    check("cannot approve imports" in pg.inner_text("main"), "registrar can upload but is told to ask an admin to approve")
    b.close()
print("FAILURES:",problems or "none"); print("bad 5xx:",bad); print("run",run, adm1, adm2, adm3, ph_new); sys.exit(1 if problems else 0)
