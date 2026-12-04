---
title: "School Management System: Competitiveness Audit"
subtitle: "Architecture, functional tests, configuration audit, scorecard and roadmap"
---

# 0. Verdict

**Score: 37 / 100 — "Not yet competitive" (below 50).**

The platform is a sound foundation for a Ugandan primary-school system: strict multi-tenant isolation, a working fee-and-payment engine, a parent portal with real access control, per-school grading, PDF receipts and report cards with school branding, and 282 passing automated tests. It is **not yet a School ERP.** There is no accounting engine, payroll, procurement, fixed assets, workflow engine, hostel or co-curricular module, student portal, or annual-result accumulation. These are the largest weighted gaps and they dominate the score.

Scores below are based only on behaviour that was executed or read in code. Where something was not tested, this report says so.

**What this audit changed (verified, 5 defects fixed):** published results could be silently altered by a later weighting change; weights over 100% were accepted; missing marks went unflagged; accounts had no lockout after repeated wrong passwords; submitting a payment twice recorded it twice. Section 6 lists them. One further defect was introduced by me during Phase 12 (the report-card publish step lost its atomic transaction) and was found and fixed during this audit.

# 1. System architecture assessment

| Area | Finding |
|---|---|
| Stack | Django 5.1 + DRF, PostgreSQL 16; React 19 + TypeScript (admin/teacher app, hand-rolled parent app), Vite, Tailwind, TanStack Query, openapi-fetch |
| Multi-tenancy | Shared schema with PostgreSQL Row-Level Security (`ENABLE` + `FORCE`), tenant set per request from the JWT. The application DB role **must** be non-superuser or RLS is bypassed (documented, verified earlier) |
| API | REST under `/api/v1/`, OpenAPI via drf-spectacular, TypeScript types generated from it; cursor pagination; one exception handler mapping validation errors to 400 |
| Auth | JWT with school and role claims; login by school code; passwords validated by Django validators; **now** database-backed lockout (5 failures / 15 min per school+username) |
| Authorisation | Backend `HasModulePermission` per module and action; frontend role menus are display-only |
| Audit | `log_change` on writes (user, time, action, previous/new value) for services that call it; payments, reversals and branding included |
| Money | Whole-UGX integers, FIFO allocation, reversal never edits history, unspent payment money is derived as credit |
| Integrations | Pesapal adapter (webhook signature verification real; outbound calls stubbed), SMS deliberately unconnected (messages stay `queued`) |
| Offline | Service worker and an offline attendance queue; parent app has stale-while-revalidate cache |
| Documents | PDFs rendered on demand with ReportLab, never stored |

**Module dependencies.** `tenancy` → everything; `academics_structure` → `pupils`, `fees`, `assessments`, `attendance`; `pupils` → `fees`, `payments`, `parent_portal`; `fees` ↔ `payments`; `assessments` → `parent_portal`, `branding` (PDFs); `branding` → `payments`, `assessments`. There is **no** ledger, so no module posts accounting entries.

**Weaknesses at architecture level:** no central posting engine; no workflow/approval engine (approvals are single hard-coded fields such as `approved_by` on waivers); configuration versioning and effective dates exist nowhere; per-process caching assumptions avoided but no shared cache is configured.

# 2. Module-by-module audit

Legend: ✔ exists and verified · ◐ partial · ✘ missing.

