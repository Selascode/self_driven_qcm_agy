"""Oracle du modèle de données canonique (ticket T02, SPEC.md §3)."""

from decimal import Decimal

import pytest
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.utils import timezone

from qcm.models import (
    Answer,
    Choice,
    Groupe,
    Participant,
    Question,
    QuestionSet,
    Quiz,
    QuizQuestion,
    Session,
    Step,
    StepQuestion,
    Student,
)

User = get_user_model()


# --- Fixtures -----------------------------------------------------------------


@pytest.fixture
def prof(db):
    return User.objects.create_user(username="prof", password="secret")


@pytest.fixture
def groupe(prof):
    return Groupe.objects.create(nom="PAO-2026", proprietaire=prof)


@pytest.fixture
def student(groupe):
    return Student.objects.create(
        groupe=groupe,
        nom="Dupont",
        prenom="Marie",
        code_etudiant="MARIE-DUP33",
    )


@pytest.fixture
def question_set(prof):
    return QuestionSet.objects.create(titre="Banque PAO", proprietaire=prof)


def _question(question_set, enonce="Question ?", type_question="UNIQUE"):
    return Question.objects.create(
        question_set=question_set,
        enonce=enonce,
        type_question=type_question,
    )


def _ajouter_choix(question, nombre, corrects=(0,)):
    Choice.objects.bulk_create(
        [
            Choice(
                question=question,
                ordre=i,
                texte=f"Choix {i}",
                est_correct=i in corrects,
            )
            for i in range(nombre)
        ]
    )
    return list(question.choices.order_by("ordre"))


@pytest.fixture
def quiz(prof):
    return Quiz.objects.create(titre="Quiz 1", proprietaire=prof)


@pytest.fixture
def session(quiz, groupe, prof):
    return Session.objects.create(
        quiz=quiz,
        groupe=groupe,
        proprietaire=prof,
        code_session="ABC123",
    )


@pytest.fixture
def step(session):
    return Step.objects.create(session=session, index=0, bloc_index=0)


@pytest.fixture
def participant(session, student):
    return Participant.objects.create(session=session, student=student, couleur_base_index=1)


# --- Groupe / Student ---------------------------------------------------------


def test_groupe_champs(prof):
    groupe = Groupe.objects.create(nom="Groupe A", proprietaire=prof)
    assert groupe.nom == "Groupe A"
    assert groupe.proprietaire == prof
    assert str(groupe) == "Groupe A"


def test_student_champs_et_identifiant_insa_optionnel(groupe):
    etudiant = Student.objects.create(
        groupe=groupe,
        nom="Martin",
        prenom="Luc",
        code_etudiant="LUC-MAR12",
    )
    assert etudiant.identifiant_insa in (None, "")
    assert etudiant.groupe == groupe
    assert "LUC-MAR12" in str(etudiant)


def test_student_code_etudiant_unique(groupe):
    Student.objects.create(
        groupe=groupe, nom="A", prenom="B", code_etudiant="UNIQUE-01"
    )
    with pytest.raises(IntegrityError), transaction.atomic():
        Student.objects.create(
            groupe=groupe, nom="C", prenom="D", code_etudiant="UNIQUE-01"
        )


def test_student_identifiant_insa_renseignable(groupe):
    etudiant = Student.objects.create(
        groupe=groupe,
        nom="Petit",
        prenom="Ana",
        code_etudiant="ANA-PET55",
        identifiant_insa="insa-2026-001",
    )
    etudiant.refresh_from_db()
    assert etudiant.identifiant_insa == "insa-2026-001"


# --- QuestionSet / Question / Choice ------------------------------------------


def test_question_set_champs(prof):
    qs = QuestionSet.objects.create(titre="Set 1", proprietaire=prof)
    assert qs.titre == "Set 1"
    assert qs.proprietaire == prof
    assert str(qs) == "Set 1"


def test_question_defauts(question_set):
    question = _question(question_set)
    assert question.type_question == Question.TypeQuestion.UNIQUE
    assert question.facteur_penalite == Decimal("0.5")
    assert not question.image
    assert "Question ?" in str(question)


