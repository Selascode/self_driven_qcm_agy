"""Modèle de données canonique de l'application QCM (SPEC.md §3)."""

from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator, RegexValidator
from django.db import models
from django.utils import timezone

CODE_SESSION_VALIDATOR = RegexValidator(
    regex=r"^[A-Z0-9]{6}$",
    message="Le code de séance doit comporter exactement 6 caractères alphanumériques majuscules.",
)


class Groupe(models.Model):
    """Groupe d'élèves appartenant à un professeur."""

    nom = models.CharField(max_length=255)
    proprietaire = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="groupes",
    )

    class Meta:
        verbose_name = "groupe"
        verbose_name_plural = "groupes"

    def __str__(self):
        return self.nom


class Student(models.Model):
    """Élève identifié par un code lisible unique, sans PIN."""

    groupe = models.ForeignKey(Groupe, on_delete=models.CASCADE, related_name="students")
    nom = models.CharField(max_length=255)
    prenom = models.CharField(max_length=255)
    code_etudiant = models.CharField(max_length=64, unique=True)
    identifiant_insa = models.CharField(max_length=64, null=True, blank=True)

    class Meta:
        verbose_name = "élève"
        verbose_name_plural = "élèves"

    def __str__(self):
        return f"{self.prenom} {self.nom} ({self.code_etudiant})"


class QuestionSet(models.Model):
    """Banque de questions appartenant à un professeur."""

    titre = models.CharField(max_length=255)
    proprietaire = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="question_sets",
    )

    class Meta:
        verbose_name = "banque de questions"
        verbose_name_plural = "banques de questions"

    def __str__(self):
        return self.titre


class Question(models.Model):
    """Question d'une banque, à choix unique ou multiple."""

    class TypeQuestion(models.TextChoices):
        UNIQUE = "UNIQUE", "Choix unique"
        MULTIPLE = "MULTIPLE", "Choix multiple"

    question_set = models.ForeignKey(
        QuestionSet, on_delete=models.CASCADE, related_name="questions"
    )
    enonce = models.TextField()
    image = models.ImageField(upload_to="questions/", null=True, blank=True)
    type_question = models.CharField(
        max_length=16,
        choices=TypeQuestion.choices,
        default=TypeQuestion.UNIQUE,
    )
    facteur_penalite = models.DecimalField(
        max_digits=4,
        decimal_places=2,
        default=Decimal("0.5"),
    )

    class Meta:
        verbose_name = "question"
        verbose_name_plural = "questions"

    def __str__(self):
        return self.enonce

    def clean(self):
        super().clean()
        if self.pk is None:
            return
        choix = list(self.choices.all())
        if not 2 <= len(choix) <= 6:
            raise ValidationError("Une question doit comporter entre 2 et 6 choix.")
        if not any(choix_item.est_correct for choix_item in choix):
            raise ValidationError("Une question doit comporter au moins un choix correct.")


class Choice(models.Model):
    """Choix de réponse rattaché à une question, affiché `A..F` (ordre 0..5)."""

    question = models.ForeignKey(Question, on_delete=models.CASCADE, related_name="choices")
    ordre = models.PositiveSmallIntegerField(
        validators=[MinValueValidator(0), MaxValueValidator(5)]
    )
    texte = models.CharField(max_length=255)
    est_correct = models.BooleanField(default=False)

    class Meta:
        verbose_name = "choix"
        verbose_name_plural = "choix"
        ordering = ["ordre"]
        constraints = [
            models.UniqueConstraint(
                fields=["question", "ordre"], name="unique_choix_par_ordre"
            )
        ]

    def __str__(self):
        return self.texte

    @property
    def lettre(self):
        """Lettre d'affichage `A..F` correspondant à l'ordre (0..5)."""
        return chr(ord("A") + self.ordre)


class Quiz(models.Model):
    """QCM composé de questions ordonnées."""

    titre = models.CharField(max_length=255)
    proprietaire = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="quiz",
    )
    questions = models.ManyToManyField(
        Question,
        through="QuizQuestion",
        related_name="quiz",
        blank=True,
    )

    class Meta:
        verbose_name = "quiz"
        verbose_name_plural = "quiz"

    def __str__(self):
        return self.titre


class QuizQuestion(models.Model):
    """Table de liaison ordonnée entre `Quiz` et `Question`."""

    quiz = models.ForeignKey(Quiz, on_delete=models.CASCADE, related_name="quiz_questions")
    question = models.ForeignKey(
        Question, on_delete=models.CASCADE, related_name="quiz_questions"
    )
    ordre = models.PositiveIntegerField(default=0)

    class Meta:
        verbose_name = "question de quiz"
        verbose_name_plural = "questions de quiz"
        ordering = ["ordre"]
        constraints = [
            models.UniqueConstraint(
                fields=["quiz", "question"], name="unique_question_par_quiz"
            )
        ]

    def __str__(self):
        return f"{self.quiz} — {self.question}"


