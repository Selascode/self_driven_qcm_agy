"""Vues publiques et espace professeur (ticket T04)."""

from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import LoginView, LogoutView
from django.shortcuts import render

from qcm.models import Groupe, QuestionSet, Quiz, Session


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
