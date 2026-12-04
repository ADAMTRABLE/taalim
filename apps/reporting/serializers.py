"""
Response shapes for the reporting endpoints. These exist for the OpenAPI
schema (so the React client gets real types) — the selectors still return
plain dicts and the views return them as-is.
"""
from rest_framework import serializers

_score = dict(max_digits=8, decimal_places=2, allow_null=True)


class ClassResultRowSerializer(serializers.Serializer):
    pupil = serializers.CharField()
    pupil_id = serializers.UUIDField()
    subject = serializers.CharField()
    final_score = serializers.DecimalField(**_score)
    grade_label = serializers.CharField()
    class_position = serializers.IntegerField(allow_null=True)
    is_locked = serializers.BooleanField()


class SubjectPerformanceSerializer(serializers.Serializer):
    subject = serializers.CharField()
    term = serializers.CharField()
    pupil_count = serializers.IntegerField()
    average_score = serializers.DecimalField(**_score)
    highest_score = serializers.DecimalField(**_score)
    lowest_score = serializers.DecimalField(**_score)
    pass_rate_percent = serializers.FloatField(allow_null=True)


class PupilPerformanceRowSerializer(serializers.Serializer):
    term = serializers.CharField()
    academic_year = serializers.CharField()
    subject = serializers.CharField()
    final_score = serializers.DecimalField(**_score)
    grade_label = serializers.CharField()
    class_position = serializers.IntegerField(allow_null=True)


class DailyAttendanceRecordSerializer(serializers.Serializer):
    pupil = serializers.CharField()
    pupil_id = serializers.UUIDField()
    status = serializers.CharField()


class DailyAttendanceSerializer(serializers.Serializer):
    date = serializers.DateField()
    counts = serializers.DictField(child=serializers.IntegerField(), help_text="status -> number of pupils")
    records = DailyAttendanceRecordSerializer(many=True)


class AttendanceSummaryRowSerializer(serializers.Serializer):
    pupil = serializers.CharField()
    pupil_id = serializers.UUIDField()
    days_recorded = serializers.IntegerField()
    days_present = serializers.IntegerField()
    attendance_percent = serializers.FloatField(allow_null=True)


class FeeCollectionSerializer(serializers.Serializer):
    term = serializers.CharField()
    total_invoiced_minor_units = serializers.IntegerField()
    total_collected_minor_units = serializers.IntegerField()
    collection_rate_percent = serializers.FloatField(allow_null=True)
    invoice_count = serializers.IntegerField()


class OutstandingFeeRowSerializer(serializers.Serializer):
    pupil = serializers.CharField()
    pupil_id = serializers.UUIDField()
    outstanding_minor_units = serializers.IntegerField()


class PaymentHistoryRowSerializer(serializers.Serializer):
    amount_minor_units = serializers.IntegerField()
    method = serializers.CharField()
    status = serializers.CharField()
    paid_at = serializers.DateTimeField(allow_null=True)
    receipt_number = serializers.CharField(allow_null=True)


class DailyCollectionsSerializer(serializers.Serializer):
    date = serializers.DateField()
    total_collected_minor_units = serializers.IntegerField()
    payment_count = serializers.IntegerField()


class PaymentMethodRowSerializer(serializers.Serializer):
    method = serializers.CharField()
    total = serializers.IntegerField()
    count = serializers.IntegerField()


class PupilRegisterRowSerializer(serializers.Serializer):
    pupil = serializers.CharField()
    pupil_id = serializers.UUIDField()
    admission_number = serializers.CharField()
    class_level = serializers.CharField(allow_null=True)
    stream = serializers.CharField(allow_null=True)
    label = serializers.CharField()


class StaffRegisterRowSerializer(serializers.Serializer):
    staff = serializers.CharField()
    staff_number = serializers.CharField()
    job_title = serializers.CharField(allow_blank=True)
    employment_status = serializers.CharField()
    role = serializers.CharField()


class TransferRowSerializer(serializers.Serializer):
    pupil = serializers.CharField()
    transfer_type = serializers.CharField()
    transfer_date = serializers.DateField()
    destination_school_name = serializers.CharField(allow_blank=True)
    reason = serializers.CharField(allow_blank=True)


class AdmissionRowSerializer(serializers.Serializer):
    prospective_pupil_name = serializers.CharField()
    status = serializers.CharField()
    desired_class_level = serializers.CharField(allow_null=True)
    decision_date = serializers.DateField(allow_null=True)
