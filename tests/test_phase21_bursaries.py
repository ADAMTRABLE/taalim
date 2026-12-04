"""Phase 21 (Step 3a): bursary request -> approval -> application to bills, late-discount credit, statement."""
import datetime

from django.core.exceptions import ValidationError

from apps.academics_structure.models import Term
from apps.accounts.models import UserAccount
from apps.core.models import AuditLog
from apps.fees import bursaries as bsv
from apps.fees.models import Bursary, Invoice
from apps.fees.services import apply_waiver, generate_invoices_for_term
from apps.payments.models import Payment
from apps.payments.services import credit_available, record_payment
from tests import test_phase6_fees_payments as P6


class BursaryTests(P6.FeesAndPaymentsTestCase):
    def setUp(self):
        super().setUp()
        self.head = UserAccount.objects.create_user(username_or_phone="head", password="x", school=self.school, role="head_teacher")

    def _req(self, **kw):
        base = dict(actor=self.bursar, pupil=self.pupil, kind="bursary", academic_year=self.year, reason="Orphan, supported by uncle")
        if "percent" not in kw and "amount_minor_units" not in kw:
            base["percent"] = 50
        return bsv.request_bursary(**{**base, **kw})

    def _inv(self):
        return Invoice.objects.get(pupil=self.pupil, term=self.term)

    def test_request_validation(self):
        for kw in ({"percent": 0}, {"percent": 101}, {"percent": 10, "amount_minor_units": 5}, {"amount_minor_units": 0}, {"reason": " "}):
            with self.assertRaises(ValidationError, msg=str(kw)):
                self._req(**kw)
        other_year_term = Term.objects.create(school=self.school, academic_year=self.year, name="Term 2", sequence=2, start_date="2026-06-01", end_date="2026-09-01")
        self.assertEqual(self._req(term=other_year_term, percent=10).status, "requested")

    def test_no_double_discount_for_same_scope(self):
        self._req(percent=10)
        with self.assertRaises(ValidationError):
            self._req(percent=20)
        with self.assertRaises(ValidationError):  # whole-bill overlaps an item award
            self._req(percent=20, fee_item_name="Tuition")

    def test_request_does_nothing_until_approved(self):
        generate_invoices_for_term(fee_structure=self.fee_structure, actor=self.admin)
        self._req()
        self.assertEqual(self._inv().total_amount_minor_units, 350_000)

    def test_approval_applies_to_existing_bill_and_is_idempotent(self):
        generate_invoices_for_term(fee_structure=self.fee_structure, actor=self.admin)
        b = bsv.decide(actor=self.head, bursary=self._req(), approve=True)
        self.assertEqual(self._inv().total_amount_minor_units, 175_000)
        self.assertEqual(b.lines.count(), 1)
        self.assertEqual(bsv.apply_to_invoice(b, self._inv()), False)  # second application adds nothing
        self.assertEqual(self._inv().total_amount_minor_units, 175_000)
        self.assertEqual(bsv.value_granted(b), 175_000)

    def test_award_applies_to_bills_generated_later(self):
        b = bsv.decide(actor=self.head, bursary=self._req(amount_minor_units=100_000), approve=True)
        generate_invoices_for_term(fee_structure=self.fee_structure, actor=self.admin)
        self.assertEqual(self._inv().total_amount_minor_units, 250_000)
        self.assertEqual(b.lines.count(), 1)

    def test_item_scoped_award_only_touches_that_item(self):
        generate_invoices_for_term(fee_structure=self.fee_structure, actor=self.admin)
        bsv.decide(actor=self.head, bursary=self._req(percent=100, fee_item_name="Tuition"), approve=True)
        self.assertEqual(self._inv().total_amount_minor_units, 50_000)  # lunch still owed

    def test_discount_never_exceeds_charges(self):
        generate_invoices_for_term(fee_structure=self.fee_structure, actor=self.admin)
        bsv.decide(actor=self.head, bursary=self._req(amount_minor_units=9_000_000), approve=True)
        self.assertEqual(self._inv().total_amount_minor_units, 0)
        self.assertEqual(self._inv().lines.get(line_type="discount").amount_minor_units, 350_000)

    def test_maker_checker(self):
        b = self._req()
        with self.assertRaises(ValidationError):
            bsv.decide(actor=self.bursar, bursary=b, approve=True)  # bursar cannot approve own request
        bsv.decide(actor=self.head, bursary=b, approve=False, note="Resubmit with letter")
        admin_req = self._req(actor=self.admin, percent=10)
        bsv.decide(actor=self.admin, bursary=admin_req, approve=True)  # lone administrator may self-approve
        log = AuditLog.objects.filter(table_name="bursary", record_id=str(admin_req.id), action="approve").get()
        self.assertTrue(log.new_value["self_approved"])
        with self.assertRaises(ValidationError):  # overlaps the approved whole-bill award
            self._req(percent=5, fee_item_name="Lunch")

    def test_reject_needs_reason_and_applies_nothing(self):
        generate_invoices_for_term(fee_structure=self.fee_structure, actor=self.admin)
        b = self._req()
        with self.assertRaises(ValidationError):
            bsv.decide(actor=self.head, bursary=b, approve=False)
        bsv.decide(actor=self.head, bursary=b, approve=False, note="Not eligible")
        self.assertEqual(self._inv().total_amount_minor_units, 350_000)
        with self.assertRaises(ValidationError):
            bsv.decide(actor=self.head, bursary=b, approve=True)  # decided already
        self.assertEqual(self._req().status, "requested")  # a rejected award no longer blocks a new request

    def test_discount_after_payment_turns_extra_into_credit(self):
        generate_invoices_for_term(fee_structure=self.fee_structure, actor=self.admin)
        record_payment(pupil=self.pupil, amount_minor_units=350_000, method=Payment.Method.CASH, actor=self.bursar)
        bsv.decide(actor=self.head, bursary=self._req(), approve=True)
        self.assertEqual(self._inv().status, Invoice.Status.PAID)
        self.assertEqual(credit_available(self.pupil), 175_000)  # money already paid is not lost

    def test_ending_award_removes_lines_of_running_term(self):
        generate_invoices_for_term(fee_structure=self.fee_structure, actor=self.admin)
        b = bsv.decide(actor=self.head, bursary=self._req(), approve=True)
        with self.assertRaises(ValidationError):
            bsv.revoke(actor=self.head, bursary=b, note=" ")
        bsv.revoke(actor=self.head, bursary=b, note="Sponsor withdrew", today=datetime.date(2026, 3, 1))
        self.assertEqual(self._inv().total_amount_minor_units, 350_000)
        self.assertEqual(Bursary.objects.get(pk=b.pk).status, "revoked")
        with self.assertRaises(ValidationError):
            bsv.revoke(actor=self.head, bursary=b, note="again")

    def test_ending_award_keeps_discount_on_finished_terms(self):
        generate_invoices_for_term(fee_structure=self.fee_structure, actor=self.admin)
        b = bsv.decide(actor=self.head, bursary=self._req(), approve=True)
        bsv.revoke(actor=self.head, bursary=b, note="Left", today=datetime.date(2026, 7, 1))  # term ended 1 May
        self.assertEqual(self._inv().total_amount_minor_units, 175_000)

    def test_late_waiver_after_payment_also_returns_credit(self):
        generate_invoices_for_term(fee_structure=self.fee_structure, actor=self.admin)
        record_payment(pupil=self.pupil, amount_minor_units=350_000, method=Payment.Method.CASH, actor=self.bursar)
        apply_waiver(pupil=self.pupil, actor=self.admin, waiver_type="hardship_waiver", invoice=self._inv(), amount_minor_units=50_000)
        self.assertEqual(credit_available(self.pupil), 50_000)
        self.assertEqual(self._inv().status, Invoice.Status.PAID)
        with self.assertRaises(ValidationError):
            apply_waiver(pupil=self.pupil, actor=self.admin, waiver_type="hardship_waiver", invoice=self._inv(), percent=150)
        with self.assertRaises(ValidationError):
            apply_waiver(pupil=self.pupil, actor=self.admin, waiver_type="hardship_waiver", invoice=self._inv(), amount_minor_units=9_000_000)

    def test_statement_reconciles_with_balance_and_credit(self):
        from apps.fees.statement import render_statement, statement_context
        generate_invoices_for_term(fee_structure=self.fee_structure, actor=self.admin)
        bsv.decide(actor=self.head, bursary=self._req(), approve=True)                     # -175,000
        record_payment(pupil=self.pupil, amount_minor_units=100_000, method=Payment.Method.CASH, actor=self.bursar)
        c = statement_context(self.pupil)
        self.assertEqual((c["billed"], c["discounts"], c["paid"]), (350_000, 175_000, 100_000))
        self.assertEqual(c["rows"][-1][4], 75_000)                 # running balance ends at what is owed
        self.assertEqual((c["owed"], c["credit"]), (75_000, 0))
        record_payment(pupil=self.pupil, amount_minor_units=100_000, method=Payment.Method.CASH, actor=self.bursar)
        c = statement_context(self.pupil)
        self.assertEqual((c["owed"], c["credit"]), (0, 25_000))
        self.assertEqual(c["rows"][-1][4], -25_000)                # negative running balance == credit held
        name, data = render_statement(self.pupil)
        self.assertTrue(data.startswith(b"%PDF") and name.startswith("fee-statement-"))


for _n in [n for n in dir(P6.FeesAndPaymentsTestCase) if n.startswith("test_")]:
    setattr(BursaryTests, _n, None)  # do not re-run the inherited phase 6 tests
