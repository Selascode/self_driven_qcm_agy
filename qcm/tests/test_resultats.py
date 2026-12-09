"""Oracle du calcul des résultats et de la vue de synthèse (`T16`).

Couvre `qcm/resultats.py` (barème, normalisation des sélections, notes et taux
de réussite) et `GET /prof/seance/<code>/resultats/` avec isolation stricte.
"""

from django.urls import reverse

from qcm.models import Answer, Choice, Question, QuizQuestion
from qcm.resultats import lettres_selection, resultats_seance, score_reponse

CODE_MARIE = "MARIE-DUP33"
CODE_LUC = "LUC-MAR44"


def _url(seance):
    return reverse("resultats_seance", args=[seance.code_session])


def _participant(seance, code_etudiant=CODE_MARIE):
    return seance.participants.select_related("student").get(
        student__code_etudiant=code_etudiant
    )


def _repondre(participant, question, choix, identifiant):
    return Answer.objects.create(
        participant=participant,
        step=participant.session.steps.get(index=0),
        question=question,
        choix_selectionnes=choix,
        id_client=identifiant,
    )


def _questions(seance):
    return [
        liaison.question
        for liaison in seance.quiz.quiz_questions.select_related(
            "question"
        ).order_by("ordre")
    ]


# --- Normalisation et barème ----------------------------------------------------


def test_lettres_selection_accepte_lettres_ordres_et_pk(seance):
    question = _questions(seance)[0]
    participant = _participant(seance)
    answer = _repondre(participant, question, ["A"], "norm-1")

    assert lettres_selection(answer, question) == {"A"}

    answer.choix_selectionnes = [0]
    answer.save(update_fields=["choix_selectionnes"])
    assert lettres_selection(answer, question) == {"A"}

    choice = question.choices.get(ordre=1)
    answer.choix_selectionnes = [choice.pk]
    answer.save(update_fields=["choix_selectionnes"])
    assert lettres_selection(answer, question) == {"B"}


def test_lettres_selection_ignore_les_valeurs_invalides(seance):
    question = _questions(seance)[0]
    participant = _participant(seance)
    answer = _repondre(participant, question, ["Z", True, None, "A"], "norm-2")

    assert lettres_selection(answer, question) == {"A"}
    assert lettres_selection(None, question) == set()


def test_bonne_reponse_unique_vaut_un_point(seance):
    question = _questions(seance)[0]
    answer = _repondre(_participant(seance), question, ["A"], "score-1")

    assert score_reponse(answer, question) == 1.0


def test_mauvaise_reponse_unique_est_penalisee(seance):
    question = _questions(seance)[0]
    answer = _repondre(_participant(seance), question, ["B"], "score-2")

    assert score_reponse(answer, question) == -0.5


def test_abstention_vaut_zero(seance):
    question = _questions(seance)[0]
    answer = _repondre(_participant(seance), question, [], "score-3")

    assert score_reponse(answer, question) == 0.0
    assert score_reponse(None, question) == 0.0


def test_question_multiple_proportionnelle_et_penalisee(prof, banque, groupe, eleves):
    question = Question.objects.create(
        question_set=banque,
        enonce="Choisir A et B",
        type_question=Question.TypeQuestion.MULTIPLE,
    )
    Choice.objects.create(question=question, ordre=0, texte="A", est_correct=True)
    Choice.objects.create(question=question, ordre=1, texte="B", est_correct=True)
    Choice.objects.create(question=question, ordre=2, texte="C")

    participant = groupe.students.first()
    from qcm.models import Participant, Session

    quiz = seance_quiz(prof)
    QuizQuestion.objects.create(quiz=quiz, question=question, ordre=0)
    seance = Session.objects.create(
        quiz=quiz, groupe=groupe, proprietaire=prof, code_session="MULT01"
    )
    from qcm.models import Step

    step = Step.objects.create(session=seance, index=0, bloc_index=0)
    participant_seance = Participant.objects.create(
        session=seance, student=participant, couleur_base_index=0
    )
    answer = Answer.objects.create(
        participant=participant_seance,
        step=step,
        question=question,
        choix_selectionnes=["A"],
        id_client="multi-1",
    )

    assert score_reponse(answer, question) == 0.5
    answer.choix_selectionnes = ["A", "B"]
    answer.save(update_fields=["choix_selectionnes"])
    assert score_reponse(answer, question) == 1.0
    answer.choix_selectionnes = ["A", "C"]
    answer.save(update_fields=["choix_selectionnes"])
    assert score_reponse(answer, question) == -0.5


