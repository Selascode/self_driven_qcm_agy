"""Vues publiques et espace professeur (tickets T04, T05)."""

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import LoginView, LogoutView
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from qcm.forms import GroupeForm, StudentForm
from qcm.models import Groupe, QuestionSet, Quiz, Session, Student
from qcm.securite import objet_du_proprietaire_ou_404
from qcm.services import generer_code_etudiant, importer_participants


def accueil(request):
    """Page d'accueil publique : uniquement les deux actions canoniques."""
    return render(request, "qcm/accueil.html")


def rejoindre(request):
    """Point d'entrée public pour rejoindre une séance (implémenté en T09)."""
    return render(request, "qcm/rejoindre.html")


class LoginProfesseurView(LoginView):
    """Connexion professeur via la session Django."""

    template_name = "qcm/login.html"
    redirect_authenticated_user = True


class LogoutProfesseurView(LogoutView):
    """Déconnexion professeur (POST uniquement)."""


@login_required
def espace_professeur(request):
    """Tableau de bord isolé aux ressources possédées par le professeur connecté."""
    context = {
        "groupes": Groupe.objects.filter(proprietaire=request.user),
        "question_sets": QuestionSet.objects.filter(proprietaire=request.user),
        "quiz": Quiz.objects.filter(proprietaire=request.user),
        "sessions": Session.objects.filter(proprietaire=request.user),
    }
    return render(request, "qcm/prof/tableau_de_bord.html", context)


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
