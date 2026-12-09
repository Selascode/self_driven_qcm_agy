"""Oracle de l'algorithme de rotation par blocs et de la création de séance (T07).

Couvre l'invariant `INV-ROT-01` : sur les `T_k` étapes d'un bloc `B_k`, chaque
participant répond exactement une fois à chacune des `T_k` questions du bloc.
Couvre aussi la génération du `code_session`, le découpage en blocs de taille
maximale 4, la création des étapes et la répartition équilibrée des couleurs.
"""

import re

import pytest
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError

from qcm.couleurs import NB_COULEURS
from qcm.models import (
    Groupe,
    Participant,
    Question,
    QuestionSet,
    Quiz,
    QuizQuestion,
    Session,
    Step,
    Student,
)
from qcm.services.seance import (
    TAILLE_BLOC_MAX,
    couleur_index_pour_etape,
    creer_seance,
    decouper_en_blocs,
    generer_code_session,
    index_local_etape,
    question_pour_participant,
    questions_etape,
)

User = get_user_model()

CODE_SESSION = re.compile(r"^[A-Z0-9]{6}$")


# --- Fixtures -----------------------------------------------------------------


@pytest.fixture
def prof(db):
    return User.objects.create_user(username="prof", password="secret")


@pytest.fixture
def groupe(prof):
    return Groupe.objects.create(nom="PAO-2026", proprietaire=prof)


def _creer_eleves(groupe, nombre):
    return [
        Student.objects.create(
            groupe=groupe,
            nom=f"Nom{i}",
            prenom=f"Prenom{i}",
            code_etudiant=f"ELEVE-{i:02d}",
        )
        for i in range(nombre)
    ]


def _creer_quiz(prof, nombre_questions):
    """Crée un QCM avec `nombre_questions` questions ordonnées."""
    banque = QuestionSet.objects.create(titre="Banque", proprietaire=prof)
    quiz = Quiz.objects.create(titre="Quiz", proprietaire=prof)
    for ordre in range(nombre_questions):
        question = Question.objects.create(
            question_set=banque, enonce=f"Question {ordre}"
        )
        QuizQuestion.objects.create(quiz=quiz, question=question, ordre=ordre)
    return quiz


@pytest.fixture
def quiz_10(prof):
    return _creer_quiz(prof, 10)


# --- Découpage en blocs -------------------------------------------------------


def test_decouper_en_blocs_taille_max_4():
    questions = list(range(10))
    blocs = decouper_en_blocs(questions)
    assert [len(bloc) for bloc in blocs] == [4, 4, 2]
    assert [q for bloc in blocs for q in bloc] == questions


@pytest.mark.parametrize(
    ("nombre", "tailles"),
    [
        (0, []),
        (1, [1]),
        (2, [2]),
        (3, [3]),
        (4, [4]),
        (5, [4, 1]),
        (8, [4, 4]),
        (9, [4, 4, 1]),
        (12, [4, 4, 4]),
        (13, [4, 4, 4, 1]),
    ],
)
def test_decouper_en_blocs_tailles_consecutives(nombre, tailles):
    assert [len(bloc) for bloc in decouper_en_blocs(range(nombre))] == tailles
    assert all(len(bloc) <= TAILLE_BLOC_MAX for bloc in decouper_en_blocs(range(nombre)))


def test_decouper_en_blocs_conserve_ordre():
    questions = ["a", "b", "c", "d", "e"]
    blocs = decouper_en_blocs(questions)
    assert blocs == [["a", "b", "c", "d"], ["e"]]


# --- Attribution déterministe (i_p + r) mod T_k -------------------------------


@pytest.mark.parametrize("taille", [1, 2, 3, 4])
def test_couleur_index_cycle_complet(taille):
    """Sur les `T_k` étapes, un rang donné parcourt chaque indice exactement une fois."""
    for rang in range(8):
        indices = [couleur_index_pour_etape(rang, r, taille) for r in range(taille)]
        assert sorted(indices) == list(range(taille))


def test_couleur_index_formule():
    assert couleur_index_pour_etape(0, 0, 4) == 0
    assert couleur_index_pour_etape(0, 1, 4) == 1
    assert couleur_index_pour_etape(3, 1, 4) == 0
    assert couleur_index_pour_etape(2, 2, 3) == 1


# --- Génération du code de séance ---------------------------------------------


def test_code_session_format_et_unicite(db):
    codes = {generer_code_session() for _ in range(50)}
    for code in codes:
        assert CODE_SESSION.match(code)
    assert len(codes) == 50


def test_code_session_unique_vis_a_vis_de_la_base(prof, groupe, quiz_10):
    _creer_eleves(groupe, 2)
    session = creer_seance(quiz_10, groupe, prof)
    assert CODE_SESSION.match(session.code_session)
    assert Session.objects.filter(code_session=session.code_session).count() == 1


# --- Création de séance : étapes ----------------------------------------------