def seance_quiz(prof):
    from qcm.models import Quiz

    return Quiz.objects.create(titre="Quiz multiple", proprietaire=prof)


# --- Synthèse de séance ---------------------------------------------------------


def test_resultats_calculent_notes_brutes_et_sur_20(seance):
    questions = _questions(seance)
    for participant in seance.participants.all():
        for rang, question in enumerate(questions):
            _repondre(
                participant,
                question,
                ["A"],
                f"ok-{participant.pk}-{rang}",
            )

    resultats = resultats_seance(seance)

    assert resultats["nombre_questions"] == 4
    assert resultats["nombre_participants"] == 2
    for ligne in resultats["lignes"]:
        assert ligne["note_brute"] == 4.0
        assert ligne["note_sur_20"] == 20.0
        assert ligne["nb_reponses"] == 4


def test_resultats_appliquent_le_plancher_zero(seance):
    questions = _questions(seance)
    for question in questions:
        _repondre(_participant(seance), question, ["B"], f"ko-{question.pk}")

    ligne = next(
        ligne
        for ligne in resultats_seance(seance)["lignes"]
        if ligne["student"].code_etudiant == CODE_MARIE
    )
    assert ligne["note_brute"] == 0.0
    assert ligne["note_sur_20"] == 0.0


def test_resultats_incluent_les_eleves_sans_reponse(seance):
    resultats = resultats_seance(seance)

    assert len(resultats["lignes"]) == 2
    assert all(ligne["note_brute"] == 0.0 for ligne in resultats["lignes"])
    assert all(ligne["nb_reponses"] == 0 for ligne in resultats["lignes"])


def test_taux_de_reussite_par_question(seance):
    questions = _questions(seance)
    _repondre(_participant(seance, CODE_MARIE), questions[0], ["A"], "taux-1")
    _repondre(_participant(seance, CODE_LUC), questions[0], ["B"], "taux-2")

    resultats = resultats_seance(seance)
    statistique = resultats["statistiques"][0]

    assert statistique["repondants"] == 2
    assert statistique["reussites"] == 1
    assert statistique["taux_reussite"] == 50.0
    assert statistique["moyenne"] == 0.25


def test_resultats_prennent_en_compte_les_reponses_papier(seance):
    question = _questions(seance)[0]
    answer = _repondre(_participant(seance), question, ["A"], "papier-1")
    answer.source = Answer.Source.PAPIER
    answer.save(update_fields=["source"])

    resultats = resultats_seance(seance)
    assert resultats["statistiques"][0]["reussites"] == 1


# --- Vue professeur -------------------------------------------------------------


def test_resultats_anonyme_redirige_vers_login(client, seance):
    response = client.get(_url(seance))
    assert response.status_code == 302
    assert response.url.startswith("/accounts/login/")


def test_resultats_autre_professeur_renvoie_404(client_autre, seance):
    assert client_autre.get(_url(seance)).status_code == 404


def test_vue_resultats_affiche_les_notes_et_liens(client_prof, seance):
    questions = _questions(seance)
    for question in questions:
        _repondre(_participant(seance), question, ["A"], f"vue-{question.pk}")

    response = client_prof.get(_url(seance))
    html = response.content.decode()

    assert response.status_code == 200
    assert "Résultats" in html
    assert "Marie" in html
    assert "Luc" in html
    assert "20,00" in html or "20.00" in html
    assert "100,0 %" in html or "100.0 %" in html
    assert reverse("export_resultats_csv", args=[seance.code_session]) in html
    assert "qcm/prof.css" in html
    assert "/admin/" not in html


def test_vue_resultats_sans_participant_est_stable(client_prof, prof, quiz):
    from qcm.models import Groupe
    from qcm.services.seance import creer_seance

    groupe_vide = Groupe.objects.create(nom="Vide", proprietaire=prof)
    seance = creer_seance(quiz, groupe_vide, prof)

    response = client_prof.get(_url(seance))

    assert response.status_code == 200
    assert "Aucun participant" in response.content.decode()
