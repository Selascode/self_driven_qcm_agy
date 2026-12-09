"""Oracle du mode papier (`T17`, `INV-PAP-01`).

Vérifie la feuille imprimable, la saisie manuelle `source='PAPIER'` et la règle
de fusion stricte : une réponse `APPLI` existante n'est jamais écrasée.
"""

from pathlib import Path

from django.contrib.staticfiles import finders
from django.urls import reverse

from qcm.models import Answer
from qcm.papier import enregistrer_reponse_papier
from qcm.services.reponses import ErreurReponse

CODE_MARIE = "MARIE-DUP33"
CODE_LUC = "LUC-MAR44"


def _questions(seance):
    return [
        liaison.question
        for liaison in seance.quiz.quiz_questions.select_related(
            "question"
        ).order_by("ordre", "pk")
    ]


def _participant(seance, code_etudiant=CODE_MARIE):
    return seance.participants.select_related("student").get(
        student__code_etudiant=code_etudiant
    )


def _url_feuille(seance):
    return reverse("feuille_reponse", args=[seance.code_session])


def _url_saisie(seance):
    return reverse("saisie_papier", args=[seance.code_session])


# --- Service de saisie papier ----------------------------------------------------


def test_saisie_papier_cree_une_reponse_source_papier(seance):
    question = _questions(seance)[0]
    participant = _participant(seance)

    resultat = enregistrer_reponse_papier(participant, question, ["A"])

    assert resultat.creee is True
    assert resultat.ignoree_application is False
    answer = resultat.answer
    assert answer.source == Answer.Source.PAPIER
    assert answer.choix_selectionnes == ["A"]
    assert answer.step.session_id == seance.pk
    assert answer.id_client.startswith("papier:")


def test_saisie_papier_normalise_les_lettres(seance):
    question = _questions(seance)[0]
    resultat = enregistrer_reponse_papier(_participant(seance), question, ["b", "A"])

    assert resultat.answer.choix_selectionnes == ["A", "B"]


def test_saisie_papier_accepte_une_abstention(seance):
    question = _questions(seance)[0]
    resultat = enregistrer_reponse_papier(_participant(seance), question, [])

    assert resultat.creee is True
    assert resultat.answer.choix_selectionnes == []


def test_reponse_application_n_est_jamais_ecrasee(seance):
    """INV-PAP-01 : l'application prime toujours sur le papier."""
    question = _questions(seance)[0]
    participant = _participant(seance)
    application = Answer.objects.create(
        participant=participant,
        step=seance.steps.get(index=0),
        question=question,
        choix_selectionnes=["B"],
        id_client="appli-prioritaire",
        source=Answer.Source.APPLI,
    )

    resultat = enregistrer_reponse_papier(participant, question, ["A"])

    assert resultat.creee is False
    assert resultat.ignoree_application is True
    assert resultat.answer.pk == application.pk
    application.refresh_from_db()
    assert application.choix_selectionnes == ["B"]
    assert application.source == Answer.Source.APPLI
    assert Answer.objects.filter(participant=participant, question=question).count() == 1


def test_une_reponse_papier_existante_peut_etre_corrigee(seance):
    question = _questions(seance)[0]
    participant = _participant(seance)
    premiere = enregistrer_reponse_papier(participant, question, ["A"])

    seconde = enregistrer_reponse_papier(participant, question, ["C"])

    assert seconde.creee is False
    assert seconde.ignoree_application is False
    assert seconde.answer.pk == premiere.answer.pk
    seconde.answer.refresh_from_db()
    assert seconde.answer.choix_selectionnes == ["C"]


def test_saisie_papier_refuse_un_choix_invalide(seance):
    question = _questions(seance)[0]
    participant = _participant(seance)

    try:
        enregistrer_reponse_papier(participant, question, ["Z"])
    except ErreurReponse as erreur:
        assert erreur.statut == 400
    else:  # pragma: no cover - garde-fou
        raise AssertionError("Un choix invalide doit être refusé.")
    assert Answer.objects.count() == 0


def test_saisie_papier_refuse_une_question_hors_quiz(seance, banque):
    from qcm.models import Question

    question = Question.objects.create(question_set=banque, enonce="Hors QCM")

    try:
        enregistrer_reponse_papier(_participant(seance), question, ["A"])
    except ErreurReponse as erreur:
        assert erreur.statut == 400
    else:  # pragma: no cover - garde-fou
        raise AssertionError("Une question hors QCM doit être refusée.")


# --- Feuille imprimable ----------------------------------------------------------


def test_feuille_anonyme_redirige_vers_login(client, seance):
    response = client.get(_url_feuille(seance))
    assert response.status_code == 302
    assert response.url.startswith("/accounts/login/")


