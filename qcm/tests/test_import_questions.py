"""Oracle de l'import transactionnel de questions CSV/JSON (ticket T06).

Couvre l'import depuis l'interface Web (`/prof/banques/<pk>/questions/import/`)
et la commande `manage.py import_quiz`. La validation stricte (2 à 6 choix, au
moins un choix correct) est appliquée avant toute insertion et l'import est
intégralement transactionnel : un fichier invalide ne laisse aucune trace.
"""

import json

import pytest
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.core.management.base import CommandError
from django.urls import reverse

from qcm.models import Question, QuestionSet
from qcm.services import importer_questions

User = get_user_model()


@pytest.fixture
def prof(db):
    return User.objects.create_user(username="professeur", password="secret")


@pytest.fixture
def prof_b(db):
    return User.objects.create_user(username="professeur-b", password="secret-b")


@pytest.fixture
def banque(prof):
    return QuestionSet.objects.create(titre="Banque PAO", proprietaire=prof)


def _csv(contenu, nom="questions.csv"):
    return SimpleUploadedFile(nom, contenu.encode("utf-8"), content_type="text/csv")


def _json(donnees, nom="questions.json"):
    return SimpleUploadedFile(
        nom, json.dumps(donnees).encode("utf-8"), content_type="application/json"
    )


CSV_VALIDE = (
    "enonce,choix,type_question,facteur_penalite\n"
    'La dérivée de $x^2$ est,"*$2x$|$x$|$x^3$",UNIQUE,0.5\n'
    'Cocher les nombres pairs,"*2|*4|3",MULTIPLE,0.25\n'
)

JSON_VALIDE = [
    {
        "enonce": "La dérivée de $x^2$ est",
        "type_question": "UNIQUE",
        "choix": [
            {"texte": "$2x$", "est_correct": True},
            {"texte": "$x$", "est_correct": False},
        ],
    },
    {
        "enonce": "Cocher les nombres pairs",
        "type_question": "MULTIPLE",
        "facteur_penalite": "0.25",
        "choix": [
            {"texte": "2", "est_correct": True},
            {"texte": "4", "est_correct": True},
            {"texte": "3", "est_correct": False},
        ],
    },
]


# --- Service : imports valides ------------------------------------------------


def test_importer_questions_csv_insere_les_choix_ordonnes(banque):
    """Un CSV valide crée les questions et leurs choix ordonnés `A..F`."""
    resultat = importer_questions(banque, CSV_VALIDE)

    assert (resultat.crees, resultat.ignores) == (2, 0)
    question = banque.questions.get(enonce="La dérivée de $x^2$ est")
    choix = list(question.choices.order_by("ordre"))
    assert [c.texte for c in choix] == ["$2x$", "$x$", "$x^3$"]
    assert [c.est_correct for c in choix] == [True, False, False]
    assert [c.lettre for c in choix] == ["A", "B", "C"]


def test_importer_questions_json_insere_les_choix(banque):
    """Un JSON valide crée les questions avec type et pénalité."""
    resultat = importer_questions(banque, json.dumps(JSON_VALIDE))

    assert (resultat.crees, resultat.ignores) == (2, 0)
    question = banque.questions.get(enonce="Cocher les nombres pairs")
    assert question.type_question == Question.TypeQuestion.MULTIPLE
    assert str(question.facteur_penalite) == "0.25"
    assert question.choices.filter(est_correct=True).count() == 2


def test_importer_questions_csv_avec_bom(banque):
    """Un CSV encodé en UTF-8 BOM est lisible et importé."""
    contenu = "\ufeff" + CSV_VALIDE

    resultat = importer_questions(banque, contenu)

    assert resultat.crees == 2


def test_importer_questions_ignore_doublons(banque):
    """Un énoncé déjà présent est ignoré, jamais dupliqué ni écrasé."""
    importer_questions(banque, CSV_VALIDE)

    resultat = importer_questions(banque, CSV_VALIDE)

    assert (resultat.crees, resultat.ignores) == (0, 2)
    assert banque.questions.count() == 2


# --- Service : validations strictes avant insertion -------------------------


@pytest.mark.parametrize(
    "choix",
    [
        "Seul",  # un seul choix
        "A|B|C|D|E|F|G",  # sept choix
        "A|B",  # aucun choix correct
    ],
)
def test_importer_questions_refuse_choix_invalides(banque, choix):
    """Moins de 2 choix, plus de 6 choix ou aucun correct : tout est rejeté."""
    contenu = f"enonce,choix\nQuestion piège,\"{choix}\"\n"

    with pytest.raises(ValueError):
        importer_questions(banque, contenu)

    assert banque.questions.count() == 0


def test_import_invalide_est_transactionnel(banque):
    """Un fichier mixte ne laisse aucune insertion partielle."""
    contenu = (
        "enonce,choix\n"
        'Valide,"*A|B"\n'
        'Invalide,"Seul"\n'
    )

    with pytest.raises(ValueError):
        importer_questions(banque, contenu)

    assert banque.questions.count() == 0


