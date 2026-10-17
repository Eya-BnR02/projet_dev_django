from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render

from accounts.decorators import recruteur_required

from .forms import OffreForm, RechercheOffreForm
from .models import Offre


@login_required
def liste_offres(request):
    offres = Offre.objects.filter(statut=Offre.Statut.OUVERTE).select_related("recruteur")

    form = RechercheOffreForm(request.GET or None)
    if form.is_valid():
        q = form.cleaned_data.get("q")
        type_contrat = form.cleaned_data.get("type_contrat")
        if q:
            offres = offres.filter(
                Q(titre__icontains=q)
                | Q(description__icontains=q)
                | Q(competences_requises__icontains=q)
            )
        if type_contrat:
            offres = offres.filter(type_contrat=type_contrat)

    return render(request, "offres/liste.html", {"offres": offres, "form": form})


@login_required
def detail_offre(request, pk):
    offre = get_object_or_404(Offre, pk=pk)
    deja_postule = offre.a_postule(request.user)
    return render(
        request, "offres/detail.html", {"offre": offre, "deja_postule": deja_postule}
    )


@recruteur_required
def creer_offre(request):
    if request.method == "POST":
        form = OffreForm(request.POST)
        if form.is_valid():
            offre = form.save(commit=False)
            offre.recruteur = request.user
            offre.save()
            messages.success(request, "Offre publiée avec succès.")
            return redirect("offres:detail", pk=offre.pk)
    else:
        form = OffreForm()
    return render(request, "offres/formulaire.html", {"form": form, "titre_page": "Publier une offre"})


@recruteur_required
def modifier_offre(request, pk):
    offre = get_object_or_404(Offre, pk=pk, recruteur=request.user)
    if request.method == "POST":
        form = OffreForm(request.POST, instance=offre)
        if form.is_valid():
            form.save()
            messages.success(request, "Offre mise à jour.")
            return redirect("offres:detail", pk=offre.pk)
    else:
        form = OffreForm(instance=offre)
    return render(
        request, "offres/formulaire.html", {"form": form, "titre_page": "Modifier l'offre"}
    )


@recruteur_required
def supprimer_offre(request, pk):
    offre = get_object_or_404(Offre, pk=pk, recruteur=request.user)
    if request.method == "POST":
        offre.delete()
        messages.success(request, "Offre supprimée.")
        return redirect("accounts:dashboard")
    return render(request, "offres/confirmer_suppression.html", {"offre": offre})
