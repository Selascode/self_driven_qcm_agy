"""Oracle de la soumission des réponses (`T11`, `INV-SEC`, `INV-SEC-01`).

Couvre `POST /api/seance/<code>/repondre/` :
- authentification stricte par cookie d'appareil ;
- validation de la fenêtre temporelle (`statut == EN_COURS`, `now <= ends_at`) ;
- réponse définitive (`409` sur un autre `id_client`) et idempotence (`200`) ;
- validation stricte du payload (`step_index`, `choix`, `id_client`) ;
- absence de toute fuite de contenu dans la réponse JSON.
"""

import json
from datetime import timedelta

import pytest
from django.contrib.auth import get_user_model
from django.test import Client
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
from qcm.services.auth_eleve import COOKIE_APPAREIL
from qcm.services.reponses import ErreurReponse, enregistrer_reponse, normaliser_choix
from qcm.services.seance import creer_seance, question_pour_participant

User = get_user_model()

CODE_MARIE = "MARIE-DUP33"
CODE_LUC = "LUC-MAR44"
CHAMPS_INTERDITS = {"enonce", "texte", "est_correct", "reponse"}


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
            groupe=groupe, nom="Dupont", prenom="Marie", code_etudiant=CODE_MARIE
        ),
        Student.objects.create(
            groupe=groupe, nom="Martin", prenom="Luc", code_etudiant=CODE_LUC
        ),
    ]


def _creer_quiz(prof):
    """Q0 (3 choix) et Q1 (2 choix) : un bloc unique de taille 2, donc 2 étapes."""
    banque = QuestionSet.objects.create(titre="Banque", proprietaire=prof)
    quiz = Quiz.objects.create(titre="Quiz", proprietaire=prof)

    q0 = Question.objects.create(question_set=banque, enonce="Question zéro")
    for ordre in range(3):
        Choice.objects.create(
            question=q0, ordre=ordre, texte=f"Choix Q0 {ordre}", est_correct=ordre == 0
        )

    q1 = Question.objects.create(question_set=banque, enonce="Question un")
    for ordre in range(2):
        Choice.objects.create(
            question=q1, ordre=ordre, texte=f"Choix Q1 {ordre}", est_correct=ordre == 1
        )

    QuizQuestion.objects.create(quiz=quiz, question=q0, ordre=0)
    QuizQuestion.objects.create(quiz=quiz, question=q1, ordre=1)
    return quiz


@pytest.fixture
def seance(prof, groupe, eleves):
    return creer_seance(_creer_quiz(prof), groupe, prof, duree_etape_sec=30)


def _participant(seance, code_etudiant=CODE_MARIE):
    return seance.participants.select_related("student").get(
        student__code_etudiant=code_etudiant
    )


def _rejoindre(client, seance, code_etudiant=CODE_MARIE):
    return client.post(
        reverse("rejoindre"),
        {"code_session": seance.code_session, "code_etudiant": code_etudiant},
    )


def _demarrer(seance, secondes=30):
    seance.statut = Session.Statut.EN_COURS
    seance.etape_courante_index = 0
    seance.ends_at = timezone.now() + timedelta(seconds=secondes)
    seance.save()
    return seance


def _url(seance):
    return reverse("repondre_seance_eleve", args=[seance.code_session])


def _poster(client, seance, payload):
    return client.post(
        _url(seance), data=json.dumps(payload), content_type="application/json"
    )


def _payload(seance, participant, id_client="client-1", choix=None):
    question = question_pour_participant(participant, seance.steps.get(index=0))
    if choix is None:
        choix = ["A"] if question.choices.count() >= 1 else []
    return {"step_index": 0, "choix": choix, "id_client": id_client}


# --- Authentification et routage ------------------------------------------------


def test_repondre_sans_cookie_refuse(client, seance):
    response = _poster(client, seance, {"step_index": 0, "choix": ["A"], "id_client": "x"})
    assert response.status_code == 403
    assert response["Content-Type"].startswith("application/json")


def test_repondre_cookie_falsifie_refuse(client, seance):
    client.cookies[COOKIE_APPAREIL] = "faux-jeton"
    response = _poster(client, seance, {"step_index": 0, "choix": ["A"], "id_client": "x"})
    assert response.status_code == 403


def test_repondre_session_inconnue(client, seance):
    _rejoindre(client, seance)
    response = client.post(
        reverse("repondre_seance_eleve", args=["ZZZ999"]),
        data=json.dumps({"step_index": 0, "choix": ["A"], "id_client": "x"}),
        content_type="application/json",
    )
    assert response.status_code == 404


def test_repondre_refuse_les_methodes_non_post(client, seance):
    _rejoindre(client, seance)
    response = client.get(_url(seance))
    assert response.status_code == 405


def test_repondre_json_invalide(client, seance):
    _rejoindre(client, seance)
    response = client.post(_url(seance), data="{invalide", content_type="application/json")
    assert response.status_code == 400


def test_repondre_json_non_objet(client, seance):
    _rejoindre(client, seance)
    response = client.post(_url(seance), data="[1, 2]", content_type="application/json")
    assert response.status_code == 400


