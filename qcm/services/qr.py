"""Génération du QR code de connexion à une séance (SPEC.md §7).

Le QR code encode l'URL élève absolue. L'hôte est l'IP LAN réelle du serveur
(jamais `localhost`) lorsque cette adresse est disponible et autorisée ; sinon
on retombe sur une adresse de bouclage pour rester utilisable en local.
"""

import io
from urllib.parse import urlencode

import qrcode
from django.conf import settings
from django.urls import reverse

from config.reseau import ip_lan

PORT_DEFAUT = 8000


def _hote_autorise(hote, port):
    """Un hôte `hote:port` est autorisé s'il figure tel quel ou seul dans ALLOWED_HOSTS."""
    allowed = list(getattr(settings, "ALLOWED_HOSTS", []))
    return hote in allowed or f"{hote}:{port}" in allowed or "*" in allowed


def _ip_lan_utilisable(port):
    """IP LAN réelle si détectée et autorisée par `ALLOWED_HOSTS`, sinon `None`."""
    hote = ip_lan()
    if not hote:
        return None
    if _hote_autorise(hote, port):
        return hote
    return None


def url_connexion(request, session):
    """URL absolue `.../rejoindre/?code=...` visant l'IP LAN réelle si possible."""
    port = request.get_port()
    hote_lan = _ip_lan_utilisable(port)
    if hote_lan:
        base = f"http://{hote_lan}:{port}"
    else:
        base = request.build_absolute_uri("/").rstrip("/")
    return f"{base}{reverse('rejoindre')}?{urlencode({'code': session.code_session})}"


def generer_qr_png(donnees):
    """Encode `donnees` (URL) dans une image PNG de QR code (bytes)."""
    qr = qrcode.QRCode(box_size=10, border=2)
    qr.add_data(donnees)
    qr.make(fit=True)
    image = qr.make_image(fill_color="black", back_color="white")
    tampon = io.BytesIO()
    image.save(tampon, format="PNG")
    return tampon.getvalue()


def qr_seance_png(request, session):
    """Retourne le PNG du QR code de connexion à `session`."""
    return generer_qr_png(url_connexion(request, session))
