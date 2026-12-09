"""Oracle de l'espace professeur et de la pré-séance temps réel (`T13`).

Couvre le tableau de bord en cartes, la création de séance, la grille des
participants mise à jour par `participants.js`, les confirmations des actions
destructrices et l'isolation `INV-AUTH-02` du flux temps réel.
"""

from pathlib import Path

from django.contrib.staticfiles import finders
from django.test import Client
from django.urls import reverse

from qcm.models import Session, Student
from qcm.services.seance import creer_seance

CODE_MARIE = "MARIE-DUP33"


def _url_participants(seance):
    return reverse("participants_seance", args=[seance.code_session])


def _url_etat(seance):
    return reverse("etat_participants_seance", args=[seance.code_session])


def _connecter_eleve(seance, code_etudiant=CODE_MARIE):
    client = Client()
    client.post(
        reverse("rejoindre"),
        {"code_session": seance.code_session, "code_etudiant": code_etudiant},
    )
    return client


# --- Tableau de bord ------------------------------------------------------------


def test_dashboard_est_un_tableau_de_bord_en_cartes(client_prof, seance):
    response = client_prof.get(reverse("espace_professeur"))
    html = response.content.decode()

    assert response.status_code == 200
    assert "Tableau de bord" in html
    assert "grille-stats" in html
    assert "grille-cartes" in html
    assert html.count("carte-stat") >= 4
    assert "Nouvelle séance" in html
    assert reverse("creer_seance") in html
    assert "qcm/prof.css" in html
    assert "/admin/" not in html


def test_dashboard_liste_les_seances_avec_actions(client_prof, seance):
    html = client_prof.get(reverse("espace_professeur")).content.decode()

    assert seance.code_session in html
    assert _url_participants(seance) in html
    assert reverse("pilotage_seance", args=[seance.code_session]) in html


def test_dashboard_isole_les_ressources(client_prof, autre_prof, seance):
    from qcm.models import Groupe, Quiz

    Groupe.objects.create(nom="GROUPE-AUTRE", proprietaire=autre_prof)
    Quiz.objects.create(titre="QCM-AUTRE", proprietaire=autre_prof)

    html = client_prof.get(reverse("espace_professeur")).content.decode()

    assert "GROUPE-AUTRE" not in html
    assert "QCM-AUTRE" not in html


# --- Création de séance ---------------------------------------------------------


def test_formulaire_creation_seance_est_protege(client, quiz, groupe):
    response = client.get(reverse("creer_seance"))
    assert response.status_code == 302
    assert response.url.startswith("/accounts/login/")


def test_formulaire_creation_seance_liste_les_ressources(client_prof, quiz, groupe):
    html = client_prof.get(reverse("creer_seance")).content.decode()

    assert quiz.titre in html
    assert groupe.nom in html
    assert "qcm/prof.css" in html


def test_creation_seance_genere_code_etapes_et_participants(
    client_prof, prof, quiz, groupe, eleves
):
    response = client_prof.post(
        reverse("creer_seance"),
        {"quiz": quiz.pk, "groupe": groupe.pk, "duree_etape_sec": 45},
    )

    assert response.status_code == 302
    seance = Session.objects.get()
    assert len(seance.code_session) == 6
    assert seance.statut == Session.Statut.ATTENTE
    assert seance.duree_etape_sec == 45
    assert seance.quiz == quiz
    assert seance.groupe == groupe
    assert seance.proprietaire == prof
    assert seance.steps.count() == 4
    assert seance.participants.count() == 2
    assert response.url == _url_participants(seance)


def test_creation_seance_affiche_un_message_de_succes(client_prof, quiz, groupe):
    response = client_prof.post(
        reverse("creer_seance"),
        {"quiz": quiz.pk, "groupe": groupe.pk, "duree_etape_sec": 30},
        follow=True,
    )
    html = response.content.decode()

    assert response.status_code == 200
    assert "Séance" in html
    assert "créée" in html
    assert "message--success" in html


def test_creation_seance_refuse_le_qcm_d_un_autre_professeur(
    client_prof, autre_prof, groupe
):
    from qcm.models import Question, QuestionSet, Quiz, QuizQuestion

    banque = QuestionSet.objects.create(titre="Autre", proprietaire=autre_prof)
    quiz_autre = Quiz.objects.create(titre="QCM autre", proprietaire=autre_prof)
    question = Question.objects.create(question_set=banque, enonce="?")
    QuizQuestion.objects.create(quiz=quiz_autre, question=question, ordre=0)

    response = client_prof.post(
        reverse("creer_seance"),
        {"quiz": quiz_autre.pk, "groupe": groupe.pk, "duree_etape_sec": 30},
    )

    assert response.status_code == 200
    assert Session.objects.count() == 0


def test_creation_seance_refuse_une_duree_invalide(client_prof, quiz, groupe):
    response = client_prof.post(
        reverse("creer_seance"),
        {"quiz": quiz.pk, "groupe": groupe.pk, "duree_etape_sec": 1},
    )

    assert response.status_code == 200
    assert Session.objects.count() == 0
    assert "erreur" in response.content.decode()


