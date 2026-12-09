"""Oracle de la vue Pré-séance et de la réinitialisation d'appareil (`T09`, `INV-SEC`).

Vérifie `GET /prof/seance/<code>/participants/` (grille des élèves, indicateur de
connexion) et l'action professeur `POST .../<pk>/reinitialiser/` qui libère
l'appareil (`cookie_appareil=None`, `connecte=False`). Couvre aussi l'isolation
`INV-AUTH-02` et le refus des requêtes anonymes/GET.
"""

import pytest
from django.contrib.auth import get_user_model
from django.test import Client
from django.urls import reverse

from qcm.models import Groupe, Question, QuestionSet, Quiz, QuizQuestion, Student
from qcm.services.auth_eleve import COOKIE_APPAREIL
from qcm.services.seance import creer_seance

User = get_user_model()


@pytest.fixture
def prof(db):
    return User.objects.create_user(username="prof", password="secret")


@pytest.fixture
def autre(db):
    return User.objects.create_user(username="autre", password="secret")


@pytest.fixture
def groupe(prof):
    return Groupe.objects.create(nom="PAO-2026", proprietaire=prof)


@pytest.fixture
def eleves(groupe):
    return [
        Student.objects.create(
            groupe=groupe, nom="Dupont", prenom="Marie", code_etudiant="MARIE-DUP33"
        ),
        Student.objects.create(
            groupe=groupe, nom="Martin", prenom="Luc", code_etudiant="LUC-MAR44"
        ),
    ]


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
def seance(prof, groupe, eleves):
    return creer_seance(_creer_quiz(prof), groupe, prof, duree_etape_sec=30)


@pytest.fixture
def client_prof(client, prof):
    client.force_login(prof)
    return client


def _url_participants(seance):
    return reverse("participants_seance", args=[seance.code_session])


def _url_reinit(seance, participant):
    return reverse(
        "reinitialiser_participant",
        args=[seance.code_session, participant.pk],
    )


def _participant(seance, code_etudiant):
    return seance.participants.select_related("student").get(
        student__code_etudiant=code_etudiant
    )


def _connecter(client, seance, code_etudiant):
    return client.post(
        reverse("rejoindre"),
        {"code_session": seance.code_session, "code_etudiant": code_etudiant},
    )


# --- Vue Pré-séance -----------------------------------------------------------


def test_participants_anonyme_redirige_vers_login(client, seance):
    response = client.get(_url_participants(seance))
    assert response.status_code == 302
    assert response.url.startswith("/accounts/login/")


def test_participants_autre_professeur_renvoie_404(autre, seance):
    client = Client()
    client.force_login(autre)
    response = client.get(_url_participants(seance))
    assert response.status_code == 404


def test_participants_liste_les_eleves_du_groupe(client_prof, seance):
    response = client_prof.get(_url_participants(seance))
    assert response.status_code == 200
    html = response.content.decode()
    assert "MARIE-DUP33" in html
    assert "LUC-MAR44" in html
    assert "Marie" in html
    assert "Luc" in html


def test_participants_indique_l_etat_de_connexion(client_prof, seance):
    _connecter(client_prof, seance, "MARIE-DUP33")

    response = client_prof.get(_url_participants(seance))

    html = response.content.decode()
    assert response.status_code == 200
    assert "Connecté" in html
    assert "En attente" in html


# --- Réinitialisation d'appareil ---------------------------------------------


def test_reinitialisation_anonyme_redirige_vers_login(client, seance):
    participant = _participant(seance, "MARIE-DUP33")
    response = client.post(_url_reinit(seance, participant))
    assert response.status_code == 302
    assert response.url.startswith("/accounts/login/")


def test_reinitialisation_get_est_refusee(client_prof, seance):
    participant = _participant(seance, "MARIE-DUP33")
    response = client_prof.get(_url_reinit(seance, participant))
    assert response.status_code == 405


def test_reinitialisation_autre_professeur_renvoie_404(autre, seance):
    client = Client()
    client.force_login(autre)
    participant = _participant(seance, "MARIE-DUP33")
    response = client.post(_url_reinit(seance, participant))
    assert response.status_code == 404


def test_reinitialisation_libere_l_appareil(client_prof, seance):
    _connecter(client_prof, seance, "MARIE-DUP33")
    participant = _participant(seance, "MARIE-DUP33")
    assert participant.cookie_appareil
    assert participant.connecte is True

    response = client_prof.post(_url_reinit(seance, participant))

    assert response.status_code == 302
    assert response.url == _url_participants(seance)
    participant.refresh_from_db()
    assert participant.cookie_appareil is None
    assert participant.connecte is False


def test_reinitialisation_permet_nouvelle_prise_de_controle(seance):
    premier = Client()
    _connecter(premier, seance, "MARIE-DUP33")
    participant = _participant(seance, "MARIE-DUP33")
    assert participant.cookie_appareil

    nouveau = Client()
    refuse = _connecter(nouveau, seance, "MARIE-DUP33")
    assert refuse.status_code == 403

    prof = User.objects.get(username="prof")
    admin = Client()
    admin.force_login(prof)
    admin.post(_url_reinit(seance, participant))

    accepte = _connecter(nouveau, seance, "MARIE-DUP33")
    assert accepte.status_code == 302
    assert COOKIE_APPAREIL in accepte.cookies
    participant.refresh_from_db()
    assert participant.cookie_appareil
    assert participant.connecte is True


def test_reinitialisation_participant_inconnu_renvoie_404(client_prof, seance, groupe):
    intrus = Student.objects.create(
        groupe=groupe, nom="Intrus", prenom="X", code_etudiant="INTRUS-01"
    )
    response = client_prof.post(
        reverse(
            "reinitialiser_participant",
            args=[seance.code_session, intrus.pk],
        )
    )
    assert response.status_code == 404
