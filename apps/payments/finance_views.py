"""The bursar's desk: daily cash-up, collection and arrears reports (JSON, Excel, PDF), refunds, arrears brought forward."""
from __future__ import annotations

import datetime

from django.core.exceptions import ValidationError as DjangoValidationError
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import mixins, serializers as S, status, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.academics_structure.models import Term
from apps.core.permissions import HasModulePermission, IsAuthenticatedWithSchool
from apps.fees import carry_forward as cf
from apps.payments import cashup, finance_reports as fr, refunds as rf
from apps.payments.models import Payment, Refund
from apps.pupils.models import Pupil
from apps.tenancy.models import School


def _perm(level):
    return [IsAuthenticatedWithSchool, HasModulePermission.for_("fees", level)]


def _wrap(fn):
    try:
        return fn()
    except DjangoValidationError as e:
        raise S.ValidationError({"detail": " ".join(e.messages)})


def _date(request, name="date"):
    raw = request.query_params.get(name) or request.data.get(name)
    try:
        return datetime.date.fromisoformat(raw) if raw else timezone.localdate()
    except ValueError:
        raise S.ValidationError({name: "Use the format YYYY-MM-DD."})


def _file(data: bytes, name: str, ctype: str) -> HttpResponse:
    r = HttpResponse(data, content_type=ctype)
    r["Content-Disposition"] = f'attachment; filename="{name}"'
    r["Cache-Control"] = "private, no-store"
    return r


XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
DATE_PARAM = OpenApiParameter("date", str, required=False, description="YYYY-MM-DD, defaults to today")
BIN = {(200, "application/pdf"): OpenApiTypes.BINARY}
BINX = {(200, XLSX): OpenApiTypes.BINARY}


# ------------------------------------------------------------------ cash-up
class CashUpSummaryView(APIView):
    permission_classes = _perm("view")

    @extend_schema(parameters=[DATE_PARAM], responses=S.DictField(), operation_id="finance_cash_up")
    def get(self, request):
        return Response(cashup.day_summary(_date(request)))


class CloseDaySerializer(S.Serializer):
    date = S.DateField(required=False)
    counted_cash = S.IntegerField(min_value=0)
    note = S.CharField(required=False, allow_blank=True, default="")


class CloseDayView(APIView):
    permission_classes = _perm("create")

    @extend_schema(request=CloseDaySerializer, responses=S.DictField(), operation_id="finance_cash_up_close")
    def post(self, request):
        s = CloseDaySerializer(data=request.data); s.is_valid(raise_exception=True)
        d = s.validated_data.get("date") or timezone.localdate()
        _wrap(lambda: cashup.close_day(actor=request.user, date=d, counted_cash=s.validated_data["counted_cash"], note=s.validated_data["note"]))
        return Response(cashup.day_summary(d), status=status.HTTP_201_CREATED)


class ReopenSerializer(S.Serializer):
    date = S.DateField()
    reason = S.CharField()


class ReopenDayView(APIView):
    permission_classes = _perm("approve")

    @extend_schema(request=ReopenSerializer, responses=S.DictField(), operation_id="finance_cash_up_reopen")
    def post(self, request):
        s = ReopenSerializer(data=request.data); s.is_valid(raise_exception=True)
        _wrap(lambda: cashup.reopen_day(actor=request.user, date=s.validated_data["date"], reason=s.validated_data["reason"]))
        return Response(cashup.day_summary(s.validated_data["date"]))


class CashUpHistoryView(APIView):
    permission_classes = _perm("view")

    @extend_schema(responses=S.ListField(child=S.DictField()), operation_id="finance_cash_up_history")
    def get(self, request):
        return Response(cashup.history())


def _cash_rows(s):
    return [[r["time"], r["receipt"], r["pupil"], r["admission_number"], r["method"].replace("_", " "), r["amount"], r["cashier"]] for r in s["rows"]]


