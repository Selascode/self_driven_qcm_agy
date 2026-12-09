"""Mode papier : saisie manuelle et fusion stricte (`T17`, `INV-PAP-01`).

Règle de fusion : une réponse existante `source='APPLI'` pour un couple
`(participant, question)` n'est **jamais** écrasée par une saisie `PAPIER`.
Seules les réponses papier peuvent être corrigées par une nouvelle saisie
papier, afin de rester utilisable en cas d'erreur de report.
"""

from __future__ import annotations

from dataclasses import dataclass
from uuid import uuid4

from django.utils import timezone

from qcm.models import Answer
from qcm.services.reponses import ErreurReponse, normaliser_choix

LONGUEUR_ID_PAPIER_MAX = 64


@dataclass(frozen=True)
class ResultatPapier:
    """Bilan d'une saisie papier.

    * `answer` : réponse finale en base (application ou papier) ;
    * `creee` : `True` si une nouvelle réponse papier a été créée ;
    * `ignoree_application` : `True` si une réponse `APPLI` a primé (`INV-PAP-01`).
    """

    answer: Answer
    creee: bool
    ignoree_application: bool


def _step_pour_question(session, question):
    """Première étape de la séance contenant `question`."""
    return (
        session.steps.filter(step_questions__question=question)
        .order_by("index", "pk")
        .first()
    )


def _id_client_papier(participant, question):
    """Identifiant unique et borné pour une réponse papier."""
    identifiant = (
        f"papier:{participant.pk}:{question.pk}:{uuid4().hex[:20]}"
    )
    return identifiant[:LONGUEUR_ID_PAPIER_MAX]


def _question_de_la_seance(session, question):
    return session.quiz.quiz_questions.filter(question=question).exists()


def enregistrer_reponse_papier(participant, question, choix, now=None):
    """Enregistre ou corrige une réponse papier sans écraser une réponse APPLI.

    Retourne un `ResultatPapier`. Lève `ErreurReponse` (`400`) si la question
    n'appartient pas au QCM de la séance ou si les choix sont invalides.
    """
    session = participant.session
    if not _question_de_la_seance(session, question):
        raise ErreurReponse(
            "Cette question n'appartient pas au QCM de la séance.", statut=400
        )

    selection = normaliser_choix(choix, question.choices.count())
    existantes = list(
        Answer.objects.filter(participant=participant, question=question).order_by(
            "soumis_at", "pk"
        )
    )
    application = next(
        (answer for answer in existantes if answer.source == Answer.Source.APPLI),
        None,
    )
    if application is not None:
        # INV-PAP-01 : l'application prime toujours, on ne touche à rien.
        return ResultatPapier(
            answer=application, creee=False, ignoree_application=True
        )

    instant = now or timezone.now()
    if existantes:
        answer = existantes[0]
        answer.choix_selectionnes = selection
        answer.soumis_at = instant
        answer.save(update_fields=["choix_selectionnes", "soumis_at"])
        return ResultatPapier(answer=answer, creee=False, ignoree_application=False)

    step = _step_pour_question(session, question)
    if step is None:
        raise ErreurReponse(
            "Aucune étape de la séance ne contient cette question.", statut=400
        )

    answer = Answer.objects.create(
        participant=participant,
        step=step,
        question=question,
        choix_selectionnes=selection,
        id_client=_id_client_papier(participant, question),
        source=Answer.Source.PAPIER,
        soumis_at=instant,
    )
    return ResultatPapier(answer=answer, creee=True, ignoree_application=False)
