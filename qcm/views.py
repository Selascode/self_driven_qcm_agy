"""Vues publiques et espace professeur (tickets T04, T05, T08, T09, T10, T11)."""

import json

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import LoginView, LogoutView
from django.core.exceptions import ValidationError
from django.http import Http404, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_GET, require_POST

from qcm.couleurs import NB_COULEURS, PALETTE
from qcm.couleurs import couleur as couleur_canonique
from qcm.exports import exporter_resultats, nom_fichier
from qcm.forms import (
    GroupeForm,
    PapierForm,
    QuestionForm,
    QuestionSetForm,
    QuizCompositionForm,
    QuizForm,
    RejoindreForm,
    SessionForm,
    StudentForm,
)
from qcm.models import Answer, Groupe, Question, QuestionSet, Quiz, Session, Student
from qcm.papier import enregistrer_reponse_papier
from qcm.resultats import resultats_seance as calculer_resultats
from qcm.securite import objet_du_proprietaire_ou_404
from qcm.services import (
    COOKIE_APPAREIL,
    DUREE_COOKIE_SECONDES,
    ErreurAccesEleve,
    connecter_eleve,
    creer_seance,
    definir_composition,
    generer_code_etudiant,
    importer_participants,
    importer_questions,
    pilotage,
    qr_seance_png,
    questions_etape,
    reinitialiser_appareil,
    synchroniser_choix,
    url_connexion,
)
from qcm.services.auth_eleve import (
    jeton_du_cookie,
    participant_du_cookie,
    student_de_la_seance,
)
from qcm.services.etat_eleve import etat_pour_participant
from qcm.services.pilotage import SECONDES_AJOUT_DEFAUT as AJOUT_TEMPS_SECONDES
from qcm.services.reponses import ErreurReponse, enregistrer_reponse


def accueil(request):
    """Page d'accueil publique : uniquement les deux actions canoniques."""
    return render(request, "qcm/accueil.html")


def _poser_cookie_appareil(response, jeton):
    """Dépose le cookie d'appareil signé `HttpOnly`, `SameSite=Lax`."""
    response.set_cookie(
        COOKIE_APPAREIL,
        jeton,
        max_age=DUREE_COOKIE_SECONDES,
        httponly=True,
        samesite="Lax",
    )
    return response


def _seance_par_code(code_session):
    """Séance correspondant au code affiché, ou erreur élève explicite `404`."""
    seance = Session.objects.select_related("groupe").filter(code_session=code_session).first()
    if seance is None:
        raise ErreurAccesEleve("Séance introuvable : vérifiez le code.", statut=404)
    return seance


def rejoindre(request):
    """Connexion élève : lie l'élève et la séance à un appareil (`INV-SEC`).

    GET affiche le formulaire (pré-rempli par `?code=`). POST valide le code de
    séance et le `code_etudiant`, verrouille l'appareil par un cookie `HttpOnly`
    et redirige vers la vue élève. Toute prise de contrôle concurrente est
    refusée par un `HTTP 403` (rendu avec le message explicite).
    """
    form = RejoindreForm(request.POST or None, initial=_code_initial(request))
    if request.method != "POST" or not form.is_valid():
        return render(request, "qcm/rejoindre.html", {"form": form})

    try:
        seance = _seance_par_code(form.cleaned_data["code_session"])
        if student_de_la_seance(seance, form.cleaned_data["code_etudiant"]) is None:
            raise ErreurAccesEleve("Code étudiant inconnu pour cette séance.", statut=404)
        participant, jeton, _ = connecter_eleve(
            seance,
            form.cleaned_data["code_etudiant"],
            jeton_du_cookie(request),
        )
    except ErreurAccesEleve as exc:
        return render(
            request,
            "qcm/rejoindre.html",
            {"form": form, "erreur": exc.message},
            status=exc.statut,
        )

    response = redirect("seance_eleve", code_session=seance.code_session)
    return _poser_cookie_appareil(response, jeton)


