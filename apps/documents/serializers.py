from rest_framework import serializers

from apps.documents.models import Document
from apps.pupils.models import Pupil
from apps.staff.models import Staff


class DocumentSerializer(serializers.ModelSerializer):
    owner_name = serializers.SerializerMethodField()

    class Meta:
        model = Document
        fields = ["id", "owner_type", "owner_id", "owner_name", "document_type", "file_url", "created_at"]
        read_only_fields = ["id", "owner_name", "created_at"]

    def get_owner_name(self, obj) -> str:
        cache = self.context.setdefault("_owner_names", {})
        key = (obj.owner_type, obj.owner_id)
        if key not in cache:
            if obj.owner_type == Document.OwnerType.PUPIL:
                p = Pupil.objects.filter(id=obj.owner_id).first()
                cache[key] = f"{p.full_name} ({p.admission_number})" if p else "Pupil no longer on record"
            elif obj.owner_type == Document.OwnerType.STAFF:
                s = Staff.objects.filter(id=obj.owner_id).first()
                cache[key] = s.full_name if s else "Staff member no longer on record"
            else:
                cache[key] = "The school"
        return cache[key]

    def validate_file_url(self, value):
        if not value.lower().startswith(("http://", "https://")):
            raise serializers.ValidationError("Enter a web address starting with http:// or https://.")
        return value

    def validate(self, attrs):
        # A document stays with the person it was filed for; to move one, delete and re-add it.
        if self.instance is not None:
            for field in ("owner_type", "owner_id"):
                if field in attrs and attrs[field] != getattr(self.instance, field):
                    raise serializers.ValidationError("A document cannot be moved to a different owner.")
            return attrs

        owner_type, owner_id = attrs["owner_type"], attrs["owner_id"]
        school_id = self.context["request"].user.school_id
        if owner_type == Document.OwnerType.PUPIL:
            exists = Pupil.objects.filter(id=owner_id).exists()
        elif owner_type == Document.OwnerType.STAFF:
            exists = Staff.objects.filter(id=owner_id).exists()
        else:
            exists = str(owner_id) == str(school_id)
        if not exists:
            raise serializers.ValidationError("That pupil, staff member or school was not found in this school.")
        return attrs
