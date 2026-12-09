"""Oracle de la vue Tableau vidéoprojecteur (`T14`, `INV-UI-01`, `INV-UI-04`).

Vérifie le plein écran 16:9, la grille adaptative 1/2/3/4 questions, les couleurs
et symboles canoniques, le minuteur géant, le compteur `X / Y`, le QR code de
pré-séance, le rendu KaTeX et l'absence totale de boutons de pilotage.
"""

import base64
from datetime import timedelta
from pathlib import Path

import pytest
from django.contrib.staticfiles import finders
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from django.utils import timezone

from qcm.couleurs import PALETTE
from qcm.models import (
    Answer,
    Choice,
    Question,
    Quiz,
    QuizQuestion,
    Session,
)
from qcm.services.seance import creer_seance

PNG_1X1 = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk"
    "+A8AAQUBAScY42YAAAAASUVORK5CYII="
)


def _quiz_de_taille(prof, banque, taille):
    """QCM de `taille` questions (2 choix chacune), composé dans l'ordre."""
    quiz = Quiz.objects.create(titre=f"Quiz {taille} questions", proprietaire=prof)
    for rang in range(taille):
        question = Question.objects.create(
            question_set=banque, enonce=f"Énoncé numéro {rang + 1}"
        )
        for ordre in range(2):
            Choice.objects.create(
                question=question,
                ordre=ordre,
                texte=f"Choix {ordre + 1} de la question {rang + 1}",
                est_correct=ordre == 0,
            )
        QuizQuestion.objects.create(quiz=quiz, question=question, ordre=rang)
    return quiz


def _url(seance):
    return reverse("tableau_seance", args=[seance.code_session])


def _url_etat(seance):
    return reverse("etat_tableau_seance", args=[seance.code_session])


def _demarrer(seance, secondes=30):
    seance.statut = Session.Statut.EN_COURS
    seance.etape_courante_index = 0
    seance.ends_at = timezone.now() + timedelta(seconds=secondes)
    seance.save()
    return seance


# --- Accès et isolation ---------------------------------------------------------


def test_tableau_anonyme_redirige_vers_login(client, seance):
    response = client.get(_url(seance))
    assert response.status_code == 302
    assert response.url.startswith("/accounts/login/")


def test_tableau_autre_professeur_renvoie_404(client_autre, seance):
    assert client_autre.get(_url(seance)).status_code == 404


def test_tableau_code_inconnu_renvoie_404(client_prof):
    assert client_prof.get(reverse("tableau_seance", args=["ZZZ999"])).status_code == 404


def test_endpoint_tableau_est_protege(client, seance):
    response = client.get(_url_etat(seance))
    assert response.status_code == 302
    assert response.url.startswith("/accounts/login/")


def test_endpoint_tableau_isole_par_proprietaire(client_autre, seance):
    assert client_autre.get(_url_etat(seance)).status_code == 404


def test_qr_est_protege_et_renvoie_un_png(client_prof, seance):
    url = reverse("qr_seance", args=[seance.code_session])
    response = client_prof.get(url)

    assert response.status_code == 200
    assert response["Content-Type"] == "image/png"
    assert response.content[:8] == b"\x89PNG\r\n\x1a\n"


def test_qr_anonyme_redirige_vers_login(client, seance):
    response = client.get(reverse("qr_seance", args=[seance.code_session]))
    assert response.status_code == 302


# --- Structure plein écran ------------------------------------------------------


def test_tableau_est_plein_ecran_sans_navigation(client_prof, seance):
    html = client_prof.get(_url(seance)).content.decode()

    assert 'class="page-tableau"' in html
    assert "contenu-tableau" in html
    assert '<header class="barre-nav"' not in html
    assert "Déconnexion" not in html
    assert "/admin/" not in html


def test_tableau_charge_les_feuilles_attendues(client_prof, seance):
    html = client_prof.get(_url(seance)).content.decode()

    assert "qcm/app.css" in html
    assert "qcm/tableau.css" in html
    assert "qcm/katex/katex.min.css" in html
    assert "qcm/katex/katex.min.js" in html
    assert "qcm/tableau.js" in html


def test_tableau_ne_contient_aucun_bouton_de_pilotage(client_prof, seance):
    html = client_prof.get(_url(seance)).content.decode()

    assert "<button" not in html.lower()
    assert "<form" not in html.lower()
    assert "csrfmiddlewaretoken" not in html
    for action in ("demarrer", "pause", "reprendre", "ajouter_temps", "suivant", "terminer"):
        assert f"/{action}/" not in html
    assert "Réinitialiser" not in html


# --- Grille adaptative et couleurs ---------------------------------------------


@pytest.mark.parametrize("taille", [1, 2, 3, 4])
def test_grille_adaptative_selon_le_nombre_de_questions(
    client_prof, prof, groupe, eleves, banque, taille
):
    seance = creer_seance(_quiz_de_taille(prof, banque, taille), groupe, prof)
    _demarrer(seance)

    html = client_prof.get(_url(seance)).content.decode()

    assert f"grille-tableau--{taille}" in html
    assert html.count('class="carte-question"') == taille
    assert f'data-nb-questions="{taille}"' in html


