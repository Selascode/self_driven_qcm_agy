"""Oracle du Design System et de l'accessibilité (`T12`, `INV-UI-02`, `INV-UI-04`).

Vérifie les fondations transverses : police locale Atkinson Hyperlegible, tokens
CSS `:root`, focus visible, badges, alertes flash, navigation professeur et
chargement systématique de `app.css` + feuille dédiée sur les pages métier.
"""

import re
from pathlib import Path

import pytest
from django.contrib.auth import get_user_model
from django.contrib.staticfiles import finders
from django.urls import reverse

from qcm.couleurs import PALETTE
from qcm.models import (
    Groupe,
    Question,
    QuestionSet,
    Quiz,
    QuizQuestion,
    Student,
)
from qcm.services.seance import creer_seance

User = get_user_model()

POLICES = (
    "AtkinsonHyperlegible-Regular.ttf",
    "AtkinsonHyperlegible-Bold.ttf",
    "AtkinsonHyperlegible-Italic.ttf",
    "AtkinsonHyperlegible-BoldItalic.ttf",
)


@pytest.fixture
def prof(db):
    return User.objects.create_user(username="prof", password="secret")


@pytest.fixture
def groupe(prof):
    return Groupe.objects.create(nom="PAO-2026", proprietaire=prof)


@pytest.fixture
def eleve(groupe):
    return Student.objects.create(
        groupe=groupe, nom="Dupont", prenom="Marie", code_etudiant="MARIE-DUP33"
    )


def _creer_quiz(prof):
    banque = QuestionSet.objects.create(titre="Banque", proprietaire=prof)
    quiz = Quiz.objects.create(titre="Quiz", proprietaire=prof)
    question = Question.objects.create(question_set=banque, enonce="Question ?")
    QuizQuestion.objects.create(quiz=quiz, question=question, ordre=0)
    return quiz


@pytest.fixture
def quiz(prof):
    return _creer_quiz(prof)


@pytest.fixture
def seance(prof, groupe, eleve, quiz):
    return creer_seance(quiz, groupe, prof)


@pytest.fixture
def client_prof(client, prof):
    client.force_login(prof)
    return client


# --- Fichiers statiques et police locale ---------------------------------------


def test_app_css_est_servie_par_les_staticfiles():
    assert finders.find("qcm/app.css")
    assert finders.find("qcm/prof.css")
    assert finders.find("qcm/eleve.css")


@pytest.mark.parametrize("nom", POLICES)
def test_polices_atkinson_sont_locales_et_non_vides(nom):
    chemin = finders.find(f"qcm/fonts/{nom}")
    assert chemin
    assert Path(chemin).stat().st_size > 10_000


def test_licence_de_la_police_presente():
    assert finders.find("qcm/fonts/OFL.txt")


def test_app_css_declare_les_quatre_graisses_en_url_locale():
    css = Path(finders.find("qcm/app.css")).read_text(encoding="utf-8")

    assert css.count("@font-face") == 4
    assert 'url("../fonts/AtkinsonHyperlegible-Regular.ttf")' in css
    assert 'url("../fonts/AtkinsonHyperlegible-Bold.ttf")' in css
    assert 'font-display: swap' in css
    assert 'font-family: "Atkinson Hyperlegible"' in css


def test_tokens_css_du_design_system():
    css = Path(finders.find("qcm/app.css")).read_text(encoding="utf-8")

    for token in (
        "--fond: #F8FAFC;",
        "--surface: #FFFFFF;",
        "--bordure: #E2E8F0;",
        "--texte: #0F172A;",
        "--texte-secondaire: #475569;",
        "--accent: #2563EB;",
        "--accent-hover: #1D4ED8;",
        "--danger: #DC2626;",
        "--succes: #16A34A;",
        "--succes-fond: #DCFCE7;",
        "--rayon: 12px;",
        "font-variant-numeric: tabular-nums;",
    ):
        assert token in css


def test_focus_visible_net_de_deux_pixels_et_boutons_44px():
    css = Path(finders.find("qcm/app.css")).read_text(encoding="utf-8")

    assert "--focus: 2px solid #2563EB;" in css
    assert "outline: var(--focus);" in css
    assert "min-height: 44px;" in css


def test_badges_de_statut_et_alertes_stylises():
    css = Path(finders.find("qcm/app.css")).read_text(encoding="utf-8")

    for classe in (
        ".badge--attente",
        ".badge--en_cours",
        ".badge--pause",
        ".badge--terminee",
        ".message--success",
        ".message--error",
    ):
        assert classe in css


