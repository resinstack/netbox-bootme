from django.urls import path

from . import views

urlpatterns = [
    path("lookup/", views.LookupView.as_view(), name="lookup"),
]
