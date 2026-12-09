"""Commande `manage.py import_quiz` (SPEC.md §8)."""

from pathlib import Path

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError

from qcm.models import QuestionSet
from qcm.services import importer_questions


class Command(BaseCommand):
    """Importe des questions (CSV ou JSON) dans une banque d'un professeur."""

    help = "Importe des questions depuis un fichier CSV ou JSON dans une banque."

    def add_arguments(self, parser):
        parser.add_argument("fichier", help="Chemin du fichier CSV ou JSON à importer.")
        parser.add_argument("--banque", required=True, help="Titre de la banque cible.")
        parser.add_argument(
            "--proprietaire",
            required=True,
            help="Nom d'utilisateur du professeur propriétaire de la banque.",
        )

    def handle(self, *args, **options):
        chemin = Path(options["fichier"])
        if not chemin.is_file():
            raise CommandError(f"Fichier introuvable : {chemin}")

        User = get_user_model()
        try:
            proprietaire = User.objects.get(username=options["proprietaire"])
        except User.DoesNotExist as exc:
            raise CommandError(
                f"Professeur introuvable : {options['proprietaire']}"
            ) from exc

        try:
            banque = QuestionSet.objects.get(
                titre__iexact=options["banque"], proprietaire=proprietaire
            )
        except QuestionSet.DoesNotExist as exc:
            raise CommandError(
                f"Banque introuvable pour ce professeur : {options['banque']}"
            ) from exc

        try:
            contenu = chemin.read_text(encoding="utf-8-sig")
        except OSError as exc:
            raise CommandError(f"Lecture impossible du fichier : {chemin}") from exc

        try:
            resultat = importer_questions(banque, contenu)
        except ValueError as exc:
            raise CommandError(f"Import annulé : {exc}") from exc

        self.stdout.write(
            self.style.SUCCESS(
                f"{resultat.crees} question(s) importée(s), {resultat.ignores} ignorée(s) "
                f"dans « {banque.titre} »."
            )
        )