class Session(models.Model):
    """Séance en direct d'un quiz pour un groupe."""

    class Statut(models.TextChoices):
        ATTENTE = "ATTENTE", "En attente"
        EN_COURS = "EN_COURS", "En cours"
        PAUSE = "PAUSE", "En pause"
        TERMINEE = "TERMINEE", "Terminée"

    quiz = models.ForeignKey(Quiz, on_delete=models.CASCADE, related_name="sessions")
    groupe = models.ForeignKey(Groupe, on_delete=models.CASCADE, related_name="sessions")
    proprietaire = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="sessions",
    )
    code_session = models.CharField(
        max_length=6, unique=True, validators=[CODE_SESSION_VALIDATOR]
    )
    statut = models.CharField(
        max_length=16, choices=Statut.choices, default=Statut.ATTENTE
    )
    etape_courante_index = models.PositiveIntegerField(default=0)
    duree_etape_sec = models.PositiveIntegerField(default=30)
    ends_at = models.DateTimeField(null=True, blank=True)
    remaining_seconds_on_pause = models.PositiveIntegerField(null=True, blank=True)

    class Meta:
        verbose_name = "séance"
        verbose_name_plural = "séances"

    def __str__(self):
        return f"Séance {self.code_session} ({self.get_statut_display()})"


class Step(models.Model):
    """Étape générée affichant simultanément 1 à 4 questions d'un bloc."""

    session = models.ForeignKey(Session, on_delete=models.CASCADE, related_name="steps")
    index = models.PositiveIntegerField()
    bloc_index = models.PositiveIntegerField()
    questions = models.ManyToManyField(
        Question,
        through="StepQuestion",
        related_name="steps",
        blank=True,
    )

    class Meta:
        verbose_name = "étape"
        verbose_name_plural = "étapes"
        constraints = [
            models.UniqueConstraint(
                fields=["session", "index"], name="unique_step_index_par_session"
            )
        ]

    def __str__(self):
        return f"Étape {self.index} (séance {self.session.code_session})"

    def clean(self):
        super().clean()
        nombre = self.questions.count()
        if not 1 <= nombre <= 4:
            raise ValidationError("Une étape doit comporter entre 1 et 4 questions.")


class StepQuestion(models.Model):
    """Table de liaison ordonnée entre `Step` et `Question`."""

    step = models.ForeignKey(Step, on_delete=models.CASCADE, related_name="step_questions")
    question = models.ForeignKey(
        Question, on_delete=models.CASCADE, related_name="step_questions"
    )
    ordre = models.PositiveIntegerField(default=0)

    class Meta:
        verbose_name = "question d'étape"
        verbose_name_plural = "questions d'étape"
        ordering = ["ordre"]
        constraints = [
            models.UniqueConstraint(
                fields=["step", "question"], name="unique_question_par_step"
            )
        ]

    def __str__(self):
        return f"{self.step} — {self.question}"


class Participant(models.Model):
    """Participant d'une séance, lié à un élève et à un appareil."""

    session = models.ForeignKey(
        Session, on_delete=models.CASCADE, related_name="participants"
    )
    student = models.ForeignKey(
        Student, on_delete=models.CASCADE, related_name="participations"
    )
    couleur_base_index = models.PositiveSmallIntegerField(default=0)
    cookie_appareil = models.CharField(max_length=128, null=True, blank=True)
    connecte = models.BooleanField(default=False)
    derniere_activite = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = "participant"
        verbose_name_plural = "participants"
        constraints = [
            models.UniqueConstraint(
                fields=["session", "student"], name="unique_participant_par_session"
            )
        ]

    def __str__(self):
        return f"{self.student} — {self.session.code_session}"


class Answer(models.Model):
    """Réponse d'un participant à une question d'une étape donnée."""

    class Source(models.TextChoices):
        APPLI = "APPLI", "Application"
        PAPIER = "PAPIER", "Papier"

    participant = models.ForeignKey(
        Participant, on_delete=models.CASCADE, related_name="answers"
    )
    step = models.ForeignKey(Step, on_delete=models.CASCADE, related_name="answers")
    question = models.ForeignKey(Question, on_delete=models.CASCADE, related_name="answers")
    choix_selectionnes = models.JSONField(default=list)
    id_client = models.CharField(max_length=64, unique=True)
    source = models.CharField(
        max_length=16, choices=Source.choices, default=Source.APPLI
    )
    soumis_at = models.DateTimeField(default=timezone.now)

    class Meta:
        verbose_name = "réponse"
        verbose_name_plural = "réponses"
        constraints = [
            models.UniqueConstraint(
                fields=["participant", "step", "question"],
                name="unique_answer_par_participant_step_question",
            )
        ]

    def __str__(self):
        return f"Réponse {self.participant} — {self.question}"
