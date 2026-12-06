from functools import wraps

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect


def candidat_required(view_func):
    @wraps(view_func)
    @login_required
    def _wrapped(request, *args, **kwargs):
        if not request.user.is_candidat:
            messages.error(request, "Cette page est réservée aux candidats.")
            return redirect("accounts:dashboard")
        return view_func(request, *args, **kwargs)

    return _wrapped


def recruteur_required(view_func):
    @wraps(view_func)
    @login_required
    def _wrapped(request, *args, **kwargs):
        if not request.user.is_recruteur:
            messages.error(request, "Cette page est réservée aux recruteurs.")
            return redirect("accounts:dashboard")
        return view_func(request, *args, **kwargs)

    return _wrapped


def admin_required(view_func):
    """Réservé aux administrateurs (is_staff / superuser / user_type = admin)."""
    @wraps(view_func)
    @login_required
    def _wrapped(request, *args, **kwargs):
        if not request.user.is_admin:
            messages.error(request, "Cette page est réservée aux administrateurs.")
            return redirect("accounts:dashboard")
        return view_func(request, *args, **kwargs)

    return _wrapped


def telephone_verifie_required(view_func):
    """Exige un numéro de téléphone vérifié par SMS (les admins sont dispensés).
    Usage : placer SOUS @login_required / @candidat_required / @recruteur_required."""
    @wraps(view_func)
    def _wrapped(request, *args, **kwargs):
        u = request.user
        if u.is_authenticated and not (u.telephone_verifie or u.is_admin):
            messages.warning(request, "Vérifiez d'abord votre numéro de téléphone pour accéder à cette fonctionnalité.")
            return redirect("accounts:telephone")
        return view_func(request, *args, **kwargs)

    return _wrapped
