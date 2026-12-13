from django.urls import path

from apps.parent_portal import views

urlpatterns = [
    path("children/", views.ChildrenListView.as_view(), name="parent-children"),
    path("children/<uuid:pupil_id>/", views.ChildDetailView.as_view(), name="parent-child-detail"),
    path("children/<uuid:pupil_id>/pay/", views.ChildPayView.as_view(), name="parent-child-pay"),
    path("children/<uuid:pupil_id>/homework/", views.ChildHomeworkView.as_view(), name="parent-child-homework"),
    path("children/<uuid:pupil_id>/receipts/<uuid:payment_id>/pdf/", views.ChildReceiptPdfView.as_view(), name="parent-child-receipt-pdf"),
    path("children/<uuid:pupil_id>/report-cards/<uuid:term_id>/pdf/", views.ChildReportCardPdfView.as_view(), name="parent-child-report-card-pdf"),
    path("children/<uuid:pupil_id>/emergency/", views.ChildEmergencyView.as_view(), name="parent-child-emergency"),
    path("children/<uuid:pupil_id>/statement/pdf/", views.ChildStatementPdfView.as_view(), name="parent-child-statement-pdf"),
    path("children/<uuid:pupil_id>/feedback/", views.ChildFeedbackView.as_view(), name="parent-child-feedback"),
    path("me/", views.ParentMeView.as_view(), name="parent-me"),
    path("me/phone-change/", views.ParentPhoneChangeView.as_view(), name="parent-phone-change"),
    path("forgot-password/", views.ForgotPasswordView.as_view(), name="parent-forgot-password"),
    path("notices/", views.NoticesView.as_view(), name="parent-notices"),
    path("change-password/", views.ChangePasswordView.as_view(), name="parent-change-password"),
]