| Module | Exists | Partial | Missing | Bugs / weaknesses found |
|---|---|---|---|---|
| School profile & config | ✔ name, contact, motto, registration; ✔ branding (logo, letterhead, colour, wording) | ◐ per-school grading (API only, **no screen**) | ✘ campus/multi-campus, ownership/classification, calendar beyond years/terms, notification settings | — |
| Academic structure | ✔ years, terms, classes, streams, subjects (screens) | ◐ class teachers | ✘ departments, capacities, subject combinations, promotion requirements | — |
| Multi-school isolation | ✔ RLS, tested (incl. branding) | — | ✘ central/multi-campus consolidation | Superuser DB role bypasses RLS (documented) |
| Admissions & pupils | ✔ admission, enrolment, guardians (per-school), documents (links), bulk import, promote, transfer out, withdraw | ◐ duplicate detection (import only) | ✘ online applications, waiting lists, admission letters, photographs, readmission, deceased | — |
| Examination engine | ✔ assessments with weights, scores with max-mark checks, locking on publish, dense ranking, per-school grade bands, missing-mark flag (new) | ◐ two assessment types only (`continuous`, `exam`); weights per class/stream | ✘ cumulative/annual results, calculation methods other than weighted, timetables, rooms, invigilation, moderation, withheld results, absent handling, bulk mark import, competency-based grading | **Fixed:** weights unbounded; missing marks silent; published results recomputed |
| Report cards | ✔ PDF, branded, marks, grade, position, average, attendance, fees, grading key, signature lines | ◐ one layout | ✘ stored teacher/head comments, conduct, promotion decision, next-term date, per-class templates | **Fixed:** attendance/fee snapshots were never saved; class printed twice; publish lost atomicity |
| Attendance | ✔ daily, offline queue, idempotent sync | ◐ reports | ✘ lesson-based, early departure, biometric/QR, parent absence alerts | Late counted as not-present by design (to be confirmed with the school) |
| Fees & billing | ✔ structures, invoices, ad-hoc lines, FIFO payments, credit, reversal, waivers (API) | ◐ discounts/waivers have **no screen** | ✘ scholarships, credit notes, debit adjustments, arrears brought forward, refunds | **Fixed:** duplicate submission recorded twice |
| Payments | ✔ cash/bank, Pesapal webhook, receipts (numbered), PDF | ◐ mobile money (outbound stubbed) | ✘ cheques, refunds, receipt approval, closed periods | Payment is immutable (DELETE/PATCH refused; verified) |
| Financial accounting | ✘ | — | ✘ chart of accounts, journals, ledger, trial balance, statements, bank reconciliation, budgets, periods | **Critical gap.** Fee income is not posted anywhere |
| HR & payroll | ◐ staff register (number, name, title, status, hire date) | — | ✘ contracts, leave, payroll, PAYE/NSSF, payslips, appraisal | **Critical gap** |
| Procurement | ✘ | — | ✘ all | — |
| Inventory | ◐ items, stock in/out with history, negative stock refused | — | ✘ multiple stores, transfers, valuation, stocktake, reorder, expiry, accounting link | Toggle-gated |
| Fixed assets | ✘ | — | ✘ all | — |
| Library | ◐ catalogue, lend, return, overdue | — | ✘ fines, authors/publishers as entities | Toggle-gated |
| Hostel | ✘ | — | ✘ all | — |
| Transport | ◐ routes, pupil allocation | — | ✘ vehicles, drivers, stops, charges, fuel/maintenance | Toggle-gated |
| Clinic / discipline | ✔ discipline, medical with need-to-know and per-record access list | ◐ | ✘ visits/medication log, parent notification | — |
| Co-curricular | ✘ | — | ✘ all | — |
| Parent portal | ✔ linked children, fees, payments, credit, attendance, results, notices, homework, receipts and report-card PDFs, strict ownership (404 for other families) | ◐ password reset (none) | ✘ update contact details, messaging with school | — |
| Student & staff portals | — | ◐ staff use the admin app by role | ✘ student portal; leave, payslips, lesson plans | — |
| Communication | ✔ messages, announcements, honest "queued" status | — | ✘ SMS vendor, email, WhatsApp, push, templates, triggers | By decision (SMS deferred) |
| Reporting | ✔ dashboards, reports, CSV export, drill-down tables | ◐ role visibility | ✘ Excel/PDF export, budget vs actual, procurement/hostel dashboards | Outstanding-fees report is N+1 per pupil |
| Workflow & approvals | ✘ | ◐ a few single-step approvals | ✘ configurable levels, thresholds, delegation, escalation, history | **High gap** |
| Security | ✔ RLS, RBAC, audit, safe image upload, lockout (new) | ◐ audit coverage is per service | ✘ MFA, password policy beyond Django validators, session management UI, closed periods | Lockout can be used to lock a known account for 15 min (documented trade-off) |

# 3. Functional test report

All rows were executed. "Evidence" names the automated test or live script.

## 3.1 Defect probes (run first, before any fix)

| # | Scenario | Expected | Actual (before) | Status | After fix |
|---|---|---|---|---|---|
| P1 | Configure weights 70% + 70% for one subject | Rejected | Accepted; full marks gave final score **140** and no grade | FAIL | Rejected with "would add up to 140%" (`test_weights_over_100_are_refused_when_configuring`) |
| P2 | One exam mark missing | Flagged | Result computed from the remaining marks with no flag | FAIL | `missing_marks` counted; publish requires an explicit "publish anyway" (`test_missing_marks_are_flagged…`) |
| P3 | Change weights after publication, recalculate | Published result unchanged | Locked result **overwritten** | FAIL (critical) | Unchanged, including position (`test_a_published_result_is_not_altered…`) |
| P4 | 12 wrong passwords, then the right one | Temporary lockout | Right password accepted; no lockout | FAIL | 429 after 5 failures; clears after 15 min or a good sign-in (3 tests) |
| P5 | Submit the same payment twice | One payment | Two payments | FAIL | One payment, second call returns the first (`test_the_same_submission_is_recorded_once`) |
| P6 | Negative or zero payment | Rejected | Rejected (400) | PASS | — |
| P7 | DELETE or PATCH a payment through the API | Refused | Refused | PASS | — |
| P8 | Publish report cards, fail on the second pupil | Nothing published | Nothing published only after I restored `@transaction.atomic` (my regression) | FAIL → fixed | `test_a_failure_part_way_through_publishing_leaves_nothing_published` |

