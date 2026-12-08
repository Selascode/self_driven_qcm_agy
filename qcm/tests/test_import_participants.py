"""Oracle de l'import transactionnel d'élèves CSV/JSON (ticket T05).

Couvre l'import depuis l'interface Web et la commande
`manage.py import_participants`, la recherche de groupe insensible à la casse
(`nom__iexact`), la génération de `code_etudiant` unique et la garantie de
non-écrasement des élèves existants.
"""

import json
import re

import pytest
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.core.management.base import CommandError
from django.urls import reverse

from qcm.models import Groupe, Student
from qcm.services import generer_code_etudiant, importer_participants

User = get_user_model()

CODE_PATTERN = re.compile(r"^MARIE-DUP\d{2}$")


@pytest.fixture
def prof(db):
    return User.objects.create_user(username="professeur", password="secret")


@pytest.fixture
def prof_b(db):
    return User.objects.create_user(username="professeur-b", password="secret-b")


@pytest.fixture
def groupe(prof):
    return Groupe.objects.create(nom="PAO-2026", proprietaire=prof)


def _csv(contenu):
    return SimpleUploadedFile("eleves.csv", contenu.encode("utf-8"), content_type="text/csv")


def _json(donnees):
    return SimpleUploadedFile(
        "eleves.json",
        json.dumps(donnees).encode("utf-8"),
        content_type="application/json",
    )


# --- Génération de code lisible ----------------------------------------------


def test_generer_code_etudiant_format_lisible(db):
    """Le code généré suit `PRENOM-NOMXX`, insensible aux accents."""
    code = generer_code_etudiant("Marie", "Dupont")
    assert CODE_PATTERN.match(code)
    assert code.isupper()


def test_generer_code_etudiant_accents_et_espaces(db):
    """Les accents et espaces sont normalisés en majuscules ASCII."""
    code = generer_code_etudiant("Chloé", "De La Tour")
    assert code.startswith("CHLOE-DEL")


def test_generer_code_etudiant_evite_les_collisions(db):
    """Un code déjà pris génère un code différent."""
    Groupe.objects.create(nom="G", proprietaire=User.objects.create_user(username="u1"))
    premier = "MARIE-DUP33"
    Student.objects.create(
        groupe=Groupe.objects.first(),
        nom="Dupont",
        prenom="Marie",
        code_etudiant=premier,
    )
    second = generer_code_etudiant("Marie", "Dupont")
    assert second != premier
    assert CODE_PATTERN.match(second)


# --- Service d'import ---------------------------------------------------------


def test_importer_participants_csv(groupe):
    """L'import CSV crée les élèves avec leur identifiant INSA optionnel."""
    contenu = "nom,prenom,identifiant_insa\nDupont,Marie,INS-1\nMartin,Paul,\n"

    resume = importer_participants(groupe, contenu)

    assert resume.crees == 2
    assert resume.ignores == 0
    marie = groupe.students.get(nom="Dupont")
    assert CODE_PATTERN.match(marie.code_etudiant)
    assert marie.identifiant_insa == "INS-1"
    paul = groupe.students.get(nom="Martin")
    assert paul.identifiant_insa in (None, "")


def test_importer_participants_json(groupe):
    """L'import JSON accepte une liste d'objets `nom/prenom/identifiant_insa`."""
    donnees = [
        {"nom": "Dupont", "prenom": "Marie", "identifiant_insa": "INS-1"},
        {"nom": "Martin", "prenom": "Paul"},
    ]

    resume = importer_participants(groupe, json.dumps(donnees))

    assert resume.crees == 2
    assert groupe.students.count() == 2


def test_importer_participants_necrase_pas_les_existants(groupe):
    """Un élève existant conservé intact : ni doublon, ni nouveau code."""
    existant = Student.objects.create(
        groupe=groupe,
        nom="Dupont",
        prenom="Marie",
        code_etudiant="MARIE-DUP33",
        identifiant_insa="ANCIEN",
    )
    contenu = "nom,prenom,identifiant_insa\nDupont,Marie,NOUVEAU\nMartin,Paul,\n"

    resume = importer_participants(groupe, contenu)

    assert resume.crees == 1
    assert resume.ignores == 1
    assert groupe.students.count() == 2
    existant.refresh_from_db()
    assert existant.code_etudiant == "MARIE-DUP33"
    assert existant.identifiant_insa == "ANCIEN"


def test_importer_participants_est_transactionnel(groupe):
    """Une ligne invalide annule tout l'import : aucune écriture partielle."""
    contenu = "nom,prenom\nDupont,Marie\nMartin,\n"

    with pytest.raises(ValueError):
        importer_participants(groupe, contenu)

    assert Student.objects.count() == 0


def test_importer_participants_fichier_vide_refuse(groupe):
    """Un fichier sans aucune ligne valide est rejeté."""
    with pytest.raises(ValueError):
        importer_participants(groupe, "nom,prenom\n")

    assert Student.objects.count() == 0