# --- Structure de base ----------------------------------------------------------


def test_base_html_ne_contient_plus_de_style_inline(client):
    html = client.get(reverse("accueil")).content.decode()

    assert "<style" not in html.lower()
    assert "qcm/app.css" in html
    assert 'lang="fr"' in html
    assert 'name="viewport"' in html
    assert "Aller au contenu principal" in html
    assert 'id="contenu"' in html


def test_navigation_principale_est_identifiee(client):
    html = client.get(reverse("accueil")).content.decode()
    assert 'aria-label="Navigation principale"' in html


def test_accueil_expose_les_deux_actions_et_aucun_lien_admin(client):
    html = client.get(reverse("accueil")).content.decode()

    assert html.count('data-action="rejoindre"') == 1
    assert html.count('data-action="espace-professeur"') == 1
    assert "/admin/" not in html


# --- Chargement des feuilles dédiées (INV-UI-02) --------------------------------


@pytest.mark.parametrize(
    "nom_url",
    [
        "espace_professeur",
        "liste_groupes",
        "liste_banques",
        "liste_quiz",
    ],
)
def test_pages_prof_chargent_app_et_prof_css(client_prof, nom_url):
    response = client_prof.get(reverse(nom_url))
    html = response.content.decode()

    assert response.status_code == 200
    assert "qcm/app.css" in html
    assert "qcm/prof.css" in html
    assert "/admin/" not in html


def test_detail_groupe_charge_les_deux_feuilles(client_prof, groupe):
    html = client_prof.get(reverse("detail_groupe", args=[groupe.pk])).content.decode()
    assert "qcm/app.css" in html
    assert "qcm/prof.css" in html


def test_detail_banque_charge_les_deux_feuilles(client_prof, groupe):
    banque = QuestionSet.objects.create(titre="Banque", proprietaire=groupe.proprietaire)
    html = client_prof.get(reverse("detail_banque", args=[banque.pk])).content.decode()
    assert "qcm/app.css" in html
    assert "qcm/prof.css" in html


def test_pilotage_charge_les_deux_feuilles(client_prof, seance):
    html = client_prof.get(
        reverse("pilotage_seance", args=[seance.code_session])
    ).content.decode()
    assert "qcm/app.css" in html
    assert "qcm/prof.css" in html


def test_page_eleve_charge_app_et_eleve_css(client, seance):
    client.post(
        reverse("rejoindre"),
        {"code_session": seance.code_session, "code_etudiant": "MARIE-DUP33"},
    )
    html = client.get(reverse("seance_eleve", args=[seance.code_session])).content.decode()

    assert "qcm/app.css" in html
    assert "qcm/eleve.css" in html


# --- Navigation active et alertes flash -----------------------------------------


def test_lien_de_navigation_actif_unique(client_prof):
    html = client_prof.get(reverse("liste_groupes")).content.decode()
    actifs = re.findall(
        r'class="nav-prof__lien nav-prof__lien--actif"\s+href="([^"]+)"', html
    )
    assert actifs == [reverse("liste_groupes")]


def test_alerte_flash_est_affichee_une_seule_fois_avec_sa_classe(client_prof):
    response = client_prof.post(
        reverse("creer_groupe"), {"nom": "PAO-TEST"}, follow=True
    )
    html = response.content.decode()

    assert response.status_code == 200
    assert "Groupe « PAO-TEST » créé." in html
    assert html.count("Groupe « PAO-TEST » créé.") == 1
    assert "message--success" in html
    assert html.count('class="messages"') == 1


def test_message_erreur_est_stylise(client_prof):
    response = client_prof.post(reverse("creer_groupe"), {"nom": "   "})
    html = response.content.decode()

    assert response.status_code == 200
    assert "obligatoire" in html
    assert "erreur" in html


# --- Accessibilité des couleurs (INV-UI-04) -------------------------------------


@pytest.mark.parametrize("index", range(4))
def test_couleurs_ont_symbole_et_libelle(index):
    couleur = PALETTE[index]
    assert couleur.symbole
    assert couleur.nom
    assert couleur.symbole in couleur.aria_label
    assert couleur.nom in couleur.aria_label


def test_page_eleve_expose_un_libelle_de_couleur(client, seance):
    client.post(
        reverse("rejoindre"),
        {"code_session": seance.code_session, "code_etudiant": "MARIE-DUP33"},
    )
    html = client.get(reverse("seance_eleve", args=[seance.code_session])).content.decode()
    assert 'aria-label="Votre couleur :' in html
    assert 'lang="fr"' in html
