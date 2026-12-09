"""Services de la banque de questions et de la composition de QCM (SPEC.md §8).

Ce module est partagé par l'interface Web (`/prof/banques/...`) et la commande
`manage.py import_quiz` : un seul chemin de code garantit la même validation
stricte (2 à 6 choix, au moins un choix correct) et la même transactionnalité.
"""

import csv
import io
import json
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

from django.core.exceptions import ValidationError
from django.db import transaction

from qcm.models import Choice, Question, QuestionSet, Quiz, QuizQuestion

NB_CHOIX_MIN = 2
NB_CHOIX_MAX = 6
_SEPARATEUR_CHOIX = "|"
_MARQUEUR_CORRECT = "*"
_TYPE_DEFAUT = Question.TypeQuestion.UNIQUE


@dataclass(frozen=True)
class ResultatImportQuestions:
    """Bilan d'un import : questions créées et doublons ignorés."""

    crees: int
    ignores: int


@dataclass(frozen=True)
class ChoixImporte:
    texte: str
    est_correct: bool


@dataclass(frozen=True)
class QuestionImportee:
    enonce: str
    type_question: str
    facteur_penalite: Decimal
    choix: list


def _cle_enonce(enonce):
    """Clé de déduplication insensible aux espaces et à la casse."""
    return " ".join((enonce or "").split()).lower()


def _valider_choix(choix, numero=None):
    """Vérifie strictement 2 à 6 choix et au moins un choix correct."""
    suffixe = f" (question {numero})" if numero is not None else ""
    if not NB_CHOIX_MIN <= len(choix) <= NB_CHOIX_MAX:
        raise ValueError(
            f"Il faut entre {NB_CHOIX_MIN} et {NB_CHOIX_MAX} choix{suffixe}."
        )
    if not any(item.est_correct for item in choix):
        raise ValueError(f"Au moins un choix correct est requis{suffixe}.")


def _analyser_type(valeur, numero):
    type_question = (valeur or _TYPE_DEFAUT).strip().upper()
    if type_question not in Question.TypeQuestion.values:
        raise ValueError(f"Type de question inconnu (question {numero}) : {valeur!r}.")
    return type_question


def _analyser_penalite(valeur, numero):
    if valeur in (None, ""):
        return Decimal("0.5")
    try:
        penalite = Decimal(str(valeur).strip())
    except (InvalidOperation, AttributeError) as exc:
        raise ValueError(f"Facteur de pénalité invalide (question {numero}).") from exc
    if not Decimal("0") <= penalite <= Decimal("1"):
        raise ValueError(
            f"Le facteur de pénalité doit être compris entre 0 et 1 (question {numero})."
        )
    return penalite


def _choix_depuis_texte(valeur, numero):
    """Analyse une liste de choix séparés par `|` (les corrects sont préfixés `*`)."""
    brut = valeur or ""
    entrees = [entree.strip() for entree in str(brut).split(_SEPARATEUR_CHOIX)]
    choix = []
    for entree in entrees:
        if not entree:
            continue
        est_correct = entree.startswith(_MARQUEUR_CORRECT)
        texte = entree[len(_MARQUEUR_CORRECT):].strip() if est_correct else entree
        if not texte:
            raise ValueError(f"Choix vide détecté (question {numero}).")
        choix.append(ChoixImporte(texte=texte, est_correct=est_correct))
    return choix


def _choix_depuis_json(valeur, numero):
    if not isinstance(valeur, list):
        raise ValueError(f"Le champ « choix » doit être une liste (question {numero}).")
    choix = []
    for entree in valeur:
        if isinstance(entree, str):
            choix.extend(_choix_depuis_texte(entree, numero))
        elif isinstance(entree, dict):
            texte = str(entree.get("texte") or "").strip()
            if not texte:
                raise ValueError(f"Un choix sans texte a été détecté (question {numero}).")
            choix.append(ChoixImporte(texte=texte, est_correct=bool(entree.get("est_correct"))))
        else:
            raise ValueError(f"Format de choix non reconnu (question {numero}).")
    return choix


def _analyser_question(ligne, numero, source_json):
    enonce = str(ligne.get("enonce") or "").strip()
    if not enonce:
        raise ValueError(f"L'énoncé est obligatoire (question {numero}).")
    if source_json:
        choix = _choix_depuis_json(ligne.get("choix"), numero)
    else:
        choix = _choix_depuis_texte(ligne.get("choix"), numero)
    _valider_choix(choix, numero)
    return QuestionImportee(
        enonce=enonce,
        type_question=_analyser_type(ligne.get("type_question"), numero),
        facteur_penalite=_analyser_penalite(ligne.get("facteur_penalite"), numero),
        choix=choix,
    )


