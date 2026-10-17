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