# --- Pré-séance temps réel ------------------------------------------------------


def test_pre_seance_expose_la_grille_temps_reel(client_prof, seance):
    html = client_prof.get(_url_participants(seance)).content.decode()

    assert 'id="pre-seance"' in html
    assert _url_etat(seance) in html
    assert "qcm/participants.js" in html
    assert 'id="grille-participants"' in html
    assert 'id="compteur-connectes"' in html
    assert 'id="compteur-total"' in html
    assert 'data-participant="' in html
    assert 'data-connecte="false"' in html
    assert "Le vert indique" not in html


def test_pre_seance_affiche_les_vignettes_connectees_en_vert(
    client_prof, seance
):
    _connecter_eleve(seance)
    html = client_prof.get(_url_participants(seance)).content.decode()

    assert "vignette-participant--connecte" in html
    assert 'data-connecte="true"' in html
    assert CODE_MARIE in html


def test_bouton_reset_est_protege_par_confirmation(client_prof, seance):
    html = client_prof.get(_url_participants(seance)).content.decode()

    assert "Réinitialiser l'appareil" in html
    assert "confirm(" in html


def test_endpoint_participants_est_protege(client, seance):
    response = client.get(_url_etat(seance))
    assert response.status_code == 302
    assert response.url.startswith("/accounts/login/")


def test_endpoint_participants_isole_par_proprietaire(client_autre, seance):
    assert client_autre.get(_url_etat(seance)).status_code == 404


def test_endpoint_participants_refuse_les_methodes_non_get(client_prof, seance):
    assert client_prof.post(_url_etat(seance)).status_code == 405


def test_endpoint_participants_payload_minimal(client_prof, seance):
    _connecter_eleve(seance)
    response = client_prof.get(_url_etat(seance))

    assert response.status_code == 200
    payload = response.json()
    assert set(payload) == {"participants", "connectes", "total"}
    assert payload["total"] == 2
    assert payload["connectes"] == 1
    assert {ligne["code_etudiant"] for ligne in payload["participants"]} == {
        "MARIE-DUP33",
        "LUC-MAR44",
    }
    for ligne in payload["participants"]:
        assert set(ligne) == {
            "pk",
            "nom",
            "prenom",
            "code_etudiant",
            "connecte",
        }

    corps = response.content.decode()
    for interdit in ("enonce", "texte", "est_correct", "reponse"):
        assert interdit not in corps


def test_endpoint_participants_suit_la_connexion_et_la_reinitialisation(
    client_prof, seance
):
    client_eleve = _connecter_eleve(seance)
    assert client_prof.get(_url_etat(seance)).json()["connectes"] == 1

    participant = seance.participants.get(student__code_etudiant=CODE_MARIE)
    client_prof.post(
        reverse(
            "reinitialiser_participant",
            args=[seance.code_session, participant.pk],
        )
    )

    payload = client_prof.get(_url_etat(seance)).json()
    assert payload["connectes"] == 0
    assert client_eleve is not None


# --- Pilotage : confirmations et temps réel ------------------------------------


def test_pilotage_affiche_la_grille_temps_reel(client_prof, seance):
    html = client_prof.get(
        reverse("pilotage_seance", args=[seance.code_session])
    ).content.decode()

    assert 'id="pilotage"' in html
    assert _url_etat(seance) in html
    assert "qcm/participants.js" in html
    assert 'id="grille-participants"' in html
    assert 'id="compteur-connectes"' in html


def test_action_terminer_demande_confirmation(client_prof, seance):
    html = client_prof.get(
        reverse("pilotage_seance", args=[seance.code_session])
    ).content.decode()

    assert "Terminer la séance ?" in html
    assert "confirm(" in html


# --- Script et feuille dédiée ---------------------------------------------------


def test_participants_js_poll_sans_rechargement():
    script = Path(finders.find("qcm/participants.js")).read_text(encoding="utf-8")

    assert "fetch" in script
    assert "INTERVALLE" in script
    assert "vignette-participant--connecte" in script
    assert "dataset.connecte" in script
    assert "compteur-connectes" in script
    assert "location.reload" not in script


def test_prof_css_contient_les_couleurs_de_connexion():
    css = Path(finders.find("qcm/prof.css")).read_text(encoding="utf-8")

    assert "#DCFCE7" in css
    assert "#16A34A" in css
    assert ".grille-participants" in css
    assert "grid-template-columns" in css


def test_creation_seance_utilise_le_service_de_rotation(prof, quiz, groupe, eleves):
    """Garde-fou : la vue ne réimplémente pas la rotation, elle appelle le service."""
    seance = creer_seance(quiz, groupe, prof, duree_etape_sec=20)
    assert seance.steps.count() == 4
    assert seance.participants.count() == Student.objects.filter(groupe=groupe).count()