def test_question_facteur_penalite_decimal(question_set):
    question = Question.objects.create(
        question_set=question_set,
        enonce="Texte",
        facteur_penalite=Decimal("0.25"),
    )
    question.refresh_from_db()
    assert question.facteur_penalite == Decimal("0.25")


def test_question_type_invalide_refuse(question_set):
    question = Question(
        question_set=question_set,
        enonce="Texte",
        type_question="TRIPLE",
    )
    with pytest.raises(ValidationError):
        question.full_clean()


def test_question_type_multiple_accepte(question_set):
    question = _question(question_set, type_question=Question.TypeQuestion.MULTIPLE)
    assert question.type_question == "MULTIPLE"


def test_choice_ordre_hors_bornes_refuse(question_set):
    question = _question(question_set)
    with pytest.raises(ValidationError):
        Choice(question=question, ordre=6, texte="X", est_correct=False).full_clean()
    with pytest.raises(ValidationError):
        Choice(question=question, ordre=-1, texte="X", est_correct=False).full_clean()


def test_choice_deux_a_six_choix(question_set):
    # 1 choix => invalide
    une_seule = _question(question_set)
    _ajouter_choix(une_seule, 1)
    with pytest.raises(ValidationError):
        une_seule.full_clean()

    # 7 choix => invalide
    trop = _question(question_set)
    _ajouter_choix(trop, 7)
    with pytest.raises(ValidationError):
        trop.full_clean()

    # 2 à 6 choix => valide
    for nombre in (2, 4, 6):
        valide = _question(question_set)
        _ajouter_choix(valide, nombre)
        valide.full_clean()  # ne doit pas lever


def test_question_au_moins_un_choix_correct(question_set):
    sans_correct = _question(question_set)
    _ajouter_choix(sans_correct, 3, corrects=())
    with pytest.raises(ValidationError):
        sans_correct.full_clean()

    avec_correct = _question(question_set)
    _ajouter_choix(avec_correct, 3, corrects=(2,))
    avec_correct.full_clean()


# --- Quiz / QuizQuestion ------------------------------------------------------


def test_quiz_questions_ordonnees(prof, question_set):
    quiz = Quiz.objects.create(titre="Quiz", proprietaire=prof)
    q1 = _question(question_set, enonce="Q1")
    q2 = _question(question_set, enonce="Q2")
    QuizQuestion.objects.create(quiz=quiz, question=q2, ordre=1)
    QuizQuestion.objects.create(quiz=quiz, question=q1, ordre=0)
    ordonnees = list(quiz.questions.all())
    assert [q.enonce for q in ordonnees] == ["Q1", "Q2"]


def test_quiz_question_unique_together(quiz, question_set):
    question = _question(question_set)
    QuizQuestion.objects.create(quiz=quiz, question=question, ordre=0)
    with pytest.raises(IntegrityError), transaction.atomic():
        QuizQuestion.objects.create(quiz=quiz, question=question, ordre=1)


# --- Session ------------------------------------------------------------------


def test_session_defauts(session):
    assert session.statut == Session.Statut.ATTENTE
    assert session.etape_courante_index == 0
    assert session.duree_etape_sec == 30
    assert session.ends_at is None
    assert session.remaining_seconds_on_pause is None


def test_session_code_unique(quiz, groupe, prof, session):
    with pytest.raises(IntegrityError), transaction.atomic():
        Session.objects.create(
            quiz=quiz, groupe=groupe, proprietaire=prof, code_session="ABC123"
        )


def test_session_code_format_valide(quiz, groupe, prof):
    valide = Session(quiz=quiz, groupe=groupe, proprietaire=prof, code_session="Z9Y8X7")
    valide.full_clean()

    invalide = Session(quiz=quiz, groupe=groupe, proprietaire=prof, code_session="abc")
    with pytest.raises(ValidationError):
        invalide.full_clean()


def test_session_statuts_disponibles():
    assert set(Session.Statut.values) == {"ATTENTE", "EN_COURS", "PAUSE", "TERMINEE"}


