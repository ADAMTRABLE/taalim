# Load test and security probe — results and limits

Run on the development sandbox: **2 CPU cores, 8 GB RAM**, with gunicorn (2 sync workers), PostgreSQL 16 and the load
generator all on the same machine. Treat every figure as a *conservative lower bound for one small box*, not a
production capacity promise. Reproduce with `scripts/loadtest_seed.py`, `scripts/loadtest_run.py`, `scripts/security_probe.py`.

## Data used
| School | Pupils | Rows created |
|---|---|---|
| `lt` | 3,000 | invoices, ~60 % paid, 60,000 attendance rows, 54,000 marks |
| `lt10k` | 10,000 | 10,000 invoices, 200,000 attendance rows, 180,000 marks, 100 assessment sets |

## What the test found and fixed
| Operation (10,000-pupil school) | Before | After |
|---|---|---|
| Fees-owing report (all pupils) | ~31 s (two queries per pupil) | 0.17 s |
| Attendance summary report (year) | 17.1 s (three queries per pupil) | 0.40 s |
| Calculate term results, one stream, 6 subjects (715 pupils) | 41.9 s (about ten queries per pupil) | 1.7 s |

All three now use a fixed number of queries however many pupils there are. Measured but **not changed**:
publishing report cards for one stream (715 pupils) takes ~10 s (it writes a snapshot and an audit row per card);
the full pupil-register report (10,000 rows, unpaginated) takes ~1.2 s.

## Single-user latency, 10,000-pupil school (warm)
pupils list 23 ms · search 23 ms · setup status 46 ms · fee collection summary 47 ms · payments list 103 ms ·
invoices list 116 ms · outstanding fees 156 ms · parent children 32 ms · parent child detail 106 ms · staff login 284 ms.

## Concurrent users (2 cores, sync workers)
30 simulated users (a third parents, two thirds office staff, thinking 0.05–0.3 s between clicks — far busier than real people):
* 3,000-pupil school: **~37 requests/s**, median 530–750 ms per screen, p95 under 1.1 s, 0 server errors.
* 10,000-pupil school: **~23 requests/s**, median 0.7–1.4 s, p95 2–3 s, 0 server errors.
Under saturation every endpoint slows by the same amount, which means the box is out of CPU, not that one query is slow.
Rough sizing: a real user clicks every ~10 s, so one 2-core box serves on the order of **200 simultaneously active users**.
A 10,000-pupil school on report-card day is unlikely to exceed that, but plan 4 cores and a separate database server for it.
Sign-in costs 0.3–0.4 s of CPU (deliberately slow password hashing): a burst of parents all signing in at once is the
heaviest moment — it queues, it does not fail.

## Not measured (be honest about it)
* Anything on real hardware, behind a real load balancer, over a real network; PDF generation under load; SMS and
  payment-gateway calls; the two frontends' bundle download times.
* More than one app server. Throttling now uses Redis when `REDIS_URL` is set (it used a per-worker memory cache before),
  and account lockout is already in the database.
* Persistent database connections (`CONN_MAX_AGE`) are **off** on purpose: the row-level-security tenant is set per
  connection, so reusing connections needs a reset-per-request guarantee proved by a test first. Turning it on (or
  adding PgBouncer) would raise throughput, and is the first thing to do if capacity becomes a problem.

## Security probe (`scripts/security_probe.py`): 33 of 33 checks pass
School A cannot read, list or modify school B's pupils/invoices by id; tenant headers and query/body school ids are
ignored; anonymous, garbage, edited-payload and `alg=none` tokens are refused; injection-style strings in search /
ordering / filters give no server error and no data change; a `role` field in the login body is ignored; sending another
school's id when creating data does not cross schools; `X-Content-Type-Options` is set; five wrong passwords lock the
account (429) for 15 minutes — a known trade-off, someone can lock a known account out for a while.

**This is a black-box self-check by the developer, not a penetration test.** An independent tester should still
review: file upload handling (photos, imports), PDF generation inputs, the payment webhook, JWT lifetime and
refresh-token handling, CSRF/CORS for the two web apps, dependency CVEs, secrets management and backups.
