from .models import Notification


def notifications(request):
    """Rend `notif_non_lues` disponible dans tous les templates (pastille de la cloche)."""
    user = getattr(request, "user", None)
    if user is None or not user.is_authenticated:
        return {}
    return {"notif_non_lues": Notification.objects.filter(destinataire=user).non_lues().count()}