def _code_initial(request):
    """Valeur initiale du champ séance issue du QR code (`?code=`)."""
    code = (request.GET.get("code") or "").strip().upper()
    return {"code_session": code} if code else {}


def seance_eleve(request, code_session):
    """Vue d'accueil élève : vérifie l'appareil puis affiche son état courant."""
    try:
        seance = _seance_par_code(code_session)
    except ErreurAccesEleve as exc:
        raise Http404(exc.message) from exc
    participant = participant_du_cookie(request, seance)
    if participant is None:
        return redirect(f"{reverse('rejoindre')}?code={seance.code_session}")
    couleur_initiale = couleur_canonique(participant.couleur_base_index % NB_COULEURS)
    context = {
        "seance": seance,
        "participant": participant,
        "couleur": couleur_initiale,
        "etat_initial": etat_pour_participant(seance, participant),
    }
    return render(request, "qcm/eleve/seance.html", context)


# --- API de polling élève (T10, INV-SEC-01) -----------------------------------


def _json_refus(message, statut):
    """Réponse JSON d'erreur minimale, sans jamais exposer de contenu métier."""
    return JsonResponse({"erreur": message}, status=statut)


@require_GET
def etat_seance_eleve(request, code_session):
    """État minimal de la séance pour le participant authentifié par son cookie.

    Retourne uniquement `statut`, `step_index`, `ends_at`, `couleur_index`,
    `couleur_hex`, `symbole`, `nb_choix` et `deja_repondu`. Aucune clé ni valeur
    `enonce`, `texte`, `est_correct` ou `reponse` ne quitte le serveur (INV-SEC-01).
    """
    seance = Session.objects.select_related("groupe").filter(
        code_session=code_session
    ).first()
    if seance is None:
        return _json_refus("Séance introuvable.", 404)

    participant = participant_du_cookie(request, seance)
    if participant is None:
        return _json_refus("Appareil non autorisé pour cette séance.", 403)

    return JsonResponse(etat_pour_participant(seance, participant))


@require_POST
def repondre_seance_eleve(request, code_session):
    """Enregistre la réponse du participant authentifié (`T11`, `INV-SEC`).

    Entrée JSON : `{"step_index": int, "choix": ["A"], "id_client": "uuid"}`.
    Retourne `200` à la création comme à l'idempotence, `400` sur payload
    invalide, `403` hors séance active, `409` sur réponse définitive ou étape
    périmée et `410` après `ends_at`. Aucun contenu de question n'est renvoyé
    (`INV-SEC-01`).
    """
    seance = Session.objects.filter(code_session=code_session).first()
    if seance is None:
        return _json_refus("Séance introuvable.", 404)

    participant = participant_du_cookie(request, seance)
    if participant is None:
        return _json_refus("Appareil non autorisé pour cette séance.", 403)

    try:
        payload = json.loads(request.body or b"{}")
    except (json.JSONDecodeError, UnicodeDecodeError):
        return _json_refus("Corps de requête JSON invalide.", 400)
    if not isinstance(payload, dict):
        return _json_refus("Corps de requête JSON invalide.", 400)

    try:
        _, creee = enregistrer_reponse(
            participant,
            payload.get("step_index"),
            payload.get("choix"),
            payload.get("id_client"),
        )
    except ErreurReponse as exc:
        return _json_refus(exc.message, exc.statut)

    return JsonResponse(
        {"enregistree": True, "deja_enregistree": not creee},
        status=200,
    )


# --- Pré-séance professeur : participants et réinitialisation d'appareil (T09) -


@login_required
def participants_seance(request, code_session):
    """Vue pré-séance : grille des élèves et bouton de réinitialisation d'appareil."""
    seance = _seance_du_professeur(request, code_session)
    participants = seance.participants.select_related("student").order_by(
        "student__nom", "student__prenom"
    )
    context = {
        "seance": seance,
        "participants": participants,
        "nombre_connectes": sum(1 for p in participants if p.connecte),
    }
    return render(request, "qcm/prof/participants.html", context)


