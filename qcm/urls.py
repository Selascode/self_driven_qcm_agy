"""Routage d'URL de l'application `qcm`."""

from django.urls import path

from qcm import views

urlpatterns = [
    path("", views.accueil, name="accueil"),
    path("rejoindre/", views.rejoindre, name="rejoindre"),
    path("seance/<str:code_session>/", views.seance_eleve, name="seance_eleve"),
    path(
        "api/seance/<str:code_session>/etat/",
        views.etat_seance_eleve,
        name="etat_seance_eleve",
    ),
    path(
        "api/seance/<str:code_session>/repondre/",
        views.repondre_seance_eleve,
        name="repondre_seance_eleve",
    ),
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
    path("prof/banques/", views.liste_banques, name="liste_banques"),
    path("prof/banques/nouvelle/", views.creer_banque, name="creer_banque"),
    path("prof/banques/<int:pk>/", views.detail_banque, name="detail_banque"),
    path("prof/banques/<int:pk>/modifier/", views.modifier_banque, name="modifier_banque"),
    path("prof/banques/<int:pk>/supprimer/", views.supprimer_banque, name="supprimer_banque"),
    path(
        "prof/banques/<int:pk>/questions/ajouter/",
        views.creer_question,
        name="creer_question",
    ),
    path(
        "prof/banques/<int:pk>/questions/<int:question_pk>/modifier/",
        views.modifier_question,
        name="modifier_question",
    ),
    path(
        "prof/banques/<int:pk>/questions/<int:question_pk>/supprimer/",
        views.supprimer_question,
        name="supprimer_question",
    ),
    path(
        "prof/banques/<int:pk>/questions/import/",
        views.importer_questions_vue,
        name="importer_questions",
    ),
    path("prof/quiz/", views.liste_quiz, name="liste_quiz"),
    path("prof/quiz/nouveau/", views.creer_quiz, name="creer_quiz"),
    path("prof/quiz/<int:pk>/", views.detail_quiz, name="detail_quiz"),
    path("prof/quiz/<int:pk>/modifier/", views.modifier_quiz, name="modifier_quiz"),
    path("prof/quiz/<int:pk>/supprimer/", views.supprimer_quiz, name="supprimer_quiz"),
    path("prof/quiz/<int:pk>/composer/", views.composer_quiz, name="composer_quiz"),
    path(
        "prof/seance/<str:code_session>/",
        views.pilotage_seance,
        name="pilotage_seance",
    ),
    path(
        "prof/seances/nouvelle/",
        views.creer_seance_vue,
        name="creer_seance",
    ),
    path(
        "prof/seance/<str:code_session>/participants/",
        views.participants_seance,
        name="participants_seance",
    ),
    path(
        "prof/seance/<str:code_session>/participants/etat/",
        views.etat_participants_seance,
        name="etat_participants_seance",
    ),
    path(
        "prof/seance/<str:code_session>/tableau/",
        views.tableau_seance,
        name="tableau_seance",
    ),
    path(
        "prof/seance/<str:code_session>/tableau/etat/",
        views.etat_tableau_seance,
        name="etat_tableau_seance",
    ),
    path(
        "prof/seance/<str:code_session>/qr.png",
        views.qr_seance,
        name="qr_seance",
    ),
    path(
        "prof/seance/<str:code_session>/resultats/",
        views.resultats_vue,
        name="resultats_seance",
    ),
    path(
        "prof/seance/<str:code_session>/resultats/export.csv",
        views.export_resultats_csv,
        name="export_resultats_csv",
    ),
    path(
        "prof/seance/<str:code_session>/feuille/",
        views.feuille_reponse,
        name="feuille_reponse",
    ),
    path(
        "prof/seance/<str:code_session>/papier/",
        views.saisie_papier,
        name="saisie_papier",
    ),
    path(
        "prof/seance/<str:code_session>/participants/<int:participant_pk>/reinitialiser/",
        views.reinitialiser_participant,
        name="reinitialiser_participant",
    ),
    path(
        "prof/seance/<str:code_session>/<str:action>/",
        views.action_seance,
        name="action_seance",
    ),
]