class CashUpPdfView(APIView):
    permission_classes = _perm("view")

    @extend_schema(parameters=[DATE_PARAM], responses=BIN, operation_id="finance_cash_up_pdf")
    def get(self, request):
        from apps.core.pdf import ugx
        d = _date(request); s = cashup.day_summary(d)
        school = School.objects.get(id=request.user.school_id)
        sub = f"{d:%A %d %B %Y} · expected cash {ugx(s['expected_cash'])}" + (f" · counted {ugx(s['closed']['counted_cash'])} · variance {ugx(s['closed']['variance'])}" if s["closed"] and s["closed"]["is_closed"] else " · day not yet closed")
        rows = [[r[0], r[1], r[2], r[4], ugx(r[5]), r[6]] for r in _cash_rows(s)]
        data = fr.table_pdf(school, "Daily cash-up", sub, ["Time", "Receipt", "Pupil", "Method", "Amount", "Cashier"], rows, [14, 28, 52, 24, 28, 38], right_cols=(4,),
                            total_row=["", "", "Total received", "", ugx(s["total_received"]), ""])
        return _file(data, f"cash-up-{d.isoformat()}.pdf", "application/pdf")


class CashUpXlsxView(APIView):
    permission_classes = _perm("view")

    @extend_schema(parameters=[DATE_PARAM], responses=BINX, operation_id="finance_cash_up_xlsx")
    def get(self, request):
        d = _date(request); s = cashup.day_summary(d)
        sub = [f"Date: {d:%A %d %B %Y}", f"Expected cash: {s['expected_cash']:,}"]
        if s["closed"] and s["closed"]["is_closed"]:
            sub.append(f"Counted: {s['closed']['counted_cash']:,}  Variance: {s['closed']['variance']:,}")
        data = fr.xlsx_bytes("Daily cash-up", ["Time", "Receipt", "Pupil", "Admission no.", "Method", "Amount (UGX)", "Cashier"], _cash_rows(s), money_cols=(5,),
                             total_row=["", "", "", "", "Total received", s["total_received"], ""], sub=sub)
        return _file(data, f"cash-up-{d.isoformat()}.xlsx", XLSX)


# ------------------------------------------------------------------ reports
TERM_PARAM = OpenApiParameter("term", str, required=True)
TERM_OPT = OpenApiParameter("term", str, required=False)


def _term(request, required=True):
    tid = request.query_params.get("term")
    if not tid:
        if required:
            raise S.ValidationError({"term": "Choose a term."})
        return None
    return get_object_or_404(Term.objects.select_related("academic_year"), id=tid)


COLS = ["class", "pupils", "fees_billed", "discounts", "brought_forward", "carried_out", "total_due", "collected", "balance", "rate"]
HEAD = ["Class", "Pupils", "Fees billed", "Discounts & waivers", "Brought forward", "Carried forward out", "Total due", "Collected", "Balance", "% collected"]


class CollectionsReportView(APIView):
    permission_classes = _perm("view")

    @extend_schema(parameters=[TERM_PARAM], responses=S.DictField(), operation_id="finance_collections")
    def get(self, request):
        return Response(fr.collections_by_class(_term(request)))


class CollectionsXlsxView(APIView):
    permission_classes = _perm("view")

    @extend_schema(parameters=[TERM_PARAM], responses=BINX, operation_id="finance_collections_xlsx")
    def get(self, request):
        rep = fr.collections_by_class(_term(request))
        rows = [[r[c] for c in COLS] for r in rep["rows"]]
        data = fr.xlsx_bytes("Collections by class", HEAD, rows, money_cols=tuple(range(2, 9)), total_row=[rep["total"][c] for c in COLS], sub=[f"Term: {rep['term']}"])
        return _file(data, "collections-by-class.xlsx", XLSX)