@login_required
@require_GET
def etat_participants_seance(request, code_session):
    """État temps réel des participants, consommé par `participants.js`.

    Renvoie uniquement les données d'affichage nécessaires au professeur :
    identité, code étudiant et présence de l'appareil. Aucun contenu de question.
    """
    seance = _seance_du_professeur(request, code_session)
    participants = seance.participants.select_related("student").order_by(
        "student__nom", "student__prenom"
    )
    lignes = [
        {
            "pk": participant.pk,
            "nom": participant.student.nom,
            "prenom": participant.student.prenom,
            "code_etudiant": participant.student.code_etudiant,
            "connecte": participant.connecte,
        }
        for participant in participants
    ]
    return JsonResponse(
        {
            "participants": lignes,
            "connectes": sum(1 for ligne in lignes if ligne["connecte"]),
            "total": len(lignes),
        }
    )


@login_required
@require_POST
def reinitialiser_participant(request, code_session, participant_pk):
    """Réinitialise l'appareil d'un participant (libère une nouvelle connexion)."""
    seance = _seance_du_professeur(request, code_session)
    participant = get_object_or_404(
        seance.participants.select_related("student"), pk=participant_pk
    )
    reinitialiser_appareil(participant)
    messages.success(
        request,
        f"Appareil réinitialisé pour {participant.student.prenom} "
        f"{participant.student.nom}.",
    )
    return redirect("participants_seance", code_session=seance.code_session)


class LoginProfesseurView(LoginView):
    """Connexion professeur via la session Django."""

    template_name = "qcm/login.html"
    redirect_authenticated_user = True


class LogoutProfesseurView(LogoutView):
    """Déconnexion professeur (POST uniquement)."""


@login_required
def espace_professeur(request):
    """Tableau de bord en cartes, isolé aux ressources du professeur connecté."""
    sessions = (
        Session.objects.filter(proprietaire=request.user)
        .select_related("quiz", "groupe")
        .order_by("-pk")
    )
    context = {
        "groupes": Groupe.objects.filter(proprietaire=request.user).order_by("nom"),
        "question_sets": QuestionSet.objects.filter(proprietaire=request.user).order_by(
            "titre"
        ),
        "quiz": Quiz.objects.filter(proprietaire=request.user).order_by("titre"),
        "sessions": sessions,
        "nombre_sessions": sessions.count(),
        "nombre_etudiants": Student.objects.filter(
            groupe__proprietaire=request.user
        ).count(),
    }
    return render(request, "qcm/prof/tableau_de_bord.html", context)


@login_required
def creer_seance_vue(request):
    """Crée une séance (étapes de rotation + participants) depuis l'espace prof."""
    form = SessionForm(request.POST or None, proprietaire=request.user)
    if request.method == "POST" and form.is_valid():
        try:
            seance = creer_seance(
                form.cleaned_data["quiz"],
                form.cleaned_data["groupe"],
                request.user,
                duree_etape_sec=form.cleaned_data["duree_etape_sec"],
            )
        except ValidationError as exc:
            messages.error(request, "; ".join(exc.messages))
        else:
            messages.success(
                request,
                f"Séance {seance.code_session} créée pour « {seance.groupe.nom} ».",
            )
            return redirect("participants_seance", code_session=seance.code_session)
    return render(request, "qcm/prof/form_seance.html", {"form": form})


# --- Groupes et élèves (T05) --------------------------------------------------


def _groupe_du_professeur(request, pk):
    """Retourne le groupe possédé par le professeur connecté, sinon `Http404`."""
    return objet_du_proprietaire_ou_404(Groupe, request.user, pk=pk)


def _student_du_groupe(groupe, pk):
    """Retourne un élève appartenant au `groupe`, sinon `Http404`."""
    return get_object_or_404(Student, pk=pk, groupe=groupe)


@login_required
def liste_groupes(request):
    """Liste des groupes du professeur connecté."""
    context = {"groupes": Groupe.objects.filter(proprietaire=request.user)}
    return render(request, "qcm/prof/liste_groupes.html", context)


