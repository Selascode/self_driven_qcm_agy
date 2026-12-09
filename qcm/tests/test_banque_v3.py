"""Oracle de la banque de questions et de la composition de QCM (ticket T06).

Couvre `INV-AUTH-02` (protection des vues professeur et isolation stricte par
`proprietaire`) et `INV-UI-02` (templates métier dédiés, aucun lien `/admin/`).
"""

import io

import pytest
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse

from qcm.models import Choice, Question, QuestionSet, Quiz, QuizQuestion
from qcm.services import synchroniser_choix

User = get_user_model()


def _image_png(nom="schema.png"):
    """Retourne une petite image PNG valide pour tester l'upload `ImageField`."""
    from PIL import Image

    tampon = io.BytesIO()
    Image.new("RGB", (4, 4), (29, 78, 216)).save(tampon, format="PNG")
    return SimpleUploadedFile(nom, tampon.getvalue(), content_type="image/png")


@pytest.fixture
def prof_a(db):
    return User.objects.create_user(username="prof-a", password="secret-a")


@pytest.fixture
def prof_b(db):
    return User.objects.create_user(username="prof-b", password="secret-b")


@pytest.fixture
def banque_a(prof_a):
    return QuestionSet.objects.create(titre="Banque PAO", proprietaire=prof_a)


@pytest.fixture
def media_temporaire(settings, tmp_path):
    """Isole les uploads d'images hors du dépôt."""
    settings.MEDIA_ROOT = tmp_path
    return tmp_path


def _creer_question(banque, enonce="1 + 1 = ?", type_question=Question.TypeQuestion.UNIQUE):
    question = Question.objects.create(
        question_set=banque, enonce=enonce, type_question=type_question
    )
    Choice.objects.create(question=question, ordre=0, texte="2", est_correct=True)
    Choice.objects.create(question=question, ordre=1, texte="3", est_correct=False)
    return question


# --- INV-AUTH-02 : protection et isolation des vues professeur ----------------


def test_vues_banque_protegees_pour_anonyme(client, banque_a):
    """INV-AUTH-02 : toutes les vues banque/QCM redirigent un anonyme vers login."""
    question = _creer_question(banque_a)
    quiz = Quiz.objects.create(titre="QCM démo", proprietaire=banque_a.proprietaire)
    urls = [
        reverse("liste_banques"),
        reverse("creer_banque"),
        reverse("detail_banque", args=[banque_a.pk]),
        reverse("modifier_banque", args=[banque_a.pk]),
        reverse("supprimer_banque", args=[banque_a.pk]),
        reverse("creer_question", args=[banque_a.pk]),
        reverse("modifier_question", args=[banque_a.pk, question.pk]),
        reverse("supprimer_question", args=[banque_a.pk, question.pk]),
        reverse("importer_questions", args=[banque_a.pk]),
        reverse("liste_quiz"),
        reverse("creer_quiz"),
        reverse("detail_quiz", args=[quiz.pk]),
        reverse("modifier_quiz", args=[quiz.pk]),
        reverse("supprimer_quiz", args=[quiz.pk]),
        reverse("composer_quiz", args=[quiz.pk]),
    ]

    for url in urls:
        response = client.get(url)
        assert response.status_code == 302
        assert response.url.startswith("/accounts/login/")


def test_liste_banques_isolee_par_proprietaire(client, prof_a, prof_b):
    """INV-AUTH-02 : la liste n'affiche que les banques du professeur connecté."""
    QuestionSet.objects.create(titre="BANQUE-A", proprietaire=prof_a)
    QuestionSet.objects.create(titre="BANQUE-B", proprietaire=prof_b)

    client.force_login(prof_a)
    response = client.get(reverse("liste_banques"))

    assert response.status_code == 200
    html = response.content.decode("utf-8")
    assert "BANQUE-A" in html
    assert "BANQUE-B" not in html


def test_banque_d_un_autre_professeur_inaccessible(client, prof_a, prof_b):
    """INV-AUTH-02 : un professeur ne touche jamais la banque d'un autre."""
    banque_b = QuestionSet.objects.create(titre="BANQUE-B", proprietaire=prof_b)
    question_b = _creer_question(banque_b)
    client.force_login(prof_a)

    assert client.get(reverse("detail_banque", args=[banque_b.pk])).status_code == 404
    assert client.get(reverse("modifier_banque", args=[banque_b.pk])).status_code == 404
    assert client.post(reverse("supprimer_banque", args=[banque_b.pk])).status_code == 404
    assert client.get(reverse("creer_question", args=[banque_b.pk])).status_code == 404
    assert (
        client.get(reverse("modifier_question", args=[banque_b.pk, question_b.pk])).status_code
        == 404
    )
    assert (
        client.post(
            reverse("supprimer_question", args=[banque_b.pk, question_b.pk])
        ).status_code
        == 404
    )
    assert (
        client.post(reverse("importer_questions", args=[banque_b.pk])).status_code == 404
    )


