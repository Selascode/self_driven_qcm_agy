"""Oracle de la gestion des groupes et élèves (ticket T05).

Couvre `INV-AUTH-02` (protection des vues professeur et isolation stricte par
`proprietaire`) ainsi que `INV-UI-02` (templates métier dédiés, hors `/admin/`).
"""

import re

import pytest
from django.contrib.auth import get_user_model
from django.urls import reverse

from qcm.models import Groupe, Student

User = get_user_model()

CODE_MARIE_DUPONT = re.compile(r"^MARIE-DUP\d{2}$")


@pytest.fixture
def prof_a(db):
    """Professeur propriétaire de référence."""
    return User.objects.create_user(username="prof-a", password="secret-a")


@pytest.fixture
def prof_b(db):
    """Second professeur, sans accès aux ressources du premier."""
    return User.objects.create_user(username="prof-b", password="secret-b")


@pytest.fixture
def groupe_a(prof_a):
    return Groupe.objects.create(nom="PAO-2026", proprietaire=prof_a)


def test_vues_groupes_protegees_pour_anonyme(client, groupe_a):
    """INV-AUTH-02 : toutes les vues groupes/élèves redirigent un anonyme."""
    eleve = Student.objects.create(
        groupe=groupe_a, nom="Dupont", prenom="Marie", code_etudiant="MARIE-DUP33"
    )
    urls = [
        reverse("liste_groupes"),
        reverse("creer_groupe"),
        reverse("detail_groupe", args=[groupe_a.pk]),
        reverse("modifier_groupe", args=[groupe_a.pk]),
        reverse("supprimer_groupe", args=[groupe_a.pk]),
        reverse("ajouter_eleve", args=[groupe_a.pk]),
        reverse("modifier_eleve", args=[groupe_a.pk, eleve.pk]),
        reverse("supprimer_eleve", args=[groupe_a.pk, eleve.pk]),
        reverse("importer_eleves", args=[groupe_a.pk]),
    ]

    for url in urls:
        response = client.get(url)
        assert response.status_code == 302
        assert response.url.startswith("/accounts/login/")


def test_liste_groupes_isolee_par_proprietaire(client, prof_a, prof_b):
    """INV-AUTH-02 : la liste ne contient que les groupes du professeur connecté."""
    Groupe.objects.create(nom="GROUPE-A", proprietaire=prof_a)
    Groupe.objects.create(nom="GROUPE-B", proprietaire=prof_b)

    client.force_login(prof_a)
    response = client.get(reverse("liste_groupes"))

    assert response.status_code == 200
    html = response.content.decode("utf-8")
    assert "GROUPE-A" in html
    assert "GROUPE-B" not in html


def test_creation_groupe(client, prof_a):
    """Un professeur crée un groupe dont il devient propriétaire."""
    client.force_login(prof_a)

    response = client.post(reverse("creer_groupe"), {"nom": "PAO-2026"})

    assert response.status_code == 302
    groupe = Groupe.objects.get(nom="PAO-2026")
    assert groupe.proprietaire == prof_a


def test_creation_groupe_nom_vide_refusee(client, prof_a):
    """Un nom vide est rejeté sans créer de groupe."""
    client.force_login(prof_a)

    response = client.post(reverse("creer_groupe"), {"nom": "   "})

    assert response.status_code == 200
    assert Groupe.objects.count() == 0


def test_modification_groupe(client, prof_a, groupe_a):
    """Le propriétaire peut renommer son groupe."""
    client.force_login(prof_a)

    response = client.post(
        reverse("modifier_groupe", args=[groupe_a.pk]), {"nom": "PAO-2027"}
    )

    assert response.status_code == 302
    groupe_a.refresh_from_db()
    assert groupe_a.nom == "PAO-2027"


def test_suppression_groupe(client, prof_a, groupe_a):
    """Le propriétaire peut supprimer son groupe."""
    client.force_login(prof_a)

    response = client.post(reverse("supprimer_groupe", args=[groupe_a.pk]))

    assert response.status_code == 302
    assert not Groupe.objects.filter(pk=groupe_a.pk).exists()


def test_acces_groupe_autre_professeur_refuse(client, prof_a, prof_b):
    """INV-AUTH-02 : un professeur ne touche jamais le groupe d'un autre."""
    groupe_b = Groupe.objects.create(nom="GROUPE-B", proprietaire=prof_b)
    client.force_login(prof_a)

    assert client.get(reverse("detail_groupe", args=[groupe_b.pk])).status_code == 404
    assert client.get(reverse("modifier_groupe", args=[groupe_b.pk])).status_code == 404
    assert client.post(reverse("supprimer_groupe", args=[groupe_b.pk])).status_code == 404
    assert (
        client.post(
            reverse("ajouter_eleve", args=[groupe_b.pk]),
            {"nom": "Dupont", "prenom": "Marie"},
        ).status_code
        == 404
    )
    assert client.get(reverse("importer_eleves", args=[groupe_b.pk])).status_code == 404