@login_required
def creer_groupe(request):
    """Crée un groupe possédé par le professeur connecté."""
    form = GroupeForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        groupe = form.save(commit=False)
        groupe.proprietaire = request.user
        groupe.save()
        messages.success(request, f"Groupe « {groupe.nom} » créé.")
        return redirect("detail_groupe", pk=groupe.pk)
    return render(request, "qcm/prof/form_groupe.html", {"form": form})


@login_required
def detail_groupe(request, pk):
    """Détail d'un groupe : ses élèves et les actions d'import/gestion."""
    groupe = _groupe_du_professeur(request, pk)
    context = {"groupe": groupe, "students": groupe.students.order_by("nom", "prenom")}
    return render(request, "qcm/prof/detail_groupe.html", context)


@login_required
def modifier_groupe(request, pk):
    """Renomme un groupe possédé par le professeur connecté."""
    groupe = _groupe_du_professeur(request, pk)
    form = GroupeForm(request.POST or None, instance=groupe)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Groupe renommé.")
        return redirect("detail_groupe", pk=groupe.pk)
    return render(
        request, "qcm/prof/form_groupe.html", {"form": form, "groupe": groupe}
    )


@login_required
@require_POST
def supprimer_groupe(request, pk):
    """Supprime un groupe possédé par le professeur connecté."""
    groupe = _groupe_du_professeur(request, pk)
    nom = groupe.nom
    groupe.delete()
    messages.success(request, f"Groupe « {nom} » supprimé.")
    return redirect("liste_groupes")


@login_required
def ajouter_eleve(request, pk):
    """Ajoute un élève à un groupe en générant son `code_etudiant` unique."""
    groupe = _groupe_du_professeur(request, pk)
    form = StudentForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        eleve = form.save(commit=False)
        eleve.groupe = groupe
        eleve.code_etudiant = generer_code_etudiant(eleve.prenom, eleve.nom)
        eleve.save()
        messages.success(
            request,
            f"Élève ajouté : {eleve.prenom} {eleve.nom} — code {eleve.code_etudiant}.",
        )
        return redirect("detail_groupe", pk=groupe.pk)
    return render(
        request, "qcm/prof/form_eleve.html", {"form": form, "groupe": groupe}
    )


@login_required
def modifier_eleve(request, pk, student_pk):
    """Édite un élève sans jamais régénérer son `code_etudiant`."""
    groupe = _groupe_du_professeur(request, pk)
    eleve = _student_du_groupe(groupe, student_pk)
    form = StudentForm(request.POST or None, instance=eleve)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Élève modifié.")
        return redirect("detail_groupe", pk=groupe.pk)
    return render(
        request,
        "qcm/prof/form_eleve.html",
        {"form": form, "groupe": groupe, "eleve": eleve},
    )


@login_required
@require_POST
def supprimer_eleve(request, pk, student_pk):
    """Retire un élève d'un groupe possédé par le professeur connecté."""
    groupe = _groupe_du_professeur(request, pk)
    eleve = _student_du_groupe(groupe, student_pk)
    eleve.delete()
    messages.success(request, "Élève supprimé.")
    return redirect("detail_groupe", pk=groupe.pk)


@login_required
def importer_eleves(request, pk):
    """Import transactionnel CSV/JSON d'élèves dans un groupe (Web)."""
    groupe = _groupe_du_professeur(request, pk)
    if request.method == "POST":
        fichier = request.FILES.get("fichier")
        if fichier is None:
            messages.error(request, "Import impossible : aucun fichier fourni.")
        else:
            try:
                contenu = fichier.read().decode("utf-8-sig")
                resultat = importer_participants(groupe, contenu)
            except (UnicodeDecodeError, ValueError) as exc:
                messages.error(request, f"Import impossible : {exc}")
            else:
                messages.success(
                    request,
                    f"Import terminé : {resultat.crees} élève(s) créé(s), "
                    f"{resultat.ignores} ignoré(s).",
                )
                return redirect("detail_groupe", pk=groupe.pk)
    context = {"groupe": groupe, "students": groupe.students.order_by("nom", "prenom")}
    return render(request, "qcm/prof/detail_groupe.html", context)