def test_session_champs_optionnels(session):
    session.ends_at = timezone.now()
    session.remaining_seconds_on_pause = 12
    session.save()
    session.refresh_from_db()
    assert session.ends_at is not None
    assert session.remaining_seconds_on_pause == 12


# --- Step / StepQuestion ------------------------------------------------------


def test_step_champs(step, session):
    assert step.session == session
    assert step.index == 0
    assert step.bloc_index == 0


def test_step_questions_ordonnees(step, question_set):
    q1 = _question(question_set, enonce="Q1")
    q2 = _question(question_set, enonce="Q2")
    StepQuestion.objects.create(step=step, question=q2, ordre=1)
    StepQuestion.objects.create(step=step, question=q1, ordre=0)
    assert [q.enonce for q in step.questions.all()] == ["Q1", "Q2"]


def test_step_question_unique_together(step, question_set):
    question = _question(question_set)
    StepQuestion.objects.create(step=step, question=question, ordre=0)
    with pytest.raises(IntegrityError), transaction.atomic():
        StepQuestion.objects.create(step=step, question=question, ordre=1)


def test_step_une_a_quatre_questions(step, question_set):
    questions = [_question(question_set, enonce=f"Q{i}") for i in range(5)]

    # 0 question => invalide
    with pytest.raises(ValidationError):
        step.full_clean()

    # 1 à 4 questions => valide
    for i in range(4):
        StepQuestion.objects.create(step=step, question=questions[i], ordre=i)
        step.full_clean()

    # 5 questions => invalide
    StepQuestion.objects.create(step=step, question=questions[4], ordre=4)
    with pytest.raises(ValidationError):
        step.full_clean()


# --- Participant --------------------------------------------------------------


def test_participant_defauts(session, student):
    participant = Participant.objects.create(session=session, student=student)
    assert participant.couleur_base_index == 0
    assert participant.cookie_appareil is None
    assert participant.connecte is False
    assert participant.derniere_activite is None


def test_participant_unique_together(session, student, participant):
    with pytest.raises(IntegrityError), transaction.atomic():
        Participant.objects.create(session=session, student=student, couleur_base_index=2)


# --- Answer -------------------------------------------------------------------


def _answer(participant, step, question, id_client="id-1", **kwargs):
    kwargs.setdefault("choix_selectionnes", ["A"])
    return Answer.objects.create(
        participant=participant,
        step=step,
        question=question,
        id_client=id_client,
        **kwargs,
    )


def test_answer_defauts(participant, step, question_set):
    question = _question(question_set)
    answer = _answer(participant, step, question)
    assert answer.source == Answer.Source.APPLI
    assert answer.choix_selectionnes == ["A"]
    assert answer.soumis_at is not None


def test_answer_source_papier(participant, step, question_set):
    question = _question(question_set)
    answer = _answer(participant, step, question, source=Answer.Source.PAPIER)
    assert answer.source == "PAPIER"


def test_answer_id_client_unique(participant, step, question_set):
    question = _question(question_set)
    _answer(participant, step, question, id_client="dup")
    with pytest.raises(IntegrityError), transaction.atomic():
        _answer(participant, step, question, id_client="dup")


def test_answer_unique_together(participant, step, question_set):
    question = _question(question_set)
    _answer(participant, step, question, id_client="first")
    with pytest.raises(IntegrityError), transaction.atomic():
        _answer(participant, step, question, id_client="second")


def test_answer_choix_selectionnes_json(participant, step, question_set):
    question = _question(question_set)
    answer = _answer(participant, step, question, choix_selectionnes=["A", "B"])
    answer.refresh_from_db()
    assert answer.choix_selectionnes == ["A", "B"]


# --- Cohérence globale --------------------------------------------------------


def test_dix_entites_canoniques_presentes():
    for modele in (
        Groupe,
        Student,
        QuestionSet,
        Question,
        Choice,
        Quiz,
        QuizQuestion,
        Session,
        Step,
        Participant,
        Answer,
    ):
        assert modele._meta.app_label == "qcm"
