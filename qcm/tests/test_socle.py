"""Oracle du socle Django et du mode SQLite WAL (ticket T01)."""

import pytest
from django.apps import apps
from django.conf import settings
from django.db import connection


def test_projet_django_charge():
    """Django est configuré, les applications sont prêtes et `qcm` est installée."""
    assert settings.configured is True
    assert apps.ready is True
    assert apps.is_installed("qcm")


def test_moteur_sqlite():
    """La base par défaut utilise le moteur SQLite."""
    assert connection.vendor == "sqlite"


@pytest.mark.django_db
def test_sqlite_mode_wal_actif():
    """La connexion SQLite est bien ouverte en mode journal WAL."""
    with connection.cursor() as cursor:
        cursor.execute("PRAGMA journal_mode;")
        mode = cursor.fetchone()[0]
    assert mode.lower() == "wal"


@pytest.mark.django_db
def test_sqlite_wal_persiste_sur_fichier():
    """Le mode WAL est stocké au niveau du fichier de base (et non en mémoire)."""
    with connection.cursor() as cursor:
        cursor.execute("PRAGMA database_list;")
        bases = cursor.fetchall()
        cursor.execute("PRAGMA journal_mode;")
        mode = cursor.fetchone()[0]
    fichier_principal = next(row for row in bases if row[1] == "main")
    assert fichier_principal[2].endswith(".sqlite3")
    assert mode.lower() == "wal"


def test_urls_racine_configuree():
    """Le module d'URLs racine est défini (`config.urls`)."""
    assert settings.ROOT_URLCONF == "config.urls"