# --- Banque de questions et QCM (T06) -----------------------------------------


def _banque_du_professeur(request, pk):
    """Retourne la banque possédée par le professeur connecté, sinon `Http404`."""
    return objet_du_proprietaire_ou_404(QuestionSet, request.user, pk=pk)


def _quiz_du_professeur(request, pk):
    """Retourne le QCM possédé par le professeur connecté, sinon `Http404`."""
    return objet_du_proprietaire_ou_404(Quiz, request.user, pk=pk)


def _question_de_la_banque(banque, pk):
    """Retourne une question appartenant à la `banque`, sinon `Http404`."""
    return get_object_or_404(Question, pk=pk, question_set=banque)


def _questions_ordonnees(quiz):
    """Questions du QCM triées par `ordre` de composition."""
    return [
        liaison.question
        for liaison in quiz.quiz_questions.select_related("question").order_by("ordre", "pk")
    ]


@login_required
def liste_banques(request):
    """Liste des banques de questions du professeur connecté."""
    context = {"banques": QuestionSet.objects.filter(proprietaire=request.user)}
    return render(request, "qcm/prof/liste_banques.html", context)


@login_required
def creer_banque(request):
    """Crée une banque de questions possédée par le professeur connecté."""
    form = QuestionSetForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        banque = form.save(commit=False)
        banque.proprietaire = request.user
        banque.save()
        messages.success(request, f"Banque « {banque.titre} » créée.")
        return redirect("detail_banque", pk=banque.pk)
    return render(request, "qcm/prof/form_banque.html", {"form": form})


@login_required
def detail_banque(request, pk):
    """Détail d'une banque : ses questions et l'action d'import."""
    banque = _banque_du_professeur(request, pk)
    context = {
        "banque": banque,
        "questions": banque.questions.order_by("pk").prefetch_related("choices"),
    }
    return render(request, "qcm/prof/detail_banque.html", context)


@login_required
def modifier_banque(request, pk):
    """Renomme une banque possédée par le professeur connecté."""
    banque = _banque_du_professeur(request, pk)
    form = QuestionSetForm(request.POST or None, instance=banque)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Banque renommée.")
        return redirect("detail_banque", pk=banque.pk)
    return render(
        request, "qcm/prof/form_banque.html", {"form": form, "banque": banque}
    )


@login_required
@require_POST
def supprimer_banque(request, pk):
    """Supprime une banque possédée par le professeur connecté."""
    banque = _banque_du_professeur(request, pk)
    titre = banque.titre
    banque.delete()
    messages.success(request, f"Banque « {titre} » supprimée.")
    return redirect("liste_banques")


def _enregistrer_question(form, banque, question=None):
    """Crée ou met à jour une question et synchronise ses choix."""
    if question is None:
        question = Question(question_set=banque)
    question.enonce = form.cleaned_data["enonce"].strip()
    question.type_question = form.cleaned_data["type_question"]
    question.facteur_penalite = form.cleaned_data["facteur_penalite"]
    image = form.cleaned_data.get("image")
    if image:
        question.image = image
    question.save()
    synchroniser_choix(question, form.choix_saisis())
    return question


@login_required
def creer_question(request, pk):
    """Ajoute une question (KaTeX et image) à une banque du professeur."""
    banque = _banque_du_professeur(request, pk)
    form = QuestionForm(request.POST or None, request.FILES or None)
    if request.method == "POST" and form.is_valid():
        _enregistrer_question(form, banque)
        messages.success(request, "Question ajoutée.")
        return redirect("detail_banque", pk=banque.pk)
    return render(
        request, "qcm/prof/form_question.html", {"form": form, "banque": banque}
    )


