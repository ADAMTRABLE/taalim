# Scalable Ugandan Primary School Management System — Frontend

**Phases 1–3** of the React frontend roadmap (Part 7 of the blueprint)
are complete: shared package + auth flow, the admin setup wizard and
staff management, and pupil/guardian management. Built fresh, only
after every backend phase was complete, per the standing project
decision.

Every phase below is verified end-to-end against the **real Django
backend** — not mocked — using headless-browser tests (Playwright)
that fill in actual forms and confirm real PostgreSQL data renders
back correctly. Screenshots in `screenshots/` are from those runs.

## What's here

```
frontend/
  packages/
    shared/              # @sms/shared — typed API client, auth token handling
    admin-teacher-app/    # School Admin / Head Teacher / Teacher / Bursar / Registrar UI
    parent-app/           # Placeholder only — full build is Phase 8
```

---

## Phase 1 — Foundation

- **`@sms/shared`**:
  - **`src/generated/api-types.ts`** — TypeScript types generated
    directly from the real backend's OpenAPI schema
    (`drf-spectacular` + `openapi-typescript`), not hand-maintained.
    Regenerate with `npm run generate-types` after any backend API
    change.
  - **`src/apiClient.ts`** — wraps `openapi-fetch` (bound to the
    generated types) with auth header injection and automatic
    refresh-on-401 (one silent retry, never a loop). Tested directly:
    token attachment, successful refresh-and-retry, refresh failure
    triggering logout, and "never even try to refresh a token that
    was never there."
  - **`src/authTokens.ts`** — `InMemoryTokenStore`, framework-agnostic
    (no React, no Zustand). Proven framework-agnostic directly:
    `admin-teacher-app` wraps it in Zustand, `parent-app` wraps the
    *exact same class* in plain `useSyncExternalStore`.
  - **`src/login.ts`** — deliberately outside the authed client, since
    login has no token to attach yet.
- **`admin-teacher-app`**: login page (chalkboard-green/manila-cream
  split layout, grounded in a Ugandan school office's registers and
  exercise books, not a generic SaaS look) → JWT tokens in Zustand →
  protected routing → a dashboard fetching `/api/v1/schools/me/` with
  the real access token.
- **`parent-app`**: minimal placeholder — Phase 8 owns its real build.
  Currently 60KB gzipped including React, comfortable headroom under
  the ~150KB budget.

### A real bug found and fixed during Phase 1

**CORS was never configured on the backend.** Eleven backend phases
were built and tested entirely through Django's test client and
direct `curl` calls — nothing ever exercised a real browser making a
cross-origin request, so the gap was invisible until the first
Playwright run: login failed with `blocked by CORS policy`. Fixed by
adding `django-cors-headers`, configured per Part 10's requirement
("CORS locked to the known frontend origins," never a wildcard) —
`config/settings.py` allowlists dev/build origins via
`CORS_ALLOWED_ORIGINS`, overridable by environment variable in
production.

A second, smaller bug from the same root cause: the API client's
`baseUrl` initially included `/api/v1`, which the generated OpenAPI
path keys *also* include — every request hit
`/api/v1/api/v1/schools/me/`. Fixed by making `baseUrl` the bare
origin only, documented in `apiClient.ts`'s own docstring.

---

## Phase 2 — School & User Management

- **Setup page (`/setup`)** — the roadmap's "admin setup wizard,"
  built as five independent sections (Academic Years, Terms, Class
  Levels, Subjects, Streams) rather than a strict linear wizard: a
  School Admin genuinely returns mid-year to add a term or subject,
  so nothing is gated behind completing a previous step. "Set as
  current" on an academic year calls the backend's `set-current`
  action directly. Verified live: created a 2026 academic year, a P5
  class level, and Mathematics; set 2026 current and watched the
  "CURRENT" badge appear.
- **Staff page (`/staff`)** — lists staff and provisions new accounts
  via the backend's `create_staff_member()` service. Verified live:
  added "Joyce Nakato" as a Teacher, watched her appear after the
  list's automatic refetch.
- **`AppShell`** — the shared top-nav layout every authenticated
  screen uses from this phase on.
- **TanStack Query**, introduced here rather than Phase 1 — Phase 1
  had exactly one authenticated fetch, which didn't justify the
  dependency; Phase 2's six list/create pairs across two pages did.

### A real backend gap found and fixed during Phase 2

**`drf-spectacular` was generating one schema for both reading and
writing each resource**, so generated frontend types demanded
read-only, server-set fields (`id`, `is_current`, `status`, ...) on
every `POST` body — impossible to satisfy from real form data. Fixed
by enabling `COMPONENT_SPLIT_REQUEST` in `SPECTACULAR_SETTINGS`,
which makes drf-spectacular emit separate `*Request` schemas that
correctly exclude read-only fields.

A second, smaller gap: two `@action` methods (`set-current` on both
`AcademicYear` and `Term`) take no request body, but spectacular
inferred one anyway. Fixed with an explicit `@extend_schema(request=None)`
on each.

---

## Phase 3 — Pupil Management

- **Pupils list (`/pupils`)** — table of pupils with an admission form
  calling the backend's `/pupils/admit/` endpoint, which creates the
  pupil and its first enrollment atomically (there's no bare "create
  pupil" endpoint by backend design — Stage 1 §10: a pupil can't
  exist without a class placement).
- **Pupil detail (`/pupils/:id`)** — the enrollment card shows the
  pupil's current placement, an expandable history section, a
  "Promote / move class" action, and a "Transfer out" action; a
  Guardians panel supports linking an existing guardian or creating
  and linking a new one in a single flow, with an unlink action.
  Verified live end-to-end: admitted "Grace Auma" into P5/2026;
  created and linked "Peter Auma (father)" as a guardian in one flow;
  promoted her to P6/2027 and confirmed the history panel shows
  exactly what the backend's design promises — **"2027 — P6 ·
  promoted · active"** above **"2026 — P5 · new · closed"** — the
  append-only enrollment history rendered as real UI for the first
  time.
