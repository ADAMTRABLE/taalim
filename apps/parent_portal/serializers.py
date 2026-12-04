from rest_framework import serializers


class ChildSummarySerializer(serializers.Serializer):
    id = serializers.UUIDField()
    full_name = serializers.CharField()
    admission_number = serializers.CharField()
    status = serializers.CharField()
    class_name = serializers.CharField()
    relationship = serializers.CharField()
    can_pay = serializers.BooleanField()
    outstanding_balance = serializers.IntegerField()


class AttendanceDaySerializer(serializers.Serializer):
    date = serializers.DateField()
    status = serializers.CharField()
    reason = serializers.CharField(allow_blank=True)


class AttendanceCountsSerializer(serializers.Serializer):
    present = serializers.IntegerField()
    absent = serializers.IntegerField()
    late = serializers.IntegerField()
    excused = serializers.IntegerField()


class AttendanceBlockSerializer(serializers.Serializer):
    term_name = serializers.CharField(allow_blank=True)
    counts = AttendanceCountsSerializer()
    days_marked = serializers.IntegerField()
    percent_present = serializers.FloatField(allow_null=True)
    recent = AttendanceDaySerializer(many=True)


class InvoiceLineViewSerializer(serializers.Serializer):
    description = serializers.CharField()
    amount = serializers.IntegerField()
    line_type = serializers.CharField()


class InvoiceViewSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    term_name = serializers.CharField()
    total = serializers.IntegerField()
    paid = serializers.IntegerField()
    balance = serializers.IntegerField()
    status = serializers.CharField()
    lines = InvoiceLineViewSerializer(many=True)


class PaymentViewSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    amount = serializers.IntegerField()
    method = serializers.CharField()
    status = serializers.CharField()
    paid_at = serializers.DateTimeField(allow_null=True)
    created_at = serializers.DateTimeField()
    receipt_number = serializers.CharField(allow_blank=True)


class FeesBlockSerializer(serializers.Serializer):
    balance = serializers.IntegerField()
    credit = serializers.IntegerField()
    invoices = InvoiceViewSerializer(many=True)
    payments = PaymentViewSerializer(many=True)


class ResultRowSerializer(serializers.Serializer):
    subject = serializers.CharField()
    final_score = serializers.FloatField(allow_null=True)
    grade = serializers.CharField(allow_blank=True)
    class_position = serializers.IntegerField(allow_null=True)


class TermResultsSerializer(serializers.Serializer):
    term_id = serializers.UUIDField()
    term_name = serializers.CharField()
    attendance_percent = serializers.FloatField(allow_null=True)
    class_teacher_comment = serializers.CharField(allow_blank=True)
    head_teacher_comment = serializers.CharField(allow_blank=True)
    conduct = serializers.CharField(allow_blank=True)
    next_term_begins = serializers.DateField(allow_null=True)
    promotion_decision = serializers.CharField(allow_blank=True)
    promotion_reason = serializers.CharField(allow_blank=True)
    subjects = ResultRowSerializer(many=True)


class TimetableEntrySerializer(serializers.Serializer):
    day = serializers.IntegerField()
    period = serializers.IntegerField()
    start = serializers.CharField()
    end = serializers.CharField()
    subject = serializers.CharField()
    teacher = serializers.CharField()
    room = serializers.CharField(allow_blank=True)


class ChildDetailSerializer(ChildSummarySerializer):
    attendance = AttendanceBlockSerializer()
    fees = FeesBlockSerializer()
    results = TermResultsSerializer(many=True)
    timetable = TimetableEntrySerializer(many=True)
    emergency = serializers.DictField(child=serializers.CharField(allow_blank=True))


class PayRequestSerializer(serializers.Serializer):
    amount = serializers.IntegerField(min_value=1, help_text="Whole Uganda shillings")


class PayResponseSerializer(serializers.Serializer):
    payment_id = serializers.UUIDField()
    status = serializers.CharField()
    amount = serializers.IntegerField()
    checkout_url = serializers.CharField(allow_null=True, help_text="Null until the mobile-money provider is connected")


class ChangePasswordSerializer(serializers.Serializer):
    current_password = serializers.CharField(write_only=True)
    new_password = serializers.CharField(write_only=True)


class CreatePortalAccountSerializer(serializers.Serializer):
    password = serializers.CharField(required=False, allow_blank=True, write_only=True)


class PortalAccountCreatedSerializer(serializers.Serializer):
    username = serializers.CharField()
    password = serializers.CharField(help_text="Shown once. Hand it to the guardian; it is not stored readably.")


class NoticeSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    title = serializers.CharField()
    body = serializers.CharField()
    publish_date = serializers.DateField()
    audience = serializers.CharField(help_text='"Whole school" or the class name')


class HomeworkItemSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    subject = serializers.CharField()
    title = serializers.CharField()
    description = serializers.CharField(allow_blank=True)
    due_date = serializers.DateField()


class ForgotPasswordSerializer(serializers.Serializer):
    school = serializers.CharField(max_length=64)
    phone = serializers.CharField(max_length=32)


class ParentMeSerializer(serializers.Serializer):
    full_name = serializers.CharField(read_only=True)
    phone = serializers.CharField(read_only=True)
    email = serializers.CharField(read_only=True, allow_blank=True)
    must_change_password = serializers.BooleanField(read_only=True)
    pending_phone_change = serializers.CharField(read_only=True, allow_blank=True)


class ParentEmailSerializer(serializers.Serializer):
    email = serializers.CharField(allow_blank=True, max_length=254)


class PhoneChangeSerializer(serializers.Serializer):
    new_phone = serializers.CharField(max_length=32)


class EmergencySerializer(serializers.Serializer):
    emergency_name = serializers.CharField(max_length=120, required=False, allow_blank=True)
    emergency_phone = serializers.CharField(max_length=32, required=False, allow_blank=True)
    emergency_relationship = serializers.CharField(max_length=60, required=False, allow_blank=True)
    emergency2_name = serializers.CharField(max_length=120, required=False, allow_blank=True)
    emergency2_phone = serializers.CharField(max_length=32, required=False, allow_blank=True)
    emergency2_relationship = serializers.CharField(max_length=60, required=False, allow_blank=True)
