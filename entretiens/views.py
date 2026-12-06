import os
from datetime import time, timedelta

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Exists, OuterRef
from django.core.exceptions import PermissionDenied
from django.http import FileResponse, Http404, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from django.utils.formats import date_format
from django.views.decorators.http import require_POST

from accounts.decorators import recruteur_required
from candidatures.models import Candidature

from . import services
from .forms import DUREES, DisponibiliteForm, EntretienForm, ReponseForm
from .models import Disponibilite, Entretien

COULEURS = {
    Entretien.Statut.PROPOSE: "#f59e0b",
    Entretien.Statut.CONFIRME: "#14b8a6",
    Entretien.Statut.EN_COURS: "#16a34a",
    Entretien.Statut.TERMINE: "#94a3b8",
}

# Taille max d'un enregistrement envoyé par le navigateur (500 Mo)
TAILLE_MAX_ENREGISTREMENT = 500 * 1024 * 1024
EXTENSIONS_AUTORISEES = {".webm", ".mp4"}


def _entretiens_de(user):
    base = Entretien.objects.select_related("candidature__offre__recruteur", "candidature__candidat")
    if user.is_recruteur:
        return base.filter(candidature__offre__recruteur=user)
    return base.filter(candidature__candidat=user)


def _entretien_pour_recruteur(request, pk):
    e = get_object_or_404(_entretiens_de(request.user), pk=pk)
    if not request.user.is_recruteur:
        raise PermissionDenied
    return e


# ------------------------------------------------------------------ calendrier
@login_required
def calendrier(request):
    return render(request, "entretiens/calendrier.html")


@login_required
def evenements(request):
    """Flux JSON lu par FullCalendar (début/fin de la période affichée dans ?start= et ?end=)."""
    debut = parse_datetime(request.GET.get("start", "")) or timezone.now() - timedelta(days=30)
    fin = parse_datetime(request.GET.get("end", "")) or timezone.now() + timedelta(days=60)
    events = []
    qs = _entretiens_de(request.user).filter(
        statut__in=list(COULEURS), debut__lt=fin, fin__gt=debut)
    for e in qs:
        autre = e.candidat if request.user.is_recruteur else e.recruteur
        events.append({
            "id": e.pk,
            "title": f"{services.nom(autre)} · {e.candidature.offre.titre}",
            "start": e.debut.isoformat(), "end": e.fin.isoformat(),
            "url": e.get_absolute_url(),
            "color": COULEURS[e.statut],
            "extendedProps": {"statut": e.get_statut_display(), "type": e.get_type_display()},
        })
    if request.user.is_recruteur:  # disponibilités = bandes vertes récurrentes en arrière-plan
        for d in Disponibilite.objects.filter(recruteur=request.user):
            events.append({
                "daysOfWeek": [(d.jour_semaine + 1) % 7],  # FullCalendar : 0 = dimanche
                "startTime": d.heure_debut.strftime("%H:%M"), "endTime": d.heure_fin.strftime("%H:%M"),
                "display": "background", "color": "#14b8a6", "classNames": ["ri-dispo"],
            })
    return JsonResponse(events, safe=False)


@login_required
def liste(request):
    maintenant = timezone.now()
    tous = _entretiens_de(request.user)
    return render(request, "entretiens/liste.html", {
        "a_venir": tous.filter(statut__in=Entretien.STATUTS_ACTIFS, fin__gt=maintenant),
        "passes": tous.exclude(statut__in=Entretien.STATUTS_ACTIFS, fin__gt=maintenant).order_by("-debut")[:30],
    })


@login_required
def detail(request, pk):
    e = get_object_or_404(_entretiens_de(request.user), pk=pk)
    return render(request, "entretiens/detail.html", {
        "e": e,
        "autre": e.candidat if request.user.is_recruteur else e.recruteur,
        "est_recruteur": request.user.is_recruteur,
    })


