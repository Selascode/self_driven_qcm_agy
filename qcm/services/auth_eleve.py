"""Connexion élève et verrouillage par appareil (SPEC.md §5, `INV-SEC`).

Chaque participant est lié à un appareil par un jeton aléatoire signé conservé
dans `Participant.cookie_appareil` et déposé dans un cookie `HttpOnly`
(`SameSite=Lax`). Une première connexion verrouille l'identifiant : une autre
machine est refusée (`HTTP 403`), et un même appareil ne peut pas changer
d'élève sur une séance donnée tant que le professeur n'a pas réinitialisé
l'accès.
"""

import secrets

from django.core import signing
from django.db import transaction
from django.utils import timezone

from qcm.models import Participant, Student

COOKIE_APPAREIL = "qcm_appareil"
DUREE_COOKIE_SECONDES = 12 * 60 * 60
_SEL_JETON = "qcm.appareil"

MESSAGE_AUTRE_APPAREIL = (
    "Identifiant déjà connecté sur un autre appareil. "
    "Demandez au professeur de réinitialiser votre accès."
)
MESSAGE_CHANGEMENT_ELEVE = (
    "Cet appareil est déjà associé à un autre élève pour cette séance. "
    "Demandez au professeur de réinitialiser votre accès."
)


class ErreurAccesEleve(Exception):
    """Refus de connexion élève portant un message explicite et un statut HTTP."""

    def __init__(self, message, statut=403):
        super().__init__(message)
        self.message = message
        self.statut = statut


def generer_jeton_appareil():
    """Retourne un jeton aléatoire signé, utilisable comme cookie d'appareil."""
    return signing.dumps(secrets.token_urlsafe(24), salt=_SEL_JETON)


def jeton_du_cookie(request):
    """Retourne le jeton d'appareil signé du navigateur, ou `None` s'il est absent/invalide."""
    valeur = (getattr(request, "COOKIES", None) or {}).get(COOKIE_APPAREIL)
    if not valeur:
        return None
    try:
        signing.loads(valeur, salt=_SEL_JETON)
    except signing.BadSignature:
        return None
    return valeur


def participant_du_cookie(request, session):
    """Participant de `session` lié au cookie d'appareil courant, sinon `None`."""
    jeton = jeton_du_cookie(request)
    if not jeton:
        return None
    return (
        session.participants.select_related("student")
        .filter(cookie_appareil=jeton)
        .first()
    )


def _participant_de_la_seance(session, code_etudiant):
    """Participant correspondant à `code_etudiant`, ou erreur explicite `404`."""
    code = (code_etudiant or "").strip()
    participant = (
        Participant.objects.select_related("student")
        .filter(session=session, student__code_etudiant__iexact=code)
        .first()
        if code
        else None
    )
    if participant is None:
        raise ErreurAccesEleve(
            "Code étudiant inconnu pour cette séance.", statut=404
        )
    return participant


def connecter_eleve(session, code_etudiant, jeton_present=None, now=None):
    """Connecte un élève et verrouille son identifiant sur l'appareil.

    Retourne `(participant, jeton, premiere_connexion)`. Lève
    `ErreurAccesEleve` (403) en cas de conflit d'appareil ou de changement
    d'élève sur le même appareil.
    """
    with transaction.atomic():
        participant = _participant_de_la_seance(session, code_etudiant)
        # Un même cookie ne peut pas représenter deux élèves d'une même séance.
        if jeton_present:
            autre = (
                Participant.objects.filter(
                    session=session, cookie_appareil=jeton_present
                )
                .exclude(pk=participant.pk)
                .exists()
            )
            if autre:
                raise ErreurAccesEleve(MESSAGE_CHANGEMENT_ELEVE, statut=403)

        if participant.cookie_appareil:
            if jeton_present and participant.cookie_appareil == jeton_present:
                participant.connecte = True
                participant.derniere_activite = now or timezone.now()
                participant.save(update_fields=["connecte", "derniere_activite"])
                return participant, jeton_present, False
            raise ErreurAccesEleve(MESSAGE_AUTRE_APPAREIL, statut=403)

        jeton = jeton_present or generer_jeton_appareil()
        participant.cookie_appareil = jeton
        participant.connecte = True
        participant.derniere_activite = now or timezone.now()
        participant.save(
            update_fields=["cookie_appareil", "connecte", "derniere_activite"]
        )
        return participant, jeton, True


# Alias attendu par la spécification : « rejoindre » côté service métier.
rejoindre = connecter_eleve


def reinitialiser_appareil(participant):
    """Libère l'appareil d'un participant pour autoriser une nouvelle connexion."""
    participant.cookie_appareil = None
    participant.connecte = False
    participant.save(update_fields=["cookie_appareil", "connecte"])
    return participant


def student_de_la_seance(session, code_etudiant):
    """Élève du groupe de `session` correspondant à `code_etudiant` (ou `None`)."""
    code = (code_etudiant or "").strip()
    if not code:
        return None
    return Student.objects.filter(
        groupe=session.groupe, code_etudiant__iexact=code
    ).first()
