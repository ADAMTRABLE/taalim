import sys, random, os
from playwright.sync_api import sync_playwright
A="http://localhost:4174"; problems=[]
def check(c,m):
    print(("PASS " if c else "FAIL ")+m)
    if not c: problems.append(m)
run=str(random.randint(1000,9999)); os.makedirs("/tmp/imp_r",exist_ok=True)
one=f"/tmp/imp_r/one{run}.csv"; open(one,"w").write(f"admission_number,first_name,last_name,class_level\nREG{run},Reg,Pupil,P5\n")
with sync_playwright() as p:
    b=p.chromium.launch()
    def login(user):
        ctx=b.new_context(viewport={"width":1200,"height":900}); pg=ctx.new_page()
        pg.goto(A+"/login"); pg.fill("#school","kjs"); pg.fill("#usernameOrPhone",user); pg.fill("#password","StrongPass123!")
        pg.click("button[type=submit]"); pg.wait_for_url(A+"/"); return pg
    pg=login("reg_a"); pg.get_by_role("link",name="Import").first.click()
    pg.set_input_files("#import-file", one); pg.get_by_role("button",name="Check file").click(); pg.wait_for_selector("text=Rows in file")
    check("cannot approve imports" in pg.inner_text("main"), "registrar can upload, but is told an admin must approve")
    pg=login("teacher_a")
    check(pg.get_by_role("link",name="Import").count()==0, "teacher has no Import link")
    b.close()
print("FAILURES:",problems or "none"); sys.exit(1 if problems else 0)