# ------------------------------------------------------------------ recruteur : planifier / modifier / annuler
def _enregistrer_proposition(request, form, candidature):
    """Crée l'entretien depuis un formulaire valide, prévient le candidat, redirige vers le détail."""
    entretien = form.save(commit=False)
    entretien.candidature = candidature
    entretien.save()
    services.proposer(entretien)
    messages.success(request, "Entretien proposé : le candidat vient d'être notifié.")
    if form.hors_disponibilites:
        messages.warning(request, "Ce créneau est en dehors de vos disponibilités habituelles.")
    return redirect(entretien)


@recruteur_required
def planifier(request, candidature_id):
    """Planifier depuis la fiche d'une candidature (le candidat est déjà choisi)."""
    candidature = get_object_or_404(
        Candidature.objects.select_related("offre", "candidat"), pk=candidature_id, offre__recruteur=request.user)
    actif = candidature.entretiens.filter(statut__in=Entretien.STATUTS_ACTIFS, fin__gt=timezone.now()).first()
    if actif:
        messages.info(request, "Cette candidature a déjà un entretien prévu : vous pouvez le modifier.")
        return redirect(actif)
    form = EntretienForm(request.POST or None, candidature=candidature)
    if request.method == "POST" and form.is_valid():
        return _enregistrer_proposition(request, form, candidature)
    return render(request, "entretiens/planifier.html", {"form": form, "candidature": candidature, "modification": False})


@recruteur_required
def nouveau(request):
    """Planifier depuis le CALENDRIER : on choisit le candidat dans une liste.
    Un clic (ou un glissement) sur un créneau du calendrier préremplit `?debut=...&duree=...`."""
    actifs = Entretien.objects.filter(
        candidature=OuterRef("pk"), statut__in=Entretien.STATUTS_ACTIFS, fin__gt=timezone.now())
    eligibles = (
        Candidature.objects.filter(offre__recruteur=request.user)
        .exclude(statut=Candidature.Statut.REFUSEE)
        .annotate(deja_planifie=Exists(actifs)).filter(deja_planifie=False)
        .select_related("offre", "candidat").order_by("offre__titre", "candidat__last_name", "candidat__username")
    )
    if not eligibles:
        messages.info(request, "Aucun candidat à convoquer pour le moment : un candidat doit d'abord postuler à "
                               "l'une de vos offres (ou tous vos candidats ont déjà un entretien prévu).")
        return redirect("entretiens:calendrier")

    choix = request.POST.get("candidature") or request.GET.get("candidature") or ""
    choisie = eligibles.filter(pk=choix).first() if choix.isdigit() else None

    if request.method == "POST":
        form = EntretienForm(request.POST, candidature=choisie or eligibles[0])
        if choisie is None:
            messages.error(request, "Choisissez d'abord le candidat à convoquer.")
        elif form.is_valid():
            return _enregistrer_proposition(request, form, choisie)
    else:
        initial = {}
        debut = parse_datetime(request.GET.get("debut", "").replace(" ", "+"))  # « + » du fuseau décodé en espace
        if debut is not None:
            if timezone.is_aware(debut):
                debut = timezone.localtime(debut)
            initial["debut"] = debut.strftime("%Y-%m-%dT%H:%M")
        duree = request.GET.get("duree", "")
        if duree.isdigit() and int(duree) in dict(DUREES):
            initial["duree_minutes"] = int(duree)
        form = EntretienForm(initial=initial, candidature=choisie or eligibles[0])
    return render(request, "entretiens/planifier.html", {
        "form": form, "candidature": choisie, "candidats": eligibles, "modification": False})


@recruteur_required
def modifier(request, pk):
    entretien = _entretien_pour_recruteur(request, pk)
    if not entretien.est_modifiable:
        messages.error(request, "Cet entretien ne peut plus être modifié.")
        return redirect(entretien)
    form = EntretienForm(request.POST or None, instance=entretien, candidature=entretien.candidature)
    if request.method == "POST" and form.is_valid():
        entretien = form.save()
        services.reprogrammer(entretien)
        messages.success(request, "Entretien reprogrammé : le candidat doit le confirmer à nouveau.")
        if form.hors_disponibilites:
            messages.warning(request, "Ce créneau est en dehors de vos disponibilités habituelles.")
        return redirect(entretien)
    return render(request, "entretiens/planifier.html",
                  {"form": form, "candidature": entretien.candidature, "entretien": entretien, "modification": True})


