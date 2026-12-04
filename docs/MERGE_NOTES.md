# Merge notes: "full-stack (10)" + "roles-approvals-results (1)"

Both branches grew from one codebase. Neither contained the other; this tree is B (roles, approvals, result schemes) with A (parent comments, class/stream, setup checklist, load tests) brought in.

## Where the two touched the same code, and what was kept

| Area | Resolution |
|---|---|
| `assessments/services.py` | B's file (Director of Studies, `is_academic_admin`, result schemes) plus A's `_compute_group_in_bulk`. A class is computed in bulk (A, 42 s to 1.7 s at 715 pupils) unless a result scheme applies to it, which keeps the per-pupil path (B). Bulk results clear `scheme`/`set_scores` so nothing stale is left from an earlier scheme. |
| `config/settings.py` | B's `apps.approvals`; A's `LOADTEST_NO_THROTTLE` and Redis rate-limit cache; new `SUPPORT_SESSION_MINUTES`. |
| `lib/roles.ts`, `App.tsx`, `AppShell.tsx` | B's `ACADEMIC_ADMIN`/`APPROVAL_ROLES`, result-scheme, approvals and platform routes; A's `SETUP_WATCH_ROLES`, setup checklist, setup banner and parent-comments routes. |
| Class and stream (A) | Taken whole: `Enrollment.class_level` always set, whole-class timetable slots, `Stream.label()`. `display_name` stays as an alias, so B's code that calls it is unchanged. |
| Migrations | No app got a migration from both branches, so no renumbering. `makemigrations --check` reports no drift. |
| Generated API types | `openapi-schema.yaml` and `api-types.ts` regenerated from the merged backend, not merged by hand. |
| Test names | Both branches have `test_phase30_*` and `test_phase31_*` with different content and different filenames; nothing was overwritten. |

## New in the merge
Platform administrator can create a school with its first administrator and open any school (see Phase 35 in `frontend/README.md`).
