"""
Phase 6 Definition of Done (roadmap): "A parent can pay fees via
mobile money and see an accurate, correctly-allocated balance." This
is the blueprint's own "highest-stakes test suite in the project"
(Part 17) — every test here exercises money moving, not just data
being stored.
"""

from django.core.exceptions import ValidationError
from django.test import TestCase

from apps.academics_structure.models import AcademicYear, ClassLevel, Term
from apps.accounts.models import UserAccount
from apps.core.db import sync_db_session_tenant
from apps.core.tenant_context import clear_tenant_context, set_current_school_id
from apps.fees.models import FeeStructure, Invoice, InvoiceLine
from apps.fees.services import apply_waiver, generate_invoices_for_term, get_outstanding_balance
from apps.payments.models import Payment, PaymentAllocation, Receipt
from apps.fees.services import recompute_invoice_total
from apps.payments.services import (
    allocate_payment,
    apply_credit,
    credit_available,
    recompute_invoice_status,
    unallocated_amount,
    confirm_mobile_money_webhook,
    initiate_mobile_money_payment,
    record_payment,
    reverse_payment,
)
from apps.pupils.services import admit_pupil
from apps.staff.services import create_staff_member
from apps.tenancy.models import School


def _set_tenant(school_id):
    set_current_school_id(school_id)
    sync_db_session_tenant(school_id)


