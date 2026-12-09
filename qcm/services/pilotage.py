"""Machine à états de `Session.statut` et contrôles professeur (SPEC.md §4, T08).

Transitions autorisées :

* ``ATTENTE`` -> ``EN_COURS`` (Démarrer) : `etape_courante_index = 0` et
  `ends_at = now + duree_etape_sec` ;
* ``EN_COURS`` -> ``PAUSE`` (Pause) : sauvegarde le temps restant arrondi au
  supérieur dans `remaining_seconds_on_pause` puis remet `ends_at = None` ;
* ``PAUSE`` -> ``EN_COURS`` (Reprendre) : `ends_at = now + remaining_seconds_on_pause` ;
* ``EN_COURS`` | ``PAUSE`` -> même statut (Ajouter temps) : ajoute `N` secondes à
  `ends_at` (en cours) ou à `remaining_seconds_on_pause` (en pause) ;
* ``EN_COURS`` | ``PAUSE`` -> ``EN_COURS`` | ``TERMINEE`` (Étape suivante,
  expiration automatique) : incrémente `etape_courante_index`, ou termine si le
  dernier index est dépassé ;
* ``EN_COURS`` | ``PAUSE`` -> même statut (Étape précédente) : décrémente
  `etape_courante_index` si `> 0` et réinitialise le minuteur de l'étape.

Toutes les fonctions acceptent un paramètre `now` injectable afin de rendre les
transitions déterministes et testables sans horloge murale.
"""

from datetime import timedelta
from math import ceil

from django.core.exceptions import ValidationError
from django.utils import timezone

from qcm.models import Session

SECONDES_AJOUT_DEFAUT = 15

STATUTS_ACTIFS = (Session.Statut.EN_COURS, Session.Statut.PAUSE)


def _now(now):
    return now if now is not None else timezone.now()


def nombre_etapes(session):
    """Nombre total d'étapes générées pour la séance."""
    return session.steps.count()


def dernier_index(session):
    """Index de la dernière étape (0 si la séance n'a aucune étape)."""
    return max(0, nombre_etapes(session) - 1)


def temps_restant(session, now=None):
    """Secondes restantes avant la fin de l'étape courante.

    - ``EN_COURS`` : arrondi supérieur de `ends_at - now`, borné à `0` ;
    - ``PAUSE`` : valeur figée dans `remaining_seconds_on_pause` ;
    - ``ATTENTE`` / ``TERMINEE`` : `0`.
    """
    if session.statut == Session.Statut.PAUSE:
        return session.remaining_seconds_on_pause or 0
    if session.statut == Session.Statut.EN_COURS and session.ends_at is not None:
        return max(0, ceil((session.ends_at - _now(now)).total_seconds()))
    return 0


def _exiger_statut(session, statuts, action):
    if session.statut not in statuts:
        raise ValidationError(
            f"Action « {action} » impossible depuis le statut {session.get_statut_display()}."
        )


def demarrer(session, now=None):
    """``ATTENTE`` -> ``EN_COURS`` : démarre l'étape 0 et lance son minuteur."""
    _exiger_statut(session, (Session.Statut.ATTENTE,), "Démarrer")
    maintenant = _now(now)
    session.etape_courante_index = 0
    session.statut = Session.Statut.EN_COURS
    session.remaining_seconds_on_pause = None
    session.ends_at = maintenant + timedelta(seconds=session.duree_etape_sec)
    session.save()
    return session


def mettre_en_pause(session, now=None):
    """``EN_COURS`` -> ``PAUSE`` : gèle le temps restant."""
    _exiger_statut(session, (Session.Statut.EN_COURS,), "Pause")
    if session.ends_at is None:
        raise ValidationError("La séance n'a pas de minuteur actif à mettre en pause.")
    restant = max(0, ceil((session.ends_at - _now(now)).total_seconds()))
    session.remaining_seconds_on_pause = restant
    session.ends_at = None
    session.statut = Session.Statut.PAUSE
    session.save()
    return session