def test_quiz_d_un_autre_professeur_inaccessible(client, prof_a, prof_b):
    """INV-AUTH-02 : un professeur ne pilote jamais le QCM d'un autre."""
    quiz_b = Quiz.objects.create(titre="QCM-B", proprietaire=prof_b)
    client.force_login(prof_a)

    assert client.get(reverse("detail_quiz", args=[quiz_b.pk])).status_code == 404
    assert client.get(reverse("modifier_quiz", args=[quiz_b.pk])).status_code == 404
    assert client.post(reverse("supprimer_quiz", args=[quiz_b.pk])).status_code == 404
    assert client.get(reverse("composer_quiz", args=[quiz_b.pk])).status_code == 404


def test_isolation_liste_quiz(client, prof_a, prof_b):
    """INV-AUTH-02 : la liste des QCM est filtrée par propriétaire."""
    Quiz.objects.create(titre="QCM-A", proprietaire=prof_a)
    Quiz.objects.create(titre="QCM-B", proprietaire=prof_b)

    client.force_login(prof_a)
    html = client.get(reverse("liste_quiz")).content.decode("utf-8")

    assert "QCM-A" in html
    assert "QCM-B" not in html


# --- CRUD QuestionSet --------------------------------------------------------


def test_creation_banque(client, prof_a):
    """Le professeur crée une banque dont il devient propriétaire."""
    client.force_login(prof_a)

    response = client.post(reverse("creer_banque"), {"titre": "Banque PAO"})

    assert response.status_code == 302
    banque = QuestionSet.objects.get(titre="Banque PAO")
    assert banque.proprietaire == prof_a


def test_creation_banque_titre_vide_refusee(client, prof_a):
    """Un titre vide est rejeté sans créer de banque."""
    client.force_login(prof_a)

    response = client.post(reverse("creer_banque"), {"titre": "   "})

    assert response.status_code == 200
    assert QuestionSet.objects.count() == 0


def test_modifier_et_supprimer_banque(client, prof_a, banque_a):
    """Le propriétaire renomme puis supprime sa banque."""
    client.force_login(prof_a)

    response = client.post(
        reverse("modifier_banque", args=[banque_a.pk]), {"titre": "Banque renommée"}
    )
    assert response.status_code == 302
    banque_a.refresh_from_db()
    assert banque_a.titre == "Banque renommée"

    response = client.post(reverse("supprimer_banque", args=[banque_a.pk]))
    assert response.status_code == 302
    assert not QuestionSet.objects.filter(pk=banque_a.pk).exists()


# --- CRUD Question + Choice (KaTeX et images) --------------------------------


def test_creation_question_avec_choix(client, prof_a, banque_a):
    """Une question est créée avec ses choix ordonnés `A..F`."""
    client.force_login(prof_a)

    response = client.post(
        reverse("creer_question", args=[banque_a.pk]),
        {
            "enonce": "La dérivée de $x^2$ est :",
            "type_question": Question.TypeQuestion.UNIQUE,
            "facteur_penalite": "0.5",
            "choix_0": "$2x$",
            "correct_0": "on",
            "choix_1": "$x$",
            "choix_2": "$x^3$",
        },
    )

    assert response.status_code == 302
    question = banque_a.questions.get()
    assert "$x^2$" in question.enonce
    choix = list(question.choices.order_by("ordre"))
    assert [c.texte for c in choix] == ["$2x$", "$x$", "$x^3$"]
    assert [c.est_correct for c in choix] == [True, False, False]
    assert [c.lettre for c in choix] == ["A", "B", "C"]


def test_creation_question_avec_image(client, prof_a, banque_a, media_temporaire):
    """L'`ImageField` optionnel est accepté et conservé."""
    client.force_login(prof_a)

    response = client.post(
        reverse("creer_question", args=[banque_a.pk]),
        {
            "enonce": "Quel est ce montage ?",
            "type_question": Question.TypeQuestion.UNIQUE,
            "facteur_penalite": "0.5",
            "image": _image_png(),
            "choix_0": "Série",
            "correct_0": "on",
            "choix_1": "Parallèle",
        },
    )

    assert response.status_code == 302
    question = banque_a.questions.get()
    assert question.image.name


@pytest.mark.parametrize(
    "donnees",
    [
        # un seul choix -> refusé
        {"choix_0": "Unique", "correct_0": "on"},
        # aucun choix correct -> refusé
        {"choix_0": "A", "choix_1": "B"},
    ],
)
def test_creation_question_choix_invalides_refusee(client, prof_a, banque_a, donnees):
    """La validation stricte (2 à 6 choix, >= 1 correct) bloque l'insertion."""
    client.force_login(prof_a)
    payload = {
        "enonce": "Question invalide",
        "type_question": Question.TypeQuestion.UNIQUE,
        "facteur_penalite": "0.5",
    }
    payload.update(donnees)

    response = client.post(reverse("creer_question", args=[banque_a.pk]), payload)

    assert response.status_code == 200
    assert banque_a.questions.count() == 0