def test_creation_genere_les_etapes_par_bloc(prof, groupe, quiz_10):
    _creer_eleves(groupe, 3)
    session = creer_seance(quiz_10, groupe, prof)
    steps = list(session.steps.order_by("index"))
    # 10 questions -> blocs [4, 4, 2] -> 4 + 4 + 2 = 10 étapes
    assert len(steps) == 10
    assert [step.index for step in steps] == list(range(10))
    assert [step.bloc_index for step in steps] == [0, 0, 0, 0, 1, 1, 1, 1, 2, 2]


def test_chaque_etape_affiche_toutes_les_questions_du_bloc(prof, groupe, quiz_10):
    _creer_eleves(groupe, 2)
    session = creer_seance(quiz_10, groupe, prof)
    steps = list(session.steps.order_by("index"))
    for bloc_index in {step.bloc_index for step in steps}:
        bloc_steps = [s for s in steps if s.bloc_index == bloc_index]
        reference = [q.pk for q in questions_etape(bloc_steps[0])]
        assert len(reference) == len(bloc_steps)
        for step in bloc_steps:
            assert [q.pk for q in questions_etape(step)] == reference
            assert len(questions_etape(step)) <= TAILLE_BLOC_MAX


def test_index_local_etape(prof, groupe, quiz_10):
    _creer_eleves(groupe, 1)
    session = creer_seance(quiz_10, groupe, prof)
    steps = list(session.steps.order_by("index"))
    assert [index_local_etape(s) for s in steps] == [0, 1, 2, 3, 0, 1, 2, 3, 0, 1]


# --- Répartition équilibrée des participants ----------------------------------


def test_participants_crees_pour_chaque_eleve(prof, groupe, quiz_10):
    eleves = _creer_eleves(groupe, 6)
    session = creer_seance(quiz_10, groupe, prof)
    participants = list(session.participants.order_by("pk"))
    assert len(participants) == len(eleves)
    assert {p.student_id for p in participants} == {e.pk for e in eleves}


def test_couleur_base_index_equilibree_modulo_4(prof, groupe, quiz_10):
    _creer_eleves(groupe, 10)
    session = creer_seance(quiz_10, groupe, prof)
    indices = [p.couleur_base_index for p in session.participants.order_by("pk")]
    assert indices == [position % NB_COULEURS for position in range(10)]


# --- INV-ROT-01 : réponse exactement une fois à chaque question du bloc --------


@pytest.mark.parametrize("nombre_questions", [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 13])
def test_inv_rot_01_chaque_eleve_repond_une_fois_par_question(prof, groupe, nombre_questions):
    """Sur les `T_k` étapes d'un bloc, chaque participant traite chaque question une fois."""
    eleves = _creer_eleves(groupe, 8)
    quiz = _creer_quiz(prof, nombre_questions)
    session = creer_seance(quiz, groupe, prof)

    steps = list(session.steps.order_by("index"))
    blocs = {}
    for step in steps:
        blocs.setdefault(step.bloc_index, []).append(step)

    for participant in session.participants.order_by("pk"):
        for bloc_steps in blocs.values():
            questions_du_bloc = [q.pk for q in questions_etape(bloc_steps[0])]
            repondues = [question_pour_participant(participant, s).pk for s in bloc_steps]
            # Chaque question du bloc est traitée exactement une fois.
            assert len(repondues) == len(questions_du_bloc)
            assert sorted(repondues) == sorted(questions_du_bloc)

    # Chaque élève a bien un participant.
    assert session.participants.count() == len(eleves)


def test_inv_rot_01_participants_voient_des_questions_differentes(prof, groupe):
    """Sur une étape, deux rangs distincts traitent deux questions distinctes du bloc."""
    _creer_eleves(groupe, 4)
    quiz = _creer_quiz(prof, 4)
    session = creer_seance(quiz, groupe, prof)
    step = session.steps.get(index=0)
    questions_vues = {
        question_pour_participant(p, step).pk for p in session.participants.all()
    }
    assert len(questions_vues) == 4


# --- Garde-fous de création ---------------------------------------------------


def test_creation_refusee_sans_question(prof, groupe):
    quiz_vide = Quiz.objects.create(titre="Vide", proprietaire=prof)
    _creer_eleves(groupe, 2)
    with pytest.raises(ValidationError):
        creer_seance(quiz_vide, groupe, prof)


def test_creation_refusee_si_non_proprietaire(prof, groupe, quiz_10):
    autre = User.objects.create_user(username="autre", password="secret")
    _creer_eleves(groupe, 2)
    with pytest.raises(ValidationError):
        creer_seance(quiz_10, groupe, autre)


def test_creation_transactionnelle_aucun_objet_partiel(prof, groupe):
    """Un échec de validation ne laisse ni séance ni étape ni participant derrière."""
    quiz_vide = Quiz.objects.create(titre="Vide", proprietaire=prof)
    _creer_eleves(groupe, 2)
    with pytest.raises(ValidationError):
        creer_seance(quiz_vide, groupe, prof)
    assert Session.objects.count() == 0
    assert Step.objects.count() == 0
    assert Participant.objects.count() == 0
