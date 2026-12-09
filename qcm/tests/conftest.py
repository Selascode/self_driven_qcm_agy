"""Fixtures partagées par les oracles UI (T13 à T18).

Les tests antérieurs conservent leurs fixtures locales ; ce module fournit un
socle commun aux nouveaux tickets sans modifier les fichiers déjà commités.
"""

import pytest
from django.contrib.auth import get_user_model

from qcm.models import (
    Choice,
    Groupe,
    Question,
    QuestionSet,
    Quiz,
    QuizQuestion,
    Student,
)
from qcm.services.seance import creer_seance

User = get_user_model()


@pytest.fixture(autouse=True)
def _autoriser_ip_lan_courante(settings):
    """Ajoute l'IP LAN détectée au moment du test à `ALLOWED_HOSTS`.

    L'environnement de développement peut changer de réseau (VPN, Wi-Fi) entre
    l'import des settings et l'exécution des tests ; cette fixture évite un
    oracle dépendant de l'heure de démarrage.
    """
    from config.reseau import ip_lan

    hote = ip_lan()
    if not hote:
        return
    hotes = list(settings.ALLOWED_HOSTS)
    for candidat in (hote, f"{hote}:8000"):
        if candidat not in hotes:
            hotes.append(candidat)
    settings.ALLOWED_HOSTS = hotes

CODE_MARIE = "MARIE-DUP33"
CODE_LUC = "LUC-MAR44"


@pytest.fixture
def prof(db):
    return User.objects.create_user(username="prof", password="secret")


@pytest.fixture
def autre_prof(db):
    return User.objects.create_user(username="autre", password="secret")


@pytest.fixture
def groupe(prof):
    return Groupe.objects.create(nom="PAO-2026", proprietaire=prof)


@pytest.fixture
def eleves(groupe):
    return [
        Student.objects.create(
            groupe=groupe, nom="Dupont", prenom="Marie", code_etudiant=CODE_MARIE
        ),
        Student.objects.create(
            groupe=groupe, nom="Martin", prenom="Luc", code_etudiant=CODE_LUC
        ),
    ]


@pytest.fixture
def banque(prof):
    return QuestionSet.objects.create(titre="Banque PAO", proprietaire=prof)


@pytest.fixture
def quiz(prof, banque):
    """QCM de 4 questions à 3 choix, toutes composées dans l'ordre."""
    quiz = Quiz.objects.create(titre="QCM PAO", proprietaire=prof)
    for rang in range(4):
        question = Question.objects.create(
            question_set=banque,
            enonce=f"Question numéro {rang + 1}",
            type_question=Question.TypeQuestion.UNIQUE,
        )
        for ordre in range(3):
            Choice.objects.create(
                question=question,
                ordre=ordre,
                texte=f"Proposition {ordre + 1} de la question {rang + 1}",
                est_correct=ordre == 0,
            )
        QuizQuestion.objects.create(quiz=quiz, question=question, ordre=rang)
    return quiz


@pytest.fixture
def seance(quiz, groupe, eleves, prof):
    return creer_seance(quiz, groupe, prof, duree_etape_sec=30)


@pytest.fixture
def client_prof(client, prof):
    client.force_login(prof)
    return client


@pytest.fixture
def client_autre(client, autre_prof):
    client.force_login(autre_prof)
    return client
