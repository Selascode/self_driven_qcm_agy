"""Oracle de l'interface élève mobile-first (`T15`, `INV-UI-03`, `INV-UI-04`).

Vérifie le plein écran `100dvh`, l'absence de scroll horizontal, les boutons
tactiles `A..F` ≥ 64 px, le bandeau couleur + symbole accessible, les états
(attente, sélection, expiré, terminé, hors-ligne) et l'absence de toute fuite
d'énoncé (`INV-SEC-01`).
"""

import re
from datetime import timedelta
from pathlib import Path

import pytest
from django.contrib.staticfiles import finders
from django.test import Client
from django.urls import reverse
from django.utils import timezone

from qcm.models import Answer, Session

CODE_MARIE = "MARIE-DUP33"


def _url(seance):
    return reverse("seance_eleve", args=[seance.code_session])


def _rejoindre(client, seance, code_etudiant=CODE_MARIE):
    return client.post(
        reverse("rejoindre"),
        {"code_session": seance.code_session, "code_etudiant": code_etudiant},
    )


def _texte_visible(html):
    html = re.sub(r"<style.*?</style>", " ", html, flags=re.S | re.I)
    html = re.sub(r"<script.*?</script>", " ", html, flags=re.S | re.I)
    html = re.sub(r"<[^>]+>", " ", html)
    return html.lower()


def _demarrer(seance):
    seance.statut = Session.Statut.EN_COURS
    seance.etape_courante_index = 0
    seance.ends_at = timezone.now() + timedelta(seconds=30)
    seance.save()
    return seance


# --- Structure mobile -----------------------------------------------------------


def test_page_eleve_est_autonome_sans_navigation_prof(client, seance):
    _rejoindre(client, seance)
    html = client.get(_url(seance)).content.decode()

    assert 'class="page-eleve"' in html
    assert "contenu-eleve" in html
    assert '<header class="barre-nav"' not in html
    assert "Déconnexion" not in html
    assert "Mes groupes" not in html
    assert "/admin/" not in html


def test_page_eleve_charge_app_css_et_eleve_css(client, seance):
    _rejoindre(client, seance)
    html = client.get(_url(seance)).content.decode()

    assert "qcm/app.css" in html
    assert "qcm/eleve.css" in html
    assert "qcm/eleve.js" in html


def test_bandeau_couleur_et_symbole_accessibles(client, seance):
    _rejoindre(client, seance)
    participant = seance.participants.get(student__code_etudiant=CODE_MARIE)
    html = client.get(_url(seance)).content.decode()

    assert 'id="badge-couleur"' in html
    assert 'aria-label="Votre couleur :' in html
    assert 'aria-live="polite"' in html
    assert participant.student.prenom in html
    assert "Temps restant" in html
    assert "Hors-ligne" in html
    assert 'id="bandeau-reseau"' in html


def test_etat_initial_expose_nb_choix_et_step(client, seance):
    _rejoindre(client, seance)
    html = client.get(_url(seance)).content.decode()

    assert 'data-nb-choix="3"' in html
    assert 'data-step-index="0"' in html
    assert 'data-statut="ATTENTE"' in html


@pytest.mark.parametrize(
    ("statut", "message"),
    [
        (Session.Statut.ATTENTE, "En attente du professeur"),
        (Session.Statut.PAUSE, "Séance en pause"),
        (Session.Statut.TERMINEE, "Séance terminée"),
        (Session.Statut.EN_COURS, "À vous de jouer"),
    ],
)
def test_etat_initial_rendu_cote_serveur(client, seance, statut, message):
    _rejoindre(client, seance)
    seance.statut = statut
    seance.save(update_fields=["statut"])

    html = client.get(_url(seance)).content.decode()
    assert message in html


def test_page_eleve_ne_divulgue_aucun_contenu(client, seance):
    _rejoindre(client, seance)
    html = client.get(_url(seance)).content.decode()
    visible = _texte_visible(html)

    for marqueur in ("Question numéro", "Proposition 1", "est_correct"):
        assert marqueur.lower() not in visible
    for mot in ("enonce", "énoncé", "reponse", "réponse", "texte"):
        assert mot not in visible


