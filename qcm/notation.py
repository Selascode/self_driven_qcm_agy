"""Fonctions pures de calcul des notes (SPEC.md §6).

Aucune dépendance HTTP ou base de données : les identifiants de choix peuvent être
des lettres (`"A"`) ou des entiers.
"""

from __future__ import annotations

from collections.abc import Iterable
from decimal import Decimal

UNIQUE = "UNIQUE"
MULTIPLE = "MULTIPLE"

PENALITE_DEFAUT = Decimal("0.5")


def _ensemble(choix: Iterable | None) -> set:
    """Normalise une sélection (éventuellement `None`) en `set`."""
    if choix is None:
        return set()
    return set(choix)


def score_unique(
    corrects: Iterable,
    selection: Iterable,
    facteur_penalite: Decimal = PENALITE_DEFAUT,
) -> float:
    """Score d'une question `UNIQUE` : +1.0 exact, 0.0 abstention, -penalite sinon."""
    bons = _ensemble(corrects)
    choisis = _ensemble(selection)
    if not choisis:
        return 0.0
    if choisis == bons:
        return 1.0
    return -float(facteur_penalite)


def score_multiple(
    corrects: Iterable,
    selection: Iterable,
    facteur_penalite: Decimal = PENALITE_DEFAUT,
) -> float:
    """Score d'une question `MULTIPLE` (proportionnel, pénalisé si choix faux)."""
    bons = _ensemble(corrects)
    choisis = _ensemble(selection)
    if not choisis:
        return 0.0
    if choisis - bons:
        return -float(facteur_penalite)
    return len(choisis) / len(bons)


def score_question(
    type_question: str,
    corrects: Iterable,
    selection: Iterable,
    facteur_penalite: Decimal = PENALITE_DEFAUT,
) -> float:
    """Aiguille vers `score_unique` ou `score_multiple` selon `type_question`."""
    if type_question == UNIQUE:
        return score_unique(corrects, selection, facteur_penalite)
    if type_question == MULTIPLE:
        return score_multiple(corrects, selection, facteur_penalite)
    raise ValueError(f"Type de question inconnu : {type_question!r}")


def note_finale(scores: Iterable[float]) -> float:
    """Note brute de séance : somme des scores, bornée à un minimum de 0."""
    total = sum(float(score) for score in scores)
    return max(0.0, total)


def note_sur_20(note_brute: float, nombre_questions: int) -> float:
    """Convertit une note brute sur `/20` proportionnellement au nombre de questions."""
    if nombre_questions <= 0:
        return 0.0
    return max(0.0, float(note_brute)) / nombre_questions * 20.0
