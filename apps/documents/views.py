from rest_framework import viewsets

from apps.core.audit import log_change

from apps.core.permissions import HasModulePermission, IsAuthenticatedWithSchool
from apps.documents.models import Document
from apps.documents.serializers import DocumentSerializer


class DocumentViewSet(viewsets.ModelViewSet):
    module = "documents"
    serializer_class = DocumentSerializer

    def get_queryset(self):
        qs = Document.objects.order_by("-created_at")
        owner_type = self.request.query_params.get("owner_type")
        owner_id = self.request.query_params.get("owner_id")
        if owner_type:
            qs = qs.filter(owner_type=owner_type)
        if owner_id:
            qs = qs.filter(owner_id=owner_id)
        return qs

    def get_permissions(self):
        action_map = {
            "list": "view", "retrieve": "view", "create": "create",
            "update": "edit", "partial_update": "edit", "destroy": "delete",
        }
        module_action = action_map.get(self.action, "edit")
        return [IsAuthenticatedWithSchool(), HasModulePermission.for_(self.module, module_action)()]

    def perform_create(self, serializer):
        staff_profile = getattr(self.request.user, "staff_profile", None)
        doc = serializer.save(school_id=self.request.user.school_id, uploaded_by=staff_profile, created_by=self.request.user)
        log_change(
            actor=self.request.user, action="create", table_name="document", record_id=str(doc.id),
            new_value={"owner_type": doc.owner_type, "owner_id": str(doc.owner_id), "document_type": doc.document_type},
            school_id=doc.school_id,
        )

    def perform_update(self, serializer):
        doc = serializer.save()
        log_change(
            actor=self.request.user, action="update", table_name="document", record_id=str(doc.id),
            new_value={"document_type": doc.document_type}, school_id=doc.school_id,
        )

    def perform_destroy(self, instance):
        log_change(
            actor=self.request.user, action="delete", table_name="document", record_id=str(instance.id),
            previous_value={"owner_type": instance.owner_type, "owner_id": str(instance.owner_id)},
            school_id=instance.school_id,
        )
        instance.delete()
