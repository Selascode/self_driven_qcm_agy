"""Détection de l'adresse IP LAN réelle du serveur (sans dépendance Django).

Ce module n'importe pas l'ORM : il peut donc être utilisé par
`config/settings.py` pour compléter `ALLOWED_HOSTS`, puis par la génération du
QR code de connexion (SPEC.md §7) qui doit viser l'IP LAN et jamais `localhost`
lorsque le serveur est joignable sur le réseau.
"""

import socket

CIBLE_SONDE = ("8.8.8.8", 80)


def ip_lan(cible=CIBLE_SONDE):
    """Retourne l'IP locale de l'interface réseau principale, ou `None`.

    La sonde UDP n'envoie aucun paquet : elle demande au système quelle adresse
    source serait utilisée pour joindre `cible`. En cas d'absence de réseau, la
    fonction renvoie `None` au lieu de lever.
    """
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    except OSError:
        return None
    try:
        sock.connect(cible)
        return sock.getsockname()[0]
    except OSError:
        return None
    finally:
        sock.close()
