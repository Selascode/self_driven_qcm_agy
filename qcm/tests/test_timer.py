"""Oracle de la machine à états et du minuteur de séance (T08, SPEC.md §4).

Toutes les transitions sont testées avec une horloge injectée (`now`) afin de
rester déterministes. Couvre : Démarrer, Pause, Reprendre, Ajouter temps,
Étape suivante/précédente, Terminer et la clôture automatique `now >= ends_at`.
"""

from datetime import timedelta

import pytest
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.utils import timezone

from qcm.models import (
    Groupe,
    Question,
    QuestionSet,
    Quiz,
    QuizQuestion,
    Session,
    Student,
)
from qcm.services import pilotage
from qcm.services.seance import creer_seance

User = get_user_model()

T0 = timezone.now().replace(microsecond=0)


# --- Fixtures -----------------------------------------------------------------


@pytest.fixture
def prof(db):
    return User.objects.create_user(username="prof", password="secret")


@pytest.fixture
def groupe(prof):
    return Groupe.objects.create(nom="PAO-2026", proprietaire=prof)


@pytest.fixture
def quiz(prof):
    """QCM de 4 questions -> blocs [4] -> 4 étapes (indices 0..3)."""
    banque = QuestionSet.objects.create(titre="Banque", proprietaire=prof)
    quiz = Quiz.objects.create(titre="Quiz", proprietaire=prof)
    for ordre in range(4):
        question = Question.objects.create(
            question_set=banque, enonce=f"Question {ordre}"
        )
        QuizQuestion.objects.create(quiz=quiz, question=question, ordre=ordre)
    return quiz


@pytest.fixture
def seance(prof, groupe, quiz):
    Student.objects.create(
        groupe=groupe, nom="Nom", prenom="Prenom", code_etudiant="ELEVE-01"
    )
    return creer_seance(quiz, groupe, prof, duree_etape_sec=30)


# --- Démarrer -----------------------------------------------------------------


def test_demarrer_depuis_attente(seance):
    assert seance.statut == Session.Statut.ATTENTE
    pilotage.demarrer(seance, now=T0)
    seance.refresh_from_db()
    assert seance.statut == Session.Statut.EN_COURS
    assert seance.etape_courante_index == 0
    assert seance.ends_at == T0 + timedelta(seconds=30)
    assert seance.remaining_seconds_on_pause is None


def test_demarrer_refuse_hors_attente(seance):
    seance.statut = Session.Statut.EN_COURS
    seance.save()
    with pytest.raises(ValidationError):
        pilotage.demarrer(seance, now=T0)


# --- Pause / Reprendre --------------------------------------------------------


def test_pause_sauvegarde_le_temps_restant(seance):
    pilotage.demarrer(seance, now=T0)
    pilotage.mettre_en_pause(seance, now=T0 + timedelta(seconds=10))
    seance.refresh_from_db()
    assert seance.statut == Session.Statut.PAUSE
    assert seance.remaining_seconds_on_pause == 20
    assert seance.ends_at is None


def test_pause_arrondit_au_superieur(seance):
    pilotage.demarrer(seance, now=T0)
    pilotage.mettre_en_pause(seance, now=T0 + timedelta(seconds=10, milliseconds=400))
    seance.refresh_from_db()
    assert seance.remaining_seconds_on_pause == 20


def test_pause_borne_a_zero_si_depassee(seance):
    pilotage.demarrer(seance, now=T0)
    pilotage.mettre_en_pause(seance, now=T0 + timedelta(seconds=45))
    seance.refresh_from_db()
    assert seance.remaining_seconds_on_pause == 0


def test_pause_refusee_hors_en_cours(seance):
    with pytest.raises(ValidationError):
        pilotage.mettre_en_pause(seance, now=T0)


def test_reprendre_recalcule_ends_at(seance):
    pilotage.demarrer(seance, now=T0)
    pilotage.mettre_en_pause(seance, now=T0 + timedelta(seconds=10))
    pilotage.reprendre(seance, now=T0 + timedelta(seconds=100))
    seance.refresh_from_db()
    assert seance.statut == Session.Statut.EN_COURS
    assert seance.ends_at == T0 + timedelta(seconds=120)
    assert seance.remaining_seconds_on_pause is None


def test_reprendre_refuse_hors_pause(seance):
    with pytest.raises(ValidationError):
        pilotage.reprendre(seance, now=T0)


# --- Ajouter temps ------------------------------------------------------------


def test_ajouter_temps_en_cours(seance):
    pilotage.demarrer(seance, now=T0)
    pilotage.ajouter_temps(seance, 15, now=T0 + timedelta(seconds=5))
    seance.refresh_from_db()
    assert seance.statut == Session.Statut.EN_COURS
    assert seance.ends_at == T0 + timedelta(seconds=45)


def test_ajouter_temps_en_pause(seance):
    pilotage.demarrer(seance, now=T0)
    pilotage.mettre_en_pause(seance, now=T0 + timedelta(seconds=10))
    pilotage.ajouter_temps(seance, 15, now=T0 + timedelta(seconds=50))
    seance.refresh_from_db()
    assert seance.statut == Session.Statut.PAUSE
    assert seance.remaining_seconds_on_pause == 35
    assert seance.ends_at is None


def test_ajouter_temps_refuse_en_attente(seance):
    with pytest.raises(ValidationError):
        pilotage.ajouter_temps(seance, 15, now=T0)


# --- Étape suivante / précédente ----------------------------------------------