def test_import_fichier_vide_refuse(banque):
    """Un contenu vide est refusé."""
    with pytest.raises(ValueError):
        importer_questions(banque, "   \n")


def test_import_banque_invalide_refuse():
    """Un objet qui n'est pas une `QuestionSet` est refusé."""
    with pytest.raises(ValueError):
        importer_questions(object(), CSV_VALIDE)


def test_import_json_non_liste_refuse(banque):
    """Un JSON qui n'est pas une liste de questions est refusé."""
    with pytest.raises(ValueError):
        importer_questions(banque, json.dumps({"enonce": "seul"}))


# --- Vue Web d'import --------------------------------------------------------


def test_import_web_csv(client, prof, banque):
    """Le professeur importe un CSV via l'interface Web dédiée."""
    client.force_login(prof)

    response = client.post(
        reverse("importer_questions", args=[banque.pk]), {"fichier": _csv(CSV_VALIDE)}
    )

    assert response.status_code == 302
    assert banque.questions.count() == 2


def test_import_web_json(client, prof, banque):
    """Le professeur importe un JSON via l'interface Web dédiée."""
    client.force_login(prof)

    response = client.post(
        reverse("importer_questions", args=[banque.pk]), {"fichier": _json(JSON_VALIDE)}
    )

    assert response.status_code == 302
    assert banque.questions.count() == 2


def test_import_web_fichier_invalide_aucune_insertion(client, prof, banque):
    """Un fichier invalide est rejeté sans insertion et sans erreur 500."""
    client.force_login(prof)
    contenu = 'enonce,choix\nInvalide,"Seul"\n'

    response = client.post(
        reverse("importer_questions", args=[banque.pk]), {"fichier": _csv(contenu)}
    )

    assert response.status_code == 302
    assert banque.questions.count() == 0


def test_import_web_sans_fichier(client, prof, banque):
    """L'absence de fichier est signalée sans insertion."""
    client.force_login(prof)

    response = client.post(reverse("importer_questions", args=[banque.pk]), {})

    assert response.status_code == 302
    assert banque.questions.count() == 0


def test_import_web_banque_autre_professeur_refusee(client, prof, prof_b):
    """INV-AUTH-02 : impossible d'importer dans la banque d'un autre professeur."""
    banque_b = QuestionSet.objects.create(titre="B", proprietaire=prof_b)
    client.force_login(prof)

    response = client.post(
        reverse("importer_questions", args=[banque_b.pk]), {"fichier": _csv(CSV_VALIDE)}
    )

    assert response.status_code == 404
    assert banque_b.questions.count() == 0


# --- Commande `manage.py import_quiz` --------------------------------------


def test_commande_import_quiz_csv(prof, prof_b, banque, tmp_path):
    """La commande importe un CSV dans la banque ciblée du propriétaire."""
    chemin = tmp_path / "questions.csv"
    chemin.write_text(CSV_VALIDE, encoding="utf-8")

    call_command(
        "import_quiz",
        str(chemin),
        banque="Banque PAO",
        proprietaire="professeur",
    )

    assert banque.questions.count() == 2


def test_commande_import_quiz_json(prof, banque, tmp_path):
    """La commande importe un JSON dans la banque ciblée."""
    chemin = tmp_path / "questions.json"
    chemin.write_text(json.dumps(JSON_VALIDE), encoding="utf-8")

    call_command(
        "import_quiz",
        str(chemin),
        banque="banque pao",  # insensible à la casse
        proprietaire="professeur",
    )

    assert banque.questions.count() == 2


def test_commande_import_quiz_banque_inconnue(prof, banque, tmp_path):
    """Une banque inconnue lève `CommandError`."""
    chemin = tmp_path / "questions.csv"
    chemin.write_text(CSV_VALIDE, encoding="utf-8")

    with pytest.raises(CommandError):
        call_command(
            "import_quiz",
            str(chemin),
            banque="Inexistante",
            proprietaire="professeur",
        )


def test_commande_import_quiz_professeur_inconnu(prof, banque, tmp_path):
    """Un professeur inconnu lève `CommandError`."""
    chemin = tmp_path / "questions.csv"
    chemin.write_text(CSV_VALIDE, encoding="utf-8")

    with pytest.raises(CommandError):
        call_command(
            "import_quiz",
            str(chemin),
            banque="Banque PAO",
            proprietaire="fantome",
        )


def test_commande_import_quiz_fichier_introuvable(prof, banque, tmp_path):
    """Un fichier introuvable lève `CommandError`."""
    with pytest.raises(CommandError):
        call_command(
            "import_quiz",
            str(tmp_path / "absent.csv"),
            banque="Banque PAO",
            proprietaire="professeur",
        )


def test_commande_import_quiz_contenu_invalide(prof, banque, tmp_path):
    """Un contenu invalide lève `CommandError` sans insertion."""
    chemin = tmp_path / "questions.csv"
    chemin.write_text('enonce,choix\nInvalide,"Seul"\n', encoding="utf-8")

    with pytest.raises(CommandError):
        call_command(
            "import_quiz",
            str(chemin),
            banque="Banque PAO",
            proprietaire="professeur",
        )

    assert banque.questions.count() == 0