def test_synchroniser_choix_rejette_plus_de_six(banque_a):
    """Le service refuse strictement plus de 6 choix."""
    question = _creer_question(banque_a)

    with pytest.raises(ValueError):
        synchroniser_choix(question, [(f"Choix {i}", i == 0) for i in range(7)])


def test_modifier_question_synchronise_les_choix(client, prof_a, banque_a):
    """Éditer une question met à jour l'énoncé et resynchronise les choix."""
    question = _creer_question(banque_a)
    client.force_login(prof_a)

    response = client.post(
        reverse("modifier_question", args=[banque_a.pk, question.pk]),
        {
            "enonce": "Énoncé corrigé",
            "type_question": Question.TypeQuestion.MULTIPLE,
            "facteur_penalite": "0.25",
            "choix_0": "Bonne",
            "correct_0": "on",
            "choix_1": "Mauvaise",
        },
    )

    assert response.status_code == 302
    question.refresh_from_db()
    assert question.enonce == "Énoncé corrigé"
    assert question.type_question == Question.TypeQuestion.MULTIPLE
    choix = list(question.choices.order_by("ordre"))
    assert [c.texte for c in choix] == ["Bonne", "Mauvaise"]
    assert [c.est_correct for c in choix] == [True, False]


def test_supprimer_question(client, prof_a, banque_a):
    """Le propriétaire supprime une question de sa banque."""
    question = _creer_question(banque_a)
    client.force_login(prof_a)

    response = client.post(reverse("supprimer_question", args=[banque_a.pk, question.pk]))

    assert response.status_code == 302
    assert not Question.objects.filter(pk=question.pk).exists()


def test_question_d_une_autre_banque_refusee(client, prof_a, banque_a):
    """Une question d'une autre banque n'est pas manipulable via cette banque."""
    autre = QuestionSet.objects.create(titre="Autre", proprietaire=prof_a)
    question = _creer_question(autre)
    client.force_login(prof_a)

    assert (
        client.get(reverse("modifier_question", args=[banque_a.pk, question.pk])).status_code
        == 404
    )
    assert (
        client.post(
            reverse("supprimer_question", args=[banque_a.pk, question.pk])
        ).status_code
        == 404
    )


# --- Composition ordonnée d'un Quiz via QuizQuestion -------------------------


def test_composition_quiz_ordonnee(client, prof_a, banque_a):
    """La composition crée des `QuizQuestion` avec l'ordre croissant saisi."""
    question_b = _creer_question(banque_a, enonce="Deuxième question")
    question_a = _creer_question(banque_a, enonce="Première question")
    quiz = Quiz.objects.create(titre="QCM PAO", proprietaire=prof_a)
    client.force_login(prof_a)

    response = client.post(
        reverse("composer_quiz", args=[quiz.pk]),
        {
            "questions": [question_a.pk, question_b.pk],
            f"ordre_{question_a.pk}": "0",
            f"ordre_{question_b.pk}": "1",
        },
    )

    assert response.status_code == 302
    liaisons = list(quiz.quiz_questions.order_by("ordre"))
    assert [liaison.question_id for liaison in liaisons] == [question_a.pk, question_b.pk]
    assert [liaison.ordre for liaison in liaisons] == [0, 1]


def test_composition_quiz_respecte_rangs_inverses(client, prof_a, banque_a):
    """Un rang plus petit place la question en tête, indépendamment de l'ordre du DOM."""
    question_b = _creer_question(banque_a, enonce="B")
    question_a = _creer_question(banque_a, enonce="A")
    quiz = Quiz.objects.create(titre="QCM", proprietaire=prof_a)
    client.force_login(prof_a)

    client.post(
        reverse("composer_quiz", args=[quiz.pk]),
        {
            "questions": [question_a.pk, question_b.pk],
            f"ordre_{question_a.pk}": "5",
            f"ordre_{question_b.pk}": "1",
        },
    )

    liaisons = list(quiz.quiz_questions.order_by("ordre"))
    assert [liaison.question_id for liaison in liaisons] == [question_b.pk, question_a.pk]


def test_composition_remplace_l_ancienne(client, prof_a, banque_a):
    """Recomposer remplace intégralement les liaisons précédentes."""
    question_a = _creer_question(banque_a, enonce="A")
    question_b = _creer_question(banque_a, enonce="B")
    quiz = Quiz.objects.create(titre="QCM", proprietaire=prof_a)
    QuizQuestion.objects.create(quiz=quiz, question=question_a, ordre=0)
    client.force_login(prof_a)

    client.post(
        reverse("composer_quiz", args=[quiz.pk]),
        {"questions": [question_b.pk], f"ordre_{question_b.pk}": "0"},
    )

    liaisons = list(quiz.quiz_questions.all())
    assert [liaison.question_id for liaison in liaisons] == [question_b.pk]


