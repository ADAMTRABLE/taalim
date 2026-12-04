from django.http import HttpResponse
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework.parsers import MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.assessments.pdf import sample_report_card
from apps.branding import services
from apps.branding.images import MAX_UPLOAD_BYTES
from apps.branding.models import SchoolBranding
from apps.branding.serializers import BrandingSerializer, BrandingUpdateSerializer, ImageUploadSerializer
from apps.core.permissions import IsSchoolAdmin
from apps.payments.pdf import sample_receipt
from apps.tenancy.models import School

KINDS = ("logo", "letterhead")


def _present(request) -> dict:
    row = SchoolBranding.objects.filter(school_id=request.user.school_id).first()
    r = services.resolve(request.user.school_id)
    return {
        "accent_color": r.accent_color, "receipt_footer_note": r.receipt_footer_note, "report_footer_note": r.report_footer_note,
        "receipt_signature_label": r.receipt_signature_label, "report_left_label": r.report_left_label, "report_right_label": r.report_right_label,
        "has_logo": bool(r.logo_data), "has_letterhead": bool(r.letterhead_data), "updated_at": row.updated_at if row else None,
    }


class BrandingView(APIView):
    """`GET/PATCH /branding/`: how this school's receipts and report cards look. School Admin only."""
    permission_classes = [IsSchoolAdmin]

    @extend_schema(responses=BrandingSerializer, operation_id="branding_get")
    def get(self, request):
        return Response(_present(request))

    @extend_schema(request=BrandingUpdateSerializer, responses=BrandingSerializer, operation_id="branding_update")
    def patch(self, request):
        s = BrandingUpdateSerializer(data=request.data); s.is_valid(raise_exception=True)
        services.update_settings(school_id=request.user.school_id, actor=request.user, data=s.validated_data)
        return Response(_present(request))


class BrandingImageView(APIView):
    """`GET` the stored image (for the preview), `POST` multipart `file` to replace it, `DELETE` to remove it."""
    permission_classes = [IsSchoolAdmin]
    parser_classes = [MultiPartParser]

    def _kind(self, kind):
        if kind not in KINDS:
            from rest_framework.exceptions import NotFound
            raise NotFound()
        return kind

    @extend_schema(responses={(200, "image/*"): OpenApiTypes.BINARY, 404: None}, operation_id="branding_image_get")
    def get(self, request, kind):
        kind = self._kind(kind)
        row = SchoolBranding.objects.filter(school_id=request.user.school_id).first()
        data = getattr(row, f"{kind}_data", None) if row else None
        if not data:
            from rest_framework.exceptions import NotFound
            raise NotFound("No image uploaded.")
        response = HttpResponse(bytes(data), content_type=getattr(row, f"{kind}_type"))
        response["Cache-Control"] = "private, no-store"
        response["X-Content-Type-Options"] = "nosniff"
        return response

    @extend_schema(request={"multipart/form-data": ImageUploadSerializer}, responses=BrandingSerializer, operation_id="branding_image_upload")
    def post(self, request, kind):
        kind = self._kind(kind)
        s = ImageUploadSerializer(data=request.data); s.is_valid(raise_exception=True)
        upload = s.validated_data["file"]
        services.set_image(school_id=request.user.school_id, actor=request.user, kind=kind, raw=upload.read(MAX_UPLOAD_BYTES + 1))
        return Response(_present(request))

    @extend_schema(request=None, responses=BrandingSerializer, operation_id="branding_image_delete")
    def delete(self, request, kind):
        kind = self._kind(kind)
        services.clear_image(school_id=request.user.school_id, actor=request.user, kind=kind)
        return Response(_present(request))


class BrandingPreviewView(APIView):
    """A SAMPLE receipt or report card (watermarked) using the school's current branding, so they can see it before real documents use it."""
    permission_classes = [IsSchoolAdmin]

    @extend_schema(responses={(200, "application/pdf"): OpenApiTypes.BINARY, 404: None}, operation_id="branding_preview")
    def get(self, request, document):
        if document not in ("receipt", "report-card"):
            from rest_framework.exceptions import NotFound
            raise NotFound()
        school = School.objects.get(id=request.user.school_id)
        data = sample_receipt(school) if document == "receipt" else sample_report_card(school)
        response = HttpResponse(data, content_type="application/pdf")
        response["Content-Disposition"] = f'inline; filename="sample-{document}.pdf"'
        response["Cache-Control"] = "private, no-store"
        return response
