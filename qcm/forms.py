"""Formulaires de l'espace professeur (groupes et élèves)."""

from django import forms

from qcm.models import Groupe, Student


class GroupeForm(forms.ModelForm):
    """Création/édition d'un groupe ; le propriétaire est injecté par la vue."""

    class Meta:
        model = Groupe
        fields = ["nom"]
        widgets = {"nom": forms.TextInput(attrs={"placeholder": "PAO-2026"})}

    def clean_nom(self):
        nom = (self.cleaned_data["nom"] or "").strip()
        if not nom:
            raise forms.ValidationError("Le nom du groupe est obligatoire.")
        return nom


class StudentForm(forms.ModelForm):
    """Ajout/édition d'un élève ; `code_etudiant` est généré côté serveur."""

    class Meta:
        model = Student
        fields = ["nom", "prenom", "identifiant_insa"]
        widgets = {
            "nom": forms.TextInput(attrs={"placeholder": "Dupont"}),
            "prenom": forms.TextInput(attrs={"placeholder": "Marie"}),
            "identifiant_insa": forms.TextInput(attrs={"placeholder": "Optionnel"}),
        }

    def _nom_obligatoire(self, champ):
        valeur = (self.cleaned_data.get(champ) or "").strip()
        if not valeur:
            raise forms.ValidationError(f"Le champ « {champ} » est obligatoire.")
        return valeur

    def clean_nom(self):
        return self._nom_obligatoire("nom")

    def clean_prenom(self):
        return self._nom_obligatoire("prenom")

    def clean_identifiant_insa(self):
        return (self.cleaned_data.get("identifiant_insa") or "").strip() or None