def test_composition_vide_refusee(client, prof_a, banque_a):
    """Une composition sans question est rejetée et conserve l'ancienne."""
    question = _creer_question(banque_a)
    quiz = Quiz.objects.create(titre="QCM", proprietaire=prof_a)
    QuizQuestion.objects.create(quiz=quiz, question=question, ordre=0)
    client.force_login(prof_a)

    response = client.post(reverse("composer_quiz", args=[quiz.pk]), {})

    assert response.status_code == 200
    assert quiz.quiz_questions.count() == 1


def test_composition_ignore_questions_d_un_autre_professeur(client, prof_a, prof_b, banque_a):
    """Une question d'un autre professeur ne peut pas être composée."""
    banque_b = QuestionSet.objects.create(titre="B", proprietaire=prof_b)
    question_b = _creer_question(banque_b, enonce="Interdite")
    question_a = _creer_question(banque_a, enonce="Autorisée")
    quiz = Quiz.objects.create(titre="QCM", proprietaire=prof_a)
    client.force_login(prof_a)

    response = client.post(
        reverse("composer_quiz", args=[quiz.pk]),
        {
            "questions": [question_a.pk, question_b.pk],
            f"ordre_{question_a.pk}": "0",
            f"ordre_{question_b.pk}": "1",
        },
    )

    assert response.status_code == 200
    assert quiz.quiz_questions.count() == 0


def test_detail_quiz_affiche_la_composition_ordonnee(client, prof_a, banque_a):
    """Le détail du QCM liste les questions dans l'ordre de composition."""
    premiere = _creer_question(banque_a, enonce="QUESTION-UN")
    seconde = _creer_question(banque_a, enonce="QUESTION-DEUX")
    quiz = Quiz.objects.create(titre="QCM", proprietaire=prof_a)
    QuizQuestion.objects.create(quiz=quiz, question=seconde, ordre=0)
    QuizQuestion.objects.create(quiz=quiz, question=premiere, ordre=1)
    client.force_login(prof_a)

    html = client.get(reverse("detail_quiz", args=[quiz.pk])).content.decode("utf-8")

    assert html.index("QUESTION-DEUX") < html.index("QUESTION-UN")


def test_creation_renommage_suppression_quiz(client, prof_a):
    """CRUD QCM : création, renommage puis suppression."""
    client.force_login(prof_a)

    response = client.post(reverse("creer_quiz"), {"titre": "QCM PAO"})
    assert response.status_code == 302
    quiz = Quiz.objects.get(titre="QCM PAO")
    assert quiz.proprietaire == prof_a

    response = client.post(reverse("modifier_quiz", args=[quiz.pk]), {"titre": "QCM PAO v2"})
    assert response.status_code == 302
    quiz.refresh_from_db()
    assert quiz.titre == "QCM PAO v2"

    response = client.post(reverse("supprimer_quiz", args=[quiz.pk]))
    assert response.status_code == 302
    assert not Quiz.objects.filter(pk=quiz.pk).exists()


# --- INV-UI-02 : pages métier dédiées, aucun lien `/admin/` ------------------


@pytest.mark.parametrize(
    "name",
    ["liste_banques", "detail_banque", "liste_quiz", "detail_quiz", "composer_quiz"],
)
def test_pages_banque_utilisent_les_feuilles_dediees(client, prof_a, banque_a, name):
    """INV-UI-02 : app.css + prof.css chargées, aucun lien vers `/admin/`."""
    quiz = Quiz.objects.create(titre="QCM démo", proprietaire=prof_a)
    args = []
    if name == "detail_banque":
        args = [banque_a.pk]
    elif name in {"detail_quiz", "composer_quiz"}:
        args = [quiz.pk]
    client.force_login(prof_a)

    response = client.get(reverse(name, args=args))

    assert response.status_code == 200
    html = response.content.decode("utf-8")
    assert "/static/qcm/app.css" in html
    assert "/static/qcm/prof.css" in html
    assert "/admin/" not in html


def test_formulaire_question_affiche_les_six_lignes(client, prof_a, banque_a):
    """Le formulaire expose 6 lignes `A..F` et hérite de `base.html`."""
    client.force_login(prof_a)

    html = client.get(reverse("creer_question", args=[banque_a.pk])).content.decode("utf-8")

    for lettre in "ABCDEF":
        assert f">{lettre}<" in html
    assert "/static/qcm/prof.css" in html
    assert "/admin/" not in html
