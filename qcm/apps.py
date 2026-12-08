"""Configuration de l'application métier `qcm`."""

from django.apps import AppConfig


class QcmConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "qcm"

    def ready(self):
        # Enregistre le récepteur `connection_created` qui active le mode WAL SQLite.
        from config import db  # noqa: F401