@login_required
def modifier_question(request, pk, question_pk):
    """Édite une question et ses choix sans jamais changer de banque."""
    banque = _banque_du_professeur(request, pk)
    question = _question_de_la_banque(banque, question_pk)
    if request.method == "POST":
        form = QuestionForm(request.POST, request.FILES)
    else:
        form = QuestionForm.depuis_instance(question)
    if request.method == "POST" and form.is_valid():
        _enregistrer_question(form, banque, question)
        messages.success(request, "Question modifiée.")
        return redirect("detail_banque", pk=banque.pk)
    return render(
        request,
        "qcm/prof/form_question.html",
        {"form": form, "banque": banque, "question": question},
    )


@login_required
@require_POST
def supprimer_question(request, pk, question_pk):
    """Supprime une question d'une banque du professeur connecté."""
    banque = _banque_du_professeur(request, pk)
    question = _question_de_la_banque(banque, question_pk)
    question.delete()
    messages.success(request, "Question supprimée.")
    return redirect("detail_banque", pk=banque.pk)


@login_required
def importer_questions_vue(request, pk):
    """Import transactionnel CSV/JSON de questions dans une banque (Web)."""
    banque = _banque_du_professeur(request, pk)
    if request.method == "POST":
        fichier = request.FILES.get("fichier")
        if fichier is None:
            messages.error(request, "Import impossible : aucun fichier fourni.")
        else:
            try:
                contenu = fichier.read().decode("utf-8-sig")
                resultat = importer_questions(banque, contenu)
            except (UnicodeDecodeError, ValueError) as exc:
                messages.error(request, f"Import impossible : {exc}")
            else:
                messages.success(
                    request,
                    f"Import terminé : {resultat.crees} question(s) créée(s), "
                    f"{resultat.ignores} ignorée(s).",
                )
                return redirect("detail_banque", pk=banque.pk)
    return redirect("detail_banque", pk=banque.pk)


@login_required
def liste_quiz(request):
    """Liste des QCM du professeur connecté."""
    context = {"quiz": Quiz.objects.filter(proprietaire=request.user)}
    return render(request, "qcm/prof/liste_quiz.html", context)


@login_required
def creer_quiz(request):
    """Crée un QCM possédé par le professeur connecté."""
    form = QuizForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        quiz = form.save(commit=False)
        quiz.proprietaire = request.user
        quiz.save()
        messages.success(request, f"QCM « {quiz.titre} » créé.")
        return redirect("composer_quiz", pk=quiz.pk)
    return render(request, "qcm/prof/form_quiz.html", {"form": form})


@login_required
def detail_quiz(request, pk):
    """Aperçu d'un QCM et de sa composition ordonnée."""
    quiz = _quiz_du_professeur(request, pk)
    context = {"quiz": quiz, "questions": _questions_ordonnees(quiz)}
    return render(request, "qcm/prof/detail_quiz.html", context)


@login_required
def modifier_quiz(request, pk):
    """Renomme un QCM possédé par le professeur connecté."""
    quiz = _quiz_du_professeur(request, pk)
    form = QuizForm(request.POST or None, instance=quiz)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "QCM renommé.")
        return redirect("detail_quiz", pk=quiz.pk)
    return render(request, "qcm/prof/form_quiz.html", {"form": form, "quiz": quiz})


@login_required
@require_POST
def supprimer_quiz(request, pk):
    """Supprime un QCM possédé par le professeur connecté."""
    quiz = _quiz_du_professeur(request, pk)
    titre = quiz.titre
    quiz.delete()
    messages.success(request, f"QCM « {titre} » supprimé.")
    return redirect("liste_quiz")