class FeesAndPaymentsTestCase(TestCase):
    @classmethod
    def setUpTestData(cls):
        clear_tenant_context()
        sync_db_session_tenant(None)
        cls.school = School.objects.create(name="Kampala Junior School", short_code="kjs")

    def setUp(self):
        _set_tenant(str(self.school.id))
        self.admin = UserAccount.objects.create_user(
            username_or_phone="admin", password="x", school=self.school, role=UserAccount.Role.SCHOOL_ADMIN
        )
        self.bursar_staff = create_staff_member(
            school_id=str(self.school.id), actor=self.admin, username_or_phone="bursar_a",
            password="BursarPass123!", role=UserAccount.Role.BURSAR, staff_number="B-001",
            first_name="Ruth", last_name="Achieng",
        )
        self.bursar = self.bursar_staff.user_account

        self.year = AcademicYear.objects.create(school=self.school, name="2026", start_date="2026-01-01", end_date="2026-12-15")
        self.term = Term.objects.create(
            school=self.school, academic_year=self.year, name="Term 1", sequence=1,
            start_date="2026-02-01", end_date="2026-05-01",
        )
        self.p5 = ClassLevel.objects.create(school=self.school, name="P5", sequence=5)

        self.fee_structure = FeeStructure.objects.create(
            school=self.school, academic_year=self.year, term=self.term, class_level=self.p5,
            name="P5 Term 1 Fees", status=FeeStructure.Status.PUBLISHED,
        )
        self.fee_structure.items.create(school=self.school, name="Tuition", amount_minor_units=300_000)
        self.fee_structure.items.create(school=self.school, name="Lunch", amount_minor_units=50_000)

        self.pupil = admit_pupil(
            school_id=str(self.school.id), actor=self.admin, admission_number="A-001",
            first_name="Grace", last_name="Auma", academic_year=self.year, admission_date=__import__('datetime').date(2026, 2, 1), class_level=self.p5,
        )

    def tearDown(self):
        clear_tenant_context()
        sync_db_session_tenant(None)

    # ------------------------------------------------------------------
    # Invoice generation
    # ------------------------------------------------------------------

    def test_generate_invoices_creates_correct_total(self):
        invoices = generate_invoices_for_term(fee_structure=self.fee_structure, actor=self.admin)
        self.assertEqual(len(invoices), 1)
        invoice = invoices[0]
        self.assertEqual(invoice.total_amount_minor_units, 350_000)
        self.assertEqual(invoice.lines.count(), 2)
        self.assertEqual(invoice.status, Invoice.Status.OPEN)

    def test_generate_invoices_is_idempotent_per_pupil_per_term(self):
        generate_invoices_for_term(fee_structure=self.fee_structure, actor=self.admin)
        second_run = generate_invoices_for_term(fee_structure=self.fee_structure, actor=self.admin)
        self.assertEqual(len(second_run), 0)
        self.assertEqual(Invoice.objects.filter(pupil=self.pupil, term=self.term).count(), 1)

    def test_cannot_generate_invoices_from_draft_fee_structure(self):
        self.fee_structure.status = FeeStructure.Status.DRAFT
        self.fee_structure.save()
        with self.assertRaises(ValidationError):
            generate_invoices_for_term(fee_structure=self.fee_structure, actor=self.admin)

    # ------------------------------------------------------------------
    # FIFO allocation — the core money-safety logic
    # ------------------------------------------------------------------

    def test_full_cash_payment_settles_invoice_and_issues_receipt(self):
        generate_invoices_for_term(fee_structure=self.fee_structure, actor=self.admin)
        payment = record_payment(
            pupil=self.pupil, amount_minor_units=350_000, method=Payment.Method.CASH, actor=self.bursar,
        )
        invoice = Invoice.objects.get(pupil=self.pupil, term=self.term)
        self.assertEqual(invoice.status, Invoice.Status.PAID)
        self.assertEqual(payment.status, Payment.Status.CONFIRMED)
        self.assertTrue(Receipt.objects.filter(payment=payment).exists())

    def test_payment_larger_than_what_is_owed_is_accepted_and_the_extra_becomes_credit(self):
        generate_invoices_for_term(fee_structure=self.fee_structure, actor=self.admin)
        payment = record_payment(pupil=self.pupil, amount_minor_units=400_000, method=Payment.Method.CASH, actor=self.bursar)
        self.assertEqual(Invoice.objects.get(pupil=self.pupil, term=self.term).status, Invoice.Status.PAID)
        self.assertEqual(get_outstanding_balance(self.pupil), 0)
        self.assertEqual(credit_available(self.pupil), 50_000)
        self.assertEqual(unallocated_amount(payment), 50_000)
        self.assertTrue(Receipt.objects.filter(payment=payment).exists())

    def test_advance_payment_with_nothing_owed_is_all_credit(self):
        record_payment(pupil=self.pupil, amount_minor_units=120_000, method=Payment.Method.BANK, actor=self.bursar)
        self.assertEqual(credit_available(self.pupil), 120_000)

    def test_credit_can_be_applied_to_any_bill_of_the_pupil_including_a_later_one(self):
        generate_invoices_for_term(fee_structure=self.fee_structure, actor=self.admin)  # Term 1: 350,000
        record_payment(pupil=self.pupil, amount_minor_units=500_000, method=Payment.Method.CASH, actor=self.bursar)
        self.assertEqual(credit_available(self.pupil), 150_000)
        term2 = Term.objects.create(
            school=self.school, academic_year=self.year, name="Term 2", sequence=2,
            start_date="2026-05-15", end_date="2026-08-01",
        )
        fs2 = FeeStructure.objects.create(
            school=self.school, academic_year=self.year, term=term2, class_level=self.p5,
            name="P5 Term 2 Fees", status=FeeStructure.Status.PUBLISHED,
        )
        fs2.items.create(school=self.school, name="Tuition", amount_minor_units=300_000)
        generate_invoices_for_term(fee_structure=fs2, actor=self.admin)
        applied = apply_credit(pupil=self.pupil, actor=self.bursar)
        self.assertEqual(applied, 150_000)
        self.assertEqual(credit_available(self.pupil), 0)
        self.assertEqual(get_outstanding_balance(self.pupil), 150_000)
        self.assertEqual(Invoice.objects.get(pupil=self.pupil, term=term2).status, Invoice.Status.PARTIALLY_PAID)

    def test_credit_can_target_a_specific_line_and_a_capped_amount(self):
        generate_invoices_for_term(fee_structure=self.fee_structure, actor=self.admin)
        record_payment(pupil=self.pupil, amount_minor_units=350_000, method=Payment.Method.CASH, actor=self.bursar)
        # a new ad-hoc charge, then pay extra as credit
        invoice = Invoice.objects.get(pupil=self.pupil, term=self.term)
        record_payment(pupil=self.pupil, amount_minor_units=80_000, method=Payment.Method.CASH, actor=self.bursar)
        self.assertEqual(credit_available(self.pupil), 80_000)
        line = InvoiceLine.objects.create(
            school=self.school, invoice=invoice, description="Trip", amount_minor_units=60_000,
            line_type=InvoiceLine.LineType.AD_HOC,
        )
        recompute_invoice_total(invoice)
        recompute_invoice_status(invoice)
        applied = apply_credit(pupil=self.pupil, actor=self.bursar, target_line_ids=[str(line.id)], amount_minor_units=25_000)
        self.assertEqual(applied, 25_000)
        self.assertEqual(credit_available(self.pupil), 55_000)
        self.assertEqual(get_outstanding_balance(self.pupil), 35_000)

    def test_applying_credit_never_exceeds_what_is_owed_or_what_is_held(self):
        generate_invoices_for_term(fee_structure=self.fee_structure, actor=self.admin)
        record_payment(pupil=self.pupil, amount_minor_units=350_000, method=Payment.Method.CASH, actor=self.bursar)
        with self.assertRaises(ValidationError):  # no credit
            apply_credit(pupil=self.pupil, actor=self.bursar)
        record_payment(pupil=self.pupil, amount_minor_units=70_000, method=Payment.Method.CASH, actor=self.bursar)
        with self.assertRaises(ValidationError):  # credit but nothing owed
            apply_credit(pupil=self.pupil, actor=self.bursar)
        self.assertEqual(credit_available(self.pupil), 70_000)

    def test_cannot_apply_more_credit_than_held(self):
        generate_invoices_for_term(fee_structure=self.fee_structure, actor=self.admin)
        record_payment(pupil=self.pupil, amount_minor_units=10_000, method=Payment.Method.CASH, actor=self.bursar)
        record_payment(pupil=self.pupil, amount_minor_units=340_000, method=Payment.Method.CASH, actor=self.bursar)
        record_payment(pupil=self.pupil, amount_minor_units=20_000, method=Payment.Method.CASH, actor=self.bursar)
        with self.assertRaises(ValidationError):
            apply_credit(pupil=self.pupil, actor=self.bursar, amount_minor_units=20_001)

    def test_reversing_a_payment_removes_its_unspent_credit(self):
        generate_invoices_for_term(fee_structure=self.fee_structure, actor=self.admin)
        payment = record_payment(pupil=self.pupil, amount_minor_units=400_000, method=Payment.Method.CASH, actor=self.bursar)
        reverse_payment(payment=payment, actor=self.admin, reason="keyed wrongly")
        self.assertEqual(credit_available(self.pupil), 0)
        self.assertEqual(get_outstanding_balance(self.pupil), 350_000)

    def test_reversing_a_payment_whose_credit_was_applied_undoes_the_applied_part_too(self):
        generate_invoices_for_term(fee_structure=self.fee_structure, actor=self.admin)
        payment = record_payment(pupil=self.pupil, amount_minor_units=400_000, method=Payment.Method.CASH, actor=self.bursar)
        term2 = Term.objects.create(
            school=self.school, academic_year=self.year, name="Term 2", sequence=2,
            start_date="2026-05-15", end_date="2026-08-01",
        )
        fs2 = FeeStructure.objects.create(
            school=self.school, academic_year=self.year, term=term2, class_level=self.p5,
            name="P5 Term 2 Fees", status=FeeStructure.Status.PUBLISHED,
        )
        fs2.items.create(school=self.school, name="Tuition", amount_minor_units=300_000)
        generate_invoices_for_term(fee_structure=fs2, actor=self.admin)
        apply_credit(pupil=self.pupil, actor=self.bursar)
        reverse_payment(payment=payment, actor=self.admin, reason="bounced")
        self.assertEqual(credit_available(self.pupil), 0)
        self.assertEqual(get_outstanding_balance(self.pupil), 650_000)

    def test_mobile_money_request_larger_than_owed_is_accepted_as_pending(self):
        generate_invoices_for_term(fee_structure=self.fee_structure, actor=self.admin)
        p = initiate_mobile_money_payment(pupil=self.pupil, amount_minor_units=999_999, actor=self.admin)
        self.assertEqual(p.status, Payment.Status.PENDING)
        self.assertEqual(credit_available(self.pupil), 0)  # pending money is not credit yet

    def test_partial_payment_marks_invoice_partially_paid(self):
        generate_invoices_for_term(fee_structure=self.fee_structure, actor=self.admin)
        record_payment(pupil=self.pupil, amount_minor_units=100_000, method=Payment.Method.CASH, actor=self.bursar)
        invoice = Invoice.objects.get(pupil=self.pupil, term=self.term)
        self.assertEqual(invoice.status, Invoice.Status.PARTIALLY_PAID)
        self.assertEqual(get_outstanding_balance(self.pupil), 250_000)

    def test_fifo_allocation_settles_oldest_invoice_first(self):
        """Two terms' invoices outstanding — a payment that only covers one should hit the OLDER one first."""
        term2 = Term.objects.create(
            school=self.school, academic_year=self.year, name="Term 2", sequence=2,
            start_date="2026-05-15", end_date="2026-08-01",
        )
        fee_structure_2 = FeeStructure.objects.create(
            school=self.school, academic_year=self.year, term=term2, class_level=self.p5,
            name="P5 Term 2 Fees", status=FeeStructure.Status.PUBLISHED,
        )
        fee_structure_2.items.create(school=self.school, name="Tuition", amount_minor_units=300_000)

        generate_invoices_for_term(fee_structure=self.fee_structure, actor=self.admin)  # Term 1: 350,000
        generate_invoices_for_term(fee_structure=fee_structure_2, actor=self.admin)      # Term 2: 300,000

        # Pay exactly the Term 1 amount.
        record_payment(pupil=self.pupil, amount_minor_units=350_000, method=Payment.Method.CASH, actor=self.bursar)

        term1_invoice = Invoice.objects.get(pupil=self.pupil, term=self.term)
        term2_invoice = Invoice.objects.get(pupil=self.pupil, term=term2)
        self.assertEqual(term1_invoice.status, Invoice.Status.PAID)
        self.assertEqual(term2_invoice.status, Invoice.Status.OPEN)

    def test_override_allocation_targets_specific_line_not_fifo_order(self):
        generate_invoices_for_term(fee_structure=self.fee_structure, actor=self.admin)
        invoice = Invoice.objects.get(pupil=self.pupil, term=self.term)
        lunch_line = invoice.lines.get(description="Lunch")

        payment = record_payment(
            pupil=self.pupil, amount_minor_units=50_000, method=Payment.Method.CASH, actor=self.bursar,
            target_line_ids=[str(lunch_line.id)],
        )
        allocation = PaymentAllocation.objects.get(payment=payment)
        self.assertEqual(allocation.invoice_line, lunch_line)

        # Tuition line (the FIFO-first line) is untouched, even though
        # a plain FIFO allocation would have hit it first.
        tuition_line = invoice.lines.get(description="Tuition")
        self.assertEqual(
            sum(PaymentAllocation.objects.filter(invoice_line=tuition_line).values_list("amount_minor_units", flat=True)),
            0,
        )

    def test_payment_allocation_never_exceeds_payment_amount(self):
        """Allocation sums to exactly the payment when the payment equals what is owed (an overpayment's extra becomes credit — see above)."""
        generate_invoices_for_term(fee_structure=self.fee_structure, actor=self.admin)
        payment = record_payment(
            pupil=self.pupil, amount_minor_units=350_000, method=Payment.Method.CASH, actor=self.bursar,
        )
        total_allocated = sum(PaymentAllocation.objects.filter(payment=payment).values_list("amount_minor_units", flat=True))
        self.assertEqual(total_allocated, payment.amount_minor_units)

    def test_multiple_partial_payments_accumulate_correctly(self):
        generate_invoices_for_term(fee_structure=self.fee_structure, actor=self.admin)
        record_payment(pupil=self.pupil, amount_minor_units=150_000, method=Payment.Method.CASH, actor=self.bursar)
        record_payment(pupil=self.pupil, amount_minor_units=100_000, method=Payment.Method.BANK, actor=self.bursar)
        self.assertEqual(get_outstanding_balance(self.pupil), 100_000)
        invoice = Invoice.objects.get(pupil=self.pupil, term=self.term)
        self.assertEqual(invoice.status, Invoice.Status.PARTIALLY_PAID)

        record_payment(pupil=self.pupil, amount_minor_units=100_000, method=Payment.Method.CASH, actor=self.bursar)
        invoice.refresh_from_db()
        self.assertEqual(invoice.status, Invoice.Status.PAID)
        self.assertEqual(get_outstanding_balance(self.pupil), 0)

    # ------------------------------------------------------------------
    # Reversal — must never mutate the original allocation history
    # ------------------------------------------------------------------

    def test_reversal_reopens_invoice_without_deleting_allocation_history(self):
        generate_invoices_for_term(fee_structure=self.fee_structure, actor=self.admin)
        payment = record_payment(pupil=self.pupil, amount_minor_units=350_000, method=Payment.Method.CASH, actor=self.bursar)

        invoice = Invoice.objects.get(pupil=self.pupil, term=self.term)
        self.assertEqual(invoice.status, Invoice.Status.PAID)

        original_allocation_count = PaymentAllocation.objects.filter(payment=payment).count()
        reversal = reverse_payment(payment=payment, actor=self.bursar, reason="Duplicate payment")

        payment.refresh_from_db()
        invoice.refresh_from_db()
        self.assertEqual(payment.status, Payment.Status.REVERSED)
        self.assertEqual(invoice.status, Invoice.Status.OPEN)  # reopened
        self.assertEqual(get_outstanding_balance(self.pupil), 350_000)  # balance restored

        # The allocation rows themselves are untouched — full history preserved.
        self.assertEqual(PaymentAllocation.objects.filter(payment=payment).count(), original_allocation_count)
        self.assertEqual(reversal.amount_minor_units, 350_000)

    def test_cannot_reverse_an_already_reversed_payment(self):
        generate_invoices_for_term(fee_structure=self.fee_structure, actor=self.admin)
        payment = record_payment(pupil=self.pupil, amount_minor_units=350_000, method=Payment.Method.CASH, actor=self.bursar)
        reverse_payment(payment=payment, actor=self.bursar, reason="First reversal")

        with self.assertRaises(ValidationError):
            reverse_payment(payment=payment, actor=self.bursar, reason="Second attempt")

    def test_reversed_payment_excluded_from_outstanding_balance_but_visible_in_history(self):
        generate_invoices_for_term(fee_structure=self.fee_structure, actor=self.admin)
        payment = record_payment(pupil=self.pupil, amount_minor_units=200_000, method=Payment.Method.CASH, actor=self.bursar)
        reverse_payment(payment=payment, actor=self.bursar, reason="Bounced")

        # Balance calculation ignores the reversed payment entirely.
        self.assertEqual(get_outstanding_balance(self.pupil), 350_000)
        # But the payment itself is still there, just marked reversed — never deleted.
        self.assertTrue(Payment.objects.filter(id=payment.id, status=Payment.Status.REVERSED).exists())

    # ------------------------------------------------------------------
    # Waivers / discounts
    # ------------------------------------------------------------------

    def test_percent_waiver_reduces_invoice_total_correctly(self):
        generate_invoices_for_term(fee_structure=self.fee_structure, actor=self.admin)
        invoice = Invoice.objects.get(pupil=self.pupil, term=self.term)

        apply_waiver(
            pupil=self.pupil, actor=self.admin, waiver_type="sibling_discount",
            invoice=invoice, percent=10, reason="Second sibling enrolled",
        )
        invoice.refresh_from_db()
        self.assertEqual(invoice.total_amount_minor_units, 315_000)  # 350,000 - 10%

    def test_fixed_amount_waiver_reduces_invoice_total_correctly(self):
        generate_invoices_for_term(fee_structure=self.fee_structure, actor=self.admin)
        invoice = Invoice.objects.get(pupil=self.pupil, term=self.term)

        apply_waiver(
            pupil=self.pupil, actor=self.admin, waiver_type="hardship_waiver",
            invoice=invoice, amount_minor_units=50_000, reason="Family hardship",
        )
        invoice.refresh_from_db()
        self.assertEqual(invoice.total_amount_minor_units, 300_000)

    def test_waiver_then_full_payment_correctly_settles_reduced_total(self):
        generate_invoices_for_term(fee_structure=self.fee_structure, actor=self.admin)
        invoice = Invoice.objects.get(pupil=self.pupil, term=self.term)
        apply_waiver(pupil=self.pupil, actor=self.admin, waiver_type="hardship_waiver", invoice=invoice, amount_minor_units=50_000)

        record_payment(pupil=self.pupil, amount_minor_units=300_000, method=Payment.Method.CASH, actor=self.bursar)
        invoice.refresh_from_db()
        self.assertEqual(invoice.status, Invoice.Status.PAID)

    # ------------------------------------------------------------------
    # Mobile money webhook — idempotency is the whole point
    # ------------------------------------------------------------------

    def test_mobile_money_payment_confirms_and_allocates_on_webhook(self):
        generate_invoices_for_term(fee_structure=self.fee_structure, actor=self.admin)
        payment = initiate_mobile_money_payment(pupil=self.pupil, amount_minor_units=350_000, actor=self.admin)
        self.assertEqual(payment.status, Payment.Status.PENDING)

        confirmed = confirm_mobile_money_webhook(provider_reference=payment.provider_reference)
        self.assertEqual(confirmed.status, Payment.Status.CONFIRMED)

        invoice = Invoice.objects.get(pupil=self.pupil, term=self.term)
        self.assertEqual(invoice.status, Invoice.Status.PAID)
        self.assertTrue(Receipt.objects.filter(payment=confirmed).exists())

    def test_replayed_webhook_does_not_double_allocate(self):
        """The exact scenario Part 10 calls out: a duplicate webhook delivery must not double-credit a payment."""
        generate_invoices_for_term(fee_structure=self.fee_structure, actor=self.admin)
        payment = initiate_mobile_money_payment(pupil=self.pupil, amount_minor_units=350_000, actor=self.admin)

        confirm_mobile_money_webhook(provider_reference=payment.provider_reference)
        confirm_mobile_money_webhook(provider_reference=payment.provider_reference)  # replay
        confirm_mobile_money_webhook(provider_reference=payment.provider_reference)  # replay again

        total_allocated = sum(
            PaymentAllocation.objects.filter(payment=payment).values_list("amount_minor_units", flat=True)
        )
        self.assertEqual(total_allocated, 350_000)  # not 700,000 or 1,050,000
        self.assertEqual(Receipt.objects.filter(payment=payment).count(), 1)  # exactly one receipt, not three

    def test_webhook_for_unknown_reference_is_a_safe_noop(self):
        result = confirm_mobile_money_webhook(provider_reference="NONEXISTENT-REF-123")
        self.assertIsNone(result)

    def test_receipt_numbers_are_sequential_and_unique_per_school(self):
        generate_invoices_for_term(fee_structure=self.fee_structure, actor=self.admin)
        p1 = record_payment(pupil=self.pupil, amount_minor_units=100_000, method=Payment.Method.CASH, actor=self.bursar)
        p2 = record_payment(pupil=self.pupil, amount_minor_units=100_000, method=Payment.Method.CASH, actor=self.bursar)

        r1 = Receipt.objects.get(payment=p1)
        r2 = Receipt.objects.get(payment=p2)
        self.assertNotEqual(r1.receipt_number, r2.receipt_number)
        self.assertEqual(r1.receipt_number, "RCT-000001")
        self.assertEqual(r2.receipt_number, "RCT-000002")


