"""Activation du mode journal SQLite WAL sur chaque connexion."""

from django.db.backends.signals import connection_created
from django.dispatch import receiver


@receiver(connection_created)
def activer_sqlite_wal(sender, connection, **kwargs):
    """Force `journal_mode=WAL` et `synchronous=NORMAL` pour SQLite."""
    if connection.vendor != "sqlite":
        return
    if connection.is_in_memory_db():
        return
    with connection.cursor() as cursor:
        cursor.execute("PRAGMA journal_mode=WAL;")
        cursor.execute("PRAGMA synchronous=NORMAL;")
