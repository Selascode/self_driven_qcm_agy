"""État de séance exposé à l'élève pour le polling (`T10`, `INV-SEC-01`).

Le payload est strictement minimal : il ne contient jamais `enonce`, `texte`,
`est_correct` ni `reponse`. Seuls le statut, la position, la couleur/symbole
assignés et la présence d'une réponse sont transmis au téléphone.
"""

from qcm.couleurs import NB_COULEURS, couleur_hex, symbole
from qcm.models import Answer
from qcm.services.seance import (
    couleur_index_pour_etape,
    index_local_etape,
    questions_etape,
)


def _etape_courante(session):
    """Étape active de la séance, ou `None` si l'index ne correspond à aucune étape."""
    return session.steps.filter(index=session.etape_courante_index).first()


def etat_pour_participant(session, participant):
    """Construit le payload de polling du participant authentifié (8 clés).

    `couleur_index` suit la rotation `(i_p + r) mod T_k` : il désigne la question
    locale que l'élève doit traiter sur l'étape courante.
    """
    step = _etape_courante(session)
    couleur_index = participant.couleur_base_index % NB_COULEURS
    nb_choix = 0
    deja_repondu = False

    if step is not None:
        questions = questions_etape(step)
        if questions:
            couleur_index = couleur_index_pour_etape(
                participant.couleur_base_index,
                index_local_etape(step),
                len(questions),
            )
            question = questions[couleur_index]
            nb_choix = question.choices.count()
            deja_repondu = Answer.objects.filter(
                participant=participant, step=step, question=question
            ).exists()

    return {
        "statut": session.statut,
        "step_index": session.etape_courante_index,
        "ends_at": session.ends_at.isoformat() if session.ends_at else None,
        "couleur_index": couleur_index,
        "couleur_hex": couleur_hex(couleur_index),
        "symbole": symbole(couleur_index),
        "nb_choix": nb_choix,
        "deja_repondu": deja_repondu,
    }