@login_required
def composer_quiz(request, pk):
    """Compose la liste ordonnée des questions d'un QCM via `QuizQuestion`."""
    quiz = _quiz_du_professeur(request, pk)
    questions_existantes = _questions_ordonnees(quiz)
    if request.method == "POST":
        form = QuizCompositionForm(request.POST, proprietaire=request.user, quiz=quiz)
        if form.is_valid():
            try:
                definir_composition(quiz, form.cleaned_data["questions"])
            except ValidationError as exc:
                messages.error(request, "; ".join(exc.messages))
            else:
                messages.success(request, "Composition du QCM enregistrée.")
                return redirect("detail_quiz", pk=quiz.pk)
    else:
        form = QuizCompositionForm(
            initial={"questions": questions_existantes},
            proprietaire=request.user,
            quiz=quiz,
        )
    context = {
        "quiz": quiz,
        "form": form,
        "questions": questions_existantes,
    }
    return render(request, "qcm/prof/composer_quiz.html", context)


# --- Pilotage de séance (T08) -------------------------------------------------


def _seance_du_professeur(request, code_session):
    """Retourne la séance possédée par le professeur connecté, sinon `Http404`."""
    return objet_du_proprietaire_ou_404(Session, request.user, code_session=code_session)


@login_required
def pilotage_seance(request, code_session):
    """Vue de pilotage : contrôles de séance et participants (INV-AUTH-02)."""
    session = _seance_du_professeur(request, code_session)
    pilotage.actualiser_etat(session)
    session.refresh_from_db()
    participants = list(
        session.participants.select_related("student").order_by("pk")
    )
    context = {
        "seance": session,
        "participants": participants,
        "nombre_connectes": sum(1 for p in participants if p.connecte),
        "nombre_etapes": pilotage.nombre_etapes(session),
        "temps_restant": pilotage.temps_restant(session),
    }
    return render(request, "qcm/prof/pilotage.html", context)


_ACTIONS_PILOTAGE = {
    "demarrer": lambda session: pilotage.demarrer(session),
    "pause": lambda session: pilotage.mettre_en_pause(session),
    "reprendre": lambda session: pilotage.reprendre(session),
    "ajouter_temps": lambda session: pilotage.ajouter_temps(session, AJOUT_TEMPS_SECONDES),
    "precedent": lambda session: pilotage.etape_precedente(session),
    "suivant": lambda session: pilotage.etape_suivante(session),
    "terminer": lambda session: pilotage.terminer(session),
}


@login_required
@require_POST
def action_seance(request, code_session, action):
    """Applique une transition de statut puis revient sur la vue de pilotage."""
    session = _seance_du_professeur(request, code_session)
    transition = _ACTIONS_PILOTAGE.get(action)
    if transition is None:
        raise Http404("Action de pilotage inconnue.")
    try:
        transition(pilotage.actualiser_etat(session))
    except ValidationError as exc:
        messages.error(request, "; ".join(exc.messages))
    return redirect("pilotage_seance", code_session=session.code_session)


# --- Vue Tableau vidéoprojecteur (T14, INV-UI-01) -----------------------------


def _step_courant(session):
    """Étape active de la séance, ou `None`."""
    return session.steps.filter(index=session.etape_courante_index).first()


@login_required
def tableau_seance(request, code_session):
    """Vue plein écran de projection : questions, couleurs, minuteur, compteur.

    Aucun bouton de pilotage n'est rendu dans cette page (`INV-UI-01`) : les
    actions professeur restent sur `/prof/seance/<code>/`.
    """
    session = _seance_du_professeur(request, code_session)
    pilotage.actualiser_etat(session)
    session.refresh_from_db()

    step = _step_courant(session)
    cartes = []
    if step is not None:
        for local, question in enumerate(questions_etape(step)):
            cartes.append(
                {
                    "question": question,
                    "couleur": PALETTE[local % NB_COULEURS],
                    "choix": list(question.choices.order_by("ordre", "pk")),
                }
            )

    reponses = Answer.objects.filter(step=step).count() if step is not None else 0
    context = {
        "seance": session,
        "step": step,
        "cartes": cartes,
        "nombre_questions": len(cartes),
        "nombre_etapes": pilotage.nombre_etapes(session),
        "nombre_reponses": reponses,
        "ends_at_iso": session.ends_at.isoformat() if session.ends_at else "",
        "total_participants": session.participants.count(),
        "url_qr": url_connexion(request, session),
        "qr_url": reverse("qr_seance", args=[session.code_session]),
    }
    return render(request, "qcm/prof/tableau.html", context)


