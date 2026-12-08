"""Oracle d'authentification professeur et de contrôle d'accès (ticket T04).

Couvre les invariants `INV-AUTH-01` (accueil public à deux actions) et
`INV-AUTH-02` (redirection des anonymes et isolation stricte par `proprietaire`).
"""

import re
from urllib.parse import parse_qs, urlparse

import pytest
from django.http import Http404

from qcm.models import Groupe, QuestionSet, Quiz, Session
from qcm.securite import objet_du_proprietaire_ou_404


@pytest.fixture
def professeur_a(db, django_user_model):
    """Professeur propriétaire des ressources de référence."""
    return django_user_model.objects.create_user(
        username="professeur-a", password="mot-de-passe-a"
    )


@pytest.fixture
def professeur_b(db, django_user_model):
    """Second professeur, sans accès aux ressources du premier."""
    return django_user_model.objects.create_user(
        username="professeur-b", password="mot-de-passe-b"
    )


def test_accueil_public_affiche_uniquement_les_deux_actions(client):
    """INV-AUTH-01 : `/` est public et n'expose que les deux actions attendues."""
    response = client.get("/")

    assert response.status_code == 200
    html = response.content.decode("utf-8")
    assert "Rejoindre une séance" in html
    assert "Espace professeur" in html
    assert 'href="/rejoindre/"' in html
    assert 'href="/accounts/login/"' in html

    actions = re.findall(r'data-action="([^"]+)"', html)
    assert actions == ["rejoindre", "espace-professeur"]
    assert "/admin/" not in html
    assert "Déconnexion" not in html


@pytest.mark.parametrize("url", ["/", "/rejoindre/", "/accounts/login/"])
def test_pages_publiques_accessibles_sans_authentification(client, url):
    """Les pages publiques répondent 200 à un visiteur anonyme."""
    assert client.get(url).status_code == 200


def test_vue_professeur_anonyme_redirige_vers_login(client):
    """INV-AUTH-02 : un anonyme sur `/prof/` reçoit une redirection HTTP 302."""
    response = client.get("/prof/")

    assert response.status_code == 302
    destination = urlparse(response.url)
    assert destination.path == "/accounts/login/"
    assert parse_qs(destination.query)["next"] == ["/prof/"]


def test_login_valide_redirige_vers_espace_professeur(client, professeur_a):
    """Une authentification valide ouvre l'espace professeur."""
    response = client.post(
        "/accounts/login/",
        {"username": "professeur-a", "password": "mot-de-passe-a"},
    )

    assert response.status_code == 302
    assert response.url == "/prof/"
    assert client.get("/prof/").status_code == 200


def test_login_invalide_reste_sur_le_formulaire(client, professeur_a):
    """Des identifiants erronés ne délivrent pas de session authentifiée."""
    response = client.post(
        "/accounts/login/",
        {"username": "professeur-a", "password": "mauvais-mot-de-passe"},
    )

    assert response.status_code == 200
    assert "Se connecter" in response.content.decode("utf-8")
    assert client.get("/prof/").status_code == 302


def test_logout_post_redirige_accueil_et_ferme_la_session(client, professeur_a):
    """La déconnexion (POST) ferme la session et renvoie vers l'accueil."""
    client.force_login(professeur_a)

    response = client.post("/accounts/logout/")

    assert response.status_code == 302
    assert response.url == "/"
    assert client.get("/prof/").status_code == 302


@pytest.mark.django_db
def test_espace_professeur_ne_divulgue_pas_les_donnees_d_un_autre(
    client, professeur_a, professeur_b
):
    """INV-AUTH-02 : l'espace professeur ne montre que les ressources possédées."""
    groupe_etranger = Groupe.objects.create(nom="GROUPE-ETRANGER-B", proprietaire=professeur_b)
    banque_etrangere = QuestionSet.objects.create(
        titre="BANQUE-ETRANGERE-B", proprietaire=professeur_b
    )
    quiz_etranger = Quiz.objects.create(titre="QUIZ-ETRANGER-B", proprietaire=professeur_b)
    session_etrangere = Session.objects.create(
        quiz=quiz_etranger,
        groupe=groupe_etranger,
        proprietaire=professeur_b,
        code_session="ZZZ999",
    )

    client.force_login(professeur_a)
    response = client.get("/prof/")

    assert response.status_code == 200
    html = response.content.decode("utf-8")
    assert groupe_etranger.nom not in html
    assert banque_etrangere.titre not in html
    assert quiz_etranger.titre not in html
    assert session_etrangere.code_session not in html


@pytest.mark.django_db
def test_isolation_par_proprietaire_sur_tous_les_modeles_professeur(
    professeur_a, professeur_b
):
    """INV-AUTH-02 : le helper de propriété renvoie 404 sur la ressource d'autrui."""
    groupe_a = Groupe.objects.create(nom="Groupe A", proprietaire=professeur_a)
    groupe_b = Groupe.objects.create(nom="Groupe B", proprietaire=professeur_b)

    banque_a = QuestionSet.objects.create(titre="Banque A", proprietaire=professeur_a)
    banque_b = QuestionSet.objects.create(titre="Banque B", proprietaire=professeur_b)

    quiz_a = Quiz.objects.create(titre="Quiz A", proprietaire=professeur_a)
    quiz_b = Quiz.objects.create(titre="Quiz B", proprietaire=professeur_b)

    session_a = Session.objects.create(
        quiz=quiz_a,
        groupe=groupe_a,
        proprietaire=professeur_a,
        code_session="AAA111",
    )
    session_b = Session.objects.create(
        quiz=quiz_b,
        groupe=groupe_b,
        proprietaire=professeur_b,
        code_session="BBB222",
    )

    ressources = [
        (Groupe, groupe_a, groupe_b),
        (QuestionSet, banque_a, banque_b),
        (Quiz, quiz_a, quiz_b),
        (Session, session_a, session_b),
    ]
    for modele, propre, etranger in ressources:
        assert objet_du_proprietaire_ou_404(modele, professeur_a, pk=propre.pk) == propre
        with pytest.raises(Http404):
            objet_du_proprietaire_ou_404(modele, professeur_a, pk=etranger.pk)
