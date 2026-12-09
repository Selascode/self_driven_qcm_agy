"""Calcul des résultats d'une séance (`T16`).

Le module est volontairement séparé des vues HTTP : il ne dépend que de l'ORM et
du barème pur `qcm.notation`. Il alimente la page de synthèse du professeur et
l'export CSV INSA (`qcm.exports`).
"""

from __future__ import annotations

from qcm.models import Answer
from qcm.notation import note_finale, note_sur_20, score_question

LETTRES = "ABCDEF"


def _questions_ordonnees(quiz):
    """Questions du QCM triées par leur rang de composition."""
    return [
        liaison.question
        for liaison in quiz.quiz_questions.select_related("question").order_by(
            "ordre", "pk"
        )
    ]


def _cartes_choix(question):
    """Index des choix par identifiant, ordre et lettre."""
    par_pk = {}
    par_ordre = {}
    par_lettre = {}
    for choice in question.choices.all():
        lettre = chr(ord("A") + choice.ordre)
        par_pk[choice.pk] = lettre
        par_ordre[choice.ordre] = lettre
        par_lettre[lettre] = lettre
    return par_pk, par_ordre, par_lettre


def lettres_selection(answer, question):
    """Normalise `choix_selectionnes` en ensemble de lettres `A..F`.

    Accepte les lettres (`"A"`), les ordres (`0`) et les identifiants de
    `Choice` (`42`), conformément au contrat `JSONField` de `Answer`.
    """
    if answer is None:
        return set()
    valeurs = answer.choix_selectionnes
    if not isinstance(valeurs, (list, tuple, set)):
        return set()

    par_pk, par_ordre, par_lettre = _cartes_choix(question)
    lettres = set()
    for valeur in valeurs:
        if isinstance(valeur, bool):
            continue
        if isinstance(valeur, int):
            if valeur in par_pk:
                lettres.add(par_pk[valeur])
            elif valeur in par_ordre:
                lettres.add(par_ordre[valeur])
            continue
        if not isinstance(valeur, str):
            continue
        texte = valeur.strip().upper()
        if texte in par_lettre:
            lettres.add(texte)
            continue
        if texte.isdigit():
            nombre = int(texte)
            if nombre in par_pk:
                lettres.add(par_pk[nombre])
            elif nombre in par_ordre:
                lettres.add(par_ordre[nombre])
    return lettres


def score_reponse(answer, question):
    """Score d'une réponse pour une question, ou `0.0` en cas d'absence."""
    if answer is None:
        return 0.0
    corrects = {
        chr(ord("A") + choice.ordre)
        for choice in question.choices.all()
        if choice.est_correct
    }
    selection = lettres_selection(answer, question)
    return score_question(
        question.type_question,
        corrects,
        selection,
        question.facteur_penalite,
    )


def resultats_seance(session):
    """Synthèse complète d'une séance : élèves, notes et réussite par question.

    Structure retournée :

    * `questions` : questions du QCM dans l'ordre de composition ;
    * `lignes` : une entrée par participant (notes, détail par question) ;
    * `statistiques` : par question, `repondants`, `reussites`, `taux_reussite`
      (pourcentage de réussites parmi les participants ayant répondu) ;
    * `nombre_questions`, `nombre_participants`.
    """
    questions = _questions_ordonnees(session.quiz)
    participants = list(
        session.participants.select_related("student").order_by(
            "student__nom", "student__prenom"
        )
    )
    answers = {
        (answer.participant_id, answer.question_id): answer
        for answer in Answer.objects.filter(
            participant__session=session,
            question__in=questions,
        )
    }

    statistiques = {
        question.pk: {
            "question": question,
            "repondants": 0,
            "reussites": 0,
            "somme_scores": 0.0,
            "taux_reussite": 0.0,
        }
        for question in questions
    }

    lignes = []
    for participant in participants:
        detail = []
        scores = []
        for question in questions:
            answer = answers.get((participant.pk, question.pk))
            score = score_reponse(answer, question)
            scores.append(score)
            statistique = statistiques[question.pk]
            if answer is not None:
                statistique["repondants"] += 1
                statistique["somme_scores"] += score
                if score == 1.0:
                    statistique["reussites"] += 1
            detail.append(
                {
                    "question": question,
                    "answer": answer,
                    "selection": sorted(lettres_selection(answer, question)),
                    "score": score,
                }
            )

        brute = note_finale(scores)
        lignes.append(
            {
                "participant": participant,
                "student": participant.student,
                "detail": detail,
                "note_brute": brute,
                "note_sur_20": note_sur_20(brute, len(questions)),
                "nb_reponses": sum(1 for item in detail if item["answer"] is not None),
            }
        )

    for statistique in statistiques.values():
        repondants = statistique["repondants"]
        statistique["taux_reussite"] = (
            statistique["reussites"] / repondants * 100.0 if repondants else 0.0
        )
        statistique["moyenne"] = (
            statistique["somme_scores"] / repondants if repondants else 0.0
        )

    return {
        "seance": session,
        "questions": questions,
        "lignes": lignes,
        "statistiques": [statistiques[question.pk] for question in questions],
        "nombre_questions": len(questions),
        "nombre_participants": len(participants),
    }
