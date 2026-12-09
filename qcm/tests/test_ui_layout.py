"""Oracle E2E Playwright : layout, console et adversarial (`T18`).

Tests exécutés sur serveur live :

* Tableau vidéoprojecteur `1280×720` : 0 erreur console, 0 débordement,
  `app.css` + `tableau.css` chargées, aucun bouton de pilotage ;
* Élève `390×844` (et `360×640`) : 0 débordement horizontal, boutons ≥ 44 px,
  parcours de réponse complet jusqu'à « Réponse enregistrée » ;
* deux navigateurs concurrents sur le même `code_etudiant` : refus HTTP 403.
"""

import os
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path

import pytest
from django.contrib.auth import get_user_model
from django.utils import timezone

# Playwright sync API fait tourner une boucle asyncio dans le thread principal :
# on autorise les appels ORM de pytest-django (fixtures et teardown E2E).
os.environ.setdefault("DJANGO_ALLOW_ASYNC_UNSAFE", "true")

from qcm.models import (
    Answer,
    Choice,
    Groupe,
    Question,
    QuestionSet,
    Quiz,
    QuizQuestion,
    Student,
)
from qcm.services.seance import creer_seance

pytest.importorskip("playwright.sync_api", reason="Playwright non installé.")

from playwright.sync_api import expect, sync_playwright  # noqa: E402

User = get_user_model()

CODE_ELEVE = "MARIE-DUP33"
MOT_DE_PASSE = "secret-e2e"


@dataclass
class DonneesE2E:
    """Données créées pour un test E2E sur la base transactionnelle."""

    prof: object
    seance: object
    code_session: str


@pytest.fixture
def donnees_e2e(transactional_db):
    """Jeu de données visible par le serveur live (transaction réelle)."""
    prof = User.objects.create_user(username="prof-e2e", password=MOT_DE_PASSE)
    groupe = Groupe.objects.create(nom="PAO-E2E", proprietaire=prof)
    Student.objects.create(
        groupe=groupe, nom="Dupont", prenom="Marie", code_etudiant=CODE_ELEVE
    )
    Student.objects.create(
        groupe=groupe, nom="Martin", prenom="Luc", code_etudiant="LUC-MAR44"
    )

    banque = QuestionSet.objects.create(titre="Banque E2E", proprietaire=prof)
    quiz = Quiz.objects.create(titre="QCM E2E", proprietaire=prof)
    for rang in range(4):
        question = Question.objects.create(
            question_set=banque,
            enonce=f"Question E2E numéro {rang + 1}",
            type_question=Question.TypeQuestion.UNIQUE,
        )
        for ordre in range(3):
            Choice.objects.create(
                question=question,
                ordre=ordre,
                texte=f"Proposition {ordre + 1}",
                est_correct=ordre == 0,
            )
        QuizQuestion.objects.create(quiz=quiz, question=question, ordre=rang)

    seance = creer_seance(quiz, groupe, prof, duree_etape_sec=120)
    seance.statut = seance.Statut.EN_COURS
    seance.etape_courante_index = 0
    seance.ends_at = timezone.now() + timedelta(seconds=120)
    seance.save()

    return DonneesE2E(prof=prof, seance=seance, code_session=seance.code_session)


def _chromium_exécutable():
    """Utilise le cache Playwright existant si le dossier standard est en lecture seule."""
    if os.environ.get("PLAYWRIGHT_BROWSERS_PATH"):
        return None
    candidats = sorted(
        Path.home().glob(".cache/ms-playwright/chromium-*/chrome-linux64/chrome")
    )
    return str(candidats[-1]) if candidats else None


@pytest.fixture(scope="session")
def navigateur():
    with sync_playwright() as playwright:
        options = {"headless": True}
        executable = _chromium_exécutable()
        if executable:
            options["executable_path"] = executable
        try:
            browser = playwright.chromium.launch(**options)
        except Exception as exc:  # pragma: no cover - dépend de l'environnement
            pytest.skip(f"Chromium Playwright indisponible : {exc}")
        yield browser
        browser.close()