@recruteur_required
@require_POST
def annuler(request, pk):
    entretien = _entretien_pour_recruteur(request, pk)
    if entretien.est_modifiable:
        services.annuler(entretien, motif=request.POST.get("motif", "").strip()[:500])
        messages.success(request, "Entretien annulé, le candidat a été prévenu.")
    return redirect(entretien)


# ------------------------------------------------------------------ candidat : confirmer / décliner
@login_required
@require_POST
def repondre(request, pk):
    entretien = get_object_or_404(_entretiens_de(request.user), pk=pk)
    if request.user.is_recruteur:
        raise PermissionDenied
    if not entretien.est_modifiable:
        messages.error(request, "Cet entretien n'est plus modifiable.")
        return redirect(entretien)
    form = ReponseForm(request.POST)
    form.is_valid()
    if request.POST.get("action") == "confirmer":
        services.repondre(entretien, True)
        messages.success(request, "Présence confirmée. Un rappel vous sera envoyé 3 h avant.")
    else:
        services.repondre(entretien, False, form.cleaned_data.get("motif", ""))
        messages.info(request, "Vous avez décliné l'entretien, le recruteur en est informé.")
    return redirect(entretien)


# ------------------------------------------------------------------ suggestions (JSON) et ICS
@recruteur_required
def api_suggestions(request):
    candidature = get_object_or_404(Candidature, pk=request.GET.get("candidature"), offre__recruteur=request.user)
    try:
        duree = max(10, min(int(request.GET.get("duree", 30)), 240))
        exclure = int(request.GET.get("exclure") or 0) or None
    except ValueError:
        return JsonResponse({"erreur": "paramètres invalides"}, status=400)
    creneaux = services.suggerer_creneaux(request.user, candidature.candidat, duree=duree, exclure_pk=exclure)
    out = []
    for t in creneaux:
        t = timezone.localtime(t)
        out.append({
            "valeur": t.strftime("%Y-%m-%dT%H:%M"),
            "jour": date_format(t, "l j F"),
            "heure": f"{t:%H:%M}–{t + timedelta(minutes=duree):%H:%M}",
        })
    return JsonResponse({"creneaux": out})


@login_required
def export_ics(request, pk):
    e = get_object_or_404(_entretiens_de(request.user), pk=pk)
    reponse = HttpResponse(services.generer_ics(e, request.user), content_type="text/calendar; charset=utf-8")
    reponse["Content-Disposition"] = f'attachment; filename="entretien-{e.pk}.ics"'
    return reponse


# ------------------------------------------------------------------ disponibilités du recruteur
@recruteur_required
def disponibilites(request):
    form = DisponibiliteForm(request.POST or None, recruteur=request.user)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Disponibilité ajoutée.")
        return redirect("entretiens:disponibilites")
    plages = Disponibilite.objects.filter(recruteur=request.user)
    par_jour = [(label, [p for p in plages if p.jour_semaine == val]) for val, label in Disponibilite.Jour.choices]
    return render(request, "entretiens/disponibilites.html", {"form": form, "par_jour": par_jour, "nb": plages.count()})


@recruteur_required
@require_POST
def disponibilite_supprimer(request, pk):
    get_object_or_404(Disponibilite, pk=pk, recruteur=request.user).delete()
    messages.success(request, "Disponibilité supprimée.")
    return redirect("entretiens:disponibilites")


