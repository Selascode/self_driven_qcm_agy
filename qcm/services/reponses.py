"""Soumission des réponses élève (`T11`, `INV-SEC` et `INV-SEC-01`).

Une réponse est définitive pour le triplet `(participant, step, question)` :

* une seconde soumission avec un **autre** `id_client` est refusée (`409`) ;
* une soumission répétée avec le **même** `id_client` est idempotente (`200`) ;
* toute réponse hors fenêtre (`statut != EN_COURS` ou `now > ends_at`) est refusée
  avec une tolérance technique de `0 ms` sur `ends_at`.

Le service ne renvoie jamais le contenu de la question : il travaille uniquement
sur les lettres de choix (`A..F`) et l'identifiant de question côté serveur.
"""

from __future__ import annotations

from django.db import IntegrityError, transaction
from django.utils import timezone

from qcm.models import Answer, Session
from qcm.services.seance import question_pour_participant

LETTRES_CHOIX = "ABCDEF"
LONGUEUR_ID_CLIENT_MAX = 64
MESSAGE_HORS_DELAI = "Le temps de réponse est écoulé."
MESSAGE_SEANCE_FERMEE = "La séance est terminée."
MESSAGE_SEANCE_INACTIVE = "La séance n'accepte pas de réponse pour le moment."
MESSAGE_DEJA_REPONDU = "Une réponse définitive existe déjà pour cette question."
MESSAGE_ETAPE_PERIMEE = "L'étape a changé : rechargez la page."
MESSAGE_ETAPE_INCONNUE = "Étape inconnue pour cette séance."
MESSAGE_CHOIX_INVALIDE = "Choix de réponse invalide."
MESSAGE_ID_CLIENT_INVALIDE = "Identifiant de soumission invalide."


class ErreurReponse(Exception):
    """Refus de soumission portant un message explicite et un statut HTTP."""

    def __init__(self, message, statut=400):
        super().__init__(message)
        self.message = message
        self.statut = statut


def _now(now):
    return now if now is not None else timezone.now()


def normaliser_choix(choix, nombre_choix):
    """Normalise `["b", "A"]` en lettres majuscules triées et valides.

    Accepte également des entiers d'ordre (`0..5`). Une sélection vide reste vide
    (abstention). Tout doublon, lettre hors `A..F` ou lettre absente de la
    question est refusé par `ErreurReponse` (`400`).
    """
    if choix is None:
        choix = []
    if not isinstance(choix, (list, tuple)):
        raise ErreurReponse(MESSAGE_CHOIX_INVALIDE, statut=400)

    lettres = []
    for element in choix:
        if isinstance(element, bool):
            raise ErreurReponse(MESSAGE_CHOIX_INVALIDE, statut=400)
        if isinstance(element, int):
            if not 0 <= element < len(LETTRES_CHOIX):
                raise ErreurReponse(MESSAGE_CHOIX_INVALIDE, statut=400)
            lettre = LETTRES_CHOIX[element]
        elif isinstance(element, str):
            lettre = element.strip().upper()
            if len(lettre) != 1 or lettre not in LETTRES_CHOIX:
                raise ErreurReponse(MESSAGE_CHOIX_INVALIDE, statut=400)
        else:
            raise ErreurReponse(MESSAGE_CHOIX_INVALIDE, statut=400)
        if lettre in lettres:
            raise ErreurReponse(MESSAGE_CHOIX_INVALIDE, statut=400)
        lettres.append(lettre)

    disponibles = {
        chr(ord("A") + ordre)
        for ordre in range(max(0, min(nombre_choix, len(LETTRES_CHOIX))))
    }
    if any(lettre not in disponibles for lettre in lettres):
        raise ErreurReponse(MESSAGE_CHOIX_INVALIDE, statut=400)
    return sorted(lettres)


def _valider_id_client(id_client):
    if not isinstance(id_client, str):
        raise ErreurReponse(MESSAGE_ID_CLIENT_INVALIDE, statut=400)
    identifiant = id_client.strip()
    if not identifiant or len(identifiant) > LONGUEUR_ID_CLIENT_MAX:
        raise ErreurReponse(MESSAGE_ID_CLIENT_INVALIDE, statut=400)
    return identifiant


def _valider_step_index(step_index):
    if isinstance(step_index, bool) or not isinstance(step_index, int) or step_index < 0:
        raise ErreurReponse("Numéro d'étape invalide.", statut=400)
    return step_index


def _verifier_fenetre(session, now):
    """Refuse toute soumission hors `EN_COURS` ou au-delà de `ends_at` (0 ms)."""
    if session.statut == Session.Statut.TERMINEE:
        raise ErreurReponse(MESSAGE_SEANCE_FERMEE, statut=410)
    if session.statut != Session.Statut.EN_COURS:
        raise ErreurReponse(MESSAGE_SEANCE_INACTIVE, statut=403)
    if session.ends_at is None or _now(now) > session.ends_at:
        raise ErreurReponse(MESSAGE_HORS_DELAI, statut=410)


def _answer_existante(participant, step, question):
    return Answer.objects.filter(
        participant=participant, step=step, question=question
    ).first()


def enregistrer_reponse(participant, step_index, choix, id_client, now=None):
    """Enregistre une réponse `APPLI` et retourne `(answer, creee)`.

    L'idempotence est évaluée en premier sur `id_client` : un retry réseau tardif
    reste un succès (`200`) même si l'étape a changé ou si le délai est écoulé.
    """
    identifiant = _valider_id_client(id_client)

    deja = Answer.objects.filter(id_client=identifiant).first()
    if deja is not None:
        if deja.participant_id != participant.pk:
            raise ErreurReponse(MESSAGE_DEJA_REPONDU, statut=409)
        return deja, False

    index = _valider_step_index(step_index)
    session = participant.session
    step = session.steps.filter(index=index).first()
    if step is None:
        raise ErreurReponse(MESSAGE_ETAPE_INCONNUE, statut=404)
    if index != session.etape_courante_index:
        raise ErreurReponse(MESSAGE_ETAPE_PERIMEE, statut=409)

    _verifier_fenetre(session, now)

    question = question_pour_participant(participant, step)
    nombre_choix = question.choices.count()
    selection = normaliser_choix(choix, nombre_choix)

    existante = _answer_existante(participant, step, question)
    if existante is not None:
        raise ErreurReponse(MESSAGE_DEJA_REPONDU, statut=409)

    try:
        with transaction.atomic():
            answer = Answer.objects.create(
                participant=participant,
                step=step,
                question=question,
                choix_selectionnes=selection,
                id_client=identifiant,
                source=Answer.Source.APPLI,
                soumis_at=_now(now),
            )
    except IntegrityError:
        # Course entre deux retries concurrents : on renvoie l'état final.
        gagnante = Answer.objects.filter(id_client=identifiant).first()
        if gagnante is not None:
            return gagnante, False
        raise ErreurReponse(MESSAGE_DEJA_REPONDU, statut=409) from None
    return answer, True