@pytest.mark.parametrize("taille", [1, 2, 3, 4])
def test_chaque_carte_porte_sa_couleur_et_son_symbole(
    client_prof, prof, groupe, eleves, banque, taille
):
    seance = creer_seance(_quiz_de_taille(prof, banque, taille), groupe, prof)
    _demarrer(seance)

    html = client_prof.get(_url(seance)).content.decode()

    for index in range(taille):
        couleur = PALETTE[index]
        assert f"--couleur-question: {couleur.hex}" in html
        assert couleur.symbole in html
        assert couleur.nom in html
        assert f'aria-label="Question {index + 1} — {couleur.aria_label}"' in html


def test_enonce_et_choix_sont_rendus_en_katex(client_prof, prof, groupe, eleves, banque):
    quiz = Quiz.objects.create(titre="Maths", proprietaire=prof)
    question = Question.objects.create(
        question_set=banque, enonce="Calculer $x^2 + 1$"
    )
    for ordre, texte in enumerate(["$0$", "$x^2$"]):
        Choice.objects.create(
            question=question, ordre=ordre, texte=texte, est_correct=ordre == 1
        )
    QuizQuestion.objects.create(quiz=quiz, question=question, ordre=0)
    seance = creer_seance(quiz, groupe, prof)
    _demarrer(seance)

    html = client_prof.get(_url(seance)).content.decode()

    assert "data-katex" in html
    assert "Calculer $x^2 + 1$" in html
    assert "$x^2$" in html


def test_image_de_question_est_affichee(
    client_prof, prof, groupe, eleves, banque, tmp_path, settings
):
    settings.MEDIA_ROOT = tmp_path
    quiz = Quiz.objects.create(titre="Image", proprietaire=prof)
    question = Question.objects.create(
        question_set=banque,
        enonce="Quelle est cette figure ?",
        image=SimpleUploadedFile("figure.png", PNG_1X1, content_type="image/png"),
    )
    Choice.objects.create(question=question, ordre=0, texte="A", est_correct=True)
    Choice.objects.create(question=question, ordre=1, texte="B")
    QuizQuestion.objects.create(quiz=quiz, question=question, ordre=0)
    seance = creer_seance(quiz, groupe, prof)
    _demarrer(seance)

    html = client_prof.get(_url(seance)).content.decode()

    assert 'class="carte-question__image"' in html
    assert "figure" in html
    assert "Illustration de la question 1" in html


# --- Minuteur, compteur et QR ---------------------------------------------------


def test_minuteur_geants_et_compteur(client_prof, seance):
    _demarrer(seance, secondes=90)
    html = client_prof.get(_url(seance)).content.decode()

    assert 'id="minuteur-tableau"' in html
    assert 'id="compteur-reponses"' in html
    assert "0 / 2" in html
    assert 'data-ends-at="' in html
    assert "Temps restant" in html


def test_compteur_reflete_les_reponses_recues(client_prof, seance):
    _demarrer(seance)
    participant = seance.participants.first()
    step = seance.steps.get(index=0)
    question = step.step_questions.select_related("question").get(ordre=0).question
    Answer.objects.create(
        participant=participant,
        step=step,
        question=question,
        choix_selectionnes=["A"],
        id_client="tableau-1",
    )

    html = client_prof.get(_url(seance)).content.decode()
    assert "1 / 2" in html


def test_pre_seance_affiche_le_qr_et_le_code(client_prof, seance):
    html = client_prof.get(_url(seance)).content.decode()

    assert "Rejoignez la séance" in html
    assert seance.code_session in html
    assert reverse("qr_seance", args=[seance.code_session]) in html
    assert "/rejoindre/" in html
    assert "qr-panel__image" in html


def test_en_cours_n_affiche_plus_le_qr(client_prof, seance):
    _demarrer(seance)
    html = client_prof.get(_url(seance)).content.decode()

    assert "Rejoignez la séance" not in html
    assert "qr-panel__image" not in html
    assert "carte-question" in html


# --- Endpoint temps réel --------------------------------------------------------


def test_endpoint_tableau_payload(client_prof, seance):
    _demarrer(seance)
    response = client_prof.get(_url_etat(seance))

    assert response.status_code == 200
    payload = response.json()
    assert set(payload) == {
        "statut",
        "step_index",
        "nombre_etapes",
        "ends_at",
        "reponses",
        "total",
    }
    assert payload["statut"] == "EN_COURS"
    assert payload["step_index"] == 0
    assert payload["nombre_etapes"] == 4
    assert payload["reponses"] == 0
    assert payload["total"] == 2
    assert "enonce" not in response.content.decode()


def test_endpoint_tableau_refuse_les_methodes_non_get(client_prof, seance):
    assert client_prof.post(_url_etat(seance)).status_code == 405


# --- Feuille et script ----------------------------------------------------------


def test_tableau_css_est_calibre_pour_le_videoprojecteur():
    css = Path(finders.find("qcm/tableau.css")).read_text(encoding="utf-8")

    assert "100vw" in css
    assert "100vh" in css
    assert "overflow: hidden" in css
    assert "12vh" in css
    assert "border-top: 6px" in css
    assert "grid-template-columns: repeat(2, minmax(0, 1fr))" in css
    assert "minuteur-tableau--alerte" in css
    assert "@keyframes pulsation-minuteur" in css


def test_tableau_js_gere_minuteur_compteur_et_rechargement():
    script = Path(finders.find("qcm/tableau.js")).read_text(encoding="utf-8")

    assert "fetch" in script
    assert "minuteur-tableau--alerte" in script
    assert "location.reload" in script
    assert "renderToString" in script
    assert "step_index" in script
