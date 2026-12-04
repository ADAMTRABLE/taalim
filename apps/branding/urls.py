from django.urls import path

from apps.branding import views

urlpatterns = [
    path("", views.BrandingView.as_view(), name="branding"),
    path("preview/<str:document>/", views.BrandingPreviewView.as_view(), name="branding-preview"),
    path("<str:kind>/", views.BrandingImageView.as_view(), name="branding-image"),
]