def test_etape_suivante_incremente_et_reinitialise(seance):
    pilotage.demarrer(seance, now=T0)
    pilotage.etape_suivante(seance, now=T0 + timedelta(seconds=40))
    seance.refresh_from_db()
    assert seance.etape_courante_index == 1
    assert seance.statut == Session.Statut.EN_COURS
    assert seance.ends_at == T0 + timedelta(seconds=70)


def test_etape_suivante_apres_derniere_termine(seance):
    pilotage.demarrer(seance, now=T0)
    seance.etape_courante_index = pilotage.dernier_index(seance)
    seance.save()
    pilotage.etape_suivante(seance, now=T0 + timedelta(seconds=5))
    seance.refresh_from_db()
    assert seance.statut == Session.Statut.TERMINEE
    assert seance.ends_at is None


def test_etape_precedente_decremente_et_reinitialise(seance):
    pilotage.demarrer(seance, now=T0)
    seance.etape_courante_index = 2
    seance.save()
    pilotage.etape_precedente(seance, now=T0 + timedelta(seconds=100))
    seance.refresh_from_db()
    assert seance.etape_courante_index == 1
    assert seance.ends_at == T0 + timedelta(seconds=130)


def test_etape_precedente_bornee_a_zero(seance):
    pilotage.demarrer(seance, now=T0)
    pilotage.etape_precedente(seance, now=T0)
    seance.refresh_from_db()
    assert seance.etape_courante_index == 0
    assert seance.ends_at == T0 + timedelta(seconds=30)


def test_etape_suivante_refusee_en_attente(seance):
    with pytest.raises(ValidationError):
        pilotage.etape_suivante(seance, now=T0)


# --- Terminer -----------------------------------------------------------------


@pytest.mark.parametrize(
    "statut",
    [Session.Statut.ATTENTE, Session.Statut.EN_COURS, Session.Statut.PAUSE],
)
def test_terminer_depuis_statuts_actifs(seance, statut):
    seance.statut = statut
    seance.ends_at = T0 + timedelta(seconds=30)
    seance.save()
    pilotage.terminer(seance, now=T0)
    seance.refresh_from_db()
    assert seance.statut == Session.Statut.TERMINEE
    assert seance.ends_at is None
    assert seance.remaining_seconds_on_pause is None


def test_terminer_idempotent_refuse_si_deja_terminee(seance):
    seance.statut = Session.Statut.TERMINEE
    seance.save()
    with pytest.raises(ValidationError):
        pilotage.terminer(seance, now=T0)


# --- Expiration automatique (now >= ends_at) ----------------------------------


def test_actualiser_etat_sans_expiration(seance):
    pilotage.demarrer(seance, now=T0)
    pilotage.actualiser_etat(seance, now=T0 + timedelta(seconds=10))
    seance.refresh_from_db()
    assert seance.etape_courante_index == 0
    assert seance.statut == Session.Statut.EN_COURS


def test_actualiser_etat_expire_a_la_seconde_exacte(seance):
    pilotage.demarrer(seance, now=T0)
    pilotage.actualiser_etat(seance, now=T0 + timedelta(seconds=30))
    seance.refresh_from_db()
    assert seance.etape_courante_index == 1
    assert seance.statut == Session.Statut.EN_COURS
    assert seance.ends_at == T0 + timedelta(seconds=60)


def test_actualiser_etat_conserve_la_cadence_apres_retard(seance):
    pilotage.demarrer(seance, now=T0)
    pilotage.actualiser_etat(seance, now=T0 + timedelta(seconds=95))
    seance.refresh_from_db()
    # 95 s => étapes 30, 60, 90 dépassées -> index 3, ends_at 120.
    assert seance.etape_courante_index == 3
    assert seance.statut == Session.Statut.EN_COURS
    assert seance.ends_at == T0 + timedelta(seconds=120)


def test_actualiser_etat_termine_apres_derniere_etape(seance):
    pilotage.demarrer(seance, now=T0)
    pilotage.actualiser_etat(seance, now=T0 + timedelta(seconds=1000))
    seance.refresh_from_db()
    assert seance.statut == Session.Statut.TERMINEE
    assert seance.ends_at is None


def test_actualiser_etat_ignore_pause(seance):
    pilotage.demarrer(seance, now=T0)
    pilotage.mettre_en_pause(seance, now=T0 + timedelta(seconds=10))
    pilotage.actualiser_etat(seance, now=T0 + timedelta(seconds=1000))
    seance.refresh_from_db()
    assert seance.statut == Session.Statut.PAUSE
    assert seance.remaining_seconds_on_pause == 20


def test_actualiser_etat_ignore_attente(seance):
    pilotage.actualiser_etat(seance, now=T0 + timedelta(seconds=1000))
    seance.refresh_from_db()
    assert seance.statut == Session.Statut.ATTENTE


# --- Temps restant ------------------------------------------------------------


def test_temps_restant_en_cours_arrondi_superieur(seance):
    pilotage.demarrer(seance, now=T0)
    assert pilotage.temps_restant(seance, now=T0 + timedelta(seconds=10, milliseconds=200)) == 20


def test_temps_restant_borne_a_zero(seance):
    pilotage.demarrer(seance, now=T0)
    assert pilotage.temps_restant(seance, now=T0 + timedelta(seconds=100)) == 0


def test_temps_restant_en_pause_est_fige(seance):
    pilotage.demarrer(seance, now=T0)
    pilotage.mettre_en_pause(seance, now=T0 + timedelta(seconds=10))
    assert pilotage.temps_restant(seance, now=T0 + timedelta(seconds=1000)) == 20


def test_temps_restant_attente_et_terminee(seance):
    assert pilotage.temps_restant(seance, now=T0) == 0
    seance.statut = Session.Statut.TERMINEE
    assert pilotage.temps_restant(seance, now=T0) == 0