class CollectionsPdfView(APIView):
    permission_classes = _perm("view")

    @extend_schema(parameters=[TERM_PARAM], responses=BIN, operation_id="finance_collections_pdf")
    def get(self, request):
        from apps.core.pdf import ugx
        rep = fr.collections_by_class(_term(request))
        fmt = lambda r: [r["class"], r["pupils"], ugx(r["total_due"]), ugx(r["collected"]), ugx(r["balance"]), "" if r["rate"] is None else f"{r['rate']}%"]  # noqa: E731
        data = fr.table_pdf(School.objects.get(id=request.user.school_id), "Collections by class", rep["term"], ["Class", "Pupils", "Total due", "Collected", "Balance", "% collected"],
                            [fmt(r) for r in rep["rows"]], [40, 20, 36, 36, 36, 24], right_cols=(1, 2, 3, 4, 5), total_row=fmt(rep["total"]))
        return _file(data, "collections-by-class.pdf", "application/pdf")


class ArrearsReportView(APIView):
    permission_classes = _perm("view")

    @extend_schema(parameters=[TERM_OPT], responses=S.DictField(), operation_id="finance_arrears")
    def get(self, request):
        return Response(fr.arrears(_term(request, required=False)))


class ArrearsXlsxView(APIView):
    permission_classes = _perm("view")

    @extend_schema(parameters=[TERM_OPT], responses=BINX, operation_id="finance_arrears_xlsx")
    def get(self, request):
        rep = fr.arrears(_term(request, required=False))
        rows = [[r["class"], r["pupil"], r["admission_number"], r["parent_phone"], r["oldest_term"], r["terms_owing"], r["balance"]] for r in rep["rows"]]
        data = fr.xlsx_bytes("Fee arrears", ["Class", "Pupil", "Admission no.", "Parent phone", "Oldest unpaid term", "Terms owing", "Balance (UGX)"], rows, money_cols=(6,),
                             total_row=["", "", "", "", "", f"{rep['pupils']} pupils", rep["total"]])
        return _file(data, "fee-arrears.xlsx", XLSX)


class ArrearsPdfView(APIView):
    permission_classes = _perm("view")

    @extend_schema(parameters=[TERM_OPT], responses=BIN, operation_id="finance_arrears_pdf")
    def get(self, request):
        from apps.core.pdf import ugx
        rep = fr.arrears(_term(request, required=False))
        rows = [[r["class"], r["pupil"], r["parent_phone"], r["oldest_term"], ugx(r["balance"])] for r in rep["rows"]]
        data = fr.table_pdf(School.objects.get(id=request.user.school_id), "Fee arrears", f"{rep['pupils']} pupils owe UGX {rep['total']:,}", ["Class", "Pupil", "Parent phone", "Oldest unpaid", "Balance"],
                            rows, [24, 56, 32, 32, 34], right_cols=(4,))
        return _file(data, "fee-arrears.pdf", "application/pdf")


# ------------------------------------------------------------------ refunds
class RefundSerializer(S.ModelSerializer):
    pupil_name = S.CharField(source="pupil.full_name", read_only=True)
    admission_number = S.CharField(source="pupil.admission_number", read_only=True)
    status_label = S.CharField(source="get_status_display", read_only=True)
    requested_by_name = S.CharField(source="requested_by.username_or_phone", read_only=True, default="")

    class Meta:
        model = Refund
        fields = ["id", "pupil", "pupil_name", "admission_number", "payment", "amount_minor_units", "method", "reason", "status", "status_label",
                  "requested_by_name", "decided_at", "decision_note", "paid_at", "payout_reference", "created_at"]
        read_only_fields = ["id", "pupil", "status", "decided_at", "decision_note", "paid_at", "payout_reference", "created_at"]


class RefundDecisionSerializer(S.Serializer):
    approve = S.BooleanField()
    note = S.CharField(required=False, allow_blank=True, default="")


class RefundPaySerializer(S.Serializer):
    reference = S.CharField(required=False, allow_blank=True, default="")


class RefundViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, mixins.CreateModelMixin, viewsets.GenericViewSet):
    serializer_class = RefundSerializer
    filterset_fields = ["status", "pupil"]

    def get_queryset(self):
        return Refund.objects.select_related("pupil", "requested_by")

    def get_permissions(self):
        level = {"create": "create", "decide": "approve", "pay": "edit"}.get(self.action, "view")
        return [IsAuthenticatedWithSchool(), HasModulePermission.for_("fees", level)()]

    def create(self, request, *args, **kwargs):
        s = RefundSerializer(data=request.data); s.is_valid(raise_exception=True)
        d = s.validated_data
        payment = get_object_or_404(Payment, id=d["payment"].id)
        r = _wrap(lambda: rf.request_refund(actor=request.user, payment=payment, amount_minor_units=d["amount_minor_units"], method=d["method"], reason=d["reason"]))
        return Response(RefundSerializer(r).data, status=status.HTTP_201_CREATED)

    @extend_schema(request=RefundDecisionSerializer, responses=RefundSerializer)
    @action(detail=True, methods=["post"])
    def decide(self, request, pk=None):
        s = RefundDecisionSerializer(data=request.data); s.is_valid(raise_exception=True)
        r = _wrap(lambda: rf.decide(actor=request.user, refund=self.get_object(), approve=s.validated_data["approve"], note=s.validated_data["note"]))
        return Response(RefundSerializer(r).data)

    @extend_schema(request=RefundPaySerializer, responses=RefundSerializer)
    @action(detail=True, methods=["post"])
    def pay(self, request, pk=None):
        s = RefundPaySerializer(data=request.data); s.is_valid(raise_exception=True)
        r = _wrap(lambda: rf.mark_paid(actor=request.user, refund=self.get_object(), reference=s.validated_data["reference"]))
        return Response(RefundSerializer(r).data)


class RefundablePaymentsView(APIView):
    """A pupil's payments that still hold unspent money, for the refund form."""
    permission_classes = _perm("view")

    @extend_schema(parameters=[OpenApiParameter("pupil", str, required=True)], responses=S.ListField(child=S.DictField()), operation_id="finance_refundable_payments")
    def get(self, request):
        from apps.payments.services import unallocated_amount
        pupil = get_object_or_404(Pupil, id=request.query_params.get("pupil"))
        out = []
        for p in Payment.objects.filter(pupil=pupil, status=Payment.Status.CONFIRMED).select_related("receipt").order_by("-paid_at"):
            room = unallocated_amount(p)
            if room > 0:
                out.append({"id": str(p.id), "receipt": getattr(getattr(p, "receipt", None), "receipt_number", ""), "paid_at": p.paid_at.isoformat(), "method": p.method,
                            "amount": p.amount_minor_units, "refundable": room})
        return Response(out)


# ------------------------------------------------------------------ arrears brought forward
class CarryForwardView(APIView):
    def get_permissions(self):
        return [IsAuthenticatedWithSchool(), HasModulePermission.for_("fees", "approve" if self.request.method == "POST" else "view")()]

    @extend_schema(parameters=[TERM_PARAM], responses=S.ListField(child=S.DictField()), operation_id="finance_carry_forward_preview")
    def get(self, request):
        return Response(cf.preview(_term(request)))

    class In(S.Serializer):
        term = S.UUIDField()

    @extend_schema(request=In, responses=S.DictField(), operation_id="finance_carry_forward_apply")
    def post(self, request):
        s = self.In(data=request.data); s.is_valid(raise_exception=True)
        term = get_object_or_404(Term, id=s.validated_data["term"])
        return Response(_wrap(lambda: cf.apply(actor=request.user, to_term=term)))


class OpeningBalanceView(APIView):
    permission_classes = _perm("approve")

    class In(S.Serializer):
        pupil = S.UUIDField()
        term = S.UUIDField()
        amount = S.IntegerField(min_value=1)
        note = S.CharField(required=False, allow_blank=True, default="")

    @extend_schema(request=In, responses=S.DictField(), operation_id="finance_opening_balance")
    def post(self, request):
        s = self.In(data=request.data); s.is_valid(raise_exception=True)
        d = s.validated_data
        line = _wrap(lambda: cf.opening_balance(actor=request.user, pupil=get_object_or_404(Pupil, id=d["pupil"]), term=get_object_or_404(Term, id=d["term"]), amount=d["amount"], note=d["note"]))
        return Response({"line": str(line.id), "amount": line.amount_minor_units}, status=status.HTTP_201_CREATED)
