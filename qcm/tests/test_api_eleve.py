"""Oracle de l'endpoint de polling élève (`T10`, `INV-SEC-01`).

Couvre `GET /api/seance/<code_session>/etat/` :

- payload strictement limité à `statut`, `step_index`, `ends_at`,
  `couleur_index`, `couleur_hex`, `symbole`, `nb_choix`, `deja_repondu` ;
- authentification par le cookie d'appareil déposé par `/rejoindre/` ;
- rotation couleur / question identique à `SPEC.md` §4 ;
- absence totale des clés et contenus `enonce`, `texte`, `est_correct` et
  `reponse` dans le JSON **et** dans le HTML rendu à l'élève (`INV-SEC-01`).
"""

import re
from datetime import datetime, timedelta

import pytest
from django.contrib.auth import get_user_model
from django.urls import reverse
from django.utils import timezone

from qcm.couleurs import PALETTE
from qcm.models import (
    Answer,
    Choice,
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

CHAMPS_ATTENDUS = {
    "statut",
    "step_index",
    "ends_at",
    "couleur_index",
    "couleur_hex",
    "symbole",
    "nb_choix",
    "deja_repondu",
}
CHAMPS_INTERDITS = {"enonce", "texte", "est_correct", "reponse"}

# Marqueurs impossibles à confondre : leur présence signalerait une fuite.
MARQUEURS = (
    "ENONCE-SECRET-Q0",
    "ENONCE-SECRET-Q1",
    "CHOIX-SECRET-Q0-A",
    "CHOIX-SECRET-Q0-B",
    "CHOIX-SECRET-Q0-C",
    "CHOIX-SECRET-Q1-A",
    "CHOIX-SECRET-Q1-B",
)

_CODE_MARIE = "MARIE-DUP33"
_CODE_LUC = "LUC-MAR44"


@pytest.fixture
def prof(db):
    return User.objects.create_user(username="prof", password="secret")


@pytest.fixture
def groupe(prof):
    return Groupe.objects.create(nom="PAO-2026", proprietaire=prof)


@pytest.fixture
def eleves(groupe):
    return [
        Student.objects.create(
            groupe=groupe, nom="Dupont", prenom="Marie", code_etudiant=_CODE_MARIE
        ),
        Student.objects.create(
            groupe=groupe, nom="Martin", prenom="Luc", code_etudiant=_CODE_LUC
        ),
    ]


def _creer_quiz(prof):
    """Q0 (3 choix) puis Q1 (2 choix) : un seul bloc de taille 2."""
    banque = QuestionSet.objects.create(titre="Banque secrète", proprietaire=prof)
    quiz = Quiz.objects.create(titre="Quiz secret", proprietaire=prof)

    q0 = Question.objects.create(question_set=banque, enonce="ENONCE-SECRET-Q0")
    for ordre, marqueur in enumerate(
        ["CHOIX-SECRET-Q0-A", "CHOIX-SECRET-Q0-B", "CHOIX-SECRET-Q0-C"]
    ):
        Choice.objects.create(
            question=q0, ordre=ordre, texte=marqueur, est_correct=ordre == 0
        )

    q1 = Question.objects.create(question_set=banque, enonce="ENONCE-SECRET-Q1")
    for ordre, marqueur in enumerate(["CHOIX-SECRET-Q1-A", "CHOIX-SECRET-Q1-B"]):
        Choice.objects.create(
            question=q1, ordre=ordre, texte=marqueur, est_correct=ordre == 1
        )

    QuizQuestion.objects.create(quiz=quiz, question=q0, ordre=0)
    QuizQuestion.objects.create(quiz=quiz, question=q1, ordre=1)
    return quiz


@pytest.fixture
def seance(prof, groupe, eleves):
    return creer_seance(_creer_quiz(prof), groupe, prof, duree_etape_sec=30)


def _url_etat(seance):
    return reverse("etat_seance_eleve", args=[seance.code_session])


def _url_seance(seance):
    return reverse("seance_eleve", args=[seance.code_session])


def _participant(seance, code_etudiant):
    return seance.participants.select_related("student").get(
        student__code_etudiant=code_etudiant
    )


def _rejoindre(client, seance, code_etudiant=_CODE_MARIE):
    """Exécute le parcours réel `/rejoindre/` pour déposer le cookie d'appareil."""
    return client.post(
        reverse("rejoindre"),
        {"code_session": seance.code_session, "code_etudiant": code_etudiant},
    )


def _texte_visible(html):
    """Texte réellement lisible : styles, scripts et balises retirés."""
    html = re.sub(r"<style.*?</style>", " ", html, flags=re.S | re.I)
    html = re.sub(r"<script.*?</script>", " ", html, flags=re.S | re.I)
    html = re.sub(r"<[^>]+>", " ", html)
    return html.lower()


# --- Authentification par cookie d'appareil -----------------------------------


def test_etat_sans_cookie_refuse(client, seance):
    response = client.get(_url_etat(seance))
    assert response.status_code == 403
    assert response["Content-Type"].startswith("application/json")


def test_etat_cookie_falsifie_refuse(client, seance):
    client.cookies[COOKIE_APPAREIL] = "faux-jeton-non-signe"
    response = client.get(_url_etat(seance))
    assert response.status_code == 403


def test_etat_code_session_inconnu(client, seance):
    _rejoindre(client, seance)
    response = client.get(reverse("etat_seance_eleve", args=["ZZZ999"]))
    assert response.status_code == 404


def test_etat_refuse_les_methodes_non_get(client, seance):
    _rejoindre(client, seance)
    response = client.post(_url_etat(seance), data={})
    assert response.status_code == 405


# --- Payload minimal ----------------------------------------------------------


def test_etat_retourne_exactement_les_huit_cles(client, seance):
    _rejoindre(client, seance)
    response = client.get(_url_etat(seance))

    assert response.status_code == 200
    payload = response.json()
    assert set(payload) == CHAMPS_ATTENDUS
    assert not (set(payload) & CHAMPS_INTERDITS)


def test_etat_valeurs_initiale_en_attente(client, seance):
    _rejoindre(client, seance)
    participant = _participant(seance, _CODE_MARIE)
    payload = client.get(_url_etat(seance)).json()

    attendu_couleur = participant.couleur_base_index % len(PALETTE)
    assert payload["statut"] == "ATTENTE"
    assert payload["step_index"] == 0
    assert payload["ends_at"] is None
    assert payload["couleur_index"] == attendu_couleur
    assert payload["couleur_hex"] == PALETTE[attendu_couleur].hex
    assert payload["symbole"] == PALETTE[attendu_couleur].symbole
    assert payload["nb_choix"] == 3
    assert payload["deja_repondu"] is False


def test_etat_ends_at_serialise_en_iso(client, seance):
    _rejoindre(client, seance)
    seance.statut = "EN_COURS"
    seance.etape_courante_index = 0
    seance.ends_at = timezone.now() + timedelta(seconds=120)
    seance.save()

    payload = client.get(_url_etat(seance)).json()

    assert payload["statut"] == "EN_COURS"
    assert datetime.fromisoformat(payload["ends_at"]) == seance.ends_at


def test_etat_couleur_et_question_suivent_la_rotation(client, seance):
    """`(i_p + r) mod T_k` oriente couleur, symbole et nombre de choix."""
    _rejoindre(client, seance)
    participant = _participant(seance, _CODE_MARIE)

    for step in seance.steps.order_by("index"):
        seance.etape_courante_index = step.index
        seance.save(update_fields=["etape_courante_index"])
        local = (participant.couleur_base_index + step.index) % 2
        payload = client.get(_url_etat(seance)).json()

        assert payload["step_index"] == step.index
        assert payload["couleur_index"] == local
        assert payload["couleur_hex"] == PALETTE[local].hex
        assert payload["symbole"] == PALETTE[local].symbole
        # Q0 porte 3 choix, Q1 en porte 2.
        assert payload["nb_choix"] == (3 if local == 0 else 2)


def test_etat_deja_repondu_passe_a_vrai(client, seance):
    _rejoindre(client, seance)
    participant = _participant(seance, _CODE_MARIE)
    step = seance.steps.get(index=0)
    question = step.step_questions.select_related("question").get(ordre=0).question

    assert client.get(_url_etat(seance)).json()["deja_repondu"] is False

    Answer.objects.create(
        participant=participant,
        step=step,
        question=question,
        choix_selectionnes=["A"],
        id_client="id-client-eleve-1",
    )
    assert client.get(_url_etat(seance)).json()["deja_repondu"] is True


# --- INV-SEC-01 : zéro fuite de contenu ----------------------------------------


def test_json_ne_fuit_aucun_enonce_ni_texte_de_choix(client, seance):
    _rejoindre(client, seance)
    response = client.get(_url_etat(seance))
    corps = response.content.decode()

    for marqueur in MARQUEURS:
        assert marqueur not in corps
    for cle in CHAMPS_INTERDITS:
        assert f'"{cle}"' not in corps


def test_html_eleve_ne_fuit_aucun_enonce_ni_texte_de_choix(client, seance):
    _rejoindre(client, seance)
    response = client.get(_url_seance(seance))
    html = response.content.decode()
    visible = _texte_visible(html)

    assert response.status_code == 200
    for marqueur in MARQUEURS:
        assert marqueur not in html
        assert marqueur.lower() not in visible
    for mot in ("enonce", "énoncé", "est_correct", "reponse", "réponse", "texte"):
        assert mot not in visible
    assert "Marie" in html