## 3.2 End-to-end scenarios from the brief

| Scenario | Result | Evidence and gaps |
|---|---|---|
| A. New academic year | **Partial** | Year, terms, classes, streams, subjects, fee structures, promotion and registration all exist and work individually. Not run as one flow; no assessment types, grading versions or promotion rules to configure |
| B. Flexible examinations | **Partial pass** | 10/30/60 and 40/60 structures both work with no code change (`test_different_schools_can_use_different_assessment_structures`). Only two assessment types exist; "disable accumulation" is not a concept yet; weights are not versioned |
| C. Annual accumulation | **Fail (not implemented)** | There is no annual result, no multi-term accumulation, no total/average/weighted-annual methods |
| D. Student financial lifecycle | **Partial pass** | Admit → invoice → partial payments → receipt (PDF) → balance → credit → parent view verified live. **No statement PDF; no ledger posting or reconciliation** |
| E. Procurement | **Fail (not implemented)** | — |
| F. Payroll | **Fail (not implemented)** | — |
| G. Parent portal | **Pass** | Live: two families, own children only, fees, credit, results after publication, receipt and report-card PDFs, other family's child/receipt/term return 404 (`test_phase8_*`, `test_phase12_*`, `e2e_phase12.py`) |

## 3.3 Suites executed

| Suite | Result |
|---|---|
| Backend (Django) | **282 tests, all pass** (full run after the fixes) |
| Frontend unit | 54 tests, all pass |
| Live browser scripts | Phases 10–14: 38 + 18 + 13 + 9 checks, all pass, no 5xx responses |
| Performance (100 → 10,000 pupils), concurrency, backup/restore | **Not executed.** No load tests exist. A known N+1 exists in the outstanding-fees report |
| Penetration testing | **Not executed** (reviewed: RLS isolation, upload handling, escaping in PDFs, lockout, no SQL built from input) |

# 4. Configuration audit (Section 18 of the brief)

"Configurable" means an authorised administrator can change it **without a developer**: through a screen (S), API only (A), or not at all (✘).

| # | Policy | Status |
|---|---|---|
| 1 | Academic calendar | S (years, terms) |
| 2 | Years and terms | S |
| 3 | Examination types | ✘ fixed to two |
| 4 | Examination weighting | S/A (per assessment; now validated ≤100%, must equal 100% to compute) |
| 5 | Result accumulation | ✘ |
| 6 | Grading systems | A only (one default scale per school; not per class/subject; **no screen**; no effective dates) |
| 7 | Ranking policy | ✘ (always dense ranking) |
| 8 | Report-card templates | Partial: S for branding and wording, layout fixed |
| 9 | Promotion rules | ✘ (promotion is manual per pupil) |
| 10 | Attendance policies | ✘ |
| 11 | Fee structures | S |
| 12 | Payment allocation policies | ✘ (FIFO fixed) |
| 13 | Discount policies | A only (waivers; no screen) |
| 14 | Payroll components | ✘ (no payroll) |
| 15 | Statutory deductions | ✘ |
| 16 | Posting setups | ✘ (no ledger) |
| 17 | Approval workflows | ✘ |
| 18 | Notification templates | ✘ |
| 19 | Roles and permissions | A/seeded (module-action matrix; no screen to edit) |
| 20 | Operational toggles | S (transport, library, inventory) |

**Result: 6 of 20 fully configurable by a school administrator; 5 partially; 9 not configurable.** Historical protection: published results are now immutable; grading scales are **not** versioned, so changing the scale will affect unpublished results only (published ones are frozen), but there is no record of which scale a result used.

# 5. Competitiveness scorecard

| Category | Weight | Score | Weighted | Basis |
|---|---:|---:|---:|---|
| Academic and examination management | 20% | 42 | 8.4 | Solid weighted-assessment core, grading, PDF cards; no accumulation, exam logistics, moderation, competency model |
| Financial management and accounting | 20% | 35 | 7.0 | Good billing/payments/credit; **no accounting engine** |
| Student and admissions | 10% | 55 | 5.5 | Core lifecycle and import good; no applications/waiting lists |
| HR and payroll | 10% | 10 | 1.0 | Staff register only |
| Procurement and inventory | 10% | 12 | 1.2 | Basic stock only |
| Parent/student/staff portals | 10% | 45 | 4.5 | Parent portal strong; no student portal, no password reset |
| Reporting and analytics | 5% | 50 | 2.5 | Dashboards and CSV; no Excel/PDF, no budget |
| School operations | 5% | 40 | 2.0 | Welfare, library, transport basics; no hostel/co-curricular |
| Security and permissions | 5% | 65 | 3.25 | Strong isolation and RBAC; no MFA/workflow |
| Integration and performance | 5% | 40 | 2.0 | Clean API and tests; no accounting integration, no load testing |
| **Total** | **100%** | | **37.4** | **Not yet competitive** |