# --- Commande `import_participants` ------------------------------------------


def test_commande_csv_recherche_groupe_insensible_a_la_casse(groupe, tmp_path):
    """La commande trouve le groupe via `nom__iexact` et importe les élèves."""
    fichier = tmp_path / "eleves.csv"
    fichier.write_text("nom,prenom,identifiant_insa\nDupont,Marie,INS-1\n", encoding="utf-8")

    call_command(
        "import_participants",
        str(fichier),
        groupe="pao-2026",
        proprietaire="professeur",
    )

    assert groupe.students.count() == 1
    assert CODE_PATTERN.match(groupe.students.get().code_etudiant)


def test_commande_json(prof, tmp_path):
    """La commande accepte aussi un fichier JSON."""
    groupe = Groupe.objects.create(nom="PAO-2026", proprietaire=prof)
    fichier = tmp_path / "eleves.json"
    fichier.write_text(
        json.dumps([{"nom": "Dupont", "prenom": "Marie"}]), encoding="utf-8"
    )

    call_command(
        "import_participants",
        str(fichier),
        groupe="PAO-2026",
        proprietaire="professeur",
    )

    assert groupe.students.count() == 1


def test_commande_groupe_inconnu_leve_commanderror(prof, tmp_path):
    """Un groupe introuvable échoue proprement, sans rien créer."""
    fichier = tmp_path / "eleves.csv"
    fichier.write_text("nom,prenom\nDupont,Marie\n", encoding="utf-8")

    with pytest.raises(CommandError):
        call_command(
            "import_participants",
            str(fichier),
            groupe="INEXISTANT",
            proprietaire="professeur",
        )

    assert Student.objects.count() == 0


def test_commande_respecte_le_proprietaire(prof, prof_b, tmp_path):
    """Deux groupes homonymes : seul celui du propriétaire visé est alimenté."""
    groupe_a = Groupe.objects.create(nom="PAO-2026", proprietaire=prof)
    groupe_b = Groupe.objects.create(nom="PAO-2026", proprietaire=prof_b)
    fichier = tmp_path / "eleves.csv"
    fichier.write_text("nom,prenom\nDupont,Marie\n", encoding="utf-8")

    call_command(
        "import_participants",
        str(fichier),
        groupe="PAO-2026",
        proprietaire="professeur-b",
    )

    assert groupe_b.students.count() == 1
    assert groupe_a.students.count() == 0


def test_commande_annule_tout_si_ligne_invalide(groupe, tmp_path):
    """Une ligne invalide fait échouer la commande sans écriture partielle."""
    fichier = tmp_path / "eleves.csv"
    fichier.write_text("nom,prenom\nDupont,Marie\nMartin,\n", encoding="utf-8")

    with pytest.raises(CommandError):
        call_command(
            "import_participants",
            str(fichier),
            groupe="PAO-2026",
            proprietaire="professeur",
        )

    assert Student.objects.count() == 0


def test_commande_fichier_absent_leve_commanderror(groupe, tmp_path):
    """Un fichier source manquant est signalé par une `CommandError`."""
    with pytest.raises(CommandError):
        call_command(
            "import_participants",
            str(tmp_path / "absent.csv"),
            groupe="PAO-2026",
            proprietaire="professeur",
        )


# --- Import via l'interface Web ----------------------------------------------


def test_import_web_csv(client, prof, groupe):
    """L'import CSV depuis la vue Groupe crée les élèves."""
    client.force_login(prof)

    response = client.post(
        reverse("importer_eleves", args=[groupe.pk]),
        {"fichier": _csv("nom,prenom\nDupont,Marie\n")},
    )

    assert response.status_code == 302
    assert groupe.students.count() == 1


def test_import_web_json_sans_ecraser(client, prof, groupe):
    """L'import Web JSON n'écrase pas les élèves existants."""
    existant = Student.objects.create(
        groupe=groupe, nom="Dupont", prenom="Marie", code_etudiant="MARIE-DUP33"
    )
    client.force_login(prof)

    response = client.post(
        reverse("importer_eleves", args=[groupe.pk]),
        {
            "fichier": _json(
                [
                    {"nom": "Dupont", "prenom": "Marie"},
                    {"nom": "Martin", "prenom": "Paul"},
                ]
            )
        },
    )

    assert response.status_code == 302
    assert groupe.students.count() == 2
    existant.refresh_from_db()
    assert existant.code_etudiant == "MARIE-DUP33"


def test_import_web_fichier_invalide_aucune_ecriture(client, prof, groupe):
    """Un import invalide depuis le Web n'écrit rien et signale l'erreur."""
    client.force_login(prof)

    response = client.post(
        reverse("importer_eleves", args=[groupe.pk]),
        {"fichier": _csv("nom,prenom\nDupont,Marie\nMartin,\n")},
    )

    assert response.status_code == 200
    assert groupe.students.count() == 0
    assert "Import" in response.content.decode("utf-8")
