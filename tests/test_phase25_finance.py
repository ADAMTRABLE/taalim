"""Phase 25 (Step 5): daily cash-up, refunds, arrears brought forward, collection and arrears reports, exports."""
import datetime

from django.core.exceptions import ValidationError
from django.utils import timezone
from rest_framework.test import APIClient

from apps.academics_structure.models import Term
from apps.accounts.models import UserAccount
from apps.fees import carry_forward as cf
from apps.fees.models import FeeStructure, Invoice
from apps.fees.services import generate_invoices_for_term
from apps.payments import cashup, finance_reports as fr, refunds as rf
from apps.payments.models import CashUp, Payment, Refund
from apps.payments.services import credit_available, record_payment, reverse_payment
from tests import test_phase6_fees_payments as P6
from tests.test_phase8_parent_portal import _login, _set_tenant


class FinanceTests(P6.FeesAndPaymentsTestCase):
    def setUp(self):
        super().setUp()
        self.head = UserAccount.objects.create_user(username_or_phone="head", password="StrongPass123!", school=self.school, role="head_teacher")
        self.adm = UserAccount.objects.create_user(username_or_phone="adm2", password="StrongPass123!", school=self.school, role="school_admin")
        generate_invoices_for_term(fee_structure=self.fee_structure, actor=self.admin)
        self.today = timezone.localdate()

    def pay(self, amount, method="cash"):
        return record_payment(pupil=self.pupil, amount_minor_units=amount, method=method, actor=self.bursar)

    # ---------------------------------------------------------------- cash-up
    def test_day_summary_totals_by_method_and_cashier(self):
        self.pay(100_000); self.pay(50_000, "bank")
        s = cashup.day_summary(self.today)
        self.assertEqual((s["by_method"]["cash"]["total"], s["by_method"]["bank"]["total"], s["expected_cash"], s["total_received"]), (100_000, 50_000, 100_000, 150_000))
        self.assertEqual(s["cash_by_cashier"], {"Ruth Achieng": 100_000})
        self.assertEqual(len(s["rows"]), 2)

    def test_same_day_reversal_is_not_subtracted_twice(self):
        p = self.pay(100_000); self.pay(20_000)
        reverse_payment(payment=p, actor=self.adm, reason="wrong pupil")
        self.assertEqual(cashup.day_summary(self.today)["expected_cash"], 20_000)

    def test_earlier_day_cash_reversal_reduces_todays_drawer(self):
        p = self.pay(100_000)
        Payment.objects.filter(pk=p.pk).update(paid_at=timezone.now() - datetime.timedelta(days=2))
        p.refresh_from_db()
        reverse_payment(payment=p, actor=self.adm, reason="bounced")
        self.assertEqual(cashup.day_summary(self.today)["expected_cash"], -100_000)

    def test_close_needs_note_for_variance_and_cannot_double_close(self):
        self.pay(100_000)
        with self.assertRaises(ValidationError):
            cashup.close_day(actor=self.bursar, date=self.today, counted_cash=95_000)
        c = cashup.close_day(actor=self.bursar, date=self.today, counted_cash=95_000, note="UGX 5,000 given as change in error")
        self.assertEqual((c.expected_cash_minor_units, c.variance_minor_units), (100_000, -5_000))
        with self.assertRaises(ValidationError):
            cashup.close_day(actor=self.bursar, date=self.today, counted_cash=100_000)
        with self.assertRaises(ValidationError):
            cashup.close_day(actor=self.bursar, date=self.today + datetime.timedelta(days=1), counted_cash=0)
        with self.assertRaises(ValidationError):
            cashup.reopen_day(actor=self.adm, date=self.today, reason=" ")
        cashup.reopen_day(actor=self.adm, date=self.today, reason="Recount")
        c = cashup.close_day(actor=self.bursar, date=self.today, counted_cash=100_000)
        self.assertEqual((c.variance_minor_units, CashUp.objects.count()), (0, 1))

    def test_closed_day_flags_later_changes(self):
        p = self.pay(100_000)
        cashup.close_day(actor=self.bursar, date=self.today, counted_cash=100_000)
        self.assertFalse(cashup.day_summary(self.today)["closed"]["changed_since_close"])
        reverse_payment(payment=p, actor=self.adm, reason="error")
        self.assertTrue(cashup.day_summary(self.today)["closed"]["changed_since_close"])

    # ---------------------------------------------------------------- refunds
    def _credit(self, amount=400_000):
        return self.pay(amount)  # 350k bill -> 50k credit

    def test_refund_workflow_removes_credit_and_hits_the_drawer(self):
        p = self._credit()
        self.assertEqual(credit_available(self.pupil), 50_000)
        r = rf.request_refund(actor=self.bursar, payment=p, amount_minor_units=30_000, method="cash", reason="Overpaid")
        self.assertEqual(credit_available(self.pupil), 50_000)  # asking holds nothing
        with self.assertRaises(ValidationError):
            rf.decide(actor=self.bursar, refund=r, approve=True)  # same person
        rf.decide(actor=self.head, refund=r, approve=True)
        self.assertEqual(credit_available(self.pupil), 20_000)
        with self.assertRaises(ValidationError):
            rf.decide(actor=self.head, refund=r, approve=False, note="x")
        rf.mark_paid(actor=self.bursar, refund=r)
        self.assertEqual(Refund.objects.get(pk=r.pk).status, "paid")
        self.assertEqual(cashup.day_summary(self.today)["expected_cash"], 400_000 - 30_000)

    def test_refund_limits(self):
        p = self._credit()
        for kw in ({"amount_minor_units": 0}, {"amount_minor_units": 50_001}, {"reason": " "}, {"method": "cheque"}):
            with self.assertRaises(ValidationError, msg=str(kw)):
                rf.request_refund(**{**dict(actor=self.bursar, payment=p, amount_minor_units=10_000, method="cash", reason="x"), **kw})
        r = rf.request_refund(actor=self.bursar, payment=p, amount_minor_units=40_000, method="bank", reason="x")
        r2 = rf.request_refund(actor=self.bursar, payment=p, amount_minor_units=40_000, method="bank", reason="x")
        rf.decide(actor=self.head, refund=r, approve=True)
        with self.assertRaises(ValidationError):  # the second one can no longer be covered
            rf.decide(actor=self.head, refund=r2, approve=True)
        with self.assertRaises(ValidationError):
            rf.mark_paid(actor=self.bursar, refund=r)  # a bank refund needs its transfer reference
        rf.mark_paid(actor=self.bursar, refund=r, reference="TX-123")

    def test_declined_refund_needs_reason_and_frees_nothing_to_lose(self):
        p = self._credit()
        r = rf.request_refund(actor=self.bursar, payment=p, amount_minor_units=10_000, method="cash", reason="x")
        with self.assertRaises(ValidationError):
            rf.decide(actor=self.head, refund=r, approve=False)
        rf.decide(actor=self.head, refund=r, approve=False, note="Keep as credit")
        self.assertEqual(credit_available(self.pupil), 50_000)

    def test_refunded_payment_cannot_be_reversed(self):
        p = self._credit()
        r = rf.request_refund(actor=self.bursar, payment=p, amount_minor_units=10_000, method="cash", reason="x")
        rf.decide(actor=self.head, refund=r, approve=True)
        with self.assertRaises(ValidationError):
            reverse_payment(payment=p, actor=self.adm, reason="oops")

    # ---------------------------------------------------------------- arrears brought forward
    def _term2(self):
        t2 = Term.objects.create(school=self.school, academic_year=self.year, name="Term 2", sequence=2, start_date="2026-06-01", end_date="2026-09-01")
        fs = FeeStructure.objects.create(school=self.school, academic_year=self.year, term=t2, class_level=self.p5, name="P5 T2", status="published")
        fs.items.create(school=self.school, name="Tuition", amount_minor_units=300_000)
        generate_invoices_for_term(fee_structure=fs, actor=self.admin)
        return t2

    def test_carry_forward_moves_the_debt_and_is_idempotent(self):
        self.pay(100_000)  # owes 250k from term 1
        t2 = self._term2()
        from apps.fees.services import get_outstanding_balance
        before = get_outstanding_balance(self.pupil)
        self.assertEqual(before, 550_000)
        pv = cf.preview(t2)
        self.assertEqual((len(pv), pv[0]["amount"]), (1, 250_000))
        self.assertEqual(cf.apply(actor=self.adm, to_term=t2), {"pupils": 1, "amount": 250_000})
        self.assertEqual(get_outstanding_balance(self.pupil), before)  # nothing forgiven
        old, new = Invoice.objects.get(pupil=self.pupil, term=self.term), Invoice.objects.get(pupil=self.pupil, term=t2)
        self.assertEqual((old.status, old.total_amount_minor_units, new.total_amount_minor_units), ("paid", 100_000, 550_000))
        self.assertEqual(cf.apply(actor=self.adm, to_term=t2), {"pupils": 0, "amount": 0})
        self.assertEqual(cf.preview(t2), [])

    def test_arrears_line_is_never_discounted(self):
        from apps.fees import bursaries as bsv
        self.pay(100_000)
        t2 = self._term2()
        cf.apply(actor=self.adm, to_term=t2)
        b = bsv.request_bursary(actor=self.bursar, pupil=self.pupil, kind="bursary", academic_year=self.year, term=t2, percent=50, reason="x")
        bsv.decide(actor=self.head, bursary=b, approve=True, note="")
        self.assertEqual(Invoice.objects.get(pupil=self.pupil, term=t2).total_amount_minor_units, 550_000 - 150_000)

    def test_opening_balance(self):
        with self.assertRaises(ValidationError):
            cf.opening_balance(actor=self.adm, pupil=self.pupil, term=self.term, amount=0)
        cf.opening_balance(actor=self.adm, pupil=self.pupil, term=self.term, amount=120_000, note="Term 3 2025")
        self.assertEqual(Invoice.objects.get(pupil=self.pupil, term=self.term).total_amount_minor_units, 470_000)
        with self.assertRaises(ValidationError):
            cf.opening_balance(actor=self.adm, pupil=self.pupil, term=self.term, amount=1)

    # ---------------------------------------------------------------- reports and exports
    def test_collections_by_class_separates_own_fees_from_arrears(self):
        self.pay(100_000)
        t2 = self._term2(); cf.apply(actor=self.adm, to_term=t2)
        rep = fr.collections_by_class(t2)
        row = rep["rows"][0]
        self.assertEqual((row["class"], row["pupils"], row["fees_billed"], row["brought_forward"], row["total_due"], row["collected"], row["balance"]), ("P5", 1, 300_000, 250_000, 550_000, 0, 550_000))
        t1 = fr.collections_by_class(self.term)["rows"][0]
        self.assertEqual((t1["fees_billed"], t1["carried_out"], t1["total_due"], t1["collected"], t1["balance"], t1["rate"]), (350_000, 250_000, 100_000, 100_000, 0, 100.0))

    def test_arrears_report_lists_biggest_first_with_phone(self):
        from apps.guardians.models import Guardian
        from apps.guardians.services import link_guardian_to_pupil
        g = Guardian.objects.create(school=self.school, first_name="Rose", last_name="Auma", phone="0700111222")
        link_guardian_to_pupil(pupil=self.pupil, guardian=g, actor=self.admin, relationship_type="mother")
        self.pay(100_000)
        rep = fr.arrears()
        self.assertEqual((rep["pupils"], rep["total"], rep["rows"][0]["parent_phone"], rep["rows"][0]["class"]), (1, 250_000, "0700111222", "P5"))

    def test_api_permissions_and_exports(self):
        self.pay(100_000)
        bur = _login(APIClient(), "kjs", "bursar_a", "BursarPass123!")
        adm = _login(APIClient(), "kjs", "adm2", "StrongPass123!")
        self.assertEqual(bur.get("/api/v1/finance/cash-up/").status_code, 200)
        self.assertEqual(bur.post("/api/v1/finance/cash-up/close/", {"counted_cash": 100_000}, format="json").status_code, 201)
        self.assertEqual(bur.post("/api/v1/finance/cash-up/reopen/", {"date": str(self.today), "reason": "x"}, format="json").status_code, 403)
        self.assertEqual(adm.post("/api/v1/finance/cash-up/reopen/", {"date": str(self.today), "reason": "recount"}, format="json").status_code, 200)
        self.assertEqual(bur.post("/api/v1/finance/carry-forward/", {"term": str(self.term.id)}, format="json").status_code, 403)
        self.assertEqual(bur.post("/api/v1/finance/opening-balance/", {"pupil": str(self.pupil.id), "term": str(self.term.id), "amount": 5}, format="json").status_code, 403)
        for url, magic in [(f"/api/v1/finance/cash-up/pdf/?date={self.today}", b"%PDF"), (f"/api/v1/finance/cash-up/xlsx/?date={self.today}", b"PK"),
                           (f"/api/v1/finance/collections/pdf/?term={self.term.id}", b"%PDF"), (f"/api/v1/finance/collections/xlsx/?term={self.term.id}", b"PK"),
                           ("/api/v1/finance/arrears/pdf/", b"%PDF"), ("/api/v1/finance/arrears/xlsx/", b"PK")]:
            r = bur.get(url)
            self.assertEqual((r.status_code, r.content[:len(magic)]), (200, magic), url)
            self.assertIn("no-store", r["Cache-Control"])
        # refund flow over the API: bursar asks, head approves, bursar cannot approve
        _set_tenant(str(self.school.id))
        p = self.pay(400_000)
        r = bur.post("/api/v1/finance/refunds/", {"payment": str(p.id), "amount_minor_units": 20_000, "method": "cash", "reason": "Overpaid"}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        rid = r.data["id"]
        self.assertEqual(bur.post(f"/api/v1/finance/refunds/{rid}/decide/", {"approve": True}, format="json").status_code, 403)
        head = _login(APIClient(), "kjs", "head", "StrongPass123!")
        self.assertEqual(head.post(f"/api/v1/finance/refunds/{rid}/decide/", {"approve": True}, format="json").status_code, 200)
        self.assertEqual(bur.post(f"/api/v1/finance/refunds/{rid}/pay/", {}, format="json").data["status"], "paid")
        _set_tenant(str(self.school.id))
        t = UserAccount.objects.create_user(username_or_phone="tch", password="StrongPass123!", school=self.school, role="teacher")
        self.assertEqual(_login(APIClient(), "kjs", "tch", "StrongPass123!").get("/api/v1/finance/cash-up/").status_code, 403)


for _n in [n for n in dir(P6.FeesAndPaymentsTestCase) if n.startswith("test_")]:
    setattr(FinanceTests, _n, None)
