"""Formulaires de l'espace professeur (groupes, élèves et banque de questions)."""

from django import forms

from qcm.models import (
    CODE_SESSION_VALIDATOR,
    Groupe,
    Participant,
    Question,
    QuestionSet,
    Quiz,
    Student,
)

NB_CHOIX_MAX = 6


class RejoindreForm(forms.Form):
    """Connexion élève : code de séance et `code_etudiant` lisible."""

    code_session = forms.CharField(
        max_length=6,
        label="Code de séance",
        widget=forms.TextInput(
            attrs={
                "placeholder": "ABC123",
                "autocomplete": "off",
                "autocapitalize": "characters",
            }
        ),
    )
    code_etudiant = forms.CharField(
        max_length=64,
        label="Code étudiant",
        widget=forms.TextInput(
            attrs={"placeholder": "MARIE-DUP33", "autocomplete": "off"}
        ),
    )

    def clean_code_session(self):
        code = (self.cleaned_data.get("code_session") or "").strip().upper()
        CODE_SESSION_VALIDATOR(code)
        return code

    def clean_code_etudiant(self):
        code = (self.cleaned_data.get("code_etudiant") or "").strip()
        if not code:
            raise forms.ValidationError("Le code étudiant est obligatoire.")
        return code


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


class QuestionSetForm(forms.ModelForm):
    """Création/édition d'une banque ; le propriétaire est injecté par la vue."""

    class Meta:
        model = QuestionSet
        fields = ["titre"]
        widgets = {"titre": forms.TextInput(attrs={"placeholder": "Banque PAO 2026"})}

    def clean_titre(self):
        titre = (self.cleaned_data["titre"] or "").strip()
        if not titre:
            raise forms.ValidationError("Le titre de la banque est obligatoire.")
        return titre