# --- Fenêtre temporelle ---------------------------------------------------------


def test_repondre_refuse_en_attente(client, seance):
    _rejoindre(client, seance)
    response = _poster(client, seance, _payload(seance, _participant(seance)))
    assert response.status_code == 403
    assert Answer.objects.count() == 0


def test_repondre_refuse_en_pause(client, seance):
    _rejoindre(client, seance)
    _demarrer(seance)
    seance.statut = Session.Statut.PAUSE
    seance.remaining_seconds_on_pause = 10
    seance.ends_at = None
    seance.save()

    response = _poster(client, seance, _payload(seance, _participant(seance)))

    assert response.status_code == 403
    assert Answer.objects.count() == 0


def test_repondre_refuse_apres_terminaison(client, seance):
    _rejoindre(client, seance)
    _demarrer(seance)
    seance.statut = Session.Statut.TERMINEE
    seance.ends_at = None
    seance.save()

    response = _poster(client, seance, _payload(seance, _participant(seance)))

    assert response.status_code == 410


def test_repondre_refuse_apres_la_date_limite(client, seance):
    _rejoindre(client, seance)
    _demarrer(seance)
    seance.ends_at = timezone.now() - timedelta(milliseconds=1)
    seance.save()

    response = _poster(client, seance, _payload(seance, _participant(seance)))

    assert response.status_code == 410
    assert Answer.objects.count() == 0


def test_service_accepte_exactement_a_ends_at(seance):
    """Tolérance technique de 0 ms : `now == ends_at` reste accepté."""
    _demarrer(seance)
    participant = _participant(seance)
    question = question_pour_participant(participant, seance.steps.get(index=0))

    answer, creee = enregistrer_reponse(
        participant,
        step_index=0,
        choix=["A"],
        id_client="limite-ok",
        now=seance.ends_at,
    )

    assert creee is True
    assert answer.question_id == question.pk


def test_service_refuse_une_milliseconde_apres_ends_at(seance):
    _demarrer(seance)
    participant = _participant(seance)

    with pytest.raises(ErreurReponse) as erreur:
        enregistrer_reponse(
            participant,
            step_index=0,
            choix=["A"],
            id_client="limite-ko",
            now=seance.ends_at + timedelta(milliseconds=1),
        )

    assert erreur.value.statut == 410


# --- Enregistrement nominal ------------------------------------------------------


def test_reponse_valide_est_enregistree(client, seance):
    _rejoindre(client, seance)
    _demarrer(seance)
    participant = _participant(seance)
    step = seance.steps.get(index=0)
    question = question_pour_participant(participant, step)

    response = _poster(client, seance, _payload(seance, participant, choix=["A"]))

    assert response.status_code == 200
    corps = response.json()
    assert corps["enregistree"] is True
    assert corps["deja_enregistree"] is False
    answer = Answer.objects.get()
    assert answer.participant == participant
    assert answer.step == step
    assert answer.question == question
    assert answer.choix_selectionnes == ["A"]
    assert answer.id_client == "client-1"
    assert answer.source == Answer.Source.APPLI


def test_choix_multiples_normalises_et_tries(client, seance):
    _rejoindre(client, seance)
    _demarrer(seance)
    participant = _participant(seance)
    question = question_pour_participant(participant, seance.steps.get(index=0))
    assert question.choices.count() >= 2

    response = _poster(
        client, seance, _payload(seance, participant, choix=["b", "A"])
    )

    assert response.status_code == 200
    assert Answer.objects.get().choix_selectionnes == ["A", "B"]


def test_abstention_vide_acceptee(client, seance):
    _rejoindre(client, seance)
    _demarrer(seance)
    participant = _participant(seance)

    response = _poster(client, seance, _payload(seance, participant, choix=[]))

    assert response.status_code == 200
    assert Answer.objects.get().choix_selectionnes == []


def test_deja_repondu_passe_a_vrai_apres_soumission(client, seance):
    _rejoindre(client, seance)
    _demarrer(seance)
    participant = _participant(seance)
    url_etat = reverse("etat_seance_eleve", args=[seance.code_session])

    assert client.get(url_etat).json()["deja_repondu"] is False
    _poster(client, seance, _payload(seance, participant))
    assert client.get(url_etat).json()["deja_repondu"] is True


def test_deux_participants_repondent_independamment(client, seance):
    _rejoindre(client, seance, CODE_MARIE)
    autre_client = Client()
    _rejoindre(autre_client, seance, CODE_LUC)
    _demarrer(seance)

    premiere = _poster(
        client,
        seance,
        _payload(seance, _participant(seance, CODE_MARIE), id_client="marie-1"),
    )
    seconde = _poster(
        autre_client,
        seance,
        _payload(seance, _participant(seance, CODE_LUC), id_client="luc-1"),
    )

    assert premiere.status_code == 200
    assert seconde.status_code == 200
    assert Answer.objects.count() == 2


# --- Idempotence et conflit -----------------------------------------------------


