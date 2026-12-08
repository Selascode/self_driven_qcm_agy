"""Routage d'URL racine du projet."""

from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path("admin/", admin.site.urls),
    path("", include("qcm.urls")),
]
