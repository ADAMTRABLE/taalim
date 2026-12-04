"""
Load test against a running server (see scripts/loadtest_seed.py for the data).

    /usr/bin/python3 scripts/loadtest_run.py --base http://127.0.0.1:8100 --users 20 --seconds 30

Each virtual user signs in once, then loops over a weighted mix of the screens staff and parents use, recording the
latency of every call. Prints p50 / p95 / max per endpoint, error counts and overall throughput.
"""
import argparse, json, random, statistics, threading, time, urllib.error, urllib.request
from collections import defaultdict

ap = argparse.ArgumentParser()
ap.add_argument("--base", default="http://127.0.0.1:8100"); ap.add_argument("--users", type=int, default=20)
ap.add_argument("--seconds", type=int, default=30); ap.add_argument("--school", default="lt")
a = ap.parse_args()


def call(method, path, token=None, body=None):
    req = urllib.request.Request(a.base + path, method=method, data=json.dumps(body).encode() if body else None)
    req.add_header("content-type", "application/json")
    if token: req.add_header("Authorization", "Bearer " + token)
    t = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            data = r.read(); code = r.status
    except urllib.error.HTTPError as e:
        data = e.read(); code = e.code
    except Exception:
        data = b""; code = 0
    return code, data, (time.perf_counter() - t) * 1000


def login(user, pw):
    code, data, ms = call("POST", "/api/v1/auth/login/", body={"school": a.school, "username_or_phone": user, "password": pw})
    return (json.loads(data)["access"] if code == 200 else None), ms, code


tok, _, _ = login("admin_lt", "StrongPass123!")
assert tok, "admin login failed - is the server up and the data seeded?"
_, d, _ = call("GET", "/api/v1/academics/terms/", tok); term = json.loads(d)["results"][0]["id"]
_, d, _ = call("GET", "/api/v1/academics/streams/", tok); streams = [s["id"] for s in json.loads(d).get("results", [])]
today = time.strftime("%Y-%m-%d")
ADMIN = [  # (weight, label, path)
    (10, "pupils list", "/api/v1/pupils/"), (6, "pupil search", "/api/v1/pupils/?search=Amina"),
    (4, "setup status", "/api/v1/schools/me/setup-status/"), (4, "invoices list", f"/api/v1/fees/invoices/?term={term}"),
    (3, "outstanding fees report", f"/api/v1/reports/finance/outstanding/?term={term}"), (3, "fee collection summary", f"/api/v1/reports/finance/collection-summary/?term={term}"),
    (3, "pupil register report", "/api/v1/reports/admin/pupil-register/"), (3, "daily attendance report", f"/api/v1/reports/attendance/daily/?date={today}"),
    (3, "payments list", "/api/v1/payments/"),
]
PARENT = [(10, "parent: children", "/api/v1/parent/children/"), (10, "parent: child detail", None)]
stats = defaultdict(list); errors = defaultdict(int); lock = threading.Lock(); stop = time.time() + a.seconds


def record(label, ms, code):
    with lock:
        stats[label].append(ms)
        if code != 200: errors[f"{label} -> {code}"] += 1


def worker(i):
    parent = i % 3 == 0  # a third of the users are parents
    if parent:
        n = random.randint(1, 50)
        t, ms, code = login(f"0771{n:06d}", "LoadPass123!"); record("login (parent)", ms, code)
        if not t: return
        _, d, _ = call("GET", "/api/v1/parent/children/", t); kids = [c["id"] for c in json.loads(d)] if d else []
        mix = PARENT
    else:
        t, ms, code = login("admin_lt" if i % 3 == 1 else "bursar_lt", "StrongPass123!"); record("login (staff)", ms, code)
        if not t: return
        mix = ADMIN
    weights = [w for w, _, _ in mix]
    while time.time() < stop:
        _, label, path = random.choices(mix, weights)[0]
        if path is None:
            if not kids: continue
            path = f"/api/v1/parent/children/{random.choice(kids)}/"
        code, _, ms = call("GET", path, t); record(label, ms, code)
        time.sleep(random.uniform(0.05, 0.3))  # a person reads the screen before the next click


start = time.time()
th = [threading.Thread(target=worker, args=(i,)) for i in range(a.users)]
[x.start() for x in th]; [x.join() for x in th]
wall = time.time() - start
total = sum(len(v) for v in stats.values())
print(f"\n{a.users} users, {wall:.0f}s, {total} requests = {total / wall:.1f} req/s, {sum(errors.values())} errors\n")
print(f"{'endpoint':28} {'n':>6} {'p50 ms':>8} {'p95 ms':>8} {'max ms':>8}")
for label, v in sorted(stats.items(), key=lambda kv: -statistics.median(kv[1])):
    v.sort(); p95 = v[min(len(v) - 1, int(len(v) * 0.95))]
    print(f"{label:28} {len(v):>6} {statistics.median(v):>8.0f} {p95:>8.0f} {v[-1]:>8.0f}")
for k, c in errors.items(): print("ERROR", k, c)