def _surveiller_console(page):
    erreurs = []
    page.on(
        "console",
        lambda message: erreurs.append(
            f"{message.type}: {message.text} @ {message.location.get('url')}"
        )
        if message.type == "error"
        else None,
    )
    page.on("pageerror", lambda exc: erreurs.append(f"pageerror: {exc}"))
    return erreurs


def _connexion_prof(page, live_server):
    page.goto(f"{live_server.url}/accounts/login/")
    page.fill("#id_username", "prof-e2e")
    page.fill("#id_password", MOT_DE_PASSE)
    page.click("button[type=submit]")
    page.wait_for_url("**/prof/")


def _connexion_eleve(page, live_server, code_session, code_etudiant=CODE_ELEVE):
    page.goto(f"{live_server.url}/rejoindre/?code={code_session}")
    page.fill("#id_code_session", code_session)
    page.fill("#id_code_etudiant", code_etudiant)
    with page.expect_response(
        lambda reponse: reponse.request.method == "POST"
        and "/rejoindre/" in reponse.url
    ) as reponse:
        page.click("button[type=submit]")
    page.wait_for_url(f"**/seance/{code_session}/")
    return reponse.value


def _metriques(page):
    return page.evaluate(
        """() => ({
            largeurContenu: document.documentElement.scrollWidth,
            largeurVue: window.innerWidth,
            hauteurContenu: document.documentElement.scrollHeight,
            hauteurVue: window.innerHeight,
            feuilles: Array.from(document.styleSheets)
                .map((feuille) => feuille.href)
                .filter(Boolean),
            boutons: document.querySelectorAll("button").length,
            formulaires: document.querySelectorAll("form").length,
            police: getComputedStyle(document.body).fontFamily,
            fond: getComputedStyle(document.body).backgroundColor,
            liensPilotage: Array.from(
                document.querySelectorAll(
                    'a[href*="/demarrer/"], a[href*="/pause/"], a[href*="/terminer/"]'
                )
            ).length,
        })"""
    )


# --- Tableau 1280×720 -----------------------------------------------------------


def test_tableau_1280x720_sans_erreur_ni_debordement(
    donnees_e2e, live_server, navigateur
):
    contexte = navigateur.new_context(viewport={"width": 1280, "height": 720})
    page = contexte.new_page()
    erreurs = _surveiller_console(page)
    try:
        _connexion_prof(page, live_server)
        page.goto(
            f"{live_server.url}/prof/seance/{donnees_e2e.code_session}/tableau/"
        )
        page.wait_for_selector(".carte-question", timeout=5000)
        page.wait_for_timeout(1500)

        metriques = _metriques(page)

        assert metriques["largeurContenu"] <= metriques["largeurVue"]
        assert metriques["hauteurContenu"] <= metriques["hauteurVue"] + 1
        assert any("qcm/app.css" in href for href in metriques["feuilles"])
        assert any("qcm/tableau.css" in href for href in metriques["feuilles"])
        assert "Atkinson Hyperlegible" in metriques["police"]
        assert metriques["boutons"] == 0
        assert metriques["formulaires"] == 0
        assert metriques["liensPilotage"] == 0
        assert erreurs == []
    finally:
        contexte.close()


def test_tableau_1280x720_affiche_les_quatre_questions(
    donnees_e2e, live_server, navigateur
):
    contexte = navigateur.new_context(viewport={"width": 1280, "height": 720})
    page = contexte.new_page()
    try:
        _connexion_prof(page, live_server)
        page.goto(
            f"{live_server.url}/prof/seance/{donnees_e2e.code_session}/tableau/"
        )
        page.wait_for_selector(".carte-question", timeout=5000)

        assert page.locator(".carte-question").count() == 4
        assert page.locator(".grille-tableau--4").count() == 1
        assert "Question E2E numéro 1" in page.content()
    finally:
        contexte.close()


# --- Élève 390×844 --------------------------------------------------------------


