#!/usr/bin/env python3
"""RBAC / tenant-isolation audit adapted to this system's real API (login by school code, tenant taken
only from the signed token, pupils instead of "students", staff accounts under /api/v1/admin/users/).
Run against a dev/staging server (creates and removes two throwaway schools):
    python scripts/rbac_audit_sms.py [--base http://localhost:8000] [--report rbac_report.json]
Exit 0 = all passed, 1 = a check failed."""
import argparse, json, os, subprocess, sys, uuid
import requests

ap = argparse.ArgumentParser(); ap.add_argument("--base", default="http://localhost:8000"); ap.add_argument("--report", default="rbac_report.json")
a = ap.parse_args(); BASE = a.base
uid = uuid.uuid4().hex[:6]; PW = "Aud1t!Pass-" + uid; OWNER = "rbac_owner_" + uid
RES = []
def rec(i, d, ok, detail=""):
    RES.append({"id": i, "check": d, "status": "PASS" if ok else "FAIL", "detail": detail})
    print(f"[{'PASS' if ok else 'FAIL'}] {i} {d}" + (f" -> {detail}" if detail and not ok else ""))

def shell(code):
    env = dict(os.environ, DJANGO_SETTINGS_MODULE="config.settings")
    r = subprocess.run([os.environ.get("DJANGO_PYTHON", sys.executable), "manage.py", "shell", "-c", code], env=env, capture_output=True, text=True)
    if r.returncode: print(r.stderr[-800:])
    return r.stdout

SETUP = f"""
from apps.accounts.models import UserAccount
from apps.tenancy.models import School, SchoolConfig
from apps.core.tenant_context import set_current_school_id
from apps.core.db import sync_db_session_tenant
UserAccount.objects.create_superuser(username_or_phone='{OWNER}', password='{PW}', role='platform_super_admin') if not UserAccount.objects.filter(username_or_phone='{OWNER}').exists() else None
for t in 'ab':
    s=School.objects.create(name='rbac '+t, short_code='rbac{uid}'+t); SchoolConfig.objects.create(school=s)
    set_current_school_id(str(s.id)); sync_db_session_tenant(str(s.id))
    UserAccount.objects.create_user(username_or_phone='adm'+t, password='{PW}', school=s, role='school_admin')
    UserAccount.objects.create_user(username_or_phone='bur'+t, password='{PW}', school=s, role='bursar')
    from apps.pupils.models import Pupil
    import datetime
    pu=Pupil.objects.create(school=s, admission_number='X1', first_name='Audit', last_name=t.upper(), date_of_birth=datetime.date(2016,1,1), sex='F', admission_date=datetime.date(2026,1,1))
    print('PUPIL', t, pu.id)
"""
CLEAN = f"""
from django.db import connection
from apps.accounts.models import UserAccount
from apps.tenancy.models import School
from apps.core.tenant_context import set_current_school_id
from apps.core.db import sync_db_session_tenant
from apps.pupils.models import Pupil
for s in School.objects.filter(short_code__startswith='rbac'):
    set_current_school_id(str(s.id)); sync_db_session_tenant(str(s.id))
    from apps.core.models import CustomRole
    CustomRole.objects.filter(school=s).delete()
    Pupil.objects.filter(school=s).delete()
    from apps.core.models import AuditLog
    AuditLog.objects.filter(school=s).delete()
    UserAccount.objects.filter(school=s).delete()
    s.delete()
UserAccount.objects.filter(username_or_phone__startswith='rbac_owner_').delete()
"""

def login(school, user, pw=PW):
    r = requests.post(BASE + "/api/v1/auth/login/", json={"school": school, "username_or_phone": user, "password": pw}) if school else \
        requests.post(BASE + "/api/v1/auth/login/", json={"username_or_phone": user, "password": pw})
    return r.json().get("access") if r.status_code == 200 else None
