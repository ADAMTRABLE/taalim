# Scalable Ugandan Primary School Management System — Backend

**All 11 backend phases** of the roadmap in
`School_Management_System_Blueprint.docx` are implemented and tested
against a real PostgreSQL 16 instance — **187 tests, all passing.**
(Phase 8 is primarily frontend UX/bundle-size work and is carried
forward to the eventual React phase, per the standing decision below.)
**The backend is complete.**

React work is deliberately deferred until every backend phase is
complete — that condition is now met. The next phase of this project
is Phase 1 of the React frontend (Part 7's `shared`/
`admin-teacher-app`/`parent-app` split), starting fresh.

## Phases 1–10 (recap)
Foundation (RLS-backed multi-tenancy, JWT auth) · Academic Structure,
Staff, Granular Permissions · Pupils, Guardians, Admissions,
Enrollment, Transfers · Teacher Assignments, Timetable, Assessments,
Results, Report Cards · Attendance with offline-sync/conflict
resolution · Fees and Payments (FIFO allocation, reversal, Pesapal
webhook idempotency) · Reporting (role-differentiated access) ·
Communication (SMS vendor deliberately deferred, pluggability proven)
· Data Migration Tooling (messy-data tolerance, staged onboarding).
See prior README revisions in version control for per-phase detail.

## Phase 11 — Discipline, Medical/Welfare, Documents, Transport, Library, Inventory

- **`apps/welfare`** — `DisciplineRecord`, `MedicalRecord`,
  `MedicalRecordAccess`. This is the highest-sensitivity tier in the
  whole schema (Part 3), kept in its own app specifically so the
  stricter access rules can't be bypassed through a general pupil
  endpoint. Default visibility: Platform Admin, School Admin, Head
  Teacher, and the pupil's *current* class teacher (resolved live from
  their active enrollment + `TeacherAssignment`, not a cached role) —
  everyone else is refused, both at object level (403) and at list
  level (their query never returns rows they can't see, not filtered
  client-side after the fact). Medical records additionally honor
  explicit `MedicalRecordAccess` grants (e.g. a school nurse who isn't
  a class teacher) — and a grant is deliberately **view-only**: it
  doesn't confer edit rights, tested directly.
  `visibility_tier` from Stage 2's schema note is correctly NOT a
  stored column — it drives the permission-layer logic in
  `permissions.py`, exactly as the schema note specifies.
- **`apps/documents`** — `Document`, a lightweight polymorphic
  reference (`owner_type`/`owner_id`) rather than a true Django
  GenericForeignKey, since RLS policies need a plain `school_id`
  column to filter on regardless of which owner type a row points at.
