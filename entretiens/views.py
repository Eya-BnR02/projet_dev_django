"""
Vues HTTP du module visioconférence.
(La partie temps réel — WebSocket — est dans consumers.py.)

HTTP views of the video-conference module.
(The real-time part — WebSocket — lives in consumers.py.)
"""

import os

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import FileResponse, Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from accounts.decorators import recruteur_required
from candidatures.models import Candidature

from .forms import EntretienForm
from .models import Entretien

# Taille max d'un enregistrement envoyé par le navigateur (500 Mo)
# Max size of a recording uploaded by the browser (500 MB)
TAILLE_MAX_ENREGISTREMENT = 500 * 1024 * 1024
EXTENSIONS_AUTORISEES = {".webm", ".mp4"}


@login_required
def liste(request):
    """Liste des entretiens de l'utilisateur connecté (recruteur OU candidat)."""
    if request.user.is_recruteur:
        entretiens = Entretien.objects.filter(candidature__offre__recruteur=request.user)
    else:
        entretiens = Entretien.objects.filter(candidature__candidat=request.user)

    entretiens = entretiens.select_related(
        "candidature__offre", "candidature__candidat", "candidature__offre__recruteur"
    )
    return render(request, "entretiens/liste.html", {"entretiens": entretiens})


@recruteur_required
def planifier(request, candidature_pk):
    """Le recruteur planifie un entretien vidéo pour une de ses candidatures."""
    # offre__recruteur=request.user : un recruteur ne peut planifier que SES candidatures
    candidature = get_object_or_404(
        Candidature, pk=candidature_pk, offre__recruteur=request.user
    )

    if request.method == "POST":
        form = EntretienForm(request.POST)
        if form.is_valid():
            entretien = form.save(commit=False)
            entretien.candidature = candidature
            entretien.save()
            messages.success(request, "Entretien planifié.")
            return redirect("entretiens:liste")
    else:
        form = EntretienForm()

    return render(
        request,
        "entretiens/planifier.html",
        {"form": form, "candidature": candidature},
    )


@login_required
def salle(request, room_id):
    """La page de la visioconférence (caméra, micro, enregistrement)."""
    entretien = get_object_or_404(
        Entretien.objects.select_related(
            "candidature__offre__recruteur", "candidature__candidat"
        ),
        room_id=room_id,
    )

    # Seuls les 2 participants prévus peuvent entrer / only the 2 participants
    if not entretien.peut_acceder(request.user):
        raise PermissionDenied

    if entretien.statut == Entretien.Statut.TERMINE:
        messages.info(request, "Cet entretien est terminé.")
        return redirect("entretiens:liste")

    # Premier arrivé : l'entretien passe « en cours » / first to arrive starts it
    if entretien.statut == Entretien.Statut.PLANIFIE:
        entretien.statut = Entretien.Statut.EN_COURS
        entretien.date_debut = timezone.now()
        entretien.save(update_fields=["statut", "date_debut"])

    interlocuteur = entretien.candidat if request.user.is_recruteur else entretien.recruteur
    return render(
        request,
        "entretiens/salle.html",
        {"entretien": entretien, "interlocuteur": interlocuteur},
    )


@recruteur_required
@require_POST
def enregistrement_upload(request, room_id):
    """
    Reçoit le fichier vidéo enregistré par le navigateur du recruteur
    (envoyé par fetch() à la fin de l'entretien).

    Receives the video file recorded in the recruiter's browser.
    """
    entretien = get_object_or_404(
        Entretien, room_id=room_id, candidature__offre__recruteur=request.user
    )

    fichier = request.FILES.get("enregistrement")
    if fichier is None:
        return JsonResponse({"ok": False, "erreur": "Aucun fichier reçu."}, status=400)

    extension = os.path.splitext(fichier.name)[1].lower()
    if extension not in EXTENSIONS_AUTORISEES:
        return JsonResponse({"ok": False, "erreur": "Format non autorisé."}, status=400)
    if fichier.size > TAILLE_MAX_ENREGISTREMENT:
        return JsonResponse({"ok": False, "erreur": "Fichier trop volumineux."}, status=413)

    # Un seul enregistrement par entretien : le dernier remplace l'ancien.
    # One recording per interview: the latest replaces the previous one.
    if entretien.enregistrement:
        entretien.enregistrement.delete(save=False)
    entretien.enregistrement.save(fichier.name, fichier, save=True)

    return JsonResponse({"ok": True})


@recruteur_required
@require_POST
def terminer(request, room_id):
    """Le recruteur clôture l'entretien."""
    entretien = get_object_or_404(
        Entretien, room_id=room_id, candidature__offre__recruteur=request.user
    )
    entretien.statut = Entretien.Statut.TERMINE
    entretien.date_fin = timezone.now()
    entretien.save(update_fields=["statut", "date_fin"])
    return JsonResponse({"ok": True})


@recruteur_required
def enregistrement_voir(request, room_id):
    """
    Sert l'enregistrement au recruteur uniquement (le fichier est dans un
    stockage privé, il n'a pas d'URL publique).

    Serves the recording to the recruiter only (private storage, no public URL).
    """
    entretien = get_object_or_404(
        Entretien, room_id=room_id, candidature__offre__recruteur=request.user
    )
    if not entretien.enregistrement:
        raise Http404("Pas d'enregistrement pour cet entretien.")

    type_mime = "video/mp4" if entretien.enregistrement.name.endswith(".mp4") else "video/webm"
    return FileResponse(entretien.enregistrement.open("rb"), content_type=type_mime)
