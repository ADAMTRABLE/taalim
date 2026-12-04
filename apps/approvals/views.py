from django.core.exceptions import PermissionDenied as DjangoPermissionDenied
from django.core.exceptions import ValidationError as DjangoValidationError
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema
from rest_framework import serializers as S
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.approvals import services as svc
from apps.approvals.models import ApprovalRequest
from apps.core.permissions import HasModulePermission, IsAuthenticatedWithSchool, IsPlatformSuperAdmin, role_has_permission
from apps.tenancy.models import School


def _wrap(fn):
    try:
        return fn()
    except DjangoValidationError as exc:
        raise ValidationError(exc.messages)
    except DjangoPermissionDenied as exc:
        raise PermissionDenied(str(exc))


def request_row(r: ApprovalRequest, detail=False) -> dict:
    step = r.chain[r.current_step] if r.status == "pending" and r.current_step < len(r.chain) else None
    out = {"id": str(r.id), "action": r.action_key, "summary": r.summary, "status": r.status, "requested_by": r.requested_by.username_or_phone,
           "requested_at": r.created_at, "step": r.current_step, "steps": len(r.chain), "waiting_for": step["roles"] if step else [],
           "error": r.error, "result": r.result, "finished_at": r.finished_at}
    if detail:
        out["chain"] = r.chain
        out["decisions"] = [{"step": d.step, "decision": d.decision, "by": d.decided_by.username_or_phone, "note": d.note,
                             "self_approved": d.self_approved, "at": d.created_at} for d in r.decisions.select_related("decided_by")]
    return out


class _Base(APIView):
    permission_classes = [IsAuthenticatedWithSchool]


class CatalogueView(_Base):
    permission_classes = [IsAuthenticatedWithSchool, HasModulePermission.for_("approvals", "view")]

    @extend_schema(responses={200: dict})
    def get(self, request):
        return Response(svc.catalogue(request.user.school_id))


class PolicySerializer(S.Serializer):
    chain = S.ListField(child=S.DictField())


class PolicyView(_Base):
    permission_classes = [IsAuthenticatedWithSchool, HasModulePermission.for_("approvals", "edit")]

    @extend_schema(request=PolicySerializer, responses={200: dict})
    def put(self, request, key):
        s = PolicySerializer(data=request.data)
        s.is_valid(raise_exception=True)
        try:
            _wrap(lambda: svc.set_policy(actor=request.user, key=key, chain=s.validated_data["chain"]))
        except KeyError:
            raise ValidationError("Unknown action.")
        return Response({"key": key, "chain": svc.effective_chain(key)})


class RequestListView(_Base):
    @extend_schema(operation_id="approvals_requests_list", responses={200: dict})
    def get(self, request):
        scope = request.query_params.get("scope", "mine")
        if scope == "to_approve":
            rows = svc.waiting_for(request.user)
        elif scope == "all":
            if not role_has_permission(request.user, "approvals", "view"):
                raise PermissionDenied("You cannot see everyone's requests.")
            rows = list(ApprovalRequest.objects.select_related("requested_by")[:200])
        else:
            rows = list(ApprovalRequest.objects.filter(requested_by=request.user).select_related("requested_by")[:100])
        return Response([request_row(r) for r in rows])


class RequestDetailView(_Base):
    @extend_schema(operation_id="approvals_request_detail", responses={200: dict})
    def get(self, request, pk):
        r = get_object_or_404(ApprovalRequest.objects.select_related("requested_by"), pk=pk)
        mine = r.requested_by_id == request.user.id
        pending_for_me = r.status == "pending" and r.current_step < len(r.chain) and svc._eligible(request.user, r.chain[r.current_step])
        if not (mine or pending_for_me or role_has_permission(request.user, "approvals", "view")):
            raise PermissionDenied("You cannot see this request.")
        return Response(request_row(r, detail=True))


class DecideSerializer(S.Serializer):
    decision = S.ChoiceField(choices=["approve", "reject"])
    note = S.CharField(required=False, allow_blank=True, default="")


class RequestDecideView(_Base):
    @extend_schema(request=DecideSerializer, responses={200: dict})
    def post(self, request, pk):
        s = DecideSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        r = get_object_or_404(ApprovalRequest.objects.select_related("requested_by"), pk=pk)
        _wrap(lambda: svc.decide(actor=request.user, req=r, approve=s.validated_data["decision"] == "approve", note=s.validated_data["note"]))
        r.refresh_from_db()
        return Response(request_row(r, detail=True))


class RequestCancelView(_Base):
    @extend_schema(request=None, responses={200: dict})
    def post(self, request, pk):
        r = get_object_or_404(ApprovalRequest.objects.select_related("requested_by"), pk=pk)
        _wrap(lambda: svc.cancel(actor=request.user, req=r))
        return Response(request_row(r))


# ---------- platform administrator ----------

class SwitchSerializer(S.Serializer):
    action = S.CharField()
    enabled = S.BooleanField()
    reason = S.CharField()


class SchoolSwitchesView(APIView):
    permission_classes = [IsPlatformSuperAdmin]

    @extend_schema(responses={200: dict})
    def get(self, request, school_id):
        get_object_or_404(School, pk=school_id)
        return Response(svc.switches_for_school(school_id))

    @extend_schema(request=SwitchSerializer, responses={200: dict})
    def put(self, request, school_id):
        get_object_or_404(School, pk=school_id)
        s = SwitchSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        d = s.validated_data
        try:
            _wrap(lambda: svc.set_switch(actor=request.user, school_id=school_id, key=d["action"], enabled=d["enabled"], reason=d["reason"]))
        except KeyError:
            raise ValidationError("Unknown action.")
        return Response(svc.switches_for_school(school_id))
