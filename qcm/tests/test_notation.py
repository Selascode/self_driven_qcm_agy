"""Oracle des fonctions pures de notation (ticket T03, SPEC.md §6)."""

from decimal import Decimal

import pytest

from qcm.notation import (
    MULTIPLE,
    UNIQUE,
    note_finale,
    note_sur_20,
    score_multiple,
    score_question,
    score_unique,
)

PENALITE = Decimal("0.5")


# --- Question à choix unique (UNIQUE) -----------------------------------------


def test_unique_bonne_reponse():
    assert score_unique({"A"}, ["A"], PENALITE) == pytest.approx(1.0)


def test_unique_abstention():
    assert score_unique({"A"}, [], PENALITE) == pytest.approx(0.0)


def test_unique_reponse_fausse():
    assert score_unique({"A"}, ["B"], PENALITE) == pytest.approx(-0.5)


def test_unique_penalite_personnalisee():
    assert score_unique({"A"}, ["B"], Decimal("0.25")) == pytest.approx(-0.25)


def test_unique_bonne_reponse_plus_erreur_est_penalisee():
    assert score_unique({"A"}, ["A", "B"], PENALITE) == pytest.approx(-0.5)


# --- Question à choix multiple (MULTIPLE) -------------------------------------


def test_multiple_abstention():
    assert score_multiple({"A", "B"}, [], PENALITE) == pytest.approx(0.0)


def test_multiple_toutes_les_bonnes_reponses():
    assert score_multiple({"A", "B"}, ["B", "A"], PENALITE) == pytest.approx(1.0)


@pytest.mark.parametrize(
    "selection, attendu",
    [(["A"], 1 / 3), (["A", "B"], 2 / 3)],
)
def test_multiple_selection_partielle(selection, attendu):
    assert score_multiple({"A", "B", "C"}, selection, PENALITE) == pytest.approx(attendu)


@pytest.mark.parametrize("selection", [["A", "D"], ["C"]])
def test_multiple_choix_faux_penalise(selection):
    assert score_multiple({"A", "B"}, selection, PENALITE) == pytest.approx(-0.5)


def test_multiple_un_seul_correct():
    assert score_multiple({"A"}, ["A"], PENALITE) == pytest.approx(1.0)


def test_multiple_identifiants_entiers():
    assert score_multiple({1, 2, 3}, [1, 2], PENALITE) == pytest.approx(2 / 3)


# --- Aiguillage score_question -------------------------------------------------


@pytest.mark.parametrize(
    "type_question, corrects, selection, attendu",
    [
        (UNIQUE, {"A"}, ["A"], 1.0),
        (UNIQUE, {"A"}, [], 0.0),
        (UNIQUE, {"A"}, ["B"], -0.5),
        (MULTIPLE, {"A", "B"}, ["A"], 0.5),
        (MULTIPLE, {"A", "B"}, [], 0.0),
        (MULTIPLE, {"A", "B"}, ["C"], -0.5),
    ],
)
def test_score_question_aiguille(type_question, corrects, selection, attendu):
    assert score_question(type_question, corrects, selection, PENALITE) == pytest.approx(
        attendu
    )


def test_score_question_penalite_par_defaut():
    assert score_question(UNIQUE, {"A"}, ["B"]) == pytest.approx(-0.5)


def test_score_question_type_inconnu():
    with pytest.raises(ValueError):
        score_question("TRIPLE", {"A"}, ["A"], PENALITE)


def test_constantes_types():
    assert UNIQUE == "UNIQUE"
    assert MULTIPLE == "MULTIPLE"


# --- Note finale et conversion sur /20 ----------------------------------------


def test_note_finale_somme_les_scores():
    assert note_finale([1.0, 1.0, 0.0, 0.5]) == pytest.approx(2.5)


def test_note_finale_clampage_a_zero():
    assert note_finale([-1.0, -1.0, 1.0]) == pytest.approx(0.0)


def test_note_finale_liste_vide():
    assert note_finale([]) == 0.0


def test_note_finale_accepte_decimal():
    assert note_finale([Decimal("1.0"), Decimal("-0.5")]) == pytest.approx(0.5)


@pytest.mark.parametrize(
    "note, nombre, attendu",
    [
        (3.0, 4, 15.0),
        (4.0, 4, 20.0),
        (0.0, 5, 0.0),
        (2.5, 5, 10.0),
    ],
)
def test_note_sur_20_proportionnelle(note, nombre, attendu):
    assert note_sur_20(note, nombre) == pytest.approx(attendu)


def test_note_sur_20_note_negative_clampée():
    assert note_sur_20(-2.0, 4) == pytest.approx(0.0)


@pytest.mark.parametrize("nombre", [0, -3])
def test_note_sur_20_nombre_questions_invalide(nombre):
    assert note_sur_20(1.0, nombre) == 0.0


def test_scenario_seance_complete():
    scores = [
        score_question(UNIQUE, {"A"}, ["A"]),          # +1.0
        score_question(MULTIPLE, {"A", "B"}, ["A"]),   # +0.5
        score_question(UNIQUE, {"C"}, ["D"]),          # -0.5
        score_question(MULTIPLE, {"A", "C"}, []),      # 0.0
    ]
    brute = note_finale(scores)
    assert brute == pytest.approx(1.0)
    assert note_sur_20(brute, len(scores)) == pytest.approx(5.0)
