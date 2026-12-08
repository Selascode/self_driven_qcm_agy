"""Génération de codes élèves et import transactionnel de participants (SPEC.md §8).

Ce module est partagé par l'interface Web (`/prof/groupes/...`) et la commande
`manage.py import_participants` : un seul chemin de code, donc un seul
comportement transactionnel et une seule règle de non-écrasement.
"""

import csv
import io
import json
import random
import re
import unicodedata
from dataclasses import dataclass

from django.db import transaction

from qcm.models import Groupe, Student

_NOM_BASE_MAX = 3
_CARACTERES_NON_AUTORISES = re.compile(r"[^A-Z0-9]")
_ESSAIS_CODE = 1000


@dataclass(frozen=True)
class ResultatImport:
    """Bilan d'un import : nombre d'élèves créés et de doublons ignorés."""

    crees: int
    ignores: int


def _normaliser(texte):
    """Retire accents et caractères non alphanumériques, puis passe en majuscules."""
    decompose = unicodedata.normalize("NFKD", texte or "")
    sans_accents = "".join(c for c in decompose if not unicodedata.combining(c))
    return _CARACTERES_NON_AUTORISES.sub("", sans_accents.upper())


def _base_code(prenom, nom):
    prenom_normalise = _normaliser(prenom) or "ELEVE"
    nom_normalise = _normaliser(nom)
    if nom_normalise:
        return f"{prenom_normalise}-{nom_normalise[:_NOM_BASE_MAX]}"
    return prenom_normalise


def generer_code_etudiant(prenom, nom):
    """Retourne un `code_etudiant` lisible et unique au format `PRENOM-NOMXX`.

    Exemple : `generer_code_etudiant("Marie", "Dupont")` -> `MARIE-DUP33`.
    """
    base = _base_code(prenom, nom)
    for _ in range(_ESSAIS_CODE):
        code = f"{base}{random.randint(0, 99):02d}"
        if not Student.objects.filter(code_etudiant=code).exists():
            return code
    for suffixe in range(10000):
        code = f"{base}{suffixe:04d}"
        if not Student.objects.filter(code_etudiant=code).exists():
            return code
    raise ValueError("Impossible de générer un code étudiant unique.")


def _lire_lignes(contenu):
    """Convertit un contenu CSV ou JSON en liste de dictionnaires normalisés."""
    if not isinstance(contenu, str):
        contenu = contenu.decode("utf-8-sig")
    contenu = contenu.strip()
    if not contenu:
        return []

    if contenu.startswith(("[", "{")):
        donnees = json.loads(contenu)
        if isinstance(donnees, dict):
            donnees = donnees.get("eleves", donnees.get("participants", [donnees]))
        lignes = []
        for item in donnees:
            if not isinstance(item, dict):
                raise ValueError("Chaque entrée JSON doit être un objet.")
            lignes.append(item)
        return lignes

    lecteur = csv.DictReader(io.StringIO(contenu))
    return [dict(ligne) for ligne in lecteur]


def _extraire_identite(ligne, numero):
    """Valide une ligne et renvoie `(nom, prenom, identifiant_insa)` nettoyés."""
    nom = (ligne.get("nom") or "").strip()
    prenom = (ligne.get("prenom") or "").strip()
    if not nom or not prenom:
        raise ValueError(
            f"Ligne {numero} invalide : les champs « nom » et « prenom » sont obligatoires."
        )
    identifiant_insa = (ligne.get("identifiant_insa") or "").strip() or None
    return nom, prenom, identifiant_insa


def importer_participants(groupe, contenu):
    """Importe transactionnellement des élèves dans `groupe`.

    Aucun élève existant n'est écrasé : un doublon `(nom, prenom)` insensible à
    la casse est ignoré. Au moindre contenu invalide, aucune écriture n'est
    conservée (rollback complet) et une `ValueError` est levée.
    """
    if not isinstance(groupe, Groupe):
        raise ValueError("Un groupe valide est requis pour l'import.")

    identites = [
        _extraire_identite(ligne, numero)
        for numero, ligne in enumerate(_lire_lignes(contenu), start=1)
    ]
    if not identites:
        raise ValueError("Le fichier ne contient aucun élève à importer.")

    existants = set(
        Student.objects.filter(groupe=groupe).values_list("nom", "prenom")
    )
    deja_vus = {(nom.upper(), prenom.upper()) for nom, prenom in existants}

    crees = 0
    ignores = 0
    with transaction.atomic():
        for nom, prenom, identifiant_insa in identites:
            cle = (nom.upper(), prenom.upper())
            if cle in deja_vus:
                ignores += 1
                continue
            Student.objects.create(
                groupe=groupe,
                nom=nom,
                prenom=prenom,
                code_etudiant=generer_code_etudiant(prenom, nom),
                identifiant_insa=identifiant_insa,
            )
            deja_vus.add(cle)
            crees += 1

    return ResultatImport(crees=crees, ignores=ignores)