**Weakest areas (largest weighted shortfall):** accounting (−13), examination depth (−11.6), HR/payroll (−9), procurement/inventory (−8.8).

# 6. Implementation report (this audit)

**Fixed and verified**

1. Published (locked) term results and positions are never recalculated (`assessments/services.py`).
2. Assessment weights for a subject/term/class cannot exceed 100% (serializer), and results are not calculated unless they total exactly 100%.
3. `TermResult.missing_marks` counts expected assessments with no mark; publishing is refused with a plain message unless the school confirms "publish anyway" (`allow_incomplete`).
4. Sign-in lockout: `accounts/lockout.py`, table `accounts_loginfailure`, settings `LOGIN_MAX_FAILURES=5`, `LOGIN_LOCKOUT_MINUTES=15`; HTTP 429 with minutes remaining.
5. Payment idempotency: optional `client_reference` (unique per school); same reference returns the original (200), a different payment under the same reference is refused (400). The payment screen sends one per form.
6. Regression I introduced: `@transaction.atomic` had moved off `publish_report_cards`. Restored, with a test.
7. Report cards now record the attendance percentage and fee balance at publication.

**Database changes:** `accounts.LoginFailure`; `assessments.TermResult.missing_marks`; `payments.Payment.client_reference` with a conditional unique constraint.

**APIs changed:** `POST /payments/record/` (`client_reference`; 200 on replay); `POST /assessments/report-cards/publish/` (`allow_incomplete`); `POST|PATCH /assessments/` (weights validation); `POST /auth/login/` (429).

**Screens changed:** Payments form (one reference per submission); Report cards (publish-anyway prompt).

**Tests:** 11 new in `test_phase14_audit_fixes.py`; 1 in `test_phase12_credit_and_pdfs.py`; live script `e2e/e2e_phase14.py` (9 checks).

**Outstanding (not done in this pass):** everything in the roadmap below.

# 7. Prioritised improvement roadmap

Sequence matters: the posting engine must exist before payroll, procurement, assets or inventory can post to it.

## Critical (prevents reliable operation as a school ERP)

| # | Item | Depends on |
|---|---|---|
| C1 | **Accounting engine:** chart of accounts, balanced journals, posting groups, periods with closing, trial balance, income and expenditure, receivables from fee invoices and receipts | — |
| C2 | Post fee invoices, receipts, reversals and waivers to the ledger; reconcile student balances to the ledger | C1 |
| C3 | Result accumulation and annual results (average, weighted, total), per-term policy, effective-dated and versioned | — |
| C4 | Grading configuration screen with versions and effective dates (record which scale produced each result) | — |

## High (required to compete)

| # | Item | Depends on |
|---|---|---|
| H1 | Configurable assessment types, availability dates, moderation and approval before publication | C4 |
| H2 | Workflow engine (levels, thresholds, delegation, history) used by waivers, reversals, results, leave, requisitions | — |
| H3 | Payroll with effective-dated PAYE/NSSF, payslips (PDF), payroll journal | C1 |
| H4 | Procurement (requisition → PO → GRN → invoice → payment) with inventory and ledger posting | C1, H2 |
| H5 | Fee statements (PDF), arrears brought forward, scholarships, credit notes, refunds, waiver screen | C2 |
| H6 | Teacher/head comments, conduct and promotion decision on report cards; per-class templates | — |
| H7 | Parent password reset; staff reset action | — |
| H8 | Real Pesapal checkout; SMS adapter and notification triggers/templates | vendor decisions |
| H9 | Load testing at 1k/5k/10k pupils; fix the outstanding-fees N+1; backup/restore drill | — |

## Medium

Student portal; leave management; fixed assets with depreciation (after C1); hostel; co-curricular; Excel/PDF report export; MFA; permissions editor screen; promotion rules; ranking and tie-break policy; absent-student handling; bulk marks import.

## Low

Multi-campus consolidation; biometric/QR attendance; WhatsApp and push; library fines; fuel and maintenance logs; lesson-plan submission.

# 8. Open decisions needed from the school/product owner

1. Should **late** count as present for attendance percentages (currently: no)?
2. Which accumulation methods are required first for annual results (average, weighted, total)?
3. Which chart of accounts or accounting standard should the default setup follow (for example IPSAS-style fund accounting, or a simple school income/expenditure model)?
4. Should school-wide SMS be restricted to the administrator and head teacher?
5. Is a temporary 15-minute lockout acceptable, or should an administrator unlock accounts?