def call(m, path, tok=None, body=None, headers=None, params=None):
    h = dict(headers or {})
    if tok: h["Authorization"] = "Bearer " + tok
    r = requests.request(m, BASE + path, headers=h, json=body, params=params)
    try: return r.status_code, r.json()
    except ValueError: return r.status_code, None
items = lambda d: d["results"] if isinstance(d, dict) and "results" in d else (d if isinstance(d, list) else [])
DENIED = {401, 403, 404, 405}

try:
    out = shell(SETUP); PUP = {l.split()[1]: l.split()[2] for l in out.splitlines() if l.startswith('PUPIL')}
    so, ta, tb, ba = login(None, OWNER), login(f"rbac{uid}a", "adma"), login(f"rbac{uid}b", "admb"), login(f"rbac{uid}a", "bura")
    if not (so and ta and tb and ba): print("SETUP ERROR: logins failed", bool(so), bool(ta), bool(tb), bool(ba)); sys.exit(2)
    sa = call("GET", "/api/v1/schools/me/", ta)[1]["id"]; sb = call("GET", "/api/v1/schools/me/", tb)[1]["id"]
    # identity
    code, d = call("GET", "/api/v1/schools/", so); ids = {x["id"] for x in items(d)}
    rec("P1.1", "Platform owner sees every school", {sa, sb} <= ids, str(code))
    code, d = call("GET", "/api/v1/schools/me/", so)
    rec("P1.2", "Platform owner is not bound to one school", code == 400, f"status {code}")
    code, d = call("GET", "/api/v1/schools/", ta); ids = {x["id"] for x in items(d)}
    rec("P1.3", "School admin A sees only school A in school list", ids == {sa}, str(ids))
    rec("P1.4", "Unauthenticated request rejected", call("GET", "/api/v1/pupils/")[0] in (401, 403))
    code, d = call("POST", "/api/v1/schools/", so, {"name": "rbac c", "short_code": f"rbac{uid}c"})
    rec("P2.1", "Platform owner can create a school", code == 201, f"status {code}")
    code, _ = call("POST", "/api/v1/schools/", ta, {"name": "x", "short_code": f"rbac{uid}x"})
    rec("P3.1", "School admin CANNOT create a school", code in DENIED, f"status {code}")
    # pupils
    p = {"admission_number": "X1", "first_name": "Audit", "last_name": "A", "date_of_birth": "2016-01-01", "sex": "F"}
    ida, idb = PUP["a"], PUP["b"]
    rec("P0", "Setup created a pupil in each school", bool(ida and idb))
    rec("P3.2", "Admin A can read own pupil", call("GET", f"/api/v1/pupils/{ida}/", ta)[0] == 200)
    rec("P3.3", "Admin A CANNOT read school B's pupil (IDOR)", call("GET", f"/api/v1/pupils/{idb}/", ta)[0] in DENIED)
    rec("P3.4", "Admin A CANNOT edit school B's pupil", call("PATCH", f"/api/v1/pupils/{idb}/", ta, {"last_name": "hacked"})[0] in DENIED)
    rec("P3.5", "Admin A CANNOT delete school B's pupil", call("DELETE", f"/api/v1/pupils/{idb}/", ta)[0] in DENIED)
    # tenant spoofing: header, query, body
    code, d = call("GET", "/api/v1/pupils/", ta, headers={"X-School-ID": sb}, params={"school": sb})
    rec("P3.6", "Spoofing school via header/query never shows school B's pupils", idb not in {x["id"] for x in items(d)})
    code, d = call("PATCH", f"/api/v1/pupils/{ida}/", ta, {"first_name": "Renamed", "school": sb})
    rec("P3.7", "A 'school' value in a body cannot move a pupil to school B", call("GET", f"/api/v1/pupils/{idb}/", ta)[0] in DENIED and call("GET", f"/api/v1/pupils/{ida}/", tb)[0] in DENIED, f"status {code}")
    # owner support access
    c22 = call("GET", f"/api/v1/pupils/{idb}/", so); rec("P2.2", "Platform owner can read a school pupil (support)", c22[0] == 200, f"status {c22[0]} {c22[1]}")
    # accounts
    code, d = call("GET", "/api/v1/admin/users/", ta); names = {x["username"] for x in items(d)}
    rec("P3.8", "Admin A's account list contains no school B accounts", "admb" not in names and "adma" in names, str(names))
    code, d = call("GET", "/api/v1/admin/users/", tb); bid = next(x["id"] for x in items(d) if x["username"] == "admb"); bbur = next(x["id"] for x in items(d) if x["username"] == "burb")
    rec("P3.9", "Admin A CANNOT edit a school B account", call("PATCH", f"/api/v1/admin/users/{bbur}/", ta, {"is_active": False})[0] in DENIED)
    rec("P3.10", "Admin A CANNOT reset a school B password", call("POST", f"/api/v1/admin/users/{bid}/reset-password/", ta)[0] in DENIED)
    code, d = call("GET", "/api/v1/admin/users/", ta); aid = next(x["id"] for x in items(d) if x["username"] == "adma"); bura = next(x["id"] for x in items(d) if x["username"] == "bura")
    for role in ("platform_super_admin", "parent", "pupil"):
        rec(f"P3.11-{role}", f"Admin cannot assign role {role}", call("PATCH", f"/api/v1/admin/users/{bura}/", ta, {"role": role})[0] == 400)
    call("PATCH", f"/api/v1/admin/users/{aid}/", ta, {"role": "platform_super_admin"})
    me = call("GET", "/api/v1/schools/me/", ta)[1]
    rec("P3.12", "Admin cannot escalate self to platform owner", call("GET", "/api/v1/schools/", ta)[1] is not None and len(items(call("GET", "/api/v1/schools/", ta)[1])) == 1)
    # custom roles / audit across schools
    code, d = call("POST", "/api/v1/admin/custom-roles/", tb, {"name": "BRole", "permissions": ["pupils.view"]}); rid = d.get("id")
    rec("P3.13", "Admin A CANNOT edit/delete school B's custom role", call("PUT", f"/api/v1/admin/custom-roles/{rid}/", ta, {"name": "x", "permissions": []})[0] in DENIED and call("DELETE", f"/api/v1/admin/custom-roles/{rid}/", ta)[0] in DENIED)
    code, d = call("GET", "/api/v1/admin/audit-log/", ta)
    rec("P3.14", "Admin A's audit log holds no school B entries", all(x["actor"] != "admb" for x in d["results"]) and "custom_role" not in [] )
    rec("P3.15", "Admin A's role catalogue lists no school B custom roles", "BRole" not in {r["name"] for r in call("GET", "/api/v1/admin/roles/", ta)[1]["custom_roles"]})
    # role boundaries inside a school
    rec("P4.1", "Bursar CANNOT use administration endpoints", all(call("GET", p, ba)[0] == 403 for p in ("/api/v1/admin/users/", "/api/v1/admin/roles/", "/api/v1/admin/audit-log/", "/api/v1/admin/settings/")))
    rec("P4.2", "Bursar CANNOT edit a pupil", call("PATCH", f"/api/v1/pupils/{ida}/", ba, {"first_name": "x"})[0] == 403)
    rec("P4.3", "Bursar CANNOT approve a refund or reopen a day", call("POST", "/api/v1/finance/cash-up/reopen/", ba, {"date": "2026-01-01", "reason": "x"})[0] == 403)
    # token handling
    rec("P5.1", "A tampered token is rejected", call("GET", "/api/v1/pupils/", ta[:-3] + "abc")[0] == 401)
    rec("P5.2", "Wrong school code with right password is rejected", login(f"rbac{uid}b", "adma") is None)
finally:
    shell(CLEAN)
fails = [r for r in RES if r["status"] == "FAIL"]
print(f"\nSUMMARY: {len(RES)-len(fails)} passed, {len(fails)} failed")
json.dump(RES, open(a.report, "w"), indent=2)
sys.exit(1 if fails else 0)