def test_ajout_eleve_genere_code_lisible(client, prof_a, groupe_a):
    """`code_etudiant` est généré au format `PRENOM-NOMXX`, sans PIN."""
    client.force_login(prof_a)

    response = client.post(
        reverse("ajouter_eleve", args=[groupe_a.pk]),
        {"nom": "Dupont", "prenom": "Marie"},
    )

    assert response.status_code == 302
    eleve = groupe_a.students.get()
    assert CODE_MARIE_DUPONT.match(eleve.code_etudiant)
    assert eleve.identifiant_insa in (None, "")


def test_ajout_eleve_identifiant_insa_optionnel(client, prof_a, groupe_a):
    """L'`identifiant_insa` facultatif est conservé quand il est fourni."""
    client.force_login(prof_a)

    client.post(
        reverse("ajouter_eleve", args=[groupe_a.pk]),
        {"nom": "Dupont", "prenom": "Marie", "identifiant_insa": "INS-2026-42"},
    )

    eleve = groupe_a.students.get()
    assert eleve.identifiant_insa == "INS-2026-42"


def test_codes_etudiants_uniques_malgre_homonymes(client, prof_a, groupe_a):
    """Deux élèves homonymes reçoivent deux codes distincts et valides."""
    autre = Groupe.objects.create(nom="AUTRE-GROUPE", proprietaire=prof_a)
    client.force_login(prof_a)

    for groupe in (groupe_a, autre):
        client.post(
            reverse("ajouter_eleve", args=[groupe.pk]),
            {"nom": "Dupont", "prenom": "Marie"},
        )

    codes = list(Student.objects.values_list("code_etudiant", flat=True))
    assert len(codes) == 2
    assert len(set(codes)) == 2
    assert all(CODE_MARIE_DUPONT.match(code) for code in codes)


def test_modification_eleve_conserve_le_code(client, prof_a, groupe_a):
    """Modifier un élève ne régénère jamais son `code_etudiant`."""
    eleve = Student.objects.create(
        groupe=groupe_a, nom="Dupont", prenom="Marie", code_etudiant="MARIE-DUP33"
    )
    client.force_login(prof_a)

    response = client.post(
        reverse("modifier_eleve", args=[groupe_a.pk, eleve.pk]),
        {"nom": "Durand", "prenom": "Marie", "identifiant_insa": "INS-42"},
    )

    assert response.status_code == 302
    eleve.refresh_from_db()
    assert eleve.nom == "Durand"
    assert eleve.identifiant_insa == "INS-42"
    assert eleve.code_etudiant == "MARIE-DUP33"


def test_suppression_eleve(client, prof_a, groupe_a):
    """Le propriétaire peut retirer un élève de son groupe."""
    eleve = Student.objects.create(
        groupe=groupe_a, nom="Dupont", prenom="Marie", code_etudiant="MARIE-DUP33"
    )
    client.force_login(prof_a)

    response = client.post(reverse("supprimer_eleve", args=[groupe_a.pk, eleve.pk]))

    assert response.status_code == 302
    assert not Student.objects.filter(pk=eleve.pk).exists()


def test_eleve_d_un_autre_groupe_refuse(client, prof_a, groupe_a):
    """Un élève d'un autre groupe n'est pas manipulable via ce groupe."""
    autre = Groupe.objects.create(nom="AUTRE", proprietaire=prof_a)
    eleve = Student.objects.create(
        groupe=autre, nom="Martin", prenom="Paul", code_etudiant="PAUL-MAR12"
    )
    client.force_login(prof_a)

    assert (
        client.post(
            reverse("modifier_eleve", args=[groupe_a.pk, eleve.pk]),
            {"nom": "Martin", "prenom": "Paul"},
        ).status_code
        == 404
    )
    assert (
        client.post(reverse("supprimer_eleve", args=[groupe_a.pk, eleve.pk])).status_code
        == 404
    )


@pytest.mark.parametrize("name", ["liste_groupes", "detail_groupe"])
def test_pages_metier_utilisent_les_feuilles_dediees(client, prof_a, groupe_a, name):
    """INV-UI-02 : pages métier dédiées (app.css + prof.css), jamais vers `/admin/`."""
    client.force_login(prof_a)
    url = (
        reverse(name) if name == "liste_groupes" else reverse(name, args=[groupe_a.pk])
    )

    response = client.get(url)

    assert response.status_code == 200
    html = response.content.decode("utf-8")
    assert "/static/qcm/app.css" in html
    assert "/static/qcm/prof.css" in html
    assert "/admin/" not in html