def test_meme_id_client_est_idempotent(client, seance):
    _rejoindre(client, seance)
    _demarrer(seance)
    participant = _participant(seance)
    payload = _payload(seance, participant)

    premiere = _poster(client, seance, payload)
    seconde = _poster(client, seance, payload)

    assert premiere.status_code == 200
    assert seconde.status_code == 200
    assert seconde.json()["deja_enregistree"] is True
    assert Answer.objects.count() == 1


def test_id_client_different_refuse_en_409(client, seance):
    _rejoindre(client, seance)
    _demarrer(seance)
    participant = _participant(seance)

    assert _poster(client, seance, _payload(seance, participant)).status_code == 200
    response = _poster(
        client, seance, _payload(seance, participant, id_client="client-2")
    )

    assert response.status_code == 409
    assert Answer.objects.count() == 1


def test_id_client_reutilise_par_un_autre_participant_refuse(client, seance):
    _rejoindre(client, seance, CODE_MARIE)
    autre_client = Client()
    _rejoindre(autre_client, seance, CODE_LUC)
    _demarrer(seance)

    _poster(
        client,
        seance,
        _payload(seance, _participant(seance, CODE_MARIE), id_client="partage"),
    )
    response = _poster(
        autre_client,
        seance,
        _payload(seance, _participant(seance, CODE_LUC), id_client="partage"),
    )

    assert response.status_code == 409
    assert Answer.objects.count() == 1


def test_retry_apres_changement_d_etape_reste_idempotent(client, seance):
    _rejoindre(client, seance)
    _demarrer(seance)
    participant = _participant(seance)
    payload = _payload(seance, participant)

    _poster(client, seance, payload)
    seance.etape_courante_index = 1
    seance.save(update_fields=["etape_courante_index"])

    response = _poster(client, seance, payload)

    assert response.status_code == 200
    assert Answer.objects.count() == 1


# --- Validation du payload ------------------------------------------------------


def test_step_index_invalide(client, seance):
    _rejoindre(client, seance)
    _demarrer(seance)
    for index in ("0", None, -1, True):
        response = _poster(
            client,
            seance,
            {"step_index": index, "choix": ["A"], "id_client": f"x-{index}"},
        )
        assert response.status_code == 400


def test_step_index_inconnu_renvoie_404(client, seance):
    _rejoindre(client, seance)
    _demarrer(seance)
    response = _poster(
        client, seance, {"step_index": 99, "choix": ["A"], "id_client": "x-99"}
    )
    assert response.status_code == 404


def test_step_perimee_refusee_en_409(client, seance):
    _rejoindre(client, seance)
    _demarrer(seance)
    seance.etape_courante_index = 1
    seance.save(update_fields=["etape_courante_index"])

    response = _poster(
        client, seance, {"step_index": 0, "choix": ["A"], "id_client": "x-perime"}
    )

    assert response.status_code == 409
    assert Answer.objects.count() == 0


@pytest.mark.parametrize(
    "choix",
    [
        "A",
        ["G"],
        [""],
        [None],
        [True],
        [99],
        ["A", "a"],
    ],
)
def test_choix_invalides_refuses(client, seance, choix):
    _rejoindre(client, seance)
    _demarrer(seance)

    response = _poster(
        client,
        seance,
        {"step_index": 0, "choix": choix, "id_client": f"invalide-{choix}"},
    )

    assert response.status_code == 400
    assert Answer.objects.count() == 0


def test_lettre_absente_de_la_question_refusee(client, seance):
    _rejoindre(client, seance)
    _demarrer(seance)
    participant = _participant(seance)
    # Base 1 -> la question locale 1 (deux choix A/B) est ciblée sur l'étape 0.
    participant.couleur_base_index = 1
    participant.save(update_fields=["couleur_base_index"])

    response = _poster(
        client,
        seance,
        {"step_index": 0, "choix": ["C"], "id_client": "hors-question"},
    )

    assert response.status_code == 400
    assert Answer.objects.count() == 0


def test_id_client_absent_ou_vide_refuse(client, seance):
    _rejoindre(client, seance)
    _demarrer(seance)
    for id_client in (None, "", "   ", 42, "x" * 65):
        response = _poster(
            client,
            seance,
            {"step_index": 0, "choix": ["A"], "id_client": id_client},
        )
        assert response.status_code == 400
    assert Answer.objects.count() == 0


def test_normaliser_choix_trie_et_valide():
    assert normaliser_choix(["b", "A"], 3) == ["A", "B"]
    assert normaliser_choix([], 3) == []
    assert normaliser_choix([0, 2], 3) == ["A", "C"]


# --- INV-SEC-01 -----------------------------------------------------------------


def test_la_reponse_json_ne_fuit_aucun_contenu(client, seance):
    _rejoindre(client, seance)
    _demarrer(seance)
    response = _poster(client, seance, _payload(seance, _participant(seance)))
    corps = response.content.decode()

    for cle in CHAMPS_INTERDITS:
        assert f'"{cle}"' not in corps
    for marqueur in ("Question zéro", "Choix Q0", "Question un"):
        assert marqueur not in corps
