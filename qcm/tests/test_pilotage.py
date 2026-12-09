"""Oracle des vues de pilotage professeur (T08, INV-AUTH-02).

Vérifie que les vues `/prof/seance/<code>/...` :
- redirigent un visiteur anonyme vers `/accounts/login/` (HTTP 302) ;
- isolent strictement par `proprietaire` (HTTP 404 pour un autre professeur) ;
- exposent les contrôles de séance et appliquent les transitions serveur.
"""

import pytest
from django.contrib.auth import get_user_model
from django.urls import reverse

from qcm.models import (
    Groupe,
    Question,
    QuestionSet,
    Quiz,
    QuizQuestion,
    Session,
    Student,
)
from qcm.services.seance import creer_seance

User = get_user_model()


# --- Fixtures -----------------------------------------------------------------


@pytest.fixture
def prof(db):
    return User.objects.create_user(username="prof", password="secret")


@pytest.fixture
def autre(db):
    return User.objects.create_user(username="autre", password="secret")


@pytest.fixture
def groupe(prof):
    return Groupe.objects.create(nom="PAO-2026", proprietaire=prof)


def _creer_quiz(prof, nombre=4):
    banque = QuestionSet.objects.create(titre="Banque", proprietaire=prof)
    quiz = Quiz.objects.create(titre="Quiz", proprietaire=prof)
    for ordre in range(nombre):
        question = Question.objects.create(
            question_set=banque, enonce=f"Question {ordre}"
        )
        QuizQuestion.objects.create(quiz=quiz, question=question, ordre=ordre)
    return quiz


@pytest.fixture
def seance(prof, groupe):
    Student.objects.create(
        groupe=groupe, nom="Nom", prenom="Prenom", code_etudiant="ELEVE-01"
    )
    return creer_seance(_creer_quiz(prof), groupe, prof, duree_etape_sec=30)


@pytest.fixture
def client_prof(client, prof):
    client.force_login(prof)
    return client


def _url_pilotage(seance):
    return reverse("pilotage_seance", args=[seance.code_session])


def _url_action(seance, action):
    return reverse("action_seance", args=[seance.code_session, action])


# --- INV-AUTH-02 : protection des vues ---------------------------------------


def test_pilotage_anonyme_redirige_vers_login(client, seance):
    response = client.get(_url_pilotage(seance))
    assert response.status_code == 302
    assert response.url.startswith("/accounts/login/")


def test_action_anonyme_redirige_vers_login(client, seance):
    response = client.post(_url_action(seance, "demarrer"))
    assert response.status_code == 302
    assert response.url.startswith("/accounts/login/")


def test_pilotage_autre_professeur_renvoie_404(client, autre, seance):
    client.force_login(autre)
    assert client.get(_url_pilotage(seance)).status_code == 404


def test_action_autre_professeur_renvoie_404(client, autre, seance):
    client.force_login(autre)
    assert client.post(_url_action(seance, "demarrer")).status_code == 404


def test_pilotage_code_inconnu_renvoie_404(client_prof):
    assert client_prof.get(reverse("pilotage_seance", args=["ZZZZZZ"])).status_code == 404


# --- Affichage de la vue ------------------------------------------------------


def test_pilotage_affiche_les_controles_attente(client_prof, seance):
    response = client_prof.get(_url_pilotage(seance))
    contenu = response.content.decode()
    assert response.status_code == 200
    assert seance.code_session in contenu
    assert "Démarrer" in contenu
    assert 'name="csrfmiddlewaretoken"' in contenu


def test_pilotage_affiche_pause_en_cours(client_prof, seance):
    seance.statut = Session.Statut.EN_COURS
    seance.save()
    contenu = client_prof.get(_url_pilotage(seance)).content.decode()
    assert "Pause" in contenu
    assert "+15 s" in contenu
    assert "Suivant" in contenu
    assert "Précédent" in contenu
    assert "Terminer" in contenu


def test_pilotage_affiche_reprendre_en_pause(client_prof, seance):
    seance.statut = Session.Statut.PAUSE
    seance.remaining_seconds_on_pause = 12
    seance.save()
    contenu = client_prof.get(_url_pilotage(seance)).content.decode()
    assert "Reprendre" in contenu


def test_pilotage_terminee_sans_controles(client_prof, seance):
    seance.statut = Session.Statut.TERMINEE
    seance.save()
    contenu = client_prof.get(_url_pilotage(seance)).content.decode()
    assert "Démarrer" not in contenu
    assert "Terminer" not in contenu


# --- Application des actions --------------------------------------------------


def test_action_demarrer(client_prof, seance):
    response = client_prof.post(_url_action(seance, "demarrer"))
    assert response.status_code == 302
    seance.refresh_from_db()
    assert seance.statut == Session.Statut.EN_COURS
    assert seance.ends_at is not None


def test_action_pause_puis_reprendre(client_prof, seance):
    client_prof.post(_url_action(seance, "demarrer"))
    client_prof.post(_url_action(seance, "pause"))
    seance.refresh_from_db()
    assert seance.statut == Session.Statut.PAUSE
    assert seance.remaining_seconds_on_pause is not None

    client_prof.post(_url_action(seance, "reprendre"))
    seance.refresh_from_db()
    assert seance.statut == Session.Statut.EN_COURS
    assert seance.ends_at is not None


def test_action_ajouter_temps(client_prof, seance):
    client_prof.post(_url_action(seance, "demarrer"))
    seance.refresh_from_db()
    avant = seance.ends_at
    client_prof.post(_url_action(seance, "ajouter_temps"))
    seance.refresh_from_db()
    assert (seance.ends_at - avant).total_seconds() == 15


def test_action_suivant_et_precedent(client_prof, seance):
    client_prof.post(_url_action(seance, "demarrer"))
    client_prof.post(_url_action(seance, "suivant"))
    seance.refresh_from_db()
    assert seance.etape_courante_index == 1
    client_prof.post(_url_action(seance, "precedent"))
    seance.refresh_from_db()
    assert seance.etape_courante_index == 0


def test_action_terminer(client_prof, seance):
    client_prof.post(_url_action(seance, "demarrer"))
    client_prof.post(_url_action(seance, "terminer"))
    seance.refresh_from_db()
    assert seance.statut == Session.Statut.TERMINEE
    assert seance.ends_at is None


def test_action_get_refusee(client_prof, seance):
    assert client_prof.get(_url_action(seance, "demarrer")).status_code == 405


def test_action_inconnue_renvoie_404(client_prof, seance):
    assert client_prof.post(_url_action(seance, "inexistante")).status_code == 404


def test_action_invalide_affiche_erreur(client_prof, seance):
    """Démarrer deux fois : la seconde transition est refusée sans erreur 500."""
    client_prof.post(_url_action(seance, "demarrer"))
    response = client_prof.post(_url_action(seance, "demarrer"), follow=True)
    assert response.status_code == 200
    seance.refresh_from_db()
    assert seance.statut == Session.Statut.EN_COURS
    assert "impossible" in response.content.decode()