@login_required
@require_GET
def etat_tableau_seance(request, code_session):
    """État temps réel du tableau : minuteur, étape et compteur de réponses."""
    session = _seance_du_professeur(request, code_session)
    pilotage.actualiser_etat(session)
    session.refresh_from_db()
    step = _step_courant(session)
    return JsonResponse(
        {
            "statut": session.statut,
            "step_index": session.etape_courante_index,
            "nombre_etapes": pilotage.nombre_etapes(session),
            "ends_at": session.ends_at.isoformat() if session.ends_at else None,
            "reponses": Answer.objects.filter(step=step).count()
            if step is not None
            else 0,
            "total": session.participants.count(),
        }
    )


@login_required
@require_GET
def qr_seance(request, code_session):
    """QR code PNG de connexion à la séance (professeur propriétaire)."""
    session = _seance_du_professeur(request, code_session)
    return HttpResponse(qr_seance_png(request, session), content_type="image/png")


# --- Résultats et export CSV (T16) --------------------------------------------


@login_required
def resultats_vue(request, code_session):
    """Synthèse professeur : notes par élève et réussite par question."""
    session = _seance_du_professeur(request, code_session)
    return render(
        request,
        "qcm/prof/resultats.html",
        {"seance": session, "resultats": calculer_resultats(session)},
    )


@login_required
@require_GET
def export_resultats_csv(request, code_session):
    """Télécharge le CSV UTF-8 avec BOM des résultats de la séance."""
    session = _seance_du_professeur(request, code_session)
    response = HttpResponse(
        exporter_resultats(session),
        content_type="text/csv; charset=utf-8",
    )
    response["Content-Disposition"] = f'attachment; filename="{nom_fichier(session)}"'
    return response


# --- Mode papier : feuille imprimable et saisie manuelle (T17) ----------------


@login_required
def feuille_reponse(request, code_session):
    """Feuille de réponse imprimable, une section par élève."""
    session = _seance_du_professeur(request, code_session)
    questions = [
        liaison.question
        for liaison in session.quiz.quiz_questions.select_related("question").order_by(
            "ordre", "pk"
        )
    ]
    participants = session.participants.select_related("student").order_by(
        "student__nom", "student__prenom"
    )
    return render(
        request,
        "qcm/prof/feuille_reponse.html",
        {
            "seance": session,
            "questions": questions,
            "participants": participants,
        },
    )


@login_required
def saisie_papier(request, code_session):
    """Saisie manuelle des réponses papier (`source='PAPIER'`, `INV-PAP-01`)."""
    session = _seance_du_professeur(request, code_session)
    if request.method == "POST":
        form = PapierForm(request.POST, session=session)
        if form.is_valid():
            try:
                resultat = enregistrer_reponse_papier(
                    form.cleaned_data["participant"],
                    form.cleaned_data["question"],
                    form.cleaned_data["choix"],
                )
            except ErreurReponse as exc:
                messages.error(request, exc.message)
            else:
                if resultat.ignoree_application:
                    messages.warning(
                        request,
                        "Une réponse application existe déjà pour cet élève et "
                        "cette question : elle n'a pas été écrasée (INV-PAP-01).",
                    )
                elif resultat.creee:
                    messages.success(request, "Réponse papier enregistrée.")
                else:
                    messages.success(request, "Réponse papier mise à jour.")
                return redirect("saisie_papier", code_session=session.code_session)
    else:
        form = PapierForm(session=session)

    answers = (
        Answer.objects.filter(participant__session=session)
        .select_related("participant__student", "question")
        .order_by("participant__student__nom", "question__pk")
    )
    return render(
        request,
        "qcm/prof/saisie_papier.html",
        {"seance": session, "form": form, "answers": answers},
    )
