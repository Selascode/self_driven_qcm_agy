"""Oracle de l'URL de connexion et du QR code de séance (T07, SPEC.md §7).

Le QR code doit viser l'IP LAN réelle du serveur, jamais `localhost` lorsque le
serveur est joignable sur le réseau, et l'hôte produit doit être autorisé par
`ALLOWED_HOSTS`.
"""

import pytest
from django.contrib.auth import get_user_model
from django.test import RequestFactory

from config.reseau import ip_lan as ip_lan_reelle
from qcm.models import Groupe, Quiz, Session
from qcm.services import qr as module_qr
from qcm.services.qr import generer_qr_png, qr_seance_png, url_connexion

User = get_user_model()

IP_LAN_TEST = "192.168.1.50"


# --- Fixtures -----------------------------------------------------------------


@pytest.fixture
def prof(db):
    return User.objects.create_user(username="prof", password="secret")


@pytest.fixture
def session(prof):
    groupe = Groupe.objects.create(nom="PAO-2026", proprietaire=prof)
    quiz = Quiz.objects.create(titre="Quiz", proprietaire=prof)
    return Session.objects.create(
        quiz=quiz,
        groupe=groupe,
        proprietaire=prof,
        code_session="ABC123",
    )


def _requete(hote="192.168.1.50:8000", port="8000"):
    requete = RequestFactory().get("/", HTTP_HOST=hote)
    requete.META["SERVER_PORT"] = port
    return requete


@pytest.fixture
def lan_disponible(monkeypatch, settings):
    """Force une IP LAN détectée et autorisée."""
    settings.ALLOWED_HOSTS = ["localhost", "127.0.0.1", IP_LAN_TEST, f"{IP_LAN_TEST}:8000"]
    monkeypatch.setattr(module_qr, "ip_lan", lambda: IP_LAN_TEST)


# --- URL de connexion ---------------------------------------------------------


def test_url_utilise_l_ip_lan_reelle(lan_disponible, session):
    url = url_connexion(_requete(), session)
    assert url.startswith(f"http://{IP_LAN_TEST}:8000")
    assert "localhost" not in url
    assert "127.0.0.1" not in url


def test_url_encode_le_code_de_session(lan_disponible, session):
    url = url_connexion(_requete(), session)
    assert "/rejoindre/" in url
    assert "code=ABC123" in url


def test_url_repli_si_ip_lan_non_autorisee(monkeypatch, settings, session):
    """Sans autorisation ALLOWED_HOSTS, on retombe sur l'hôte de la requête."""
    settings.ALLOWED_HOSTS = ["localhost", "127.0.0.1"]
    monkeypatch.setattr(module_qr, "ip_lan", lambda: IP_LAN_TEST)
    url = url_connexion(_requete("localhost:8000"), session)
    assert url.startswith("http://localhost:8000")
    assert "code=ABC123" in url


def test_url_repli_si_aucune_ip_lan(monkeypatch, settings, session):
    settings.ALLOWED_HOSTS = ["localhost", "127.0.0.1"]
    monkeypatch.setattr(module_qr, "ip_lan", lambda: None)
    url = url_connexion(_requete("localhost:8000"), session)
    assert url.startswith("http://localhost:8000")


# --- Génération du PNG --------------------------------------------------------


def test_generer_qr_png_est_un_png_valide():
    donnees = generer_qr_png("http://192.168.1.50:8000/rejoindre/?code=ABC123")
    assert donnees[:8] == b"\x89PNG\r\n\x1a\n"
    assert len(donnees) > 100


def test_generer_qr_png_depend_du_contenu():
    a = generer_qr_png("http://192.168.1.50:8000/rejoindre/?code=ABC123")
    b = generer_qr_png("http://192.168.1.50:8000/rejoindre/?code=XYZ789")
    assert a != b


def test_qr_seance_png_encode_l_url_lan(lan_disponible, session):
    png = qr_seance_png(_requete(), session)
    assert png[:8] == b"\x89PNG\r\n\x1a\n"
    # Le QR encode l'URL LAN ; l'image générée correspond exactement à ces données.
    url = url_connexion(_requete(), session)
    assert png == generer_qr_png(url)


# --- Cohérence ALLOWED_HOSTS --------------------------------------------------


def test_allowed_hosts_contient_ip_lan_detectee(settings):
    """L'IP LAN réelle détectée au démarrage est autorisée par `ALLOWED_HOSTS`."""
    hote = ip_lan_reelle()
    if hote is None:  # Pas de réseau : rien à garantir.
        pytest.skip("Aucune IP LAN détectable sur cette machine.")
    assert hote in settings.ALLOWED_HOSTS
