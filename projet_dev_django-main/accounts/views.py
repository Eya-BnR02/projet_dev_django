from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.shortcuts import redirect, render

from .forms import CandidatProfileForm, InscriptionForm, RecruteurProfileForm


def inscription(request):
    if request.user.is_authenticated:
        return redirect("accounts:dashboard")

    if request.method == "POST":
        form = InscriptionForm(request.POST)
        if form.is_valid():
            user = form.save()
            login(request, user)
            messages.success(request, "Bienvenue ! Votre compte a été créé.")
            return redirect("accounts:dashboard")
    else:
        form = InscriptionForm()

    return render(request, "accounts/inscription.html", {"form": form})


@login_required
def dashboard(request):
    user = request.user
    if user.is_candidat:
        candidatures = user.candidatures.select_related("offre", "note_ia").all()
        return render(
            request,
            "accounts/dashboard_candidat.html",
            {"candidatures": candidatures},
        )
    else:
        offres = user.offres.all()
        return render(
            request,
            "accounts/dashboard_recruteur.html",
            {"offres": offres},
        )


@login_required
def modifier_profil(request):
    """Redirige vers le bon formulaire selon le type de compte connecté."""
    if request.user.is_candidat:
        return redirect("accounts:modifier_profil_candidat")
    return redirect("accounts:modifier_profil_recruteur")


@login_required
def modifier_profil_candidat(request):
    profil = request.user.candidat_profile
    if request.method == "POST":
        form = CandidatProfileForm(request.POST, request.FILES, instance=profil)
        if form.is_valid():
            form.save()
            messages.success(request, "Profil mis à jour.")
            return redirect("accounts:dashboard")
    else:
        form = CandidatProfileForm(instance=profil)
    return render(request, "accounts/modifier_profil.html", {"form": form})


@login_required
def modifier_profil_recruteur(request):
    profil = request.user.recruteur_profile
    if request.method == "POST":
        form = RecruteurProfileForm(request.POST, instance=profil)
        if form.is_valid():
            form.save()
            messages.success(request, "Profil entreprise mis à jour.")
            return redirect("accounts:dashboard")
    else:
        form = RecruteurProfileForm(instance=profil)
    return render(request, "accounts/modifier_profil.html", {"form": form})