@recruteur_required
@require_POST
def disponibilites_modele(request):
    """Raccourci : remplace tout par lun-ven 09:00-12:00 et 14:00-17:00."""
    Disponibilite.objects.filter(recruteur=request.user).delete()
    for jour in range(5):
        Disponibilite.objects.create(recruteur=request.user, jour_semaine=jour, heure_debut=time(9), heure_fin=time(12))
        Disponibilite.objects.create(recruteur=request.user, jour_semaine=jour, heure_debut=time(14), heure_fin=time(17))
    messages.success(request, "Horaires de bureau appliqués (lun-ven, 9h-12h et 14h-17h).")
    return redirect("entretiens:disponibilites")


# =====================================================================================
# Visioconférence (module de Dhia) : salle WebRTC, enregistrement privé, clôture.
# La partie temps réel (WebSocket de signalisation) est dans consumers.py.
# =====================================================================================
@login_required
def salle(request, room_id):
    """La page de la visioconférence (caméra, micro, enregistrement)."""
    entretien = get_object_or_404(
        Entretien.objects.select_related("candidature__offre__recruteur", "candidature__candidat"),
        room_id=room_id,
    )

    # Seuls les 2 participants prévus peuvent entrer
    if not entretien.peut_acceder(request.user):
        raise PermissionDenied

    if entretien.statut == Entretien.Statut.TERMINE:
        messages.info(request, "Cet entretien est terminé.")
        return redirect("entretiens:liste")
    raison = entretien.raison_salle_fermee
    if raison:
        messages.warning(request, raison)
        return redirect(entretien)

    # Premier arrivé : l'entretien passe « en cours »
    if entretien.statut == Entretien.Statut.CONFIRME:
        entretien.statut = Entretien.Statut.EN_COURS
        entretien.date_debut = timezone.now()
        entretien.save(update_fields=["statut", "date_debut"])

    interlocuteur = entretien.candidat if request.user.is_recruteur else entretien.recruteur
    return render(request, "entretiens/salle.html", {"entretien": entretien, "interlocuteur": interlocuteur})


@recruteur_required
@require_POST
def enregistrement_upload(request, room_id):
    """Reçoit le fichier vidéo enregistré par le navigateur du recruteur (envoyé par fetch())."""
    entretien = get_object_or_404(Entretien, room_id=room_id, candidature__offre__recruteur=request.user)

    fichier = request.FILES.get("enregistrement")
    if fichier is None:
        return JsonResponse({"ok": False, "erreur": "Aucun fichier reçu."}, status=400)

    extension = os.path.splitext(fichier.name)[1].lower()
    if extension not in EXTENSIONS_AUTORISEES:
        return JsonResponse({"ok": False, "erreur": "Format non autorisé."}, status=400)
    if fichier.size > TAILLE_MAX_ENREGISTREMENT:
        return JsonResponse({"ok": False, "erreur": "Fichier trop volumineux."}, status=413)

    # Un seul enregistrement par entretien : le dernier remplace l'ancien.
    if entretien.enregistrement:
        entretien.enregistrement.delete(save=False)
    entretien.enregistrement.save(fichier.name, fichier, save=True)
    return JsonResponse({"ok": True})


@recruteur_required
@require_POST
def terminer(request, room_id):
    """Le recruteur clôture l'entretien."""
    entretien = get_object_or_404(Entretien, room_id=room_id, candidature__offre__recruteur=request.user)
    entretien.statut = Entretien.Statut.TERMINE
    entretien.date_fin = timezone.now()
    entretien.save(update_fields=["statut", "date_fin"])
    services.annuler_notifications_entretien(entretien)
    return JsonResponse({"ok": True})


@recruteur_required
def enregistrement_voir(request, room_id):
    """Sert l'enregistrement au recruteur uniquement (stockage privé : pas d'URL publique)."""
    entretien = get_object_or_404(Entretien, room_id=room_id, candidature__offre__recruteur=request.user)
    if not entretien.enregistrement:
        raise Http404("Pas d'enregistrement pour cet entretien.")
    type_mime = "video/mp4" if entretien.enregistrement.name.endswith(".mp4") else "video/webm"
    return FileResponse(entretien.enregistrement.open("rb"), content_type=type_mime)
