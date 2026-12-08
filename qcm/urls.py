"""Routage d'URL de l'application `qcm`."""

from django.urls import path

from qcm import views

urlpatterns = [
    path("", views.accueil, name="accueil"),
    path("rejoindre/", views.rejoindre, name="rejoindre"),
    path("accounts/login/", views.LoginProfesseurView.as_view(), name="login"),
    path("accounts/logout/", views.LogoutProfesseurView.as_view(), name="logout"),
    path("prof/", views.espace_professeur, name="espace_professeur"),
]
