"""Oracle de la palette canonique et de l'accessibilité couleur (ticket T03, INV-UI-04)."""

import dataclasses

import pytest

from qcm.couleurs import (
    NB_COULEURS,
    PALETTE,
    Couleur,
    aria_label,
    couleur,
    couleur_hex,
    index_valide,
    libelle,
    symbole,
)

# (index, libellé, code hex, symbole, forme) — SPEC.md §7.
ATTENDU = [
    (0, "Bleu", "#1D4ED8", "●", "cercle"),
    (1, "Rouge", "#B91C1C", "▲", "triangle"),
    (2, "Vert", "#15803D", "■", "carré"),
    (3, "Jaune/Or", "#B45309", "◆", "losange"),
]


def test_palette_contient_quatre_couleurs():
    assert NB_COULEURS == 4
    assert len(PALETTE) == 4
    assert [c.index for c in PALETTE] == [0, 1, 2, 3]


@pytest.mark.parametrize("index, nom, code_hex, glyphe, forme", ATTENDU)
def test_couleur_canonique(index, nom, code_hex, glyphe, forme):
    coul = couleur(index)
    assert isinstance(coul, Couleur)
    assert coul.index == index
    assert coul.nom == nom
    assert coul.hex == code_hex
    assert coul.symbole == glyphe
    assert coul.forme == forme


@pytest.mark.parametrize("index, nom, code_hex, glyphe, forme", ATTENDU)
def test_helpers_palette(index, nom, code_hex, glyphe, forme):
    assert couleur_hex(index) == code_hex
    assert symbole(index) == glyphe
    assert libelle(index) == nom

    label = aria_label(index)
    assert nom in label
    assert forme in label


def test_inv_ui_04_couleurs_doublees_par_symbole_et_libelle():
    """INV-UI-04 : chaque couleur porte un symbole distinct et un libellé textuel."""
    glyphes = [c.symbole for c in PALETTE]
    hexa = [c.hex for c in PALETTE]
    assert len(set(glyphes)) == 4
    assert len(set(hexa)) == 4

    for coul in PALETTE:
        assert coul.symbole.strip()
        assert coul.nom.strip()
        assert coul.forme.strip()
        # Le libellé accessible contient la couleur et la forme, pas seulement le glyphe.
        assert coul.nom in coul.aria_label
        assert coul.forme in coul.aria_label
        assert coul.aria_label != coul.symbole
        assert len(coul.aria_label) > len(coul.symbole)


def test_couleur_immuable():
    coul = couleur(0)
    with pytest.raises(dataclasses.FrozenInstanceError):
        coul.nom = "Autre"


@pytest.mark.parametrize("invalide", [-1, 4, 99])
def test_index_hors_palette_leve(invalide):
    with pytest.raises(ValueError):
        couleur(invalide)


def test_index_non_entier_leve():
    with pytest.raises(TypeError):
        couleur("0")


def test_index_valide():
    assert all(index_valide(i) for i in range(NB_COULEURS))
    assert not index_valide(-1)
    assert not index_valide(NB_COULEURS)
    assert not index_valide(True)
