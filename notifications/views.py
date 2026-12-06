from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.utils.timesince import timesince
from django.views.decorators.http import require_POST

from .models import Notification


def _il_y_a(dt):
    if (timezone.now() - dt).total_seconds() < 60:
        return "à l'instant"
    return f"il y a {timesince(dt).split(',')[0]}"


def _mes_notifications(user):
    return Notification.objects.filter(destinataire=user).visibles()


@login_required
def liste(request):
    qs = _mes_notifications(request.user)
    seulement_non_lues = request.GET.get("filtre") == "non_lues"
    if seulement_non_lues:
        qs = qs.filter(lue=False)
    page = Paginator(qs, 15).get_page(request.GET.get("page"))
    return render(request, "notifications/liste.html", {
        "page": page,
        "seulement_non_lues": seulement_non_lues,
    })


@login_required
def ouvrir(request, pk):
    """Marque la notification comme lue puis redirige vers son lien."""
    notif = get_object_or_404(_mes_notifications(request.user), pk=pk)
    if not notif.lue:
        notif.lue = True
        notif.save(update_fields=["lue"])
    cible = notif.lien
    if cible and url_has_allowed_host_and_scheme(cible, allowed_hosts={request.get_host()}):
        return redirect(cible)
    return redirect("notifications:liste")


@login_required
@require_POST
def marquer_toutes_lues(request):
    _mes_notifications(request.user).filter(lue=False).update(lue=True)
    suite = request.POST.get("next", "")
    if suite and url_has_allowed_host_and_scheme(suite, allowed_hosts={request.get_host()}):
        return redirect(suite)
    return redirect("notifications:liste")


@login_required
def api_recentes(request):
    """JSON utilisé par la cloche (appelé toutes les 30 s par static/js/notifications.js)."""
    visibles = _mes_notifications(request.user)
    recentes = [
        {
            "id": n.pk,
            "titre": n.titre,
            "message": n.message,
            "icone": n.icone,
            "lue": n.lue,
            "il_y_a": _il_y_a(n.envoyer_a),
            "url": f"/notifications/{n.pk}/ouvrir/",
        }
        for n in visibles[:8]
    ]
    return JsonResponse({"non_lues": visibles.filter(lue=False).count(), "recentes": recentes})
