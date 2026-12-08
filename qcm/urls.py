"""Routage d'URL de l'application `qcm`."""

from django.urls import path

from qcm import views

urlpatterns = [
    path("", views.accueil, name="accueil"),
    path("rejoindre/", views.rejoindre, name="rejoindre"),
    path("accounts/login/", views.LoginProfesseurView.as_view(), name="login"),
    path("accounts/logout/", views.LogoutProfesseurView.as_view(), name="logout"),
    path("prof/", views.espace_professeur, name="espace_professeur"),
    path("prof/groupes/", views.liste_groupes, name="liste_groupes"),
    path("prof/groupes/nouveau/", views.creer_groupe, name="creer_groupe"),
    path("prof/groupes/<int:pk>/", views.detail_groupe, name="detail_groupe"),
    path("prof/groupes/<int:pk>/modifier/", views.modifier_groupe, name="modifier_groupe"),
    path("prof/groupes/<int:pk>/supprimer/", views.supprimer_groupe, name="supprimer_groupe"),
    path("prof/groupes/<int:pk>/eleves/ajouter/", views.ajouter_eleve, name="ajouter_eleve"),
    path(
        "prof/groupes/<int:pk>/eleves/import/",
        views.importer_eleves,
        name="importer_eleves",
    ),
    path(
        "prof/groupes/<int:pk>/eleves/<int:student_pk>/modifier/",
        views.modifier_eleve,
        name="modifier_eleve",
    ),
    path(
        "prof/groupes/<int:pk>/eleves/<int:student_pk>/supprimer/",
        views.supprimer_eleve,
        name="supprimer_eleve",
    ),
]
