"""Palette canonique des couleurs, symboles et libellés (SPEC.md §7, INV-UI-04).

Chaque couleur de question est systématiquement doublée par un symbole distinct et
un libellé textuel afin de rester accessibles aux personnes daltoniennes.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Couleur:
    """Description immuable d'une couleur canonique (index 0..3)."""

    index: int
    nom: str
    hex: str
    symbole: str
    forme: str

    @property
    def aria_label(self) -> str:
        """Libellé accessible combinant couleur, forme et symbole."""
        return f"{self.nom} — {self.forme} ({self.symbole})"


PALETTE: tuple[Couleur, ...] = (
    Couleur(0, "Bleu", "#1D4ED8", "●", "cercle"),
    Couleur(1, "Rouge", "#B91C1C", "▲", "triangle"),
    Couleur(2, "Vert", "#15803D", "■", "carré"),
    Couleur(3, "Jaune/Or", "#B45309", "◆", "losange"),
)

NB_COULEURS = len(PALETTE)


def index_valide(index: object) -> bool:
    """`True` si `index` est un entier (hors booléen) dans l'intervalle 0..3."""
    if isinstance(index, bool) or not isinstance(index, int):
        return False
    return 0 <= index < NB_COULEURS


def couleur(index: int) -> Couleur:
    """Retourne la couleur canonique associée à `index` (0..3)."""
    if isinstance(index, bool) or not isinstance(index, int):
        raise TypeError("L'index de couleur doit être un entier.")
    if not 0 <= index < NB_COULEURS:
        raise ValueError(f"Index de couleur hors palette (0..{NB_COULEURS - 1}) : {index}")
    return PALETTE[index]


def couleur_hex(index: int) -> str:
    """Code hexadécimal canonique de la couleur `index`."""
    return couleur(index).hex


def symbole(index: int) -> str:
    """Symbole canonique (● ▲ ■ ◆) de la couleur `index`."""
    return couleur(index).symbole


def libelle(index: int) -> str:
    """Libellé textuel (Bleu, Rouge, Vert, Jaune/Or) de la couleur `index`."""
    return couleur(index).nom


def aria_label(index: int) -> str:
    """Libellé accessible (couleur + forme + symbole) de la couleur `index`."""
    return couleur(index).aria_label
