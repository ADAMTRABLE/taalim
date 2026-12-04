"""Phase 34: bursaries, refunds and re-marks run on the shared approval engine (switch + school-chosen chain)."""
from django.core.exceptions import PermissionDenied, ValidationError

from apps.accounts.models import UserAccount
from apps.approvals import services as approvals
from apps.approvals.models import ApprovalRequest
from apps.core.models import AuditLog
from apps.fees import bursaries as bsv
from apps.fees.models import Bursary
from apps.payments import refunds as rf
from apps.payments.models import Refund
from tests import test_phase21_bursaries as P21
from tests import test_phase25_finance as P25

BURSARY, REFUND = "fees.bursary", "payments.refund"


def _silence_inherited(cls, base):
    for name in dir(base):
        if name.startswith("test_") and name not in cls.__dict__:
            setattr(cls, name, None)


class BursaryOnEngineTests(P21.BursaryTests):
    def setUp(self):
        super().setUp()
        self.dos = UserAccount.objects.create_user(username_or_phone="dos", password="x", school=self.school, role="director_of_studies")

    def set_chain(self, key, roles):
        approvals.set_policy(actor=self.admin, key=key, chain=[{"roles": roles}])

    def switch(self, key, enabled):
        approvals.set_switch(actor=self.admin, school_id=self.school.id, key=key, enabled=enabled, reason="School asked")

    def test_a_request_waits_in_the_default_chain_and_the_old_endpoint_goes_through_it(self):
        b = self._req()
        req = ApprovalRequest.objects.get(action_key=BURSARY)
        self.assertEqual((req.status, req.payload["id"]), ("pending", str(b.id)))
        bsv.decide(actor=self.head, bursary=b, approve=True)      # the old call still works, and runs the chain
        b.refresh_from_db(); req.refresh_from_db()
        self.assertEqual((b.status, b.decided_by_id, req.status), ("approved", self.head.id, "executed"))

    def test_the_school_can_hand_bursary_approval_to_the_director_of_studies(self):
        self.set_chain(BURSARY, ["director_of_studies"])
        b = self._req()
        with self.assertRaises(PermissionDenied):                  # the head teacher is no longer in the chain
            bsv.decide(actor=self.head, bursary=b, approve=True)
        req = ApprovalRequest.objects.get(action_key=BURSARY)
        approvals.decide(actor=self.dos, req=req, approve=True)    # what the Approvals screen calls
        b.refresh_from_db()
        self.assertEqual((b.status, b.decided_by_id), ("approved", self.dos.id))

    def test_rejecting_in_the_chain_rejects_the_bursary_with_the_note(self):
        b = self._req()
        req = ApprovalRequest.objects.get(action_key=BURSARY)
        with self.assertRaises(ValidationError):
            approvals.decide(actor=self.head, req=req, approve=False)  # a reason is needed
        approvals.decide(actor=self.head, req=req, approve=False, note="Resubmit with the letter")
        b.refresh_from_db()
        self.assertEqual((b.status, b.decision_note), ("rejected", "Resubmit with the letter"))

    def test_with_approval_switched_off_the_award_is_approved_at_once_and_audited(self):
        self.switch(BURSARY, False)
        b = self._req()
        self.assertEqual(b.status, "approved")
        self.assertFalse(ApprovalRequest.objects.filter(action_key=BURSARY).exists())
        self.assertTrue(AuditLog.objects.filter(table_name="approval_bypassed").exists())

    def test_the_administrator_may_still_approve_their_own_request(self):
        b = self._req(actor=self.admin, percent=10)
        bsv.decide(actor=self.admin, bursary=b, approve=True)
        req = ApprovalRequest.objects.get(action_key=BURSARY)
        self.assertTrue(req.decisions.get().self_approved)


class RefundOnEngineTests(P25.FinanceTests):
    def refund(self, actor=None):
        p = self._credit()
        return rf.request_refund(actor=actor or self.bursar, payment=p, amount_minor_units=30_000, method="cash", reason="Overpaid")

    def test_nobody_approves_their_own_refund_even_when_alone_in_the_chain(self):
        approvals.set_policy(actor=self.admin, key=REFUND, chain=[{"roles": ["school_admin"]}])
        r = self.refund(actor=self.admin)
        with self.assertRaisesMessage(ValidationError, "own request"):
            rf.decide(actor=self.admin, refund=r, approve=True)
        self.assertEqual(Refund.objects.get(pk=r.pk).status, "requested")

    def test_a_refund_that_can_no_longer_be_covered_stays_waiting_and_can_be_rejected(self):
        p = self._credit()
        r1 = rf.request_refund(actor=self.bursar, payment=p, amount_minor_units=40_000, method="bank", reason="x")
        r2 = rf.request_refund(actor=self.bursar, payment=p, amount_minor_units=40_000, method="bank", reason="x")
        rf.decide(actor=self.head, refund=r1, approve=True)
        with self.assertRaises(ValidationError):                   # the credit is gone: nothing is saved, the error is shown
            rf.decide(actor=self.head, refund=r2, approve=True)
        req = ApprovalRequest.objects.get(action_key=REFUND, payload__id=str(r2.id))
        self.assertEqual(req.status, "pending")
        rf.decide(actor=self.head, refund=r2, approve=False, note="Credit already used")
        self.assertEqual(Refund.objects.get(pk=r2.pk).status, "rejected")

    def test_switched_off_a_refund_is_approved_without_a_second_person(self):
        approvals.set_switch(actor=self.admin, school_id=self.school.id, key=REFUND, enabled=False, reason="One-person bursary")
        r = self.refund(actor=self.bursar)
        self.assertEqual(r.status, "approved")


_silence_inherited(BursaryOnEngineTests, P21.BursaryTests)
_silence_inherited(RefundOnEngineTests, P25.FinanceTests)
