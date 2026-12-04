# Term results, promotion, approvals and roles

What was added, who sets it up, and how it behaves. Backend behaviour is covered by `tests/test_phase30_roles.py`,
`test_phase31_approvals.py`, `test_phase32_result_schemes.py` and `test_phase33_promotion_basis.py`.

## 1. Term results from exam sets (school setup: Director of Studies or administrator)

A term has exam sets (Beginning, Midterm, End of term, or whatever the school runs). Three layers, each built from the one below:

    marks  ->  set result (one subject in one exam set, 0-100)  ->  term result (by the school's scheme)

1. **Exam sets** (`/api/v1/assessments/set-types/`): the school's own list. Each exam *session* is tagged with one.
2. **Result scheme** (`/api/v1/assessments/schemes/`): how the term result is built. A school has a default and may set one per
   class level, optionally from a date; the most specific one in force wins.
   - `weighted`: each counted set contributes a percentage (they must total 100). 30/40/30, 50/50/0 (ignore one), or End 100 (end only).
   - `average`: average of the counted sets.
   - `best_n`: average of the best N sets.
   - **Set not held:** `rescale` (ignore it, rescale the rest) or `zero`.
   - Inside one set, paper weights are relative and need not total 100.
3. **No scheme set?** Nothing changes: the old per-assessment weights (which must total 100) still apply.

Each term result records which scheme and which set scores produced it. Report cards show a column per exam set when a scheme was used.

**Results stay current.** Entering or changing a mark updates that pupil's term result immediately. Class positions are recalculated when
results are calculated for the class, and always at publishing (publishing recalculates every subject first, then locks).

## 2. What promotion is decided on (`PATCH /api/v1/assessments/policy/`)

`promotion_basis` is one of: `annual` (the year's result, as before), `last_term`, `last_term_set` (needs `promotion_set_type`, e.g. End of term),
`best_set` (each subject's best exam set in the year). The year's own marks are still worked out by `annual_method`; the basis only chooses which marks
the minimum average and per-subject minimum are checked against. If the chosen basis has no marks for a pupil, there is no suggestion rather than a guess.

## 3. Approvals

One engine for anything that needs sign-off.

| Who | Does what |
|---|---|
| **Platform administrator** | Switches approval on or off per school and per action: `PUT /api/v1/platform/approvals/schools/<school>/switches/` with `action`, `enabled`, `reason` (required: the school's request or ticket). Recorded in the platform audit log and the school's own audit log. |
| **School administrator** | Chooses who approves, in what order (up to 4 steps): `PUT /api/v1/approvals/policies/<action>/`. Steps can use built-in roles or roles the platform administrator made. |
| **Anyone** | Raises the action as usual. If approval is on, the response is `202` with an approval request; otherwise it just happens. |
| **Approvers** | `GET /api/v1/approvals/requests/?scope=to_approve`, then `POST .../requests/<id>/decide/` (`approve` / `reject`, note required to reject). |

Actions wired in:
- **New approvals** (default **off**, so nothing changes until the platform administrator switches one on): publish report cards, reopen an exam session, reopen a closed term, promotion decision.
- **Bursaries, refunds and re-marks** (default **on**, with chains that match what they always did, so nothing changes until a school edits a chain or you switch one off).
  These keep their own records. A request waits in the chain; the final approval finalises the record as the approver, and a rejection anywhere rejects it with the note.
  The old decide endpoints still work and now run the chain. If the school's chain excludes the caller, they are refused. With approval switched off, the record is approved on the spot and audited.
  If a final approval cannot be carried out (for example a refund whose credit has since been used), the error is shown, nothing is saved, and the request stays waiting so it can be rejected with a note.
  A refund can never be approved by the person who asked for it, even if they are alone in the chain; the school administrator may still approve their own bursary or re-mark.

Rules: nobody approves their own request when another eligible person exists; if a step has no one else (a one-person role), the requester clears it and it is
recorded as self-approved. If the action cannot run when the last approval arrives (for example a session was reopened meanwhile), the request is kept as *failed*
with the reason, not lost. With approval **off**, the action still runs and still leaves an audit entry.


## 4. Roles and permissions

- **Director of Studies** is a built-in role: runs academics (terms, classes, subjects, exams, results, publishing, moderation, re-mark decisions), no money or staff changes.
  "Runs academic work" is now decided by the `assessments.approve` permission, not a fixed list of roles.
- **Platform administrator** (`/api/v1/platform/`):
  - `GET permissions/`: every permission, each built-in role's defaults and current overrides.
  - `PUT roles/builtin/<role>/` with `grants`, `revokes`, optional `school`: widen or narrow a built-in role for every school or one school (a school's own setting wins).
    A school administrator cannot be stripped of `staff.edit` or `approvals.edit`.
  - `POST/PUT/DELETE roles/`: create roles from permission flags. Schools attach them to staff (`PATCH /api/v1/admin/users/<id>/` with `platform_role`).
    A role in use cannot be deleted, only switched off.
- Effective permissions = built-in role (with overrides) + the attached platform role + the school's own custom role. Changes apply within seconds
  (the grant cache is cleared on change; it also expires after 60 seconds, which bounds staleness across server processes).
- Every platform change is recorded in `PlatformAuditLog` (read-only in Django admin).
- The platform administrator's screen is **Platform > Roles and approvals** (`/platform`): role permission grids (for every school or one), custom roles, and approval switches per school.

## Not done yet
- Approvers are not notified (no SMS/WhatsApp/email on a new request).
- The generated TypeScript API types were not regenerated; the new screens call the new endpoints through `lib/queries/loose.ts`.
