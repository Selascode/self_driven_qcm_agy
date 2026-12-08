"""Contrôle d'accès par propriétaire pour les vues professeur (SPEC.md §2)."""

from django.http import Http404


def objet_du_proprietaire_ou_404(modele, utilisateur, **filtres):
    """Retourne l'objet possédé par `utilisateur`, sinon lève `Http404`.

    Lève également `Http404` si l'objet n'existe pas : un professeur ne peut ni
    lire ni déduire l'existence des ressources d'un autre propriétaire.
    """
    try:
        return modele.objects.get(proprietaire=utilisateur, **filtres)
    except modele.DoesNotExist as exc:
        raise Http404(f"{modele._meta.verbose_name} introuvable.") from exc