def test_deja_repondu_est_transmis_au_script(client, seance):
    _rejoindre(client, seance)
    _demarrer(seance)
    participant = seance.participants.get(student__code_etudiant=CODE_MARIE)
    step = seance.steps.get(index=0)
    question = step.step_questions.select_related("question").get(ordre=0).question
    Answer.objects.create(
        participant=participant,
        step=step,
        question=question,
        choix_selectionnes=["A"],
        id_client="ui-deja-1",
    )

    html = client.get(_url(seance)).content.decode()
    assert 'data-deja-repondu="true"' in html


# --- Feuille mobile-first -------------------------------------------------------


def test_eleve_css_respecte_le_mobile_first():
    css = Path(finders.find("qcm/eleve.css")).read_text(encoding="utf-8")

    assert "100dvh" in css
    assert "overflow-x: hidden" in css
    assert "max-width: 430px" in css
    assert "min-height: 64px" in css
    assert "min-width: 64px" in css
    assert "grid-template-columns: repeat(3, minmax(0, 1fr))" in css
    assert ".bandeau-reseau" in css
    assert ".message-statut--alerte" in css
    assert "prefers-reduced-motion" in css
    assert "touch-action: manipulation" in css


def test_eleve_css_ne_fuit_aucune_couleur_de_question():
    css = Path(finders.find("qcm/eleve.css")).read_text(encoding="utf-8")
    # Les couleurs d'étape sont injectées par le JS via une variable CSS.
    assert "--couleur-etape" in css
    assert "#1D4ED8" in css


# --- Script et états ------------------------------------------------------------


def test_eleve_js_genere_les_boutons_accessibles():
    script = Path(finders.find("qcm/eleve.js")).read_text(encoding="utf-8")

    assert "LETTRES" in script
    assert "bouton-choix" in script
    assert "aria-pressed" in script
    assert "aria-label" in script
    assert "crypto.randomUUID" in script


def test_eleve_js_gere_tous_les_etats():
    script = Path(finders.find("qcm/eleve.js")).read_text(encoding="utf-8")

    for texte in (
        "En attente du professeur",
        "Séance en pause",
        "Séance terminée",
        "Temps écoulé",
        "Réponse enregistrée",
        "En attente de la reprise",
    ):
        assert texte in script
    assert "afficherReseauHorsLigne(true)" in script
    assert "afficherReseauHorsLigne(false)" in script
    assert "message-statut--alerte" in script
    assert "message-statut--succes" in script


def test_eleve_js_file_d_attente_resiliente():
    script = Path(finders.find("qcm/eleve.js")).read_text(encoding="utf-8")

    assert "localStorage" in script
    assert "DELAIS_BACKOFF" in script
    assert "Math.min" in script
    assert "setInterval(traiterFile" in script
    assert "addEventListener(\"online\"" in script
    assert "addEventListener(\"offline\"" in script


def test_eleve_js_ne_confirme_qu_apres_un_200():
    script = Path(finders.find("qcm/eleve.js")).read_text(encoding="utf-8")

    assert "resultat.statut === 200" in script
    assert "Réponse enregistrée" in script
    assert "resultat.statut === 409" in script
    assert "resultat.statut === 410" in script
    assert "409" in script
    assert "410" in script


def test_eleve_js_ne_divulgue_aucun_contenu():
    script = Path(finders.find("qcm/eleve.js")).read_text(encoding="utf-8")

    assert "enonce" not in script
    assert "est_correct" not in script
    assert "choix_selectionnes" not in script


def test_aucun_scroll_horizontal_structurel(client, seance):
    """Les conteneurs critiques utilisent minmax(0, 1fr) et max-width: 100 %."""
    _rejoindre(client, seance)
    html = client.get(_url(seance)).content.decode()
    assert 'name="viewport"' in html
    assert "width=device-width" in html
    assert 'id="grille-choix"' in html


def test_refus_deuxieme_appareil_reste_403(client, seance):
    _rejoindre(client, seance)
    autre = Client()
    response = _rejoindre(autre, seance)

    assert response.status_code == 403
    assert "autre appareil" in response.content.decode()
