from .models import Amitie


def reseau(request):
    """Nombre de demandes d'ami en attente (pastille à côté du lien « Réseau » du menu)."""
    user = getattr(request, "user", None)
    if not user or not user.is_authenticated:
        return {}
    return {
        "reseau_demandes_en_attente": Amitie.objects.filter(
            destinataire=user, statut=Amitie.Statut.EN_ATTENTE
        ).count()
    }