def test_eleve_390x844_sans_debordement_et_boutons_44px(
    donnees_e2e, live_server, navigateur
):
    contexte = navigateur.new_context(viewport={"width": 390, "height": 844})
    page = contexte.new_page()
    erreurs = _surveiller_console(page)
    try:
        _connexion_eleve(page, live_server, donnees_e2e.code_session)
        page.wait_for_selector(".bouton-choix", timeout=5000)
        page.wait_for_timeout(500)

        metriques = _metriques(page)
        tailles = page.evaluate(
            """() => Array.from(
                document.querySelectorAll(".bouton-choix, .bouton-valider")
            ).map((element) => {
                const rect = element.getBoundingClientRect();
                return {largeur: rect.width, hauteur: rect.height};
            })"""
        )

        assert metriques["largeurContenu"] <= metriques["largeurVue"]
        assert any("qcm/app.css" in href for href in metriques["feuilles"])
        assert any("qcm/eleve.css" in href for href in metriques["feuilles"])
        assert "Atkinson Hyperlegible" in metriques["police"]
        assert metriques["hauteurContenu"] <= metriques["hauteurVue"] + 1
        assert tailles
        assert all(taille["largeur"] >= 44 for taille in tailles)
        assert all(taille["hauteur"] >= 44 for taille in tailles)
        assert page.locator("header.barre-nav").count() == 0
        assert erreurs == []
    finally:
        contexte.close()


def test_eleve_360x640_reste_sans_debordement(donnees_e2e, live_server, navigateur):
    contexte = navigateur.new_context(viewport={"width": 360, "height": 640})
    page = contexte.new_page()
    erreurs = _surveiller_console(page)
    try:
        _connexion_eleve(page, live_server, donnees_e2e.code_session)
        page.wait_for_selector(".bouton-choix", timeout=5000)
        page.wait_for_timeout(500)

        metriques = _metriques(page)
        assert metriques["largeurContenu"] <= metriques["largeurVue"]
        assert erreurs == []
    finally:
        contexte.close()


def test_eleve_soumet_une_reponse_et_voit_la_confirmation(
    donnees_e2e, live_server, navigateur
):
    contexte = navigateur.new_context(viewport={"width": 390, "height": 844})
    page = contexte.new_page()
    erreurs = _surveiller_console(page)
    try:
        _connexion_eleve(page, live_server, donnees_e2e.code_session)
        page.wait_for_selector(".bouton-choix", timeout=5000)
        page.locator(".bouton-choix").first.click()
        page.locator("#valider-choix").click()

        expect(page.locator("#message-statut")).to_have_text("Réponse enregistrée")
        assert (
            Answer.objects.filter(
                participant__session=donnees_e2e.seance,
                participant__student__code_etudiant=CODE_ELEVE,
            ).count()
            == 1
        )
        assert erreurs == []
    finally:
        contexte.close()


# --- Adversarial : deux navigateurs --------------------------------------------


def test_deux_navigateurs_concurrents_sur_le_meme_identifiant(
    donnees_e2e, live_server, navigateur
):
    premier = navigateur.new_context(viewport={"width": 390, "height": 844})
    second = navigateur.new_context(viewport={"width": 390, "height": 844})
    page_premier = premier.new_page()
    page_second = second.new_page()
    try:
        _connexion_eleve(page_premier, live_server, donnees_e2e.code_session)
        page_premier.wait_for_selector(".bouton-choix", timeout=5000)

        page_second.goto(
            f"{live_server.url}/rejoindre/?code={donnees_e2e.code_session}"
        )
        page_second.fill("#id_code_session", donnees_e2e.code_session)
        page_second.fill("#id_code_etudiant", CODE_ELEVE)
        with page_second.expect_response(
            lambda reponse: reponse.request.method == "POST"
            and "/rejoindre/" in reponse.url
        ) as reponse:
            page_second.click("button[type=submit]")

        assert reponse.value.status == 403
        corps = page_second.content()
        assert "déjà connecté sur un autre appareil" in corps
        assert "Réinitialiser" not in corps
    finally:
        premier.close()
        second.close()
