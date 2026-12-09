"""Oracle de la connexion élève et du verrouillage par cookie (`T09`, `INV-SEC`).

Couvre `/rejoindre/` :
- première connexion : jeton aléatoire signé stocké dans `Participant.cookie_appareil`,
  `connecte=True` et cookie `HttpOnly` / `SameSite=Lax` ;
- reconnexion avec le bon cookie ;
- refus `HTTP 403` d'un autre appareil et d'un changement d'élève ;
- messages d'erreur explicites et codes inconnus (`404`).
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
    Student,
)
from qcm.services.auth_eleve import COOKIE_APPAREIL
from qcm.services.seance import creer_seance

User = get_user_model()

MESSAGE_AUTRE_APPAREIL = (
    "Identifiant déjà connecté sur un autre appareil. "
    "Demandez au professeur de réinitialiser votre accès."
)


@pytest.fixture
def prof(db):
    return User.objects.create_user(username="prof", password="secret")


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
def eleves(groupe):
    return [
        Student.objects.create(
            groupe=groupe, nom="Dupont", prenom="Marie", code_etudiant="MARIE-DUP33"
        ),
        Student.objects.create(
            groupe=groupe, nom="Martin", prenom="Luc", code_etudiant="LUC-MAR44"
        ),
    ]


@pytest.fixture
def seance(prof, groupe, eleves):
    return creer_seance(_creer_quiz(prof), groupe, prof, duree_etape_sec=30)


@pytest.fixture
def autre_client(client):
    from django.test import Client

    return Client()


def _url_rejoindre():
    return reverse("rejoindre")


def _url_seance(seance):
    return reverse("seance_eleve", args=[seance.code_session])


def _participant(seance, code_etudiant):
    return seance.participants.select_related("student").get(
        student__code_etudiant=code_etudiant
    )


def _post_rejoindre(client, seance, code_etudiant):
    return client.post(
        _url_rejoindre(),
        {"code_session": seance.code_session, "code_etudiant": code_etudiant},
    )


# --- Formulaire ---------------------------------------------------------------


def test_get_rejoindre_affiche_le_formulaire(client):
    response = client.get(_url_rejoindre())
    assert response.status_code == 200
    html = response.content.decode()
    assert 'name="code_session"' in html
    assert 'name="code_etudiant"' in html


def test_get_rejoindre_prefill_le_code_de_seance(client, seance):
    response = client.get(_url_rejoindre() + f"?code={seance.code_session}")
    assert response.status_code == 200
    assert seance.code_session in response.content.decode()


# --- Première connexion -------------------------------------------------------


def test_premiere_connexion_verrouille_l_appareil(client, seance):
    participant = _participant(seance, "MARIE-DUP33")
    assert participant.cookie_appareil is None
    assert participant.connecte is False

    response = _post_rejoindre(client, seance, "MARIE-DUP33")

    assert response.status_code == 302
    assert response.url == _url_seance(seance)
    participant.refresh_from_db()
    assert participant.cookie_appareil
    assert participant.connecte is True
    jeton = response.cookies[COOKIE_APPAREIL].value
    assert jeton == participant.cookie_appareil


def test_cookie_est_httponly_et_samesite_lax(client, seance):
    response = _post_rejoindre(client, seance, "MARIE-DUP33")
    cookie = response.cookies[COOKIE_APPAREIL]
    assert cookie["httponly"] is True
    assert cookie["samesite"] == "Lax"
    assert cookie["max-age"] > 0


def test_jeton_est_signe_et_non_predictible(client, seance):
    _post_rejoindre(client, seance, "MARIE-DUP33")
    participant = _participant(seance, "MARIE-DUP33")
    # Le cookie porte une signature Django : un jeton brut n'a pas de séparateur.
    assert participant.cookie_appareil
    assert participant.cookie_appareil.count(":") == 2
    autre = _participant(seance, "LUC-MAR44")
    assert autre.cookie_appareil is None


# --- Reconnexion --------------------------------------------------------------


def test_reconnexion_avec_le_bon_cookie_reussit(client, seance):
    premiere = _post_rejoindre(client, seance, "MARIE-DUP33")
    jeton = premiere.cookies[COOKIE_APPAREIL].value

    response = _post_rejoindre(client, seance, "MARIE-DUP33")

    assert response.status_code == 302
    assert response.url == _url_seance(seance)
    # L'appareil reste le même : le jeton ne change pas.
    assert response.cookies[COOKIE_APPAREIL].value == jeton
    participant = _participant(seance, "MARIE-DUP33")
    assert participant.cookie_appareil == jeton


def test_vue_seance_avec_bon_cookie_affiche_l_eleve(client, seance):
    _post_rejoindre(client, seance, "MARIE-DUP33")
    response = client.get(_url_seance(seance))
    assert response.status_code == 200
    html = response.content.decode()
    assert "Marie" in html
    assert "Dupont" in html


def test_vue_seance_sans_cookie_redirige_vers_rejoindre(client, seance):
    response = client.get(_url_seance(seance))
    assert response.status_code == 302
    assert "/rejoindre/" in response.url


# --- Refus concurrents (INV-SEC) ---------------------------------------------


def test_autre_appareil_refuse_en_403(client, autre_client, seance):
    _post_rejoindre(client, seance, "MARIE-DUP33")

    response = _post_rejoindre(autre_client, seance, "MARIE-DUP33")

    assert response.status_code == 403
    assert MESSAGE_AUTRE_APPAREIL in response.content.decode()
    participant = _participant(seance, "MARIE-DUP33")
    assert participant.cookie_appareil


def test_changement_d_eleve_sur_meme_appareil_refuse(client, seance):
    _post_rejoindre(client, seance, "MARIE-DUP33")

    response = _post_rejoindre(client, seance, "LUC-MAR44")

    assert response.status_code == 403
    assert "autre élève" in response.content.decode()
    autre = _participant(seance, "LUC-MAR44")
    assert autre.cookie_appareil is None
    assert autre.connecte is False


def test_cookie_falsifie_traite_comme_absent(client, seance):
    _post_rejoindre(client, seance, "MARIE-DUP33")
    client.cookies[COOKIE_APPAREIL] = "faux-jeton-non-signe"

    response = _post_rejoindre(client, seance, "MARIE-DUP33")

    assert response.status_code == 403
    assert MESSAGE_AUTRE_APPAREIL in response.content.decode()


# --- Codes inconnus -----------------------------------------------------------


def test_code_session_inconnu_renvoie_404(client, seance):
    response = client.post(
        _url_rejoindre(),
        {"code_session": "ZZZ999", "code_etudiant": "MARIE-DUP33"},
    )
    assert response.status_code == 404
    assert "introuvable" in response.content.decode().lower()


def test_code_etudiant_inconnu_renvoie_404(client, seance):
    response = _post_rejoindre(client, seance, "INCONNU-99")
    assert response.status_code == 404
    assert "inconnu" in response.content.decode().lower()
