from django.urls import path

from apps.approvals import views as v

urlpatterns = [
    path("catalogue/", v.CatalogueView.as_view()),
    path("policies/<str:key>/", v.PolicyView.as_view()),
    path("requests/", v.RequestListView.as_view()),
    path("requests/<uuid:pk>/", v.RequestDetailView.as_view()),
    path("requests/<uuid:pk>/decide/", v.RequestDecideView.as_view()),
    path("requests/<uuid:pk>/cancel/", v.RequestCancelView.as_view()),
]