def reprendre(session, now=None):
    """``PAUSE`` -> ``EN_COURS`` : relance le minuteur avec le temps figé."""
    _exiger_statut(session, (Session.Statut.PAUSE,), "Reprendre")
    restant = session.remaining_seconds_on_pause or 0
    session.ends_at = _now(now) + timedelta(seconds=restant)
    session.remaining_seconds_on_pause = None
    session.statut = Session.Statut.EN_COURS
    session.save()
    return session


def ajouter_temps(session, secondes=SECONDES_AJOUT_DEFAUT, now=None):
    """Ajoute `secondes` au minuteur courant sans changer le statut.

    En ``EN_COURS``, le bonus s'ajoute à `ends_at` ; en ``PAUSE``, il s'ajoute au
    temps figé `remaining_seconds_on_pause`.
    """
    _exiger_statut(session, STATUTS_ACTIFS, "Ajouter temps")
    if secondes < 0:
        raise ValidationError("Le temps ajouté doit être positif.")
    if session.statut == Session.Statut.EN_COURS:
        base = session.ends_at or _now(now)
        session.ends_at = base + timedelta(seconds=secondes)
    else:
        session.remaining_seconds_on_pause = (
            session.remaining_seconds_on_pause or 0
        ) + secondes
    session.save()
    return session


def _reinitialiser_minuteur(session, now):
    if session.statut == Session.Statut.EN_COURS:
        session.ends_at = _now(now) + timedelta(seconds=session.duree_etape_sec)
    elif session.statut == Session.Statut.PAUSE:
        session.remaining_seconds_on_pause = session.duree_etape_sec


def etape_suivante(session, now=None):
    """Passe à l'étape suivante, ou termine la séance après la dernière étape."""
    _exiger_statut(session, STATUTS_ACTIFS, "Étape suivante")
    suivante = session.etape_courante_index + 1
    if suivante > dernier_index(session):
        session.statut = Session.Statut.TERMINEE
        session.etape_courante_index = dernier_index(session)
        session.ends_at = None
        session.remaining_seconds_on_pause = None
    else:
        session.etape_courante_index = suivante
        _reinitialiser_minuteur(session, now)
    session.save()
    return session


def etape_precedente(session, now=None):
    """Revient à l'étape précédente et réinitialise le minuteur de l'étape."""
    _exiger_statut(session, STATUTS_ACTIFS, "Étape précédente")
    if session.etape_courante_index > 0:
        session.etape_courante_index -= 1
    _reinitialiser_minuteur(session, now)
    session.save()
    return session


def terminer(session, now=None):
    """Termine immédiatement la séance et désactive le minuteur."""
    _exiger_statut(
        session,
        (Session.Statut.ATTENTE, Session.Statut.EN_COURS, Session.Statut.PAUSE),
        "Terminer",
    )
    session.statut = Session.Statut.TERMINEE
    session.ends_at = None
    session.remaining_seconds_on_pause = None
    session.save()
    return session


def actualiser_etat(session, now=None):
    """Applique l'expiration automatique du minuteur.

    Tant que ``statut == EN_COURS`` et ``now >= ends_at``, avance d'une étape en
    conservant la cadence (`ends_at + duree_etape_sec`) ; si le dernier index est
    dépassé, la séance bascule en ``TERMINEE`` avec `ends_at = None`. Une séance
    en ``PAUSE`` ne s'expire jamais : son minuteur est figé.
    """
    maintenant = _now(now)
    if session.statut != Session.Statut.EN_COURS or session.ends_at is None:
        return session

    modifie = False
    while session.statut == Session.Statut.EN_COURS and maintenant >= session.ends_at:
        suivante = session.etape_courante_index + 1
        if suivante > dernier_index(session):
            session.statut = Session.Statut.TERMINEE
            session.etape_courante_index = dernier_index(session)
            session.ends_at = None
            session.remaining_seconds_on_pause = None
            break
        session.etape_courante_index = suivante
        session.ends_at = session.ends_at + timedelta(seconds=session.duree_etape_sec)
        modifie = True

    if modifie or session.statut == Session.Statut.TERMINEE:
        session.save()
    return session