class QuestionForm(forms.Form):
    """Création/édition d'une question avec ses 2 à 6 choix (KaTeX et image)."""

    enonce = forms.CharField(
        label="Énoncé",
        widget=forms.Textarea(attrs={"rows": 3, "placeholder": "Énoncé (KaTeX accepté)"}),
    )
    image = forms.ImageField(label="Image (optionnel)", required=False)
    type_question = forms.ChoiceField(
        label="Type", choices=Question.TypeQuestion.choices, initial=Question.TypeQuestion.UNIQUE
    )
    facteur_penalite = forms.DecimalField(
        label="Facteur de pénalité", min_value=0, max_value=1, initial=0.5, decimal_places=2
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for index in range(NB_CHOIX_MAX):
            self.fields[f"choix_{index}"] = forms.CharField(
                label=f"Choix {chr(ord('A') + index)}", required=False
            )
            self.fields[f"correct_{index}"] = forms.BooleanField(
                label=f"Correct {chr(ord('A') + index)}", required=False
            )

    def choix_saisis(self):
        """Renvoie la liste ordonnée de `(texte, est_correct)` non vides."""
        choix = []
        for index in range(NB_CHOIX_MAX):
            texte = (self.cleaned_data.get(f"choix_{index}") or "").strip()
            if not texte:
                continue
            choix.append((texte, bool(self.cleaned_data.get(f"correct_{index}"))))
        return choix

    def lignes_choix(self):
        """Paires de champs `(texte, correct)` prêtes à l'affichage du template."""
        lignes = []
        for index in range(NB_CHOIX_MAX):
            lignes.append(
                {
                    "lettre": chr(ord("A") + index),
                    "texte": self[f"choix_{index}"],
                    "correct": self[f"correct_{index}"],
                }
            )
        return lignes

    def clean(self):
        cleaned = super().clean()
        if self.errors:
            return cleaned
        choix = self.choix_saisis()
        if not 2 <= len(choix) <= NB_CHOIX_MAX:
            raise forms.ValidationError("Une question doit comporter entre 2 et 6 choix.")
        if not any(correct for _, correct in choix):
            raise forms.ValidationError("Une question doit comporter au moins un choix correct.")
        return cleaned

    @classmethod
    def depuis_instance(cls, question):
        """Construit un formulaire prérempli à partir d'une question existante."""
        choix = list(question.choices.order_by("ordre", "pk"))
        data = {
            "enonce": question.enonce,
            "type_question": question.type_question,
            "facteur_penalite": question.facteur_penalite,
        }
        for index, item in enumerate(choix[:NB_CHOIX_MAX]):
            data[f"choix_{index}"] = item.texte
            data[f"correct_{index}"] = item.est_correct
        return cls(initial=data)


class QuizForm(forms.ModelForm):
    """Création/édition d'un QCM (titre uniquement, la composition est séparée)."""

    class Meta:
        model = Quiz
        fields = ["titre"]
        widgets = {"titre": forms.TextInput(attrs={"placeholder": "QCM PAO 2026"})}

    def clean_titre(self):
        titre = (self.cleaned_data["titre"] or "").strip()
        if not titre:
            raise forms.ValidationError("Le titre du QCM est obligatoire.")
        return titre


class QuizCompositionForm(forms.Form):
    """Sélection ordonnée de questions (chaque ligne porte son rang explicite)."""

    questions = forms.ModelMultipleChoiceField(
        label="Questions",
        queryset=Question.objects.none(),
        widget=forms.CheckboxSelectMultiple,
        error_messages={
            "required": "Sélectionnez au moins une question.",
        },
    )

    def __init__(self, *args, proprietaire=None, quiz=None, **kwargs):
        super().__init__(*args, **kwargs)
        queryset = Question.objects.select_related("question_set").order_by(
            "question_set__titre", "question_set_id", "pk"
        )
        if proprietaire is not None:
            queryset = queryset.filter(question_set__proprietaire=proprietaire)
        self.fields["questions"].queryset = queryset
        self.questions_disponibles = list(queryset)
        self._ordres_initiaux = {}
        if quiz is not None:
            self._ordres_initiaux = {
                liaison.question_id: liaison.ordre
                for liaison in quiz.quiz_questions.all()
            }
        for index, question in enumerate(self.questions_disponibles, start=1):
            self.fields[f"ordre_{question.pk}"] = forms.IntegerField(
                required=False,
                min_value=0,
                initial=self._ordres_initiaux.get(question.pk, index),
                widget=forms.NumberInput(attrs={"min": 0, "class": "champ-ordre"}),
            )

    def lignes(self):
        """Lignes du template : question, case à cocher et rang éditable."""
        return [
            {
                "question": question,
                "selectionnee": question.pk in self._ordres_initiaux,
                "case": self["questions"][index],
                "rang": self[f"ordre_{question.pk}"],
            }
            for index, question in enumerate(self.questions_disponibles)
        ]

    def clean(self):
        """Ordonne les questions retenues selon le rang saisi par le professeur.

        L'ordonnancement est réalisé dans `clean()` (et non `clean_questions`)
        car les champs `ordre_<pk>` ne sont nettoyés qu'après `questions`.
        """
        cleaned = super().clean()
        questions = cleaned.get("questions")
        if questions is None:
            return cleaned
        questions = list(questions)
        rang_par_defaut = {question.pk: index for index, question in enumerate(questions)}

        def cle(question):
            rang = cleaned.get(f"ordre_{question.pk}")
            if rang is None:
                rang = rang_par_defaut[question.pk]
            return (rang, rang_par_defaut[question.pk])

        cleaned["questions"] = sorted(questions, key=cle)
        return cleaned


class SessionForm(forms.Form):
    """Création d'une séance : QCM et groupe du professeur connecté."""

    quiz = forms.ModelChoiceField(
        label="QCM",
        queryset=Quiz.objects.none(),
        empty_label="Choisir un QCM",
    )
    groupe = forms.ModelChoiceField(
        label="Groupe",
        queryset=Groupe.objects.none(),
        empty_label="Choisir un groupe",
    )
    duree_etape_sec = forms.IntegerField(
        label="Durée d'une étape (secondes)",
        min_value=5,
        max_value=600,
        initial=30,
        widget=forms.NumberInput(attrs={"min": 5, "max": 600, "step": 5}),
    )

    def __init__(self, *args, proprietaire=None, **kwargs):
        super().__init__(*args, **kwargs)
        if proprietaire is not None:
            self.fields["quiz"].queryset = Quiz.objects.filter(
                proprietaire=proprietaire
            ).order_by("titre")
            self.fields["groupe"].queryset = Groupe.objects.filter(
                proprietaire=proprietaire
            ).order_by("nom")
        else:
            self.fields["quiz"].queryset = Quiz.objects.none()
            self.fields["groupe"].queryset = Groupe.objects.none()


class ParticipantChoiceField(forms.ModelChoiceField):
    """Choix d'un participant affiché avec l'identité de l'élève."""

    def label_from_instance(self, obj):
        return f"{obj.student.prenom} {obj.student.nom} ({obj.student.code_etudiant})"


class PapierForm(forms.Form):
    """Saisie manuelle d'une réponse papier (`source='PAPIER'`)."""

    participant = ParticipantChoiceField(
        label="Élève",
        queryset=Participant.objects.none(),
        empty_label="Choisir un élève",
    )
    question = forms.ModelChoiceField(
        label="Question",
        queryset=Question.objects.none(),
        empty_label="Choisir une question",
    )
    choix = forms.MultipleChoiceField(
        label="Réponses cochées",
        choices=[(lettre, lettre) for lettre in "ABCDEF"],
        widget=forms.CheckboxSelectMultiple,
        required=False,
    )

    def __init__(self, *args, session=None, **kwargs):
        super().__init__(*args, **kwargs)
        if session is None:
            self.fields["participant"].queryset = Participant.objects.none()
            self.fields["question"].queryset = Question.objects.none()
            return
        self.fields["participant"].queryset = (
            session.participants.select_related("student").order_by(
                "student__nom", "student__prenom"
            )
        )
        questions = [
            liaison.question
            for liaison in session.quiz.quiz_questions.select_related(
                "question"
            ).order_by("ordre", "pk")
        ]
        self.fields["question"].queryset = Question.objects.filter(
            pk__in=[question.pk for question in questions]
        ).order_by("pk")
        # Conserve l'ordre de composition dans le libellé.
        self._ordre_questions = {question.pk: rang for rang, question in enumerate(questions)}

    def clean(self):
        cleaned = super().clean()
        question = cleaned.get("question")
        choix = cleaned.get("choix") or []
        if question is not None:
            lettres_valides = {
                chr(ord("A") + choice.ordre) for choice in question.choices.all()
            }
            if any(lettre not in lettres_valides for lettre in choix):
                raise forms.ValidationError(
                    "Un choix sélectionné n'existe pas pour cette question."
                )
        return cleaned
