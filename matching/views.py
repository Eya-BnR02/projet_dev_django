from django.shortcuts import get_object_or_404, render

from accounts.decorators import candidat_required, recruteur_required
from offres.models import Offre

from .models import MatchScore
from .services.matcher import obtenir_ou_calculer

NB_RECOMMANDATIONS = 10
NB_OFFRES_ANALYSEES = 30  # limite de calculs lors d'une visite de la page


@recruteur_required
def classement_offre(request, offre_pk):
    """Classement des candidats d'une offre du recruteur selon leur score de matching."""
    offre = get_object_or_404(Offre, pk=offre_pk, recruteur=request.user)

    lignes = []
    for candidature in offre.candidatures.select_related("candidat"):
        match = obtenir_ou_calculer(candidature.candidat, offre)
        lignes.append({"candidature": candidature, "match": match})
    lignes.sort(key=lambda ligne: ligne["match"].score, reverse=True)

    return render(
        request, "matching/classement_offre.html", {"offre": offre, "lignes": lignes}
    )


@candidat_required
def recommandations(request):
    """Offres ouvertes les mieux adaptées au profil du candidat."""
    offres = Offre.objects.filter(statut=Offre.Statut.OUVERTE)[:NB_OFFRES_ANALYSEES]
    for offre in offres:
        obtenir_ou_calculer(request.user, offre)

    scores = (
        MatchScore.objects.filter(candidat=request.user, offre__statut=Offre.Statut.OUVERTE)
        .select_related("offre")
        .order_by("-score")[:NB_RECOMMANDATIONS]
    )
    profil = getattr(request.user, "candidat_profile", None)
    return render(
        request,
        "matching/recommandations.html",
        {"scores": scores, "profil_vide": profil is None or not (profil.cv or profil.competences)},
    )
