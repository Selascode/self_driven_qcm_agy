"""Export CSV INSA des résultats (`T16`, SPEC.md §8).

Le fichier est encodé en UTF-8 **avec BOM** pour qu'Excel reconnaisse les
accents, utilise le point-virgule (séparateur français) et des décimales à
virgule. Les colonnes de score par question suivent l'ordre de composition du
QCM (`Q1`, `Q2`, ...).
"""

from __future__ import annotations

import csv
import io

from qcm.resultats import resultats_seance

DELIMITEUR = ";"
FIN_DE_LIGNE = "\r\n"
BOM = "\ufeff"
COLONNES_FIXES = (
    "identifiant_insa",
    "code_etudiant",
    "nom",
    "prenom",
    "note_brute",
    "note_sur_20",
)


def nombre_francais(valeur):
    """Formate un nombre avec deux décimales et une virgule."""
    return f"{float(valeur):.2f}".replace(".", ",")


def entetes(resultats):
    """En-têtes CSV : colonnes fixes puis scores par question."""
    return list(COLONNES_FIXES) + [
        f"Q{index}" for index in range(1, resultats["nombre_questions"] + 1)
    ]


def construire_lignes(resultats):
    """Construit le tableau CSV (liste de listes) à partir d'une synthèse."""
    lignes = [entetes(resultats)]
    for ligne in resultats["lignes"]:
        etudiant = ligne["student"]
        valeurs = [
            etudiant.identifiant_insa or "",
            etudiant.code_etudiant,
            etudiant.nom,
            etudiant.prenom,
            nombre_francais(ligne["note_brute"]),
            nombre_francais(ligne["note_sur_20"]),
        ]
        valeurs.extend(nombre_francais(detail["score"]) for detail in ligne["detail"])
        lignes.append(valeurs)
    return lignes


def generer_csv(resultats):
    """Génère le contenu CSV complet, BOM UTF-8 inclus."""
    tampon = io.StringIO()
    redacteur = csv.writer(
        tampon,
        delimiter=DELIMITEUR,
        lineterminator=FIN_DE_LIGNE,
        quoting=csv.QUOTE_MINIMAL,
    )
    redacteur.writerows(construire_lignes(resultats))
    return BOM + tampon.getvalue()


def exporter_resultats(session):
    """Genère l'export CSV d'une `Session`."""
    return generer_csv(resultats_seance(session))


def nom_fichier(session):
    """Nom de fichier d'export, sans caractère dangereux."""
    return f"resultats_{session.code_session}.csv"
