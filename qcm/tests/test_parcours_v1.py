"""Oracle du parcours élève de bout en bout (`T11`, `INV-SEC-01`).

Rejoue le scénario réel : connexion par `/rejoindre/`, lecture de l'état,
soumission d'une réponse puis relecture de l'état. Vérifie également que la page
mobile charge le script de file d'attente et ne divulgue aucun contenu métier.
"""

import json
import re
from datetime import timedelta
from pathlib import Path

import pytest
from django.conf import settings
from django.contrib.auth import get_user_model
from django.urls import reverse
from django.utils import timezone

from qcm.models import (
    Answer,
    Choice,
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

CODE_ELEVE = "MARIE-DUP33"
MARQUEURS_INTERDITS = (
    "ENONCE-INTERDIT",
    "CHOIX-INTERDIT-A",
    "CHOIX-INTERDIT-B",
    "est_correct",
)


@pytest.fixture
def prof(db):
    return User.objects.create_user(username="prof", password="secret")


@pytest.fixture
def groupe(prof):
    return Groupe.objects.create(nom="PAO-2026", proprietaire=prof)


@pytest.fixture
def eleve(groupe):
    return Student.objects.create(
        groupe=groupe, nom="Dupont", prenom="Marie", code_etudiant=CODE_ELEVE
    )


def _creer_quiz(prof):
    banque = QuestionSet.objects.create(titre="Banque", proprietaire=prof)
    quiz = Quiz.objects.create(titre="Quiz", proprietaire=prof)
    question = Question.objects.create(
        question_set=banque, enonce="ENONCE-INTERDIT"
    )
    for ordre, marqueur in enumerate(["CHOIX-INTERDIT-A", "CHOIX-INTERDIT-B"]):
        Choice.objects.create(
            question=question, ordre=ordre, texte=marqueur, est_correct=ordre == 0
        )
    QuizQuestion.objects.create(quiz=quiz, question=question, ordre=0)
    return quiz


@pytest.fixture
def seance(prof, groupe, eleve):
    return creer_seance(_creer_quiz(prof), groupe, prof, duree_etape_sec=30)


def _rejoindre(client, seance):
    return client.post(
        reverse("rejoindre"),
        {"code_session": seance.code_session, "code_etudiant": CODE_ELEVE},
    )


def _url_seance(seance):
    return reverse("seance_eleve", args=[seance.code_session])


def _url_etat(seance):
    return reverse("etat_seance_eleve", args=[seance.code_session])


def _url_repondre(seance):
    return reverse("repondre_seance_eleve", args=[seance.code_session])


def _demarrer(seance):
    seance.statut = Session.Statut.EN_COURS
    seance.etape_courante_index = 0
    seance.ends_at = timezone.now() + timedelta(seconds=30)
    seance.save()
    return seance


def _poster(client, seance, id_client="parcours-1", choix=None):
    return client.post(
        _url_repondre(seance),
        data=json.dumps(
            {"step_index": 0, "choix": choix or ["A"], "id_client": id_client}
        ),
        content_type="application/json",
    )


def _texte_visible(html):
    html = re.sub(r"<style.*?</style>", " ", html, flags=re.S | re.I)
    html = re.sub(r"<script.*?</script>", " ", html, flags=re.S | re.I)
    html = re.sub(r"<[^>]+>", " ", html)
    return html.lower()


# --- Page mobile -----------------------------------------------------------------


def test_page_eleve_charge_le_script_de_file_d_attente(client, seance):
    _rejoindre(client, seance)
    response = client.get(_url_seance(seance))
    html = response.content.decode()

    assert response.status_code == 200
    assert 'id="app-eleve"' in html
    assert "qcm/eleve.js" in html
    assert "qcm/eleve.css" in html
    assert _url_etat(seance) in html
    assert _url_repondre(seance) in html


def test_page_eleve_ne_divulgue_aucun_contenu(client, seance):
    _rejoindre(client, seance)
    response = client.get(_url_seance(seance))
    html = response.content.decode()
    visible = _texte_visible(html)

    assert response.status_code == 200
    for marqueur in MARQUEURS_INTERDITS:
        assert marqueur not in html
        assert marqueur.lower() not in visible
    for mot in ("enonce", "énoncé", "est_correct", "reponse", "réponse", "texte"):
        assert mot not in visible


def test_script_eleve_implemente_la_file_et_le_backoff():
    script = Path(settings.BASE_DIR / "static/qcm/eleve.js").read_text(encoding="utf-8")

    assert "localStorage" in script
    assert "DELAIS_BACKOFF" in script
    assert "id_client" in script
    assert "409" in script
    assert "410" in script
    # La confirmation n'est posée qu'après un statut HTTP 200.
    assert 'resultat.statut === 200' in script
    assert "Réponse enregistrée" in script
    assert "navigator.onLine" not in script  # la détection passe par online/offline


# --- Parcours complet -------------------------------------------------------------


def test_parcours_complet_connexion_etat_soumission_relecture(client, seance):
    _rejoindre(client, seance)
    assert client.get(_url_etat(seance)).json()["statut"] == Session.Statut.ATTENTE

    _demarrer(seance)
    etat = client.get(_url_etat(seance)).json()
    assert etat["statut"] == Session.Statut.EN_COURS
    assert etat["deja_repondu"] is False
    assert etat["nb_choix"] == 2

    soumission = _poster(client, seance)
    assert soumission.status_code == 200
    assert soumission.json()["enregistree"] is True

    etat = client.get(_url_etat(seance)).json()
    assert etat["deja_repondu"] is True
    assert Answer.objects.count() == 1


def test_retry_reseau_avec_le_meme_id_client_est_idempotent(client, seance):
    _rejoindre(client, seance)
    _demarrer(seance)

    assert _poster(client, seance, id_client="retry-1").status_code == 200
    retry = _poster(client, seance, id_client="retry-1")

    assert retry.status_code == 200
    assert retry.json()["deja_enregistree"] is True
    assert Answer.objects.count() == 1


def test_nouvelle_tentative_avec_un_autre_id_client_est_refusee(client, seance):
    _rejoindre(client, seance)
    _demarrer(seance)

    assert _poster(client, seance, id_client="final-1").status_code == 200
    conflit = _poster(client, seance, id_client="final-2")

    assert conflit.status_code == 409
    assert Answer.objects.count() == 1
