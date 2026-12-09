"""Oracle de l'export CSV INSA (`T16`, SPEC.md §8).

Vérifie le BOM UTF-8, le séparateur français, les colonnes obligatoires, les
scores par question, les décimales à virgule, le nom de fichier et l'isolation
de la vue de téléchargement.
"""

import csv
import io

from django.urls import reverse

from qcm.exports import (
    BOM,
    DELIMITEUR,
    construire_lignes,
    entetes,
    generer_csv,
    nom_fichier,
)
from qcm.models import Answer
from qcm.resultats import resultats_seance

CODE_MARIE = "MARIE-DUP33"


def _questions(seance):
    return [
        liaison.question
        for liaison in seance.quiz.quiz_questions.select_related(
            "question"
        ).order_by("ordre")
    ]


def _repondre(seance, code_etudiant, question, choix, identifiant):
    participant = seance.participants.get(student__code_etudiant=code_etudiant)
    return Answer.objects.create(
        participant=participant,
        step=seance.steps.get(index=0),
        question=question,
        choix_selectionnes=choix,
        id_client=identifiant,
    )


def _url(seance):
    return reverse("export_resultats_csv", args=[seance.code_session])


def test_entetes_contiennent_les_colonnes_insa_et_les_questions(seance):
    resultats = resultats_seance(seance)
    assert entetes(resultats) == [
        "identifiant_insa",
        "code_etudiant",
        "nom",
        "prenom",
        "note_brute",
        "note_sur_20",
        "Q1",
        "Q2",
        "Q3",
        "Q4",
    ]


def test_lignes_contiennent_tous_les_eleves(seance):
    resultats = resultats_seance(seance)
    lignes = construire_lignes(resultats)

    assert len(lignes) == 1 + 2
    codes = {ligne[1] for ligne in lignes[1:]}
    assert codes == {"MARIE-DUP33", "LUC-MAR44"}


def test_valeurs_et_decimales_francaises(seance):
    questions = _questions(seance)
    _repondre(seance, CODE_MARIE, questions[0], ["A"], "export-1")
    _repondre(seance, CODE_MARIE, questions[1], ["B"], "export-2")

    resultats = resultats_seance(seance)
    lignes = construire_lignes(resultats)
    entete = lignes[0]
    ligne = next(ligne for ligne in lignes[1:] if ligne[1] == CODE_MARIE)

    assert ligne[entete.index("note_brute")] == "0,50"
    assert ligne[entete.index("note_sur_20")] == "2,50"
    assert ligne[entete.index("Q1")] == "1,00"
    assert ligne[entete.index("Q2")] == "-0,50"
    assert ligne[entete.index("Q3")] == "0,00"


def test_csv_commence_par_le_bom_utf8(seance):
    contenu = generer_csv(resultats_seance(seance))

    assert contenu.startswith(BOM)
    assert contenu.lstrip(BOM).startswith("identifiant_insa")
    assert contenu.encode("utf-8").startswith(b"\xef\xbb\xbf")


def test_csv_est_parsable_et_utilise_le_point_virgule(seance):
    contenu = generer_csv(resultats_seance(seance))
    lecteur = csv.reader(io.StringIO(contenu.lstrip(BOM)), delimiter=DELIMITEUR)
    lignes = list(lecteur)

    assert lignes[0][0] == "identifiant_insa"
    assert len(lignes[0]) == 10
    assert len(lignes) == 3
    assert all(len(ligne) == 10 for ligne in lignes)


def test_identifiant_insa_vide_est_laisse_vide(seance):
    resultats = resultats_seance(seance)
    lignes = construire_lignes(resultats)

    assert all(ligne[0] == "" for ligne in lignes[1:])


def test_identifiant_insa_present_est_exporte(seance):
    from qcm.models import Student

    Student.objects.filter(code_etudiant=CODE_MARIE).update(
        identifiant_insa="INSA-2026-001"
    )

    resultats = resultats_seance(seance)
    lignes = construire_lignes(resultats)
    ligne = next(ligne for ligne in lignes[1:] if ligne[1] == CODE_MARIE)

    assert ligne[0] == "INSA-2026-001"


def test_csv_ne_contient_aucun_enonce(seance):
    contenu = generer_csv(resultats_seance(seance))
    assert "Question numéro" not in contenu
    assert "Proposition" not in contenu


def test_nom_de_fichier(seance):
    assert nom_fichier(seance) == f"resultats_{seance.code_session}.csv"
    assert "/" not in nom_fichier(seance)


# --- Vue HTTP -------------------------------------------------------------------


def test_export_anonyme_redirige_vers_login(client, seance):
    response = client.get(_url(seance))
    assert response.status_code == 302
    assert response.url.startswith("/accounts/login/")


def test_export_autre_professeur_renvoie_404(client_autre, seance):
    assert client_autre.get(_url(seance)).status_code == 404


def test_export_http_renvoie_un_csv_telechargeable(client_prof, seance):
    response = client_prof.get(_url(seance))

    assert response.status_code == 200
    assert response["Content-Type"].startswith("text/csv")
    assert "attachment" in response["Content-Disposition"]
    assert nom_fichier(seance) in response["Content-Disposition"]
    assert response.content.startswith(b"\xef\xbb\xbf")


def test_export_http_contient_les_notes(client_prof, seance):
    questions = _questions(seance)
    for question in questions:
        _repondre(seance, CODE_MARIE, question, ["A"], f"http-{question.pk}")

    corps = client_prof.get(_url(seance)).content.decode("utf-8-sig")

    assert "MARIE-DUP33" in corps
    assert "LUC-MAR44" in corps
    assert "20,00" in corps
    assert "note_sur_20" in corps