def _lire_lignes(contenu):
    """Convertit un contenu CSV ou JSON en `(liste de lignes, source_json)`."""
    if not isinstance(contenu, str):
        contenu = contenu.decode("utf-8-sig")
    contenu = contenu.lstrip("\ufeff").strip()
    if not contenu:
        return [], False

    if contenu.startswith(("[", "{")):
        donnees = json.loads(contenu)
        if isinstance(donnees, dict):
            donnees = donnees.get("questions", [donnees])
        if not isinstance(donnees, list):
            raise ValueError("Le JSON doit contenir une liste de questions.")
        for item in donnees:
            if not isinstance(item, dict):
                raise ValueError("Chaque entrée JSON doit être un objet.")
        return donnees, True

    lecteur = csv.DictReader(io.StringIO(contenu))
    return [dict(ligne) for ligne in lecteur], False


def importer_questions(question_set, contenu):
    """Importe transactionnellement des questions dans `question_set`.

    Toutes les lignes sont validées (2 à 6 choix, au moins un choix correct)
    avant la moindre insertion. Une question dont l'énoncé existe déjà dans la
    banque est ignorée, jamais écrasée. Au moindre contenu invalide, aucune
    écriture n'est conservée et une `ValueError` est levée.
    """
    if not isinstance(question_set, QuestionSet):
        raise ValueError("Une banque de questions valide est requise pour l'import.")

    lignes, source_json = _lire_lignes(contenu)
    questions = [
        _analyser_question(ligne, numero, source_json)
        for numero, ligne in enumerate(lignes, start=1)
    ]
    if not questions:
        raise ValueError("Le fichier ne contient aucune question à importer.")

    existants = {
        _cle_enonce(enonce) for enonce in question_set.questions.values_list("enonce", flat=True)
    }

    crees = 0
    ignores = 0
    with transaction.atomic():
        for donnee in questions:
            cle = _cle_enonce(donnee.enonce)
            if cle in existants:
                ignores += 1
                continue
            question = Question.objects.create(
                question_set=question_set,
                enonce=donnee.enonce,
                type_question=donnee.type_question,
                facteur_penalite=donnee.facteur_penalite,
            )
            Choice.objects.bulk_create(
                [
                    Choice(
                        question=question,
                        ordre=ordre,
                        texte=item.texte,
                        est_correct=item.est_correct,
                    )
                    for ordre, item in enumerate(donnee.choix)
                ]
            )
            existants.add(cle)
            crees += 1

    return ResultatImportQuestions(crees=crees, ignores=ignores)


def synchroniser_choix(question, choix):
    """Applique une liste ordonnée de `(texte, est_correct)` à une question.

    La validation stricte (2 à 6 choix, au moins un correct) est effectuée avant
    toute écriture. Les choix existants conservent leur identité par position.
    """
    nettoyes = [
        ChoixImporte(texte=(texte or "").strip(), est_correct=bool(correct))
        for texte, correct in choix
    ]
    nettoyes = [item for item in nettoyes if item.texte]
    _valider_choix(nettoyes)

    existants = list(question.choices.order_by("ordre", "pk"))
    with transaction.atomic():
        for index, objet in enumerate(existants):
            objet.ordre = 100 + index
            objet.save(update_fields=["ordre"])
        for index, item in enumerate(nettoyes):
            if index < len(existants):
                objet = existants[index]
                objet.ordre = index
                objet.texte = item.texte
                objet.est_correct = item.est_correct
                objet.save(update_fields=["ordre", "texte", "est_correct"])
            else:
                Choice.objects.create(
                    question=question,
                    ordre=index,
                    texte=item.texte,
                    est_correct=item.est_correct,
                )
        for surplus in existants[len(nettoyes):]:
            surplus.delete()


def definir_composition(quiz, questions):
    """Remplace la composition ordonnée d'un `Quiz` via `QuizQuestion`."""
    if not isinstance(quiz, Quiz):
        raise ValidationError("Un QCM valide est requis pour la composition.")
    questions = list(questions)
    if not questions:
        raise ValidationError("Un QCM doit comporter au moins une question.")
    for question in questions:
        if question.question_set.proprietaire_id != quiz.proprietaire_id:
            raise ValidationError(
                "Une question composée doit appartenir à une banque du professeur."
            )
    with transaction.atomic():
        quiz.quiz_questions.all().delete()
        QuizQuestion.objects.bulk_create(
            [
                QuizQuestion(quiz=quiz, question=question, ordre=ordre)
                for ordre, question in enumerate(questions)
            ]
        )
