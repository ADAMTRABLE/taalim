"""Phase 31: the approval engine: platform switch, school-chosen chain, steps, self-approval rules, audit."""
from django.core.cache import cache
from rest_framework.test import APIClient

from apps.accounts.models import UserAccount
from apps.approvals.models import ApprovalRequest, SchoolApprovalSwitch
from apps.assessments.models import ExamSession, ReportCard, TermResult
from decimal import Decimal

from apps.assessments.services import advance_session, compute_term_results_for_group, enter_scores
from apps.core.models import AuditLog, PlatformAuditLog
from apps.core.db import sync_db_session_tenant
from apps.core.tenant_context import clear_tenant_context, get_current_school_id
from tests import test_phase16_exam_engine as E16
from tests.test_phase8_parent_portal import _login, _set_tenant

PW = "StrongPass123!"
PUBLISH = "assessments.publish_report_cards"


class _PlatformClient(APIClient):
    def request(self, **kw):
        before = get_current_school_id()
        clear_tenant_context()
        sync_db_session_tenant(None)
        try:
            return super().request(**kw)
        finally:
            if before:
                _set_tenant(before)


class ApprovalTests(E16.ExamEngineTests):
    """Reuses the exam-engine fixtures (a school, a class with marks, moderated sessions)."""

    def setUp(self):
        super().setUp()
        cache.clear()
        self.dos = UserAccount.objects.create_user(username_or_phone="dos", password=PW, school=self.school, role="director_of_studies")
        self.hm = UserAccount.objects.create_user(username_or_phone="hm", password=PW, school=self.school, role="head_teacher")
        self.admin_u = UserAccount.objects.create_user(username_or_phone="sadm", password=PW, school=self.school, role="school_admin")
        clear_tenant_context(); sync_db_session_tenant(None)
        self.root = UserAccount.objects.create_user(username_or_phone="root", password=PW, role="platform_super_admin")
        _set_tenant(str(self.school.id))
        self.plat = _PlatformClient(); self.plat.force_authenticate(self.root)
        # Everything publishing needs: marks in for both pupils, the session moderated, results calculated.
        self.open()
        for pupil in (self.pupil, self.hana):
            enter_scores(assessment=self.test, pupil=pupil, score=Decimal(50), actor=self.admin)
            enter_scores(assessment=self.exam, pupil=pupil, score=Decimal(70), actor=self.admin)
        advance_session(session=self.session, to="closed", actor=self.admin)
        advance_session(session=self.session, to="moderated", actor=self.admin)
        compute_term_results_for_group(term=self.term, subject_id=str(self.math.id), class_level=self.p5)

    def tearDown(self):
        cache.clear()

    def as_(self, name):
        c = _login(APIClient(), "kjs", name, PW)
        _set_tenant(str(self.school.id))
        return c

    def switch(self, enabled, key=PUBLISH, reason="School asked on 2026-11-23"):
        return self.plat.put(f"/api/v1/platform/approvals/schools/{self.school.id}/switches/", {"action": key, "enabled": enabled, "reason": reason}, format="json")

    def chain(self, steps, key=PUBLISH):
        c = self.as_("sadm")
        r = c.put(f"/api/v1/approvals/policies/{key}/", {"chain": [{"roles": s} for s in steps]}, format="json")
        self.assertEqual(r.status_code, 200, r.content)

    def body(self):
        return {"term": str(self.term.id), "class_level": str(self.p5.id)}

    def test_off_by_default_runs_straight_away_but_leaves_a_trail(self):
        self.assertEqual(self.as_("dos").get("/api/v1/approvals/catalogue/").data["actions"][0]["enabled"], False)
        r = self.as_("dos").post("/api/v1/assessments/report-cards/publish/", self.body(), format="json")
        self.assertEqual(r.status_code, 201, r.content)
        _set_tenant(str(self.school.id))
        self.assertTrue(ReportCard.objects.exists())
        self.assertTrue(AuditLog.objects.filter(table_name="approval_bypassed").exists())

    def test_only_platform_admin_flips_the_switch_and_must_give_a_reason(self):
        r = self.as_("sadm").put(f"/api/v1/platform/approvals/schools/{self.school.id}/switches/", {"action": PUBLISH, "enabled": True, "reason": "x"}, format="json")
        self.assertEqual(r.status_code, 403)
        self.assertEqual(self.switch(True, reason="  ").status_code, 400)
        self.assertEqual(self.switch(True, key="nope.nothing").status_code, 400)
        self.assertEqual(self.switch(True).status_code, 200)
        log = PlatformAuditLog.objects.filter(subject="approval_switch").first()
        self.assertEqual((log.note, log.new_value["enabled"], log.school_id), ("School asked on 2026-11-23", True, self.school.id))
        _set_tenant(str(self.school.id))
        self.assertTrue(AuditLog.objects.filter(table_name="approval_switch").exists())  # the school can see it too

    def test_chain_dos_then_head_runs_the_action_only_after_the_last_step(self):
        self.switch(True)
        self.chain([["director_of_studies"], ["head_teacher"]])
        r = self.as_("sadm").post("/api/v1/assessments/report-cards/publish/", self.body(), format="json")
        # the administrator is not in the chain: the request waits for the DOS
        self.assertEqual(r.status_code, 202, r.content)
        rid = r.data["approval_request"]
        _set_tenant(str(self.school.id))
        self.assertFalse(ReportCard.objects.exists())
        self.assertEqual(self.as_("hm").post(f"/api/v1/approvals/requests/{rid}/decide/", {"decision": "approve"}, format="json").status_code, 403)  # wrong step
        self.assertEqual([x["id"] for x in self.as_("dos").get("/api/v1/approvals/requests/?scope=to_approve").data], [rid])
        self.assertEqual(self.as_("dos").post(f"/api/v1/approvals/requests/{rid}/decide/", {"decision": "approve"}, format="json").status_code, 200)
        _set_tenant(str(self.school.id))
        self.assertFalse(ReportCard.objects.exists())  # still waiting for the head
        r = self.as_("hm").post(f"/api/v1/approvals/requests/{rid}/decide/", {"decision": "approve", "note": "ok"}, format="json")
        self.assertEqual((r.status_code, r.data["status"]), (200, "executed"), r.content)
        _set_tenant(str(self.school.id))
        self.assertTrue(ReportCard.objects.exists())
        self.assertEqual(len(r.data["decisions"]), 2)
        self.assertEqual(self.as_("dos").post(f"/api/v1/approvals/requests/{rid}/decide/", {"decision": "approve"}, format="json").status_code, 400)  # already done

    def test_rejection_stops_it_and_needs_a_reason(self):
        self.switch(True)
        self.chain([["director_of_studies"]])
        rid = self.as_("sadm").post("/api/v1/assessments/report-cards/publish/", self.body(), format="json").data["approval_request"]
        self.assertEqual(self.as_("dos").post(f"/api/v1/approvals/requests/{rid}/decide/", {"decision": "reject"}, format="json").status_code, 400)
        r = self.as_("dos").post(f"/api/v1/approvals/requests/{rid}/decide/", {"decision": "reject", "note": "Maths not marked"}, format="json")
        self.assertEqual(r.data["status"], "rejected")
        _set_tenant(str(self.school.id))
        self.assertFalse(ReportCard.objects.exists())

    def test_sole_holder_of_a_role_clears_their_own_step_and_it_is_recorded(self):
        self.switch(True)
        self.chain([["director_of_studies"]])
        r = self.as_("dos").post("/api/v1/assessments/report-cards/publish/", self.body(), format="json")
        self.assertEqual(r.status_code, 201, r.content)  # the only DOS, so nobody else could approve: it ran
        _set_tenant(str(self.school.id))
        req = ApprovalRequest.objects.get()
        self.assertEqual(req.status, "executed")
        self.assertTrue(req.decisions.get().self_approved)

    def test_cannot_approve_own_request_when_someone_else_can(self):
        self.switch(True)
        UserAccount.objects.create_user(username_or_phone="dos2", password=PW, school=self.school, role="director_of_studies")
        self.chain([["director_of_studies"]])
        rid = self.as_("dos").post("/api/v1/assessments/report-cards/publish/", self.body(), format="json").data["approval_request"]
        self.assertEqual(self.as_("dos").post(f"/api/v1/approvals/requests/{rid}/decide/", {"decision": "approve"}, format="json").status_code, 400)
        self.assertEqual(self.as_("dos2").post(f"/api/v1/approvals/requests/{rid}/decide/", {"decision": "approve"}, format="json").data["status"], "executed")

    def test_action_that_cannot_run_is_kept_as_failed_not_lost(self):
        self.switch(True)
        self.chain([["director_of_studies"]])
        rid = self.as_("sadm").post("/api/v1/assessments/report-cards/publish/", self.body(), format="json").data["approval_request"]
        _set_tenant(str(self.school.id))
        ExamSession.objects.filter(term=self.term).update(status="marks_open")  # no longer moderated when approval arrives
        r = self.as_("dos").post(f"/api/v1/approvals/requests/{rid}/decide/", {"decision": "approve"}, format="json")
        self.assertEqual(r.data["status"], "failed")
        self.assertIn("not moderated", r.data["error"])
        _set_tenant(str(self.school.id))
        self.assertFalse(ReportCard.objects.exists())

    def test_requester_can_cancel_and_a_cancelled_request_cannot_be_approved(self):
        self.switch(True)
        self.chain([["head_teacher"]])
        rid = self.as_("sadm").post("/api/v1/assessments/report-cards/publish/", self.body(), format="json").data["approval_request"]
        self.assertEqual(self.as_("dos").post(f"/api/v1/approvals/requests/{rid}/cancel/").status_code, 403)
        self.assertEqual(self.as_("sadm").post(f"/api/v1/approvals/requests/{rid}/cancel/").data["status"], "cancelled")
        self.assertEqual(self.as_("hm").post(f"/api/v1/approvals/requests/{rid}/decide/", {"decision": "approve"}, format="json").status_code, 400)

    def test_chain_rules_and_who_may_edit_it(self):
        self.assertEqual(self.as_("hm").put(f"/api/v1/approvals/policies/{PUBLISH}/", {"chain": [{"roles": ["head_teacher"]}]}, format="json").status_code, 403)
        c = self.as_("sadm")
        for bad in ([], [{"roles": []}], [{"roles": ["parent"]}], [{"roles": ["head_teacher"]}] * 5, [{"roles": ["custom:00000000-0000-0000-0000-000000000000"]}]):
            self.assertEqual(c.put(f"/api/v1/approvals/policies/{PUBLISH}/", {"chain": bad}, format="json").status_code, 400, bad)
        self.assertEqual(c.put("/api/v1/approvals/policies/nope.nothing/", {"chain": [{"roles": ["head_teacher"]}]}, format="json").status_code, 400)

    def test_platform_made_role_can_sit_in_a_chain(self):
        from apps.core.models import PlatformRole
        role = PlatformRole.objects.create(name="Exams Board")
        self.switch(True)
        self.chain([[f"custom:{role.id}"]])
        _set_tenant(str(self.school.id))
        _set_tenant(str(self.school.id))
        member = UserAccount.objects.create_user(username_or_phone="board", password=PW, school=self.school, role="teacher", platform_role=role)
        rid = self.as_("sadm").post("/api/v1/assessments/report-cards/publish/", self.body(), format="json").data["approval_request"]
        self.assertEqual(self.as_("board").post(f"/api/v1/approvals/requests/{rid}/decide/", {"decision": "approve"}, format="json").data["status"], "executed")

    def test_reopening_a_session_goes_through_the_chain_but_moving_forward_does_not(self):
        key = "assessments.reopen_session"
        self.switch(True, key=key)
        self.chain([["head_teacher"]], key=key)
        _set_tenant(str(self.school.id))
        s = ExamSession.objects.filter(term=self.term, status="moderated").first()
        r = self.as_("dos").post(f"/api/v1/assessments/sessions/{s.id}/advance/", {"to": "closed", "reason": "Wrong paper marked"}, format="json")
        self.assertEqual(r.status_code, 202, r.content)
        _set_tenant(str(self.school.id)); s.refresh_from_db()
        self.assertEqual(s.status, "moderated")
        self.as_("hm").post(f"/api/v1/approvals/requests/{r.data['approval_request']}/decide/", {"decision": "approve"}, format="json")
        _set_tenant(str(self.school.id)); s.refresh_from_db()
        self.assertEqual(s.status, "closed")
        # no reason: refused before anyone is asked
        r = self.as_("dos").post(f"/api/v1/assessments/sessions/{s.id}/advance/", {"to": "marks_open"}, format="json")
        self.assertEqual(r.status_code, 400)


# This class reuses the fixture of its base but not the base's own tests (they run in their own module).
for _name in dir(E16.ExamEngineTests):
    if _name.startswith("test_") and _name not in ApprovalTests.__dict__:
        setattr(ApprovalTests, _name, None)