def test_feuille_autre_professeur_renvoie_404(client_autre, seance):
    assert client_autre.get(_url_feuille(seance)).status_code == 404


def test_feuille_affiche_chaque_eleve_et_ses_cases(client_prof, seance):
    response = client_prof.get(_url_feuille(seance))
    html = response.content.decode()

    assert response.status_code == 200
    assert "Feuille de réponse" in html
    assert "Marie" in html
    assert "Luc" in html
    assert CODE_MARIE in html
    assert CODE_LUC in html
    assert "Question numéro 1" in html
    assert "qcm/papier.css" in html
    assert "page-feuille" in html
    assert "Imprimer" in html
    assert "/admin/" not in html


def test_feuille_affiche_les_lettres_valides_seulement(client_prof, seance):
    html = client_prof.get(_url_feuille(seance)).content.decode()

    # 2 élèves × 4 questions × 3 choix = 24 cases.
    assert html.count('class="case-papier"') == 24
    for lettre in ("A", "B", "C"):
        assert f'<span class="case-papier__lettre">{lettre}</span>' in html
    assert '<span class="case-papier__lettre">D</span>' not in html


def test_feuille_css_est_imprimable():
    css = Path(finders.find("qcm/papier.css")).read_text(encoding="utf-8")

    assert "@media print" in css
    assert "@page" in css
    assert "size: A4 portrait" in css
    assert "page-break-after" in css
    assert ".no-print" in css


# --- Formulaire de saisie --------------------------------------------------------


def test_saisie_anonyme_redirige_vers_login(client, seance):
    response = client.get(_url_saisie(seance))
    assert response.status_code == 302
    assert response.url.startswith("/accounts/login/")


def test_saisie_autre_professeur_renvoie_404(client_autre, seance):
    assert client_autre.get(_url_saisie(seance)).status_code == 404


def test_formulaire_saisie_presente_la_regle_de_fusion(client_prof, seance):
    response = client_prof.get(_url_saisie(seance))
    html = response.content.decode()

    assert response.status_code == 200
    assert "INV-PAP-01" in html
    assert "n'est" in html and "jamais" in html
    assert 'name="participant"' in html
    assert 'name="question"' in html
    assert 'name="choix"' in html
    assert CODE_MARIE in html


def test_post_saisie_cree_une_reponse_papier(client_prof, seance):
    question = _questions(seance)[0]
    participant = _participant(seance)

    response = client_prof.post(
        _url_saisie(seance),
        {"participant": participant.pk, "question": question.pk, "choix": ["A"]},
        follow=True,
    )
    html = response.content.decode()

    assert response.status_code == 200
    assert "Réponse papier enregistrée" in html
    assert "message--success" in html
    answer = Answer.objects.get()
    assert answer.source == Answer.Source.PAPIER
    assert answer.choix_selectionnes == ["A"]


def test_post_saisie_ne_reécrase_pas_une_reponse_application(client_prof, seance):
    question = _questions(seance)[0]
    participant = _participant(seance)
    application = Answer.objects.create(
        participant=participant,
        step=seance.steps.get(index=0),
        question=question,
        choix_selectionnes=["B"],
        id_client="appli-2",
        source=Answer.Source.APPLI,
    )

    response = client_prof.post(
        _url_saisie(seance),
        {"participant": participant.pk, "question": question.pk, "choix": ["A"]},
        follow=True,
    )
    html = response.content.decode()

    assert response.status_code == 200
    assert "INV-PAP-01" in html
    assert "message--warning" in html
    application.refresh_from_db()
    assert application.choix_selectionnes == ["B"]
    assert Answer.objects.count() == 1


def test_post_saisie_choix_invalide_reste_sur_le_formulaire(client_prof, seance):
    question = _questions(seance)[0]
    participant = _participant(seance)

    response = client_prof.post(
        _url_saisie(seance),
        {"participant": participant.pk, "question": question.pk, "choix": ["Z"]},
    )

    assert response.status_code == 200
    assert Answer.objects.count() == 0
    assert "erreur" in response.content.decode()


def test_saisie_liste_les_reponses_existantes_avec_leur_source(client_prof, seance):
    question = _questions(seance)[0]
    participant = _participant(seance)
    Answer.objects.create(
        participant=participant,
        step=seance.steps.get(index=0),
        question=question,
        choix_selectionnes=["A"],
        id_client="source-appli",
        source=Answer.Source.APPLI,
    )

    html = client_prof.get(_url_saisie(seance)).content.decode()

    assert "Application" in html
    assert "badge--en_cours" in html
