"""Services métier réutilisables par les vues et les commandes `manage.py`."""

from qcm.services import auth_eleve
from qcm.services.auth_eleve import (
    COOKIE_APPAREIL,
    DUREE_COOKIE_SECONDES,
    ErreurAccesEleve,
    connecter_eleve,
    generer_jeton_appareil,
    jeton_du_cookie,
    participant_du_cookie,
    reinitialiser_appareil,
    student_de_la_seance,
)
from qcm.services.banque import (
    ResultatImportQuestions,
    definir_composition,
    importer_questions,
    synchroniser_choix,
)
from qcm.services.etat_eleve import etat_pour_participant
from qcm.services.participants import (
    ResultatImport,
    generer_code_etudiant,
    importer_participants,
)
from qcm.services.qr import generer_qr_png, qr_seance_png, url_connexion
from qcm.services.reponses import (
    ErreurReponse,
    enregistrer_reponse,
    normaliser_choix,
)
from qcm.services.seance import (
    couleur_index_pour_etape,
    creer_seance,
    decouper_en_blocs,
    generer_code_session,
    index_local_etape,
    question_pour_participant,
    questions_etape,
)

__all__ = [
    "COOKIE_APPAREIL",
    "DUREE_COOKIE_SECONDES",
    "ErreurAccesEleve",
    "ErreurReponse",
    "ResultatImport",
    "ResultatImportQuestions",
    "auth_eleve",
    "connecter_eleve",
    "couleur_index_pour_etape",
    "creer_seance",
    "decouper_en_blocs",
    "definir_composition",
    "enregistrer_reponse",
    "etat_pour_participant",
    "generer_code_etudiant",
    "generer_code_session",
    "generer_jeton_appareil",
    "generer_qr_png",
    "importer_participants",
    "importer_questions",
    "index_local_etape",
    "jeton_du_cookie",
    "normaliser_choix",
    "participant_du_cookie",
    "qr_seance_png",
    "question_pour_participant",
    "questions_etape",
    "reinitialiser_appareil",
    "student_de_la_seance",
    "synchroniser_choix",
    "url_connexion",
]
