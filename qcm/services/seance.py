"""Création de séance et algorithme de rotation par blocs (SPEC.md §4).

Invariant couvert : `INV-ROT-01`. Le quiz est partitionné en blocs consécutifs
de taille maximale 4. Chaque bloc `B_k` (taille `T_k`) génère `T_k` étapes qui
affichent toutes les `T_k` questions du bloc. Un participant de rang `i_p`
répond, à l'étape locale `r`, à la question locale `(i_p + r) mod T_k` : sur les
`T_k` étapes du bloc, il traite donc chaque question exactement une fois.
"""

import secrets

from django.core.exceptions import ValidationError
from django.db import transaction

from qcm.couleurs import NB_COULEURS
from qcm.models import Participant, Session, Step, StepQuestion

TAILLE_BLOC_MAX = 4
LONGUEUR_CODE_SESSION = 6
ALPHABET_CODE_SESSION = "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"
_ESSAIS_CODE_SESSION = 1000


def generer_code_session():
    """Retourne un code de séance unique de 6 caractères alphanumériques majuscules."""
    for _ in range(_ESSAIS_CODE_SESSION):
        code = "".join(
            secrets.choice(ALPHABET_CODE_SESSION) for _ in range(LONGUEUR_CODE_SESSION)
        )
        if not Session.objects.filter(code_session=code).exists():
            return code
    raise RuntimeError("Impossible de générer un code de séance unique.")


def decouper_en_blocs(questions, taille_max=TAILLE_BLOC_MAX):
    """Partitionne une liste ordonnée en blocs consécutifs de taille au plus `taille_max`."""
    if taille_max < 1:
        raise ValueError("La taille maximale d'un bloc doit être au moins 1.")
    questions = list(questions)
    return [questions[i:i + taille_max] for i in range(0, len(questions), taille_max)]


def couleur_index_pour_etape(rang, index_local, taille_bloc):
    """Attribution déterministe `(i_p + r) mod T_k` (SPEC.md §4.3)."""
    if taille_bloc < 1:
        raise ValueError("La taille du bloc doit être au moins 1.")
    return (rang + index_local) % taille_bloc


def _questions_ordonnees(quiz):
    """Questions du QCM triées par `ordre` de composition."""
    return [
        liaison.question
        for liaison in quiz.quiz_questions.select_related("question").order_by("ordre", "pk")
    ]


def _creer_etapes(session, blocs):
    """Crée les `T_k` étapes de chaque bloc, chacune affichant les questions du bloc."""
    index_global = 0
    for bloc_index, bloc in enumerate(blocs):
        for _ in range(len(bloc)):
            step = Step.objects.create(
                session=session, index=index_global, bloc_index=bloc_index
            )
            StepQuestion.objects.bulk_create(
                [
                    StepQuestion(step=step, question=question, ordre=ordre)
                    for ordre, question in enumerate(bloc)
                ]
            )
            index_global += 1


def _creer_participants(session, groupe):
    """Crée un participant par élève avec `couleur_base_index` équilibré modulo 4."""
    for position, student in enumerate(groupe.students.order_by("pk")):
        Participant.objects.create(
            session=session,
            student=student,
            couleur_base_index=position % NB_COULEURS,
        )


def creer_seance(quiz, groupe, proprietaire, duree_etape_sec=30):
    """Crée une séance complète : code, étapes de rotation et participants.

    - `code_session` aléatoire unique de 6 caractères ;
    - partition des questions en blocs de taille max 4 puis génération des étapes ;
    - un `Participant` par élève du groupe, `couleur_base_index` équilibré modulo 4.

    Le professeur doit être propriétaire du QCM et du groupe.
    """
    if quiz.proprietaire_id != proprietaire.pk:
        raise ValidationError("Le QCM n'appartient pas au professeur.")
    if groupe.proprietaire_id != proprietaire.pk:
        raise ValidationError("Le groupe n'appartient pas au professeur.")

    questions = _questions_ordonnees(quiz)
    if not questions:
        raise ValidationError(
            "Un QCM doit contenir au moins une question pour créer une séance."
        )

    blocs = decouper_en_blocs(questions)
    with transaction.atomic():
        session = Session.objects.create(
            quiz=quiz,
            groupe=groupe,
            proprietaire=proprietaire,
            code_session=generer_code_session(),
            duree_etape_sec=duree_etape_sec,
        )
        _creer_etapes(session, blocs)
        _creer_participants(session, groupe)
    return session


def index_local_etape(step):
    """Indice local `r` (0..T_k-1) de l'étape au sein de son bloc."""
    debut_bloc = step.session.steps.filter(bloc_index__lt=step.bloc_index).count()
    return step.index - debut_bloc


def questions_etape(step):
    """Questions d'une étape, triées par ordre local."""
    return [
        liaison.question
        for liaison in step.step_questions.select_related("question").order_by("ordre", "pk")
    ]


def question_pour_participant(participant, step):
    """Question que `participant` doit traiter sur cette étape (rotation déterministe)."""
    questions = questions_etape(step)
    taille = len(questions)
    if taille == 0:
        raise ValueError("L'étape ne contient aucune question.")
    local = couleur_index_pour_etape(
        participant.couleur_base_index, index_local_etape(step), taille
    )
    return questions[local]