class Phase6RLSIsolationTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        clear_tenant_context()
        sync_db_session_tenant(None)
        cls.school_a = School.objects.create(name="Kampala Junior School", short_code="kjs")
        cls.school_b = School.objects.create(name="Entebbe Primary School", short_code="eps")

    def setUp(self):
        clear_tenant_context()
        sync_db_session_tenant(None)

    def tearDown(self):
        clear_tenant_context()
        sync_db_session_tenant(None)

    def test_invoices_and_payments_are_isolated_per_school(self):
        _set_tenant(str(self.school_a.id))
        admin = UserAccount.objects.create_user(
            username_or_phone="admin_a", password="x", school=self.school_a, role=UserAccount.Role.SCHOOL_ADMIN
        )
        year = AcademicYear.objects.create(school=self.school_a, name="2026", start_date="2026-01-01", end_date="2026-12-15")
        term = Term.objects.create(
            school=self.school_a, academic_year=year, name="Term 1", sequence=1,
            start_date="2026-02-01", end_date="2026-05-01",
        )
        p5 = ClassLevel.objects.create(school=self.school_a, name="P5", sequence=5)
        fee_structure = FeeStructure.objects.create(
            school=self.school_a, academic_year=year, term=term, class_level=p5,
            name="Fees", status=FeeStructure.Status.PUBLISHED,
        )
        fee_structure.items.create(school=self.school_a, name="Tuition", amount_minor_units=100_000)
        pupil = admit_pupil(
            school_id=str(self.school_a.id), actor=admin, admission_number="A-001",
            first_name="Grace", last_name="Auma", academic_year=year, admission_date=__import__('datetime').date(2026, 2, 1), class_level=p5,
        )
        generate_invoices_for_term(fee_structure=fee_structure, actor=admin)

        _set_tenant(str(self.school_b.id))
        self.assertEqual(list(Invoice.all_objects.all()), [])
        self.assertEqual(list(Payment.all_objects.all()), [])

    def test_receipt_sequences_are_independent_per_school(self):
        """Two schools issuing receipts concurrently must never collide or share a counter."""
        _set_tenant(str(self.school_a.id))
        admin_a = UserAccount.objects.create_user(
            username_or_phone="admin_a", password="x", school=self.school_a, role=UserAccount.Role.SCHOOL_ADMIN
        )
        bursar_a = create_staff_member(
            school_id=str(self.school_a.id), actor=admin_a, username_or_phone="bursar_a",
            password="x" * 8, role=UserAccount.Role.BURSAR, staff_number="B-001", first_name="A", last_name="B",
        ).user_account
        year_a = AcademicYear.objects.create(school=self.school_a, name="2026", start_date="2026-01-01", end_date="2026-12-15")
        term_a = Term.objects.create(
            school=self.school_a, academic_year=year_a, name="Term 1", sequence=1,
            start_date="2026-02-01", end_date="2026-05-01",
        )
        p5_a = ClassLevel.objects.create(school=self.school_a, name="P5", sequence=5)
        fs_a = FeeStructure.objects.create(
            school=self.school_a, academic_year=year_a, term=term_a, class_level=p5_a,
            name="Fees", status=FeeStructure.Status.PUBLISHED,
        )
        fs_a.items.create(school=self.school_a, name="Tuition", amount_minor_units=100_000)
        pupil_a = admit_pupil(
            school_id=str(self.school_a.id), actor=admin_a, admission_number="A-001",
            first_name="Grace", last_name="Auma", academic_year=year_a, admission_date=__import__('datetime').date(2026, 2, 1), class_level=p5_a,
        )
        generate_invoices_for_term(fee_structure=fs_a, actor=admin_a)
        payment_a = record_payment(pupil=pupil_a, amount_minor_units=100_000, method=Payment.Method.CASH, actor=bursar_a)

        _set_tenant(str(self.school_b.id))
        admin_b = UserAccount.objects.create_user(
            username_or_phone="admin_b", password="x", school=self.school_b, role=UserAccount.Role.SCHOOL_ADMIN
        )
        bursar_b = create_staff_member(
            school_id=str(self.school_b.id), actor=admin_b, username_or_phone="bursar_b",
            password="x" * 8, role=UserAccount.Role.BURSAR, staff_number="B-001", first_name="C", last_name="D",
        ).user_account
        year_b = AcademicYear.objects.create(school=self.school_b, name="2026", start_date="2026-01-01", end_date="2026-12-15")
        term_b = Term.objects.create(
            school=self.school_b, academic_year=year_b, name="Term 1", sequence=1,
            start_date="2026-02-01", end_date="2026-05-01",
        )
        p5_b = ClassLevel.objects.create(school=self.school_b, name="P5", sequence=5)
        fs_b = FeeStructure.objects.create(
            school=self.school_b, academic_year=year_b, term=term_b, class_level=p5_b,
            name="Fees", status=FeeStructure.Status.PUBLISHED,
        )
        fs_b.items.create(school=self.school_b, name="Tuition", amount_minor_units=100_000)
        pupil_b = admit_pupil(
            school_id=str(self.school_b.id), actor=admin_b, admission_number="B-001",
            first_name="Peter", last_name="Okumu", academic_year=year_b, admission_date=__import__('datetime').date(2026, 2, 1), class_level=p5_b,
        )
        generate_invoices_for_term(fee_structure=fs_b, actor=admin_b)
        payment_b = record_payment(pupil=pupil_b, amount_minor_units=100_000, method=Payment.Method.CASH, actor=bursar_b)

        receipt_b = Receipt.objects.get(payment=payment_b)
        # Both schools' first-ever receipt is "RCT-000001" — independent counters, not shared.
        self.assertEqual(receipt_b.receipt_number, "RCT-000001")

        _set_tenant(str(self.school_a.id))
        receipt_a = Receipt.objects.get(payment=payment_a)
        self.assertEqual(receipt_a.receipt_number, "RCT-000001")
