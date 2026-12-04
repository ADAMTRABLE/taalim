"""
Black-box security probe against a running server (NOT a substitute for an independent penetration test).

    /usr/bin/python3 scripts/security_probe.py --base http://127.0.0.1:8100 --school-a lt --school-b lt10k

Needs two seeded schools (scripts/loadtest_seed.py). Checks: cross-school access by id, forged / tampered / expired
tokens, anonymous access, school spoofing through headers/query/body, injection-style filter input, mass assignment of
role / school, response headers, and login brute-force throttling.
"""
import argparse, base64, json, urllib.error, urllib.request

ap = argparse.ArgumentParser()
ap.add_argument("--base", default="http://127.0.0.1:8100"); ap.add_argument("--school-a", default="lt"); ap.add_argument("--school-b", default="lt10k")
a = ap.parse_args(); fails = []


def call(method, path, token=None, body=None, headers=None):
    req = urllib.request.Request(a.base + path, method=method, data=json.dumps(body).encode() if body is not None else None)
    req.add_header("content-type", "application/json")
    if token: req.add_header("Authorization", "Bearer " + token)
    for k, v in (headers or {}).items(): req.add_header(k, v)
    try:
        with urllib.request.urlopen(req, timeout=30) as r: return r.status, r.read(), r.headers
    except urllib.error.HTTPError as e: return e.code, e.read(), e.headers


def login(school, user="admin_lt", pw="StrongPass123!"):
    c, d, _ = call("POST", "/api/v1/auth/login/", body={"school": school, "username_or_phone": user, "password": pw})
    return json.loads(d)["access"] if c == 200 else None


def check(ok, name):
    print(("PASS " if ok else "FAIL ") + name)
    if not ok: fails.append(name)


ta, tb = login(a.school_a), login(a.school_b)
assert ta and tb, "could not sign in to both schools"
b_pupil = json.loads(call("GET", "/api/v1/pupils/", tb)[1])["results"][0]["id"]
b_term = json.loads(call("GET", "/api/v1/academics/terms/", tb)[1])["results"][0]["id"]

# 1. Cross-school access by id (IDOR)
for path in (f"/api/v1/pupils/{b_pupil}/", f"/api/v1/pupils/{b_pupil}/profile/", f"/api/v1/fees/invoices/?pupil={b_pupil}"):
    c, d, _ = call("GET", path, ta)
    leaked = c == 200 and (b_pupil in d.decode() and '"count":0' not in d.decode().replace(" ", "") and "results\":[]" not in d.decode().replace(" ", ""))
    check(c in (403, 404) or not leaked, f"school A cannot read school B data: GET {path.split('?')[0][:40]} -> {c}")
c, _, _ = call("PATCH", f"/api/v1/pupils/{b_pupil}/", ta, {"first_name": "Hacked"}); check(c in (403, 404), f"school A cannot modify a school B pupil -> {c}")
# 2. School spoofing: tenant comes only from the signed token
for hdr in ({"X-School": a.school_b}, {"X-School-Id": a.school_b}, {"X-Tenant": a.school_b}):
    c, d, _ = call("GET", "/api/v1/pupils/", ta, headers=hdr); check(b_pupil not in d.decode(), f"tenant header ignored {list(hdr)[0]}")
b_claims = json.loads(base64.urlsafe_b64decode(tb.split(".")[1] + "=" * (-len(tb.split(".")[1]) % 4)))
b_school = b_claims.get("school_id") or b_claims.get("school") or "x"
c, d, _ = call("GET", f"/api/v1/pupils/?school={b_school}&school_id={b_school}", ta)
check(c == 200 and b_pupil not in d.decode() and "LT/" in d.decode(), "school in query string ignored (still school A's own pupils)")
# 3. Tokens
check(call("GET", "/api/v1/pupils/")[0] == 401, "anonymous request refused")
check(call("GET", "/api/v1/pupils/", "not.a.token")[0] == 401, "garbage token refused")
h, p, s = ta.split("."); pad = lambda x: x + "=" * (-len(x) % 4)
claims = json.loads(base64.urlsafe_b64decode(pad(p))); claims["role"] = "school_admin"; claims["school_id"] = claims.get("school_id", "x")
forged = ".".join([h, base64.urlsafe_b64encode(json.dumps(claims).encode()).decode().rstrip("="), s])
check(call("GET", "/api/v1/pupils/", forged)[0] == 401, "token with edited payload refused")
none_hdr = base64.urlsafe_b64encode(json.dumps({"alg": "none", "typ": "JWT"}).encode()).decode().rstrip("=")
check(call("GET", "/api/v1/pupils/", f"{none_hdr}.{p}.")[0] == 401, "alg=none token refused")
# 4. Injection-style input must never be a 500 or return everything
for evil in ("' OR 1=1 --", "1; DROP TABLE pupils_pupil;--", "%00", "../../etc/passwd", "<script>alert(1)</script>"):
    for path in ("/api/v1/pupils/?search=", "/api/v1/pupils/?ordering=", "/api/v1/fees/invoices/?term="):
        c, _, _ = call("GET", path + urllib.request.quote(evil), ta); check(c < 500, f"no server error for {evil[:14]!r} on {path[:22]}")
check(call("GET", "/api/v1/pupils/", ta)[0] == 200, "database still intact after injection strings")
# 5. Mass assignment
c, d, _ = call("POST", "/api/v1/auth/login/", body={"school": a.school_a, "username_or_phone": "admin_lt", "password": "StrongPass123!", "role": "platform_super_admin"})
check(c == 200 and "platform" not in d.decode().lower().split('"role"')[-1][:40], "login ignores a role field in the body")
c, d, _ = call("POST", "/api/v1/academics/class-levels/", ta, {"name": "PX", "sequence": 77, "school": b_term}); 
check(c in (400, 201) and (c == 400 or json.loads(d).get("school") != b_term), "cannot create data in another school by sending a school id")
# 6. Headers
_, _, hd = call("GET", "/api/v1/pupils/", ta)
check("x-content-type-options" in {k.lower() for k in hd.keys()}, "X-Content-Type-Options set")
# 7. Brute force: repeated bad passwords against one account must lock it (bursar_lt, so the probe's own admin login keeps working)
codes = [call("POST", "/api/v1/auth/login/", body={"school": a.school_a, "username_or_phone": "bursar_lt", "password": f"wrong{i}"})[0] for i in range(15)]
check(all(c in (400, 401, 429) for c in codes), f"wrong passwords never succeed: {sorted(set(codes))}")
check(429 in codes, "the account locks after repeated failed sign-ins (429)")
print("\nFAILED:" if fails else "\nALL PASS", fails)

# (the probe leaves bursar_lt locked for 15 minutes; it clears by itself)