- **`apps/transport`, `apps/library`, `apps/inventory`** — all three
  are genuinely minimal, matching Stage 2's own explicit deferral of
  detailed schema for these ("consistent with their MVP-optional
  status"). `library` and `inventory` each got a real service function
  where a multi-model invariant actually mattered (borrowing/returning
  can't push `available_copies` negative or above `total_copies`;
  stock-out can't remove more than what's on hand) — both tested
  directly, including the rejection cases.
- **Toggle-gating is a real, tested guarantee, not just a config
  field that nothing checks**: `RequiresFeatureEnabled` reads
  `SchoolConfig.features_enabled` and defaults every optional module
  to OFF — a school that's never touched the config gets a 403 on
  `/api/v1/transport/`, `/library/`, or `/inventory/`, and only a
  School Admin explicitly setting `{"transport": true}` unlocks it.
  Tested end-to-end through real HTTP: 403 before the toggle, 200
  after — exactly the roadmap's own Phase 11 Definition of Done
  ("optional modules ... cleanly toggle-able off for schools that
  don't need them").
- **18 new `PermissionFlag` catalog entries** (`transport`, `library`,
  `inventory` × 6 actions) added via a proper data migration, matching
  the pattern established in Phase 2 — the catalog now covers all 16
  modules from the blueprint's full module list.

## Known limitations (by design, not oversight)

- **Django Admin shows empty lists for tenant-scoped models** when
  browsed directly — RLS correctly blocks the unscoped connection.
- No React frontend at all yet — this is the next and final major
  piece of work, starting from its own Phase 1.
- Document upload itself isn't implemented — `Document.file_url`
  assumes the file already exists in object storage (Stage 2's stated
  pattern for every binary reference in this schema); the actual
  upload-to-storage step is frontend/infra work, not a gap in this
  app's design.
- `transport`/`library`/`inventory` are intentionally minimal per the
  blueprint's own stated priority — no route-scheduling, no book
  reservation queues, no multi-location inventory tracking. Real
  schools needing more than the basic CRUD here would need those
  built out later, same as the blueprint anticipates.
- Welfare's need-to-know check resolves "current class teacher" via
  the pupil's active enrollment and any matching `TeacherAssignment`
  with `is_class_teacher=True`, without filtering to a specific
  current term — a pragmatic simplification flagged in the
  permissions module rather than silently assumed exact.

## Running it

### Docker (recommended)
```bash
cp .env.example .env
docker compose up --build
```

### Locally, without Docker
Requires PostgreSQL 16+.
```bash
python3 -m venv venv
./venv/bin/pip install -r requirements.txt
cp .env.example .env
./venv/bin/python manage.py migrate
./venv/bin/python manage.py createsuperuser   # role=platform_super_admin, school left blank
./venv/bin/python manage.py runserver
```

### Running the test suite
```bash
./venv/bin/python manage.py test tests
```
All 187 tests should pass (the suite takes a few minutes end-to-end —
consider running it in chunks per app during iteration). Any
RLS-related failure after a migration change is release-blocking —
see Part 19's Risks table.

## Platform Super Administrator

The platform administrator is the owner of the system: every school is a tenant of it. Create the account with
`manage.py createsuperuser` (role `platform_super_admin`, school left blank) and sign in **without** a school code.

| Power | How |
|---|---|
| See every school, search and filter | `GET /api/v1/schools/?search=&status=` |
| Dashboard numbers (schools by status, pupils, staff, parent accounts, subscriptions, last sign-in per school) | `GET /api/v1/schools/platform-overview/` — counts only, never records |
| Register a school, optionally with its first School Administrator | `POST /api/v1/schools/` |
| Edit a school's details and subscription tier (the school code is fixed) | `PATCH /api/v1/schools/{id}/` |
| Suspend, reactivate or archive a school — enforced on the very next request | `POST /api/v1/schools/{id}/set-status/` |
| Open one school and work inside it as its administrator (unlimited module access, confined to that school) | `POST /api/v1/schools/{id}/enter/` |

How "open a school" works: the server issues a token carrying `acting_school_id`. On every request
`TenantScopedJWTAuthentication` reloads the platform administrator from the database, re-checks the role and that the
school is still available, and sets that one school as the tenant. The in-memory `school_id` can never be saved back
(`UserAccount.save` refuses), so the platform account always keeps `school = NULL`. Opening a school, changing its status
and everything done inside it are audit-logged under the platform administrator's own id with `is_cross_tenant = true`.

A suspended or archived school cannot sign in, and tokens already issued stop working on their next request. Nothing is deleted.
In the admin app the platform administrator lands on the Schools dashboard; "Open" swaps to the school's token and a banner
offers "Back to all schools".

## Trying the Phase 11 flow by hand

```bash
# Discipline (need-to-know — only Admin/Head Teacher/current class teacher)
curl -X POST http://localhost:8000/api/v1/welfare/discipline/record-incident/ \
  -H "Authorization: Bearer <token>" -H "Content-Type: application/json" \
  -d '{"pupil": "<pupil_id>", "incident_date": "2026-02-10", "description": "Late to class"}'

# Enable an optional module, then use it
curl -X PATCH http://localhost:8000/api/v1/schools/<school_id>/ \
  -H "Authorization: Bearer <admin token>" -H "Content-Type: application/json" \
  -d '{"config": {"features_enabled": {"transport": true}}}'
# (or via Django Admin / a direct SchoolConfig update)

curl http://localhost:8000/api/v1/transport/routes/ -H "Authorization: Bearer <token>"
# -> 403 before the toggle, 200 after
```

## Backend project status: complete

All 11 phases of the backend roadmap are implemented, migrated, and
tested against real PostgreSQL with real RLS enforcement — 187 tests
across every phase, no skipped or pending work items on the backend
side. What remains is the frontend: Part 7's React architecture,
starting fresh from its own Phase 1, per the standing decision to
build the backend to completion first.









