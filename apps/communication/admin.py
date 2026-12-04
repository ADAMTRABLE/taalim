from django.contrib import admin

from apps.communication.models import Announcement, Homework, Message, MessageRecipient


class MessageRecipientInline(admin.TabularInline):
    model = MessageRecipient
    extra = 0
    readonly_fields = ("guardian", "staff", "delivery_status", "provider_message_id")


@admin.register(Message)
class MessageAdmin(admin.ModelAdmin):
    list_display = ("channel", "audience_type", "trigger_type", "sent_at")
    list_filter = ("channel", "audience_type", "trigger_type")
    inlines = [MessageRecipientInline]


@admin.register(Announcement)
class AnnouncementAdmin(admin.ModelAdmin):
    list_display = ("title", "audience_scope", "class_level", "publish_date")
    list_filter = ("audience_scope",)


@admin.register(Homework)
class HomeworkAdmin(admin.ModelAdmin):
    list_display = ("title", "subject", "class_level", "stream", "due_date")