- Two small, legitimate backend additions made to support the detail
  page: `filterset_fields = ["pupil"]` on the enrollment/transfer/
  guardian-link read-only viewsets (there was no way to fetch "just
  this pupil's history" without it), and explicit `@extend_schema`
  annotations on four more custom actions (`admit`, `promote`,
  `transfer-out`, `link-to-pupil`) that were generating inaccurate
  request types — the same class of issue fixed once in Phase 2,
  now fixed everywhere it recurred.

### A real bug found and fixed during Phase 3

**`useLinkGuardianToPupil(guardianId)` took the guardian ID as a hook
argument**, which works fine for linking an *existing* guardian but
breaks for "create a new guardian, then immediately link it" — the ID
doesn't exist yet when the component first renders, so the hook
captured a stale empty string in its closure. Fixed by moving
`guardianId` into the mutation's *call-time variables* instead of the
hook's arguments — the value used is always the one from the actual
call, never a stale render.

### A mid-session environment reset, and how it was handled

Partway through this phase, the sandbox environment was reset,
wiping everything outside previously-saved output files. Recovery:
restored the project from the last delivered zip (end of Phase 2),
rebuilt PostgreSQL/the Python venv/`node_modules` from scratch, and
**redid** the Phase 3 backend edits that had been made but not yet
saved — verified by rerunning the exact backend and frontend test
suites afterward rather than assuming the recreated code was correct.
Nothing in this README describes work that wasn't independently
re-verified after the reset.

---

## Known limitations / deviations (documented, not silent)

- **Refresh token is held in memory, not an httpOnly cookie.** Part 10
  describes an httpOnly-cookie refresh token; the actual backend
  returns both tokens in the JSON response body (standard
  `djangorestframework-simplejwt` behavior) — it was never extended
  to set a cookie. Documented in `authTokens.ts`'s own docstring, not
  silently pretending to match the blueprint's ideal. Switching later
  is a backend change plus a small change to `attemptRefresh()` in
  `apiClient.ts` — nothing else in either app would need to change.
- **Google Fonts don't load in this sandboxed build/test
  environment** — its network egress is restricted to package
  registries. The design still renders correctly via each font's
  fallback (visible in the screenshots); a real deployment with
  normal internet access loads the actual typefaces.
- **No design-system component library yet** — Part 7 describes a
  shared component library; three phases in, there's `Button`,
  `TextField`, `SelectField`, `Card`, and `AppShell` in
  `admin-teacher-app/src/components/`, which is enough real usage to
  extract from responsibly. Formal extraction into a shared package
  is still deferred until the parent app also needs some of them.
- **`parent-app` is a placeholder**, not a built app — Phase 8 owns it.
- **No admission-application review flow** — the backend's
  `AdmissionApplication` model and accept-path exist (Phase 3 of the
  backend), but the frontend's admission flow goes straight through
  `/pupils/admit/` rather than a separate "review applications"
  screen. Reasonable for now since most schools process admissions
  as a single administrative action, not a multi-person review
  workflow; worth revisiting if that assumption turns out wrong.

## Running it

### Backend must be running first
See the backend's own README (`../README.md`) — `docker compose up`
or the local Postgres setup, plus at least one school/user seeded for
login to succeed against.

### Install and run

```bash
cd frontend
npm install
npm run dev:admin      # admin-teacher-app, http://localhost:5173
npm run dev:parent     # parent-app placeholder, http://localhost:5174
```

Copy `packages/admin-teacher-app/.env.example` to `.env` if your
backend isn't on `http://localhost:8000`.

### Running the tests

```bash
cd packages/shared && npx vitest run             # 14 tests
cd packages/admin-teacher-app && npx vitest run   # 3 tests
```

### Regenerating API types after a backend change

```bash
cd ../../  # to the Django project root
./venv/bin/python manage.py spectacular --file frontend/packages/shared/openapi-schema.yaml
cd frontend/packages/shared
npm run generate-types
```

## Phase 4 — Marks Entry & Timetable

**Marks** (`/marks`): pick term → class → subject, then create assessments (continuous/exam, max score, weight %), enter scores per pupil in a grid (saves on blur/Enter, per-row "Saved ✓" or error), and press *Compute results* to rank the class. **Timetable** (`/timetable`): a Mon–Fri × 8-period grid per stream; only subjects/teachers actually assigned to that stream for the term are offered, and teachers already booked that period are labelled "(busy this period)".

Screenshots: `screenshots/marks_scores_results.png`, `marks_overmax_error.png`, `timetable_grid.png`, `timetable_clash.png`.

New frontend pieces: `lib/queries/{assessments,roster,timetable,util}.ts`, `lib/classOptions.ts`, `pages/{MarksPage,TimetablePage}.tsx`. `util.ts` holds `unwrap`, `fetchAllPages` (follows cursor pagination — rosters can exceed one 25-row page) and `errorMessage` (flattens any DRF error shape to one sentence); older hooks still carry their own copy of `unwrap` and can be migrated opportunistically.

### Real backend problems found by using the screens (all fixed, all tested)

1. **Business-rule errors were HTTP 500s.** Ten service modules raise Django's `ValidationError`, which DRF doesn't translate. Entering 77 on a /50 assessment crashed with a 500. Fixed once, globally: `apps/core/exceptions.py` + `EXCEPTION_HANDLER` maps it to a 400 with the message. This was latent across assessments, fees, payments, attendance, imports, etc.
2. **No way to read saved scores back.** Added `GET /api/v1/assessments/{id}/scores/` (view permission, unpaginated — one row per pupil).
3. **List endpoints lacked filters** the screens need: assessments (term/subject/class_level/stream/type), results, report cards, timetable, teacher assignments, enrollments (stream/class_level/year/status).
4. **Timetable clash messages were generic.** DRF's auto unique-together validator fired before the friendly check ("fields staff, day_of_week… must make a unique set"). Disabled it on that serializer so the readable messages show.
5. Custom actions `enter-score`, `compute`, `publish` annotated with `@extend_schema` so generated types are accurate.

Tests added in `tests/test_phase4_api_e2e.py` (over-max → 400, scores action + filters, teacher/stream clash text).

### Environment note: RLS only protects non-superusers
After a sandbox reset I recreated the dev DB role as a Postgres **superuser**; superusers bypass row-level security even with `FORCE`, and `test_assessments_and_results_are_isolated_per_school` failed because of it. The app role must be `NOSUPERUSER` (needs `CREATEDB` for tests). The dev seed script is `scripts/seed_dev.py` (`python manage.py shell < scripts/seed_dev.py`).

### Known Phase 4 limits
- Grades show "—" until the school defines grading bands (per-school bands decision); there is no UI for bands yet.
- Publishing report cards and re-opening locked results have backend endpoints but no screen yet (comes with the report/dashboard phase).
- Timetable periods are a fixed 8×40-minute default (times editable per slot); no break/lunch modelling.
- Marks entry is online-only; the offline queue is Frontend Phase 5 (attendance).

## Phase 5 — Attendance with an Offline Queue

**Attendance** (`/attendance`): choose term, class and date; tap Present / Absent / Late / Excused per pupil (or *Mark all present* and fix the exceptions); *Save register*. A banner shows when the device is offline and how many marks are waiting to sync.

### How the offline path works
- **Online:** Save calls `POST /attendance/bulk-mark/` directly.
- **Offline, or the connection drops mid-save:** the marks go into `AttendanceQueue` (`lib/offline/attendanceQueue.ts`), persisted to `localStorage` under a key containing the school and user id, so a closed tab or dead battery loses nothing and two teachers sharing a device never see each other's queue. A newer mark for the same pupil+date replaces the older one.
- **Replay:** automatically when the browser fires `online`, on page load, and every 30 s (the `online` event is unreliable on flaky links), or via *Sync now*. Replay goes through `POST /attendance/sync-offline/` in `client_timestamp` order with one idempotency key per entry, one batch per class; only one flush runs at a time.
- **Conflicts are never silently overwritten.** If someone changed the record on the server after the mark was queued, the server keeps its version and the page tells the teacher exactly which pupil/date disagreed ("you marked excused, the register now says absent").
- **Rejections** (e.g. not the class teacher) keep the entries queued with the server's reason attached; network errors keep everything and retry later.

The queue is framework-free and unit-tested (10 tests: persistence, per-user keys, replacement, batching per class, offline/conflict/rejection outcomes, concurrent flush, corrupt/blocked storage). React reads it through `useSyncExternalStore`.

### Verified live (Playwright against the real backend, row-level security enforced)
Online save → persists across in-app navigation → browser set offline → marks queued (2 entries in localStorage) → a second actor changes one of those pupils on the server → browser back online → auto-sync applied one mark, reported the other as a conflict, queue emptied, UI matched the server. Also: the class teacher saved successfully; a teacher who is not the class teacher got the readable 403 message. Zero 500s, zero console errors. Screenshots: `attendance_offline_queued.png`, `attendance_conflict.png`.

### Backend changes this phase
`date/pupil/status/enrollment` filters on the attendance list; `@extend_schema` on `bulk-mark`/`sync-offline` plus an `OfflineSyncResult` serializer so the generated response type is accurate (it had been mis-inferred as a single record); test for the date filter.

### Known Phase 5 limits
- Offline only covers attendance. Marks entry is still online-only, and there is no service worker, so the *page itself* needs to have been loaded while online (the PWA shell arrives with the parent/teacher portal phase).
- Auth tokens are memory-only (by design), so after a full page reload the teacher must sign in — which needs a connection — before queued marks can replay. They stay safely on the device meanwhile.
- No reason-code UI for Excused/Absent yet (the API supports it).
- A past-dated register can be marked; there is no school-defined cutoff rule.

## Phase 6 — Fees, Invoices & Payments

**Fees** (`/fees`) has three tabs. *Fee structures:* create one per term (optionally per class), add/remove fee items while it is a draft (amounts typed as "1,500,000", kept as whole-shilling integers), publish (items then lock), and *Generate invoices* (safe to re-run — pupils who already have a term invoice are skipped, so a re-run reports "Generated 0"). *Invoices:* filter by term/status, billed/collected/outstanding totals, expandable line items. *Payments:* record a cash/bank payment (a receipt number is issued, e.g. RCT-000004), see the pupil's outstanding balance as you type, start a mobile-money payment (creates a **pending** payment), reverse a confirmed payment with a reason (the invoice returns to open; history is never edited).

Screenshots: `fees_structure.png`, `fees_invoices.png`, `fees_payments.png`.

New pieces: `lib/money.ts` (UGX formatting/parsing, 4 tests — UGX has no minor unit, so `*_minor_units` are whole shillings), `lib/queries/{fees,payments}.ts`, `components/PupilPicker.tsx` (type-to-filter), `components/ui/Badge.tsx`, `pages/FeesPage.tsx` + `pages/fees/*`. List failures (e.g. a teacher without fee permission: "You do not have permission to perform this action.") show an error instead of a misleading empty table.

### Backend changes found by using the screens
1. **Overpayment was silently accepted (superseded in Phase 12).** It was first rejected; the school then chose instead to accept it and keep the extra as credit on the pupil's account, usable on any of their bills. See the Phase 12 section.
2. **Wrong generated types:** POST actions returning lists (`generate-invoices`, `bulk-mark`, `compute`, `publish`) were typed as paginated; the API returns plain lists. Fixed with `pagination_class=None`. The committed OpenAPI types were also stale (missing the fee-item and balance endpoints) — regenerate after any backend change.

### Known Phase 6 limits
- **No parent-facing payment screen yet.** The parent app is still a placeholder; the parent payment flow is built with it in Phase 8. What exists now is the bursar/admin side.
- **Mobile money stops at "pending".** Pesapal's checkout hand-off is still stubbed on the backend, so no payer is redirected anywhere; the payment confirms only when the (verified) webhook arrives.
- Receipts show a number only; no PDF yet. Waivers/discounts have a backend API but no screen. Per-line payment targeting (`target_line_ids`) is supported by the API but not exposed in the form; payments allocate oldest-first.
- Pupil pickers load all pupils and filter client-side — fine at primary-school scale.
- The nav shows every section regardless of role; permission errors are handled gracefully, but hiding links by role is part of the Phase 8 portal work.

## Phase 7 — Reports & Dashboards

**Dashboard** (`/`): KPI tiles (pupils enrolled, present today, fees collected %, outstanding) plus four charts — attendance today (one 100% stacked bar), average score by subject, collections by payment method, largest balances owed. **Reports** (`/reports`): 14 reports in four groups (Academic, Attendance, Finance, Administration), each with its own filters (term, class, subject, date or date range, pupil, status), a results table, and **Download CSV**.

Screenshots: `dashboard_admin.png`, `dashboard_bursar.png`, `reports_attendance_summary.png`.

### Role-aware by design
Panels, report links and nav items appear only for roles the backend allows (`lib/roles.ts` mirrors `apps/reporting/permissions.py`). Verified live: a **bursar** sees only the finance tiles/charts and finance reports; a **teacher** sees attendance and academic only and no Fees link; the admin sees everything. This is display-only — the backend still enforces every request. Roles the token can't classify (custom roles) are shown the link and rely on the backend's answer, which the pages surface as a message.

### Charts (data-viz method applied)
Hand-built, dependency-free components in `components/charts/` (no chart library, so the bundle stays small). Single-series magnitude = one dark hue with thin baseline-anchored bars and every value labelled; the one part-to-whole chart uses the **validated** 4-slot categorical palette (CVD ΔE 9.1, normal-vision ΔE 22.9, checked with the skill's `validate_palette.js`), a fixed colour per attendance status, 2px gaps between segments, direct labels and a legend. Three of the four hues sit under 3:1 contrast on the card surface, so every chart ships a **"View as table"** alternative and keyboard-focusable marks with hover/focus tooltips. No dual axes; no colour-only identity.

### Verified live (real backend, seeded data)
Every figure was checked by hand against the data: Math average (97+84+66.4+48)/4 = 73.85, collected 2.6M / invoiced 7.2M = 36.1%, outstanding 4.6M across 3 pupils, 2 attendance days per pupil. CSV export downloads with correct content. 0 server errors, 0 console errors.

### Backend changes this phase
All 14 report endpoints were untyped `APIView`s and so absent from the OpenAPI schema; each now has a response serializer and documented query parameters (`apps/reporting/serializers.py`), so the client is fully typed.

### Things worth knowing
- **"Attendance %" means "present" only; late is counted separately** (the backend's existing definition). The dashboard was briefly counting late as present, which disagreed with the report; it now matches.
- **CSV safety:** names are user-entered, so cells starting with `= + - @` are prefixed with `'` (spreadsheet formula injection); tested.
- The outstanding-fees report loops over pupils on the server (one balance query each). Fine for hundreds of pupils; it should become a single aggregated query before a school reaches thousands.
- Subject averages on the dashboard make one request per subject (the API reports one subject at a time).
- No PDF export or printing; CSV only. Report cards are not here (they belong with the publish flow).
- Admin bundle is now ~107 KB gzipped; route-level code splitting is a Phase 8 task.

## Phase 8 — Parent Portal, Bundle Budget & Offline Shell

### What was missing first
The backend had **no parent side at all**: nothing let a guardian have a login, and the role had no endpoints (the permissions file promised "dedicated, narrowly-scoped endpoints" that were never written). So this phase started in the backend:

- `apps/parent_portal/` — `GET /parent/children/`, `GET /parent/children/{id}/` (profile, attendance, fees, published results, timetable in one small payload), `POST /parent/children/{id}/pay/`, `POST /parent/change-password/`.
- `POST /guardians/{id}/create-portal-account/` (staff) — username is the guardian's phone, password returned **once**; the guardian list now reports `has_portal_account`.
- Every parent query starts from that guardian's own `PupilGuardian` links. Someone else's child returns **404, not 403**, so ids can't be probed. Parents get no access to any staff endpoint (tested against six of them).
- Visibility rules: results appear only for terms with a published report card; "present" means present only (late is shown separately); pending/failed/reversed payments never reduce the balance; guardians with `view_only` / `no_payment` cannot pay (403, and the button is not shown).
- 16 backend tests (`tests/test_phase8_parent_portal.py`), including two families in one school and the same phone number in two schools (separate accounts, no link).

### The parent app (`packages/parent-app`)
Sign in (school code, phone, password) → My children → one child with Overview / Attendance / Fees / Results / Timetable → Pay → Account. Hand-rolled, as decided: `lib/cache.ts` is a ~100-line stale-while-revalidate cache, `lib/router.ts` is hash routing, no UI or query library. System fonts, one small stylesheet.

- **Size:** 68 KB gzipped on first load (React is most of it); Pay and Account load on demand. Budget was ~150 KB.
- **Slow networks:** on Chrome's Fast-3G preset the login screen is usable in about 1.0 s cold (`e2e/e2e_3g.py`; sandbox server is local, so real latency will add to this).
- **Offline:** after one visit the shell opens with no signal (service worker). If the parent ticked *Keep me signed in on this phone*, the last-fetched children/fees/results are readable offline, with an "Updated 5 min ago / Couldn't refresh" line and a "No internet" bar. Paying is disabled offline. Without that tick (the default) nothing is stored and the refresh token stays in memory, as in the staff app.
- **Sign out wipes** the token and every cached child record (unit-tested).
- **Pay:** amount defaults to everything owed; cannot exceed what is owed. Because Pesapal checkout is still stubbed, the result screen says plainly that the request was recorded, **no money has been taken**, and the balance is unchanged; the payment shows as *pending*.

### Staff app
- **Route-level code splitting:** entry bundle 107 KB → 79 KB gzipped; each screen is its own chunk (Fees 4.9 KB, Reports 4.6 KB, …). A teacher who only takes attendance never downloads the charts or reports.
- **Offline shell:** same service worker approach; the build emits `asset-manifest.json` so **every** screen (lazy chunks included) is precached on first visit (24 files). Without that, a screen not yet opened would not exist offline.
- **Sign-in screen warns about parked marks:** reopening offline shows "N attendance marks are saved safely on this device…" (`lib/offline/pending.ts`, tested).
- **Pupil page → Guardians:** "Create parent portal login" shows the one-time password in a box that is gone once dismissed.

### Verified live (real backend, row-level security enforced; scripts in `frontend/e2e/`)
Rose (2 children) sees exactly her two, balances 420,000 / 620,000 (billed 620,000, paid 200,000); attendance 70% = 7 present of 10 (late and excused not counted); Brian's unpublished marks hidden; paying more than owed is blocked; a partial request leaves the balance unchanged and lists as pending; Grace (view-only) sees no pay button; an unknown child id is handled; offline reload shows saved data and disables paying; sign-out wipes storage; a login created by staff in the browser works for the parent. 0 server errors. Screenshots: `frontend/screenshots/parent_*.png`, `admin_portal_login_issued.png`, `login_offline_pending.png`, `attendance_offline_queued_p8.png`.

Demo data: `python manage.py shell < scripts/seed_parent_demo.py` (after `seed_dev.py`) — parents `0700111222 / RosePass12345!` and `0700333444 / GracePass12345!`, school `kjs`.

### Known Phase 8 limits
- **No password reset for parents.** A forgotten password needs an SMS code (vendor deferred) or a staff reset action, and there is no staff reset yet — `create-portal-account` refuses if one exists. Next small backend task.
- **Offline attendance still needs the register opened while online** (the roster lives in memory), and a teacher cannot *sign in* offline, so marks parked on a phone that was reloaded offline wait until the next sign-in with signal. Prefetching rosters and a persisted staff session are the two fixes; the second is a security decision I did not make for you.
- Fees tab shows balances and payments but there are no PDF receipts or report cards (still no rendering pipeline).
- Advance payments with no open invoice are still rejected (Phase 6 decision, still unconfirmed).
- English only. Mobile-money checkout is the stub; the Pay flow will need the redirect/confirm step once Pesapal is live.
- Fonts (Fraunces etc.) still cannot be checked in the sandbox; the parent app uses system fonts on purpose.

## Phase 9 — Messaging, Notices & Homework

### Staff app → Messages (new nav item; roles that hold the communication permission)
- **SMS to parents:** compose to the whole school, one class, or one pupil's guardians; character and SMS-part counter; history with a per-message delivery summary ("3 guardians: 3 queued (not sent)") that expands to each guardian's status. **Fee reminders** (one per pupil who owes, with a confirm step).
- **Notices:** post a notice for the whole school or one class level, with show-from / hide-after dates; list shows Showing / Scheduled / Expired; delete with confirmation. Parents read these in the Parent Portal — **no SMS needed**.
- **Homework:** set per class/stream and subject (teachers only for their own assignments — the backend enforces it and the message is shown).
- **Honest about SMS:** a banner on the page says text messages are **not being sent** because no vendor is connected, buttons say "Save message (queued)", and results say "queued, not sent". It reads the new `GET /communication/status/` flag, so the wording flips by itself once an adapter exists.

### Parent app
New **Notices** screen (school-wide plus notices for a class one of your children is in; scheduled and expired ones hidden) and a **Homework** tab per child (that child's stream/class only, from a week ago onward). Both use the offline cache. Parent bundle 68 KB gz; staff entry 79 KB; the Messages screen is a 5 KB lazy chunk.

### Bugs found in the backend by reading it for this phase (fixed, tested)
- A **"class" message with no class chosen went to every guardian in the school**; "individual" with no pupil and blank bodies were accepted. Now 400.
- A **class-scoped notice with no class** and an expiry before the publish date caused a server error / bad data; now validated. Homework needs a class or stream.
- Sending to nobody reported success; the UI now says "Nobody received this".
- `Message` list now returns counts (`recipient_count`, `status_counts`, `without_phone`) instead of every recipient; the per-guardian list is on the detail view with names. (Existing `send` still returns the full detail.)
- New parent endpoints: `GET /parent/notices/`, `GET /parent/children/{id}/homework/` (404 for someone else's child).
- 9 new backend tests (`tests/test_phase9_messaging_ui.py`): validation, counts, no-phone guardians, notice/homework visibility per class, role separation both ways.

### Verified live (`frontend/e2e/e2e_messages.py`)
Admin saves a school-wide message → 3 guardians queued, never "sent"; a class message can't be submitted until a class is chosen; fee reminders need confirmation; four notices posted (school, P5, P6, future) → Rose sees school + P5 only; homework posted for P5 Blue → shows on Amina's Homework tab. 0 server errors. Screenshots: `messages_*.png`, `parent_notices.png`, `parent_homework.png`.

### Known Phase 9 limits
- **Nothing is delivered by SMS** until a vendor adapter exists (by design). Guardians with no phone number are flagged but can never be reached by SMS anyway.
- **Teachers and bursars may send school-wide SMS**: that is what the existing permission matrix grants (`communication: create`). Worth deciding whether school-wide should be admin/head-teacher only before SMS goes live; it is one rule in `apps/core/permissions.py` plus a hide in the audience list.
- No editing of a notice or homework after posting (delete and repost); no attachments; no read receipts; parents cannot reply.
- Fee reminders are one message per pupil, so a guardian with three children owing fees gets three texts.
- No push notifications; the parent has to open the app to see new notices.

## Phase 10 — Bulk Import (pupils, guardians, opening balances)

### The screens (`/import`, `pages/ImportPage.tsx`, `pages/imports/ReviewBatch.tsx`)
Choose what to import → download a blank template → pick a CSV → **Check file (nothing is saved yet)** → review → confirm → done. History of past imports sits underneath; a checked-but-not-imported file can be reopened and approved later.
- **Preview first:** three tiles (rows / ready / problems). Problem rows show by default, each with plain-language reasons ("Class does not match any class level in Setup", "Date of birth is not a date we can read…"). Problem rows are never imported and never guessed at.
- **Download problem rows to fix:** a CSV of the original rows plus a `what_to_fix` column; fix and upload just those rows.
- **Import the good rows now**, skip the rest. A confirmation step says how many will be saved and that it cannot be undone from this screen.
- **Roles mirror the backend:** a registrar can *upload* but not *approve* (the screen says "ask the School Admin or Head Teacher"); a head teacher can approve but not upload; teachers/bursars have no Import link.
- Excel files are refused with the exact "Save As → CSV UTF-8" instruction; non-UTF-8 files get a warning; over 2 MB / 3,000 rows is explained by the server.

### Changed in this pass
- **Guardian import now handles siblings.** Before, a parent with two children had to appear on two rows and the second was flagged as a duplicate; a sibling admitted later was flagged because the parent already existed — so any school with siblings could not import guardians cleanly. Now the same phone **and** the same name means the same person: the pupil is linked to the existing guardian (one guardian, two children). The same phone with a **different name** is still flagged for a human (e.g. a couple sharing one phone) and is never auto-merged. Importing a link that already exists is flagged instead of crashing the commit. (3 new backend tests; two older tests updated to the new rules.)
- **Phone numbers survive CSV downloads:** the spreadsheet-formula protection used to put an apostrophe in front of `+256…`, which would corrupt a re-uploaded problem file. Phone-shaped text (digits and separators only) is now left alone; anything with letters or operators is still neutralised (tested).
- Error wording for the two new reasons, and for `sex` / `relationship_type` ("use M, F, male or female…").
- **gzip enabled** on API responses: a 3,000-row preview is ~1.5 MB of JSON.

### Verified live (`frontend/e2e/e2e_import.py`, `e2e_import_roles.py`)
Pupils file with 6 rows (3 good; unknown class, an admission number already in the system, a garbage date) → 6 / 3 / 3, reasons shown, problem file downloaded, import blocked until an academic year is chosen, then 3 imported. Guardians file → one guardian linked to two siblings, the existing parent linked to the new pupil (not duplicated; checked in the database), the shared-phone-different-name row and the bad relationship flagged, a `+256…` phone intact in the download. Opening balances: unknown pupil flagged; importing the same file twice is refused with a clear message. Registrar and teacher behaviour as above. 0 server errors. Screenshots: `import_p10_*.png`.

### Known Phase 10 limits
- CSV only (no .xlsx), comma-separated: a file saved with semicolons (some regional Excel settings) shows the "missing required column" message from the server.
- A guardian row needs a phone for sibling detection; rows with no phone always create a new guardian.
- Pupils are enrolled at class level (no stream), as in the backend; assign streams afterwards.
- Opening-balance amounts are whole shillings in a column still called `opening_balance_minor_units` (the backend's name; UGX has no minor unit).
- No undo for a committed import; no re-validate of a fixed file inside the same batch (upload the fixed rows as a new file).
- The past-imports list shows the latest 25.

## Phase 11 - welfare, documents and the optional modules
Screens: **Welfare** (Discipline and Medical tabs), **Documents**, **Modules** (the on/off switches), and **Transport**, **Library**, **Inventory**.
- **Need-to-know welfare.** The server decides who sees what; the screen only reflects it. Administrators and head teachers see every pupil; a class teacher sees their own class and gets a clear message if they try to record for another class; a staff member added to a medical record (for example the nurse) can read it but not change it and sees no access list; nobody outside those groups sees discipline records.
- **Medical access list.** Administrators and head teachers add or remove named staff on a record. An empty medical form is refused with a plain message.
- **Documents.** Stores a link to the file, not the file itself. Links open in a new tab safely. Head teachers can view; only the School Admin adds or removes. Removing a document does not delete the file.
- **Optional modules.** Transport, Library and Inventory start switched off. While off they are absent from the nav, and opening the address shows "switched off" with a link to Modules for the administrator. Switching off keeps the records; switching back on restores them.
- **Library.** Lend is disabled when no copy is on the shelf; past-due loans show as Overdue; return puts the copy back. Librarians cannot delete books.
- **Inventory.** Stock in and out with history; taking out more than is on hand is refused. Store officers cannot delete items.
- **Fix found while verifying.** `DocumentsPage` did not compile under strict TypeScript (the document type is optional in the generated API types), so the production build failed. Fixed; the build is clean.
- **Verified live** (`e2e/e2e_phase11.py`, 38 checks, real backend): admin, nurse, class teacher, librarian and store officer each see only their own screens; no 5xx responses. Demo data: `scripts/seed_phase11_demo.py` (run after `seed_dev.py`); reset with `scripts/reset_phase11_demo.py`.
- **Known limits.** Documents are links only (no upload or storage yet). No transport fees or stop times, no fines for late library books, no reorder alerts for stock.

**This completes the frontend roadmap.**

## Phase 12 - overpayment credit, PDF receipts and report cards
**Decision recorded:** an overpayment is accepted and the extra is kept as credit toward the next bill, and can be applied to any bill of that pupil.
- **Credit is never stored as a balance.** It is the part of confirmed payments not yet spent on a charge, so it cannot drift: reversing a payment removes its unspent credit, and spending credit is an ordinary allocation row, so history stays intact. Cash, bank and mobile-money payments all behave the same way.
- **Bursar screen** (Fees, Payments): while typing an amount, the form says how much will be kept as credit. When a pupil has credit, an "Apply credit" panel lets the bursar choose a bill (any term) or oldest first, and optionally an amount. The payments table has a "Kept as credit" column. The panel refetches the pupil's bills each time it opens, so a bill generated by someone else is offered immediately.
- **Credit is applied by a person, not automatically** when a new bill is generated. That keeps the bursar in control; say so if you would rather it apply automatically.
- **Parent app:** shows "Credit on account" on the child's Overview.
- **PDF receipts.** Staff: Fees, Payments, "Receipt PDF". Parents: a PDF link beside each confirmed payment. A receipt shows the school letterhead, receipt number, pupil, class, method, what the money was applied to, any credit kept, and the balance today. A reversed payment prints with a REVERSED watermark and a "not valid" heading; pending and failed payments have no receipt.
- **PDF report cards.** New **Report cards** screen: choose term and class; the head teacher or school administrator publishes (with a confirmation that parents will see the cards); anyone with access can download a pupil's PDF. Parents download from the Results tab, and only for published terms. The card shows marks per subject, grade, position, average, attendance, fees owed when issued, the school's own grading key, and signature lines.
- **Fix found while building this:** publishing a report card never filled in the attendance and fee-balance snapshots, so the parent app's per-term attendance was always empty. Both are now recorded at publish time (attendance counts only "present", like every other report).
- **Fix found in verification:** a class printed twice ("P5 P5 Blue") when the stream name already contains the class; the PDFs now use the same rule as the parent app.
- **How PDFs are made:** rendered on demand with ReportLab from live records, never stored, so nothing can go stale and there is no file storage to secure. Responses are `private, no-store`. All school and pupil text is escaped. Parents get a 404 for another family's child, receipt or term. `fonts-dejavu-core` is added to the Dockerfile so accented names print correctly; without it the PDFs fall back to Helvetica.
- **Verified live** (`e2e/e2e_phase12.py`, 18 checks): overpay, credit panel, receipt PDF text, parent credit and receipt, applying credit to a later bill, publishing, report card PDF, parent download only after publication, teacher cannot publish, bursar has no link. Backend: 259 tests pass (11 new in `test_phase12_credit_and_pdfs.py`; one Phase 8 test was rewritten for the new overpayment rule). Frontend: 54 unit tests pass. Reset demo data with `scripts/reset_phase12_demo.py`.
- **Known limits.** No teacher or head-teacher comments are stored, so the card has blank lines to write on. There is no logo image on the letterhead yet. Receipts and cards cannot be emailed or sent by SMS (no SMS vendor). Report cards are one pupil at a time; there is no whole-class print.

## Phase 13 - school branding for receipts and report cards
A school can make its printed documents look like its own. **Letterhead** in the menu (School Admin only).
- **Logo:** sits beside the printed school name and contact lines. **Letterhead:** a full-width banner that replaces the printed name and contact lines (use one or the other; the banner wins if both are uploaded).
- **Accent colour** for headings, rules and table headers. It must be dark enough to read white text (4.5:1 contrast); too-light colours are refused with a plain message.
- **Wording:** a footer note for receipts, a footer note for report cards, the receipt signature line (for example "Bursar") and the two report-card signature labels (for example "Form teacher", "Headmistress").
- **See how it looks:** "Sample receipt" and "Sample report card" download a watermarked SAMPLE with pretend pupil details, using what is saved, so a school can check before real documents change.
- **Applies everywhere:** staff receipts and report cards, the parent app's downloads, and reprints of documents issued earlier (the look is applied when printed, not frozen at issue).
- **Upload safety.** PNG and JPEG only (SVG is refused because it can carry scripts); the real format is read from the bytes, not the file name; files over 2 MB or over 25 million pixels are refused before decoding; the picture is then re-encoded and downscaled (logo 600 px, letterhead 1800 px), which removes hidden metadata. The stored picture is served with `no-store` and `nosniff`. Text typed into notes is printed literally, never interpreted.
- **Storage:** images are kept in the database (small, per school, protected by the same row-level security as other tenant data), so there is nothing extra to configure. A move to object storage is possible later without changing the screens.
- **Audit:** every change is logged (which setting changed; for pictures only "uploaded" or "removed", never the picture).
- **Verified live** (`e2e/e2e_phase13.py`, 13 checks): a fake image is refused and nothing stored; logo upload and preview; too-light colour refused; saved wording appears on the sample receipt and report card; a banner replaces the logo; a real receipt and the parent's copy carry the branding with no SAMPLE mark; logo removal; a teacher has no Letterhead link. Backend: 270 tests pass (11 new in `test_phase13_branding.py`, including a check that one school cannot see another's branding). Frontend: 54 unit tests pass.
- **Known limits.** Only the school's own picture and wording can be changed; the page layout (what appears where) is fixed. There is no cropping tool, so a logo should be roughly square and a letterhead wide and short. Fonts are the system defaults, not the school's own typeface. A school that uploaded a Word or PDF template would need a different approach (see below).
- **Why not uploaded Word templates.** Rendering a school's own .docx needs a Word-to-PDF converter on the server and breaks when a placeholder is mistyped. If a school truly needs a layout we do not offer, that is a separate piece of work.

## Phase 14 - audit fixes

A competitiveness audit (see `docs/AUDIT_REPORT.md`, also sent as a Word file) found five defects. All are fixed and tested.

- Published (locked) term results are never recalculated, so a later weighting change cannot alter history.
- Assessment weights for a subject, term and class cannot exceed 100%, and results are only computed when they total exactly 100%.
- `TermResult.missing_marks` flags pupils with absent marks. Publishing is refused unless the school confirms "publish anyway".
- Sign-in lockout: 5 failures in a row locks that school+username for 15 minutes (HTTP 429). The counter is in the database, so it works across workers. Trade-off: someone who knows a username can lock that account for 15 minutes.
- Payments accept an optional `client_reference`; resubmitting the same one returns the original payment instead of recording a second.

Also fixed: a regression of mine where `publish_report_cards` lost its `@transaction.atomic` (regression test added), and attendance and fee balance are now saved on the report card at publication.

Tests: 282 backend tests pass; live script `e2e/e2e_phase14.py`. Not executed: load testing at 1,000 to 10,000 pupils, and penetration testing.

## Phase 15 - grading schemes (examination engine, step 1)

Scope and plan: `docs/STEP1_EXAM_ENGINE_SPEC.md`.

- A school can define several grading scales. A scale can apply to the whole school, one class, one subject, or a class and subject, and can start from a date. The most specific scale wins; among equals the latest one in force for the term start date.
- Each term result records the scale that produced its grade (`TermResult.grading_scale`). A scale that produced results cannot be deleted. A scale that produced *published* results cannot be edited; "Make a new version" copies it.
- Bands cannot overlap or exceed 100, and any marks left without a grade are reported as gaps.
- Report-card grading keys show the scale(s) actually used.
- Writes are now School Admin only. Before this, any signed-in user could change grading (found while building this step).
- Screen: Grading (admin menu), with presets for letters (A-E), PLE style (D1-F9) and competency descriptors. The PLE bands are from general knowledge, not an official source: check them against your school.
- API: `/api/v1/schools/grading-scales/` (+ `new-version/`) and `/grading-bands/`.
- Tests: 6 new (288 backend total pass); live script `e2e/e2e_phase15.py`.

Next in step 1: assessment types and weights screen, exam sessions with approval, bulk marks upload.

## Phases 16-19 - examination engine (step 1 complete)

Plan: `docs/STEP1_EXAM_ENGINE_SPEC.md`. Screens are in the admin menu: Exam setup, Marks, Year-end results, Report comments, Results analysis, Grading.

**Phase 16 - assessment kinds, exam sessions, marks**
- Schools define their own assessment kinds (Activity, Test, Project, End of term exam...), each counting as continuous or exam.
- Exam sessions move Draft > Marks open > Marking closed > Moderated. Teachers can enter marks only while a session is open. After closing, only the head teacher or administrator can change a mark, and must give a reason. Going back a step needs a reason. Report cards cannot be published until the session is moderated.
- Absent (counts as 0) and excused (left out, the rest scaled up) are separate from "no mark yet".
- Every mark change keeps history: who, when, from, to, why. Saving an unchanged mark adds nothing.
- Bulk upload: download a class sheet (Excel), fill it in, upload Excel or CSV. The file is checked row by row first; nothing is saved while any row has an error; re-uploading the same file is harmless.
- Moderation checks per assessment: no marks, all zero, missing marks, marks far from the class, class average far from the subject's usual, changes made after entry.
- Assessments cannot be changed once their session is closed or their results are published.

**Phase 17 - year-end results and promotion**
- Policy: how terms combine (average, weighted, total, or none), pass mark, required subjects.
- Annual results per pupil and subject, graded on the 0-100 average, ranked by overall average. Promotion suggestion with the reasons. The head teacher records the decision (promoted, promoted on trial, repeat); a reason is required unless promoted. Decided years are not recalculated.
- The decision is recorded and printed; actually moving the pupil to the next class still uses the existing promote screen.

**Phase 18 - report card comments**
- Class teacher comment and conduct (only that class's class teacher, the head teacher or the administrator); head teacher comment (head teacher/administrator only). A bank of ready-made phrases matched to the pupil's average. Next-term date per term.
- All of it, plus the year-end decision on the last term's card, is copied onto the card at publication and printed on the PDF.

**Phase 19 - analysis and exports**
- Class mark sheet with positions, subject analysis (mean, median, highest, lowest, pass rate, grade counts), top pupils, most improved (against the previous term), pupils needing support.
- Download as Excel (three sheets) or PDF; pupil transcript PDF (published results only).

**Defects found by the live tests and fixed**
- A duplicate assessment-kind name returned a server error instead of a message.
- The subject list on the policy form was built before any school was known, so no subject could be chosen.
- The "decision" box kept the default from before results were calculated.
- "Class teacher" was wrongly read from the staff record; it is a flag on the teaching assignment. (My first unit test hid this by setting an attribute that did not exist.)
- Publishing did not refresh the comments and year-end screens.

**Tests (step 1):** 325 backend tests, 54 frontend unit tests, live scripts `e2e/e2e_phase15.py` to `e2e_phase19.py`, all passing.

**Not done in step 1:** ranking policy choice (dense ranking only), exam timetables / rooms / hall tickets, re-mark requests, per-class report-card layouts, a screen to create assessments in bulk across classes, and editing the comment phrase bank on screen (the API exists). Performance has not been tested at 1,000 to 10,000 pupils.

## Phase 20 - teachers (step 2)

Screens: **Staff** (profile editor), **Teaching** (assignments), **My classes** (for teachers). Marks entry, single and bulk, was built in step 1 and is limited to the classes and subjects assigned here.

**Bio data.** Staff records now hold gender, date of birth, address, highest qualification and details, subjects/specialisation, teacher registration number, National ID and an emergency contact. National ID and emergency contact are shown only to the administrator, head teacher, deputy and the person themselves, and their values are never copied into the audit log (it records only that they changed). Every profile change is audited. Staff can correct their own contact and emergency details; they cannot change their role, number or title.

**Assigning classes and subjects.** For each term, pick teacher, subject and class (or stream). The system refuses:
- a teacher who is not active, or whose role does not teach;
- a stream from a different academic year;
- a subject the class does not offer (only when the school has declared that class's subject list);
- a second teacher for the same subject in the same class (a class-level and a stream assignment of the same class count as the same class);
- a second class teacher for a class.
Each refusal says why and names the other teacher. Create, change and remove are all audited.

**Coverage grid** shows every class by subject, who teaches each cell, the class teacher, and highlights unassigned subjects (click one to fill the form). **Teacher workload** lists classes, subjects, distinct pupils (counted once however many subjects) and timetable periods per week, and includes teachers with nothing assigned. **Copy from another term** starts a new term from an earlier one, skips anything that no longer fits and lists why; running it twice copies nothing extra. **My classes** shows a teacher only their own load, with the class-teacher flag.

**Defects found and fixed**
- No role held permission to delete an assignment, so a wrong assignment could never be removed. Removal now uses the edit permission.
- Two assignments with an empty stream were not caught by the database constraint (NULLs count as different), so duplicates were possible. The rules above now check this.
- Stream names are stored both as "Blue" and as "P5 Blue"; the class mark sheet export printed "P5 P5 Blue". There is now one shared display name.
- The staff list showed only the first 25 people. It now loads every page.
- A staff number already in use returned a server error; it is now a message.
- Reopening a profile straight after saving showed the old values; saving now waits for the fresh record.
- The menu showed Staff to everyone, including teachers who then got "forbidden". It is now role-based.

**Tests:** 11 new backend tests (335 in total, all passing) (`tests/test_phase20_teachers.py`) and the live script `e2e/e2e_phase20.py`, which drives the screens as administrator and as a teacher.

**Not done in step 2:** staff photo (will share the picture upload built for pupils in step 3), importing staff from a spreadsheet, a leave or substitute-teacher process (belongs with HR).

Setting a person to "left the school" stops their login; setting them back to active restores it (tested).

## Phase 21 - bursaries, discounts and the fee statement

**Workflow.** Fees > *Bursaries & discounts*. A bursar (or admin) requests an award for a pupil: a percentage or a fixed UGX amount per term, for one term or every term of a year, optionally limited to one fee item, with a reason and an optional sponsor. A **head teacher or school admin approves or rejects it** (maker-checker; the bursar sees "Awaiting approval" and no Approve button). Approval writes discount lines onto the pupil's invoices, including invoices generated later; ending an award takes its own lines back.

**Rules.** Overlapping awards for the same pupil and period are refused. Percent must be 1-100. A waiver or discount cannot exceed the remaining charges. If a discount arrives after the parent has paid, the surplus is kept as credit rather than lost. The head teacher role was given the fees *approve* permission for this.

**Fee statement.** A PDF per pupil (letterhead, every invoice line, discounts, payments, balance) from the pupil's page.

**Defects found and fixed while building it:** payments made after a discount were spread over the original (larger) lines and the extra not kept as credit; waivers had no validation.

**Tests:** `tests/test_phase21_bursaries.py` (14). Live check: `frontend/e2e/e2e_phase21_22.py`.

**Not done:** automatic sibling detection, sponsor reports, the parent-facing statement (Step 4).

## Phase 22 - admissions pipeline

**Workflow.** Admissions (school admin, registrar). Record an application (child, guardian, previous school, class and year sought) and get a reference such as `ADM-2026-0001`. Move it: *Offer place*, *Waitlist*, *Reject* / *Withdraw* (reason required), reopen later. An offer produces a PDF **offer letter** (fees from the published fee structure, requirements list). *Admit* suggests the next admission number in the school's own pattern (e.g. `KJS/26/008`), creates the pupil, the enrolment and the guardian (reused by phone number for siblings), and marks the application Admitted.

**Safeguards.** Look-alike detection (word order ignored, phone formats normalised) warns on applications and on admission, with an explicit "different child - save anyway". Siblings sharing a guardian phone are not flagged. **Class and stream capacity** (Setup > "Seats") blocks offers and admissions when full; offers reserve a seat; the waiting list is ordered by application date.

**Tests:** `tests/test_phase22_admissions.py` (11). Head teachers can view but not create pupils, so they do not see the Admissions menu.

**Not done:** online application form for parents, entrance-exam scores, application fee, bulk intake.

**Note on this build.** A sandbox reset lost this work once before it was delivered; it was rebuilt from the session record and re-verified (backend tests, browser checks), not restored from a backup.

## Phase 23 - pupil bio data, photo and the bio-data sheet

**What it does.** The pupil's page now opens with a *Bio data* panel: identity (name, date of birth, sex), nationality, religion, place of birth, home address / village / district, day or boarding (and house), previous school and class, learning-support needs, and two emergency contacts. A checklist ("Still to collect: Photo, Emergency contact...") shows what is missing; it never blocks saving. A photo can be uploaded, replaced or removed. **Bio-data sheet (PDF)** prints everything with the school letterhead, the photo, guardians and emergency contacts.

**Rules.** Only school admin and registrar can edit; other roles with pupil access see it read-only. Photos are PNG or JPEG only, up to 2 MB, re-encoded and shrunk on upload (same hardening as the logo; SVG is refused), kept in a separate table so pupil lists never load image bytes, served with `no-store`. Names cannot be blanked, a date of birth cannot be in the future, an emergency phone must be a full number. Every change is written to the audit log with before and after values. Both new tables have row-level security.

**Medical records** stay in the Welfare module (every read is logged); they are deliberately not copied into this sheet.

**Tests:** `tests/test_phase23_pupil_profile.py` (6). Live check: `frontend/e2e/e2e_phase23.py` (the teacher read-only step was skipped because the demo teacher's list does not include that pupil; it is covered by a backend test).

**Not done:** ID-card printing, bulk photo import, a pupil's full history timeline (attendance, discipline, results on one page), document attachments (birth certificate), medical summary on the sheet.

## Phase 24 - parent account: forgot password, contacts, statement, report comments

**Forgot password.** There is no SMS vendor yet, so a parent cannot be sent a code. On the sign-in screen "Forgot your password?" takes the school code and phone number and tells the school. The answer is identical whether or not the number has an account, so it cannot be used to find out who is registered; phone formats (`0700...`, `+256 700...`) are matched, and only one open request exists per parent. Staff see it under **Parent requests** (school admin, registrar) and press *Issue temporary password*: a random one-time password is shown once, the old password stops working, any sign-in lockout is cleared, and the parent **must choose their own password at first sign-in** - the server refuses every other parent endpoint until they do. Staff can also reset directly from the guardian on the pupil's page. Declining needs a reason. When an SMS vendor is chosen, the same service can send the password instead of showing it.

**Contact changes.** A parent edits their own email directly. Their phone number is their login, so a change is a request that staff approve (refused if another account already uses the number); approval moves the login to the new number. Parents with full permission on a child can update that child's two emergency contacts (and nothing else) themselves; the school sees them in the bio data. Every change is audit-logged with the parent as actor.

**Fee statement and report comments.** The child's Fees tab has "Download fee statement (PDF)" (same statement staff print). Results now show conduct, class teacher and head teacher comments, promotion decision and next-term date, copied from the published report card.

**Tests:** `tests/test_phase24_parent_account.py` (13). Live check: `frontend/e2e/e2e_phase24.py` (forgot, issue, forced change, email, phone change and approval, emergency contact, statement, comments).

**Not done:** self-service reset by SMS, parent-uploaded documents, parents messaging teachers, fee-reminder notifications, a parent app test for the new screens beyond the live check.

## Phase 25 - the bursar's desk (Finance)

A new **Finance** menu (bursar, head teacher, school admin) with five tabs.

**Daily cash-up.** For any day: what came in by method (cash, mobile money, bank), cash by cashier, every receipt, and the cash the drawer *should* hold. Expected cash = cash received - cash refunded that day - cash returned for payments reversed that were taken on an earlier day (a payment taken and reversed the same day is already absent, so it is not subtracted twice). The bursar enters the counted cash; any difference forces a written explanation; **Close the day** freezes the figures. A closed day can only be reopened by a head teacher or admin, with a reason. If a payment is reversed after a day was closed, the screen says the system now expects a different figure. Excel and PDF of the day's sheet.

**Collections by class.** Per term: fees billed, discounts and waivers, arrears brought forward, carried out, total due, collected, balance and % collected, with a whole-school line. Arrears moved between terms are shown separately, so a class's collection rate is not distorted. Excel and PDF.

**Arrears.** Everyone who owes, biggest first, with class, parent phone and oldest unpaid term; for everything owed or one term. Excel and PDF.

**Refunds.** Only unspent credit can be returned (never money already used on fees). The bursar requests it against a specific payment; a head teacher or admin (never the same person) approves or declines with a reason; the bursar marks it paid out (a bank or mobile-money refund needs the transfer reference). From approval the amount stops being available credit, so it cannot be spent twice; a cash refund reduces that day's expected cash. A payment that has been refunded can no longer be reversed.

**Brought forward.** At the start of a term, preview and apply "move what is still owed from earlier terms onto this term's bill". Nothing is forgiven: the old invoice gets a flagged carry-forward waiver and shows as settled; the new one an "Arrears brought forward" charge for the same amount. It never earns a bursary discount, and running it again does nothing. Also **opening balance** for fees owed before the system was used (once per pupil). Applying needs head teacher or admin.

**Tests:** `tests/test_phase25_finance.py` (15); live check `frontend/e2e/e2e_phase25.py` (cash-up with variance, close, bursar cannot reopen, all four downloads, refund request -> approve -> pay-out -> shows in cash-up, carry-forward preview/apply/idempotent, report shows it separately).

**Not done:** formal numbered credit notes (waivers and bursaries cover reductions today), cheque handling, bank-statement import and matching, mobile-money statement reconciliation, per-fee-item collection report, and a general ledger. The arrears and collections reports have not been load-tested at 10,000 pupils (they use a fixed number of queries per report, not one per pupil).

## Phase 26 - Administration

A new **Administration** menu (School Administrator; the head teacher sees the audit log only), under `/api/v1/admin/`.

**People & access.** Every staff sign-in with name, role, extra custom role, last sign-in and status. The administrator can change a role, attach a custom role, switch an account off or on (a switched-off person cannot sign in; history is kept) and issue a temporary password (shown once, never written to the audit log). Safeguards: you cannot change your own role or switch yourself off, and the school must always keep one active School Administrator. "Other staff" must have a custom role, since it has no permissions of its own. Every change is audited with before and after.

**Roles.** Custom roles are built by ticking exactly which actions (view, create, edit, approve, delete, export) apply to which area; they cannot be deleted while anyone uses them, and names are unique per school. A read-only matrix shows what each standard role can do, taken from the same table the server enforces. Any signed-in user can change their own password (`/admin/me/change-password/`, strength-checked).

**Audit log.** Filter by area, action, person and dates; paginated (50 a row page); expand an entry to see before and after; export to Excel. Strictly the school's own entries.

**School settings.** Name, motto, registration number, address, phone, email, terms per year, default contact channel, and years before records are flagged for review. Saved changes are audited.

**Tests:** `tests/test_phase26_admin.py` (11); live check `frontend/e2e/e2e_phase26.py`.

**Not done:** a temporary staff password is not yet *forced* to be changed at next sign-in (the flag is set and the change-password endpoint exists, but only the parent portal enforces it; no staff screen for it yet). No two-factor sign-in screens (the account field exists). The audit log records the actions the services log; it does not record every read. Staff login history and lockout viewing are not surfaced. Platform-level (multi-school) administration is not built.

## Phase 27/28 - fixes from the first user test report

**Portal lockout.** Parent and pupil tokens are refused by every staff endpoint (`IsStaffUser` is the project default; `IsAuthenticatedWithSchool` also refuses portal roles). The staff sign-in needs a school code (only the platform administrator ticks the exception) and refuses a parent account with a clear message. Tests: `tests/test_phase27_portal_lockout.py`.

**Term lifecycle.** Term dates must sit inside the academic year, not overlap another term, have a unique sequence in the right date order; class-level sequences are unique. A head teacher/administrator can **close** a term (marks, attendance and timetable lock) and **reopen** it with a reason. Marks of a closed term change only through a **re-mark request** (teacher asks on the Marks page, head teacher/administrator approves on *Academics > Re-mark requests*; no self-approval except the school administrator). Only bursar/administrator may invoice a closed term; new admissions are not billed for terms that ended before their admission date.

**Timetable and attendance.** A *periods* table (bell schedule with breaks) is managed under *School > Setup*; slots use it, and a class or teacher cannot be double-booked. Attendance can be taken only in an open current term, on a date inside it (not in the future), by the class teacher or a teacher with a lesson in that class that weekday (admin/head any).

**Teachers.** Teachers see only the pupils of classes assigned to them this term; Setup and other office screens are hidden and guarded. Navigation is grouped into dropdown menus.

**Admissions.** Offering a place prints the offer letter; the Pupils-page admit form has "Different child - admit anyway" for duplicate warnings; transferred/withdrawn pupils cannot be promoted or given year-end decisions.

**Bursar.** The bursar may publish fee structures and generate invoices (fees *edit*). Bursary, refund and reopen approvals deliberately stay with the head teacher/administrator (maker-checker).

Live check: `frontend/e2e/e2e_phase27.py`.

**Also in this batch.** Exam setup shows a 4-step order with progress, and sessions cannot be created before assessment kinds exist; the Marks form explains an empty session list. Dashboard has drill-down links; *My classes* links to Pupils/Attendance/Marks/Timetable. The parent app widens to a multi-column layout on tablets and desktops (no phone frame). Parents can write a comment on a child's fees, attendance or marks; the bursar (fees), the child's teachers (attendance, marks) and head/admin see and reply in *Messages > Parent comments*; the reply shows in the parent app (`apps/guardians/feedback.py`, `tests/test_phase29_parent_feedback.py`, `frontend/e2e/e2e_phase29.py`).

**Still open:** manual text for the new steps, a deeper per-class drill-down on the dashboard, exam timetables/hall tickets.

## Phase 30 - a stream never stands alone

* **One label.** A stream stores only its own name ("Blue"); it is always shown as `"{Class} - {Stream}"` ("P7 - Blue"), a class with no streams as "P7". The rule lives in `Stream.label` / `stream_label()`; APIs return `label`, and the UI uses it everywhere (class pickers, Setup, pupil page, timetable, reports, PDFs, parent app). Typing "P7 Blue" or "P7 - Blue" as a stream name is cleaned to "Blue"; duplicates within a class and year are refused. Existing names were cleaned by migration `academics_structure.0006`.
* **Enrollments always store the class.** `Enrollment.class_level` is filled from the stream (backfilled by `pupils.0006`), so a pupil's class is never reachable only through a stream.
* **A streamed class must use its streams.** Admitting, enrolling or promoting a pupil into a class that has streams for that year without choosing one is refused ("P5 is split into streams (P5 - Blue, ...). Choose one."); a stream that does not belong to the chosen class is refused.
* Teacher assignments, assessments and homework keep "whole class" vs "one stream" as a deliberate scope, not an alternative to the class.
* Tests: `tests/test_phase30_class_and_stream.py`; live check `frontend/e2e/e2e_phase30.py`.

## Phase 31 - setup checklist and warning

`GET /api/v1/schools/me/setup-status/` (`apps/tenancy/setup_status.py`) computes, live from the data, what the school still has to configure: school profile and logo; current year, terms and current term; classes, streams, subjects (per class) and daily periods; key personnel (head teacher, bursar, registrar, deputy); teacher assignments and a class teacher for every class/stream; a published fee structure for every class and generated invoices; assessment kinds, grading scale, exam session for the term and assessments. Each check is *required* or *recommended*, says who does it and links to the screen that fixes it.

The staff app shows a standing amber **Setup incomplete** banner on every page to the people who can act (administrator, head, deputy, bursar, registrar) until all required steps are done; *School > Setup checklist* shows the full list with progress. Teachers never see it. Tests: `tests/test_phase31_setup_status.py`; live check `frontend/e2e/e2e_phase31.py`.

## Phase 32 - timetable for a stream or a whole class

A timetable slot now stores its class (`class_level`) and an optional `stream`. A streamed class is timetabled per stream ("P7 - Blue"); a class with no streams is timetabled as a whole ("P1"). A streamed class cannot be given a whole-class timetable (the message lists its streams), and a stream must belong to the class given. Clash rules (class, teacher, bell schedule, breaks) work the same for both, backed by two database constraints. Attendance permission and the parent app's timetable read both kinds. Migration `timetable.0005` backfills existing slots. Tests in `tests/test_phase28_terms.py`; live check `frontend/e2e/e2e_phase32.py`.

## Phase 33 - load test, query fixes, security probe

See `docs/LOAD_AND_SECURITY_REPORT.md`. Three per-pupil query loops were replaced by fixed-query versions (fees owing 31 s -> 0.17 s, attendance summary 17 s -> 0.4 s, term-result calculation 42 s -> 1.7 s for a 715-pupil stream, at 10,000 pupils). New scripts: `scripts/loadtest_seed.py` (LT_PUPILS, LT_CODE), `scripts/loadtest_run.py`, `scripts/security_probe.py`. `LOADTEST_NO_THROTTLE=1` lifts the per-hour API limit for load tests only. Rate-limit counters move to Redis when `REDIS_URL` is set.

## Security audit script

`scripts/rbac_audit_sms.py` (adapted from the supplied `rbac_audit.py` to this API: school-code login, tenant taken only from the signed token, pupils, staff accounts) creates two throwaway schools and checks: the platform owner is a different kind of user from a school admin; a school admin cannot read, edit or delete another school's pupils, accounts, custom roles or audit entries; spoofing the school by header, query or body has no effect; roles cannot be escalated to platform owner, parent or pupil; a bursar cannot reach administration, edit pupils or reopen a cash-up; tampered tokens and wrong school codes are refused. Run: `DJANGO_PYTHON=.venv/bin/python python3 scripts/rbac_audit_sms.py --base http://localhost:8000`. Last run: 28 passed, 1 failed (below). It is a functional check, not a penetration test.

**Finding (resolved in Phase 35, below):** the platform owner could not read or change data inside a school (no tenant context, so row-level security hides it), and a school plus its first administrator could only be provisioned from the server shell.

## Phase 35 - merge of the two branches; platform administrator creates and opens schools

This phase joins the branch with parent comments, class/stream clean-up, the setup checklist and the load-test fixes to the branch with roles, approvals and result schemes (see `docs/MERGE_NOTES.md`), and closes the finding above.

- **Create a school:** Platform > Schools > Create. `POST /api/v1/schools/` (platform administrator only) takes an optional `admin` object and creates the school, its settings and its first School Administrator in one transaction. A password left empty is generated and shown once; a weak one rolls the whole thing back.
- **Open a school:** the Open button calls `POST /api/v1/platform/schools/<id>/open/`, which returns a one-hour access token for that school (claims `school_id`, `support_session`, `school_name`; no refresh token). The server binds the school from that signed token only; the platform administrator's own account is read tenant-less first and must still be a platform administrator. Row-level security then shows that school and no other. "Back to platform" restores the platform sign-in kept in memory.
- **Recorded twice:** each create and open is written to the platform audit log and to the school's own audit log (`by_platform`).
- **Guarded:** a `support_session` claim on any other account is refused (401); `UserAccount.save()` refuses to run on an account in a support session, so the borrowed school can never be written to the account row.
- Tests: `tests/test_phase35_platform_schools.py` (15), `lib/__tests__/supportSession.test.ts`.

## Phase 36 - the exam flow (components, one scheme, generated papers, submitted sheets)

See `docs/EXAM_FLOW.md`. Continuous assessment is a component beside the exam sets; the result scheme is the only place weights are set; an exam event generates its papers; teachers submit their mark sheets; closing waits for them; each class level can have its own grading scale. Tests: `tests/test_phase36_exam_flow.py` (18).

## Phase 37 - who may see and enter marks

A subject teacher sees and enters only their own subjects. A class teacher also sees every subject of their class, and the Director of Studies every subject; both enter other people's subjects on behalf of the subject teacher with a reason, and their own subjects normally. The head teacher and school administrator are unchanged. See `docs/EXAM_FLOW.md`. Tests: `tests/test_phase37_mark_entry_rules.py` (14).

## Phase 38 - Subjects per class

Setup > Subjects per class: bulk assign or remove subjects for classes by academic year (one subject to all classes, all subjects to one class, all to all, or any selection), with a summary, a class x subject grid and per-class management. Exam paper generation reads it and links here when a class has none. See `docs/SUBJECTS_PER_CLASS.md`. Tests: `tests/test_phase38_subjects_per_class.py` (20).

## Phase 39 - Streams in the marks sheet and pupil import

The marks template has Class and Stream columns and the upload validates them; the pupil import has a `stream` column checked against the academic year and class. See `docs/STREAMS_IN_IMPORTS.md`. Tests: `tests/test_phase39_stream_imports.py` (22).

## Phase 40 - Results reports, report designer and weighted report cards

Exam-set printouts and class/stream/consolidated broadsheets (PDF and Excel), interim "visitation day" results, saved report layouts, weighted-contribution columns on the report card, and reproducible published cards, all from one results engine. See `docs/RESULTS_REPORTS.md`. Tests: `tests/test_phase40_results_reports.py` (49).

## What remains before go-live
The parent password reset, the real Pesapal checkout and an SMS adapter, a persisted staff session for offline sign-in, and offline roster prefetch.
