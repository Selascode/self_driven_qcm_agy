"""Commande `manage.py import_participants` (SPEC.md §8)."""

from pathlib import Path

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError

from qcm.models import Groupe
from qcm.services import importer_participants


class Command(BaseCommand):
    """Importe des élèves (CSV ou JSON) dans le groupe d'un professeur."""

    help = "Importe des participants depuis un fichier CSV ou JSON dans un groupe."

    def add_arguments(self, parser):
        parser.add_argument("fichier", help="Chemin du fichier CSV ou JSON à importer.")
        parser.add_argument("--groupe", required=True, help="Nom du groupe cible.")
        parser.add_argument(
            "--proprietaire",
            required=True,
            help="Nom d'utilisateur du professeur propriétaire du groupe.",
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
            groupe = Groupe.objects.get(
                nom__iexact=options["groupe"], proprietaire=proprietaire
            )
        except Groupe.DoesNotExist as exc:
            raise CommandError(
                f"Groupe introuvable pour ce professeur : {options['groupe']}"
            ) from exc

        try:
            contenu = chemin.read_text(encoding="utf-8-sig")
        except OSError as exc:
            raise CommandError(f"Lecture impossible du fichier : {chemin}") from exc

        try:
            resultat = importer_participants(groupe, contenu)
        except ValueError as exc:
            raise CommandError(f"Import annulé : {exc}") from exc

        self.stdout.write(
            self.style.SUCCESS(
                f"{resultat.crees} élève(s) importé(s), {resultat.ignores} ignoré(s) "
                f"dans « {groupe.nom} »."
            )
        )
