"""
Cerveau du calendrier intelligent :
  - détection de conflits (recruteur ET candidat, avec une pause entre deux entretiens)
  - suggestion de créneaux libres
  - rappels automatiques 3 h avant
  - notifications des changements (proposition, report, annulation, réponse du candidat)
  - export ICS (Google Calendar / Outlook / Apple Calendar)
"""
from datetime import datetime, time, timedelta
from datetime import timezone as dt_timezone

from django.conf import settings
from django.db.models import Q
from django.urls import reverse
from django.utils import timezone
from django.utils.formats import date_format

from notifications.models import Notification
from notifications.services import annuler_notifications, notifier

from .models import Disponibilite, Entretien

RAPPEL_AVANT = timedelta(hours=3)
HORAIRES_PAR_DEFAUT = [(time(9, 0), time(12, 0)), (time(14, 0), time(17, 0))]  # lun-ven


def pause():
    """Pause obligatoire entre deux entretiens (réglable : ENTRETIEN_PAUSE_MINUTES)."""
    return timedelta(minutes=getattr(settings, "ENTRETIEN_PAUSE_MINUTES", 10))


def nom(user):
    return user.get_full_name() or user.username


def quand(dt):
    dt = timezone.localtime(dt)
    return f"{date_format(dt, 'l j F')} à {date_format(dt, 'H:i')}"


# ------------------------------------------------------------------ conflits
def _entretiens_occupes(user, debut, fin, exclure_pk=None):
    qs = Entretien.objects.filter(
        statut__in=Entretien.STATUTS_ACTIFS, debut__lt=fin, fin__gt=debut
    ).filter(Q(candidature__offre__recruteur=user) | Q(candidature__candidat=user))
    if exclure_pk:
        qs = qs.exclude(pk=exclure_pk)
    return qs


def conflits(user, debut, fin, exclure_pk=None):
    """Entretiens de `user` (en tant que recruteur OU candidat) qui gênent [debut, fin],
    pause incluse."""
    p = pause()
    return _entretiens_occupes(user, debut - p, fin + p, exclure_pk).select_related(
        "candidature__candidat", "candidature__offre"
    )


def est_dans_disponibilites(recruteur, debut, fin):
    """True si [debut, fin] tient dans une plage de disponibilité du recruteur."""
    debut_l, fin_l = timezone.localtime(debut), timezone.localtime(fin)
    if debut_l.date() != fin_l.date():
        return False
    plages = fenetres_du_jour(recruteur, debut_l.date())
    return any(d <= debut_l.time() and fin_l.time() <= f for d, f in plages)


def fenetres_du_jour(recruteur, jour):
    """Plages (heure_debut, heure_fin) du recruteur pour une date. Si le recruteur n'a rien
    configuré du tout, on propose des horaires de bureau par défaut (lun-ven)."""
    dispos = Disponibilite.objects.filter(recruteur=recruteur)
    if not dispos.exists():
        return HORAIRES_PAR_DEFAUT if jour.weekday() < 5 else []
    return [(d.heure_debut, d.heure_fin) for d in dispos if d.jour_semaine == jour.weekday()]


# ------------------------------------------------------------------ suggestions
def suggerer_creneaux(recruteur, candidat, duree=30, jours=14, nb=8, pas=30,
                      max_par_jour=2, exclure_pk=None, maintenant=None):
    """
    Propose jusqu'à `nb` créneaux où recruteur ET candidat sont libres.

    Règles :
      1. uniquement dans les disponibilités du recruteur (ou horaires de bureau par défaut) ;
      2. jamais en conflit avec un entretien existant (pause comprise) ;
      3. au moins 1 h après maintenant ;
      4. au plus `max_par_jour` propositions par jour, espacées de 90 min minimum, pour offrir
         de VRAIS choix plutôt que 8 créneaux collés le même matin ;
      5. à égalité, on préfère les heures « confortables » (9h-12h, 14h-17h).
    """
    maintenant = maintenant or timezone.now()
    plus_tot = maintenant + timedelta(hours=1)
    debut_zone = timezone.localtime(maintenant).date()
    fin_zone = timezone.make_aware(datetime.combine(debut_zone + timedelta(days=jours + 1), time.min))
    p, d = pause(), timedelta(minutes=duree)

    occupes = [
        (e.debut - p, e.fin + p)
        for e in Entretien.objects.filter(
            statut__in=Entretien.STATUTS_ACTIFS, debut__lt=fin_zone, fin__gt=maintenant
        ).filter(Q(candidature__offre__recruteur=recruteur) | Q(candidature__candidat=candidat))
        .exclude(pk=exclure_pk or 0)
    ]

    def libre(a, b):
        return not any(od < b and of > a for od, of in occupes)

    def penalite(t):
        h = t.hour + t.minute / 60
        return 0 if (9 <= h < 12 or 14 <= h < 17) else 1

    choisis = []
    for i in range(jours + 1):
        jour = debut_zone + timedelta(days=i)
        candidats = []
        for h_debut, h_fin in fenetres_du_jour(recruteur, jour):
            t = timezone.make_aware(datetime.combine(jour, h_debut))
            borne = timezone.make_aware(datetime.combine(jour, h_fin))
            while t + d <= borne:
                if t >= plus_tot and libre(t, t + d):
                    candidats.append(t)
                t += timedelta(minutes=pas)
        candidats.sort(key=lambda t: (penalite(timezone.localtime(t)), t))
        retenus = []
        for t in candidats:
            if len(retenus) >= max_par_jour:
                break
            if all(abs((t - r).total_seconds()) >= 90 * 60 for r in retenus):
                retenus.append(t)
        choisis.extend(sorted(retenus))
        if len(choisis) >= nb:
            break
    return choisis[:nb]


# ------------------------------------------------------------------ rappels et notifications
def _cle_rappel(entretien, user=None):
    base = f"rappel:entretien:{entretien.pk}:"
    return base + str(user.pk) if user else base


def annuler_notifications_entretien(entretien):
    """Supprime les rappels pas encore envoyés (ex : entretien terminé en avance)."""
    annuler_notifications(_cle_rappel(entretien))


def programmer_rappels(entretien):
    """(Re)crée les rappels « 3 h avant » pour le recruteur et le candidat.
    Si l'entretien a lieu dans moins de 3 h, aucun rappel séparé : la notification de
    création/report fait déjà office d'alerte."""
    annuler_notifications(_cle_rappel(entretien))
    if not entretien.est_actif:
        return
    envoi = entretien.heure_rappel
    if envoi <= timezone.now():
        return
    for user, autre in ((entretien.recruteur, entretien.candidat), (entretien.candidat, entretien.recruteur)):
        notifier(
            user,
            titre=f"Rappel : entretien à {date_format(timezone.localtime(entretien.debut), 'H:i')}",
            message=(f"Entretien avec {nom(autre)} — {entretien.candidature.offre.titre}\n"
                     f"{quand(entretien.debut)} ({entretien.duree_minutes} min, {entretien.get_type_display()})"),
            lien=entretien.get_absolute_url(),
            type=Notification.Type.RAPPEL,
            envoyer_a=envoi,
            cle=_cle_rappel(entretien, user),
            par_email=True,
        )


def _infos(entretien):
    offre = entretien.candidature.offre.titre
    return f"{offre} — {quand(entretien.debut)} ({entretien.duree_minutes} min, {entretien.get_type_display()})"


def proposer(entretien):
    """À appeler juste après la création d'un entretien."""
    candidature = entretien.candidature
    if candidature.statut != candidature.Statut.RETENUE:
        candidature.statut = candidature.Statut.RETENUE
        candidature.save(update_fields=["statut"])
    notifier(
        entretien.candidat, "Invitation à un entretien",
        f"{nom(entretien.recruteur)} vous propose un entretien :\n{_infos(entretien)}\nMerci de confirmer ou de décliner.",
        lien=entretien.get_absolute_url(), type=Notification.Type.ENTRETIEN, par_email=True,
    )
    programmer_rappels(entretien)


def reprogrammer(entretien):
    """Après modification de la date : le candidat doit confirmer de nouveau."""
    entretien.statut = Entretien.Statut.PROPOSE
    entretien.save()
    notifier(
        entretien.candidat, "Entretien reprogrammé",
        f"Nouveau créneau proposé par {nom(entretien.recruteur)} :\n{_infos(entretien)}\nMerci de confirmer.",
        lien=entretien.get_absolute_url(), type=Notification.Type.ENTRETIEN, par_email=True,
    )
    programmer_rappels(entretien)


def annuler(entretien, motif=""):
    """Annulation par le recruteur."""
    entretien.statut = Entretien.Statut.ANNULE
    entretien.motif = motif
    entretien.save()
    annuler_notifications(_cle_rappel(entretien))
    notifier(
        entretien.candidat, "Entretien annulé",
        f"{nom(entretien.recruteur)} a annulé l'entretien du {quand(entretien.debut)}."
        + (f"\nMotif : {motif}" if motif else ""),
        lien=entretien.get_absolute_url(), type=Notification.Type.ENTRETIEN, par_email=True,
    )


def repondre(entretien, accepte, motif=""):
    """Réponse du candidat : confirmer ou décliner."""
    if accepte:
        entretien.statut = Entretien.Statut.CONFIRME
        entretien.save()
        notifier(
            entretien.recruteur, f"{nom(entretien.candidat)} a confirmé l'entretien",
            _infos(entretien), lien=entretien.get_absolute_url(),
            type=Notification.Type.ENTRETIEN, par_email=True,
        )
    else:
        entretien.statut = Entretien.Statut.REFUSE
        entretien.motif = motif
        entretien.save()
        annuler_notifications(_cle_rappel(entretien))
        notifier(
            entretien.recruteur, f"{nom(entretien.candidat)} a décliné l'entretien",
            f"{_infos(entretien)}" + (f"\nMotif : {motif}" if motif else "") + "\nVous pouvez proposer un autre créneau.",
            lien=reverse("candidatures:detail", args=[entretien.candidature_id]),
            type=Notification.Type.ENTRETIEN, par_email=True,
        )


def maintenance(maintenant=None):
    """Tâche de ménage lancée par la commande `envoyer_rappels` :
    - un entretien confirmé dont l'heure de fin est passée devient « Terminé » ;
    - un entretien « en cours » oublié (le recruteur a fermé l'onglet sans cliquer sur
      « Terminer ») est clôturé 1 h après l'heure de fin prévue ;
    - une proposition restée sans réponse alors que l'heure est passée est annulée."""
    maintenant = maintenant or timezone.now()
    termines = Entretien.objects.filter(statut=Entretien.Statut.CONFIRME, fin__lt=maintenant).update(
        statut=Entretien.Statut.TERMINE
    )
    termines += Entretien.objects.filter(
        statut=Entretien.Statut.EN_COURS, fin__lt=maintenant - timedelta(hours=1)
    ).update(statut=Entretien.Statut.TERMINE, date_fin=maintenant)
    expires = 0
    for e in Entretien.objects.filter(statut=Entretien.Statut.PROPOSE, debut__lt=maintenant):
        e.statut = Entretien.Statut.ANNULE
        e.motif = "Expiré : le candidat n'a pas répondu avant l'heure prévue."
        e.save()
        notifier(
            e.recruteur, "Proposition d'entretien expirée",
            f"{nom(e.candidat)} n'a pas répondu à temps ({quand(e.debut)}). Vous pouvez proposer un autre créneau.",
            lien=reverse("candidatures:detail", args=[e.candidature_id]), type=Notification.Type.ENTRETIEN,
        )
        expires += 1
    return termines, expires


# ------------------------------------------------------------------ export ICS
def _echapper(texte):
    return (texte.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,")
            .replace("\r\n", "\\n").replace("\n", "\\n"))


def _plier(ligne):
    """RFC 5545 : lignes de 75 octets maximum, suite préfixée d'une espace."""
    octets = ligne.encode("utf-8")
    if len(octets) <= 75:
        return ligne
    morceaux, debut = [], 0
    while debut < len(octets):
        fin = debut + (75 if debut == 0 else 74)
        while fin < len(octets) and (octets[fin] & 0xC0) == 0x80:  # ne pas couper un caractère UTF-8
            fin -= 1
        morceaux.append(octets[debut:fin].decode("utf-8"))
        debut = fin
    return "\r\n ".join(morceaux)


def generer_ics(entretien, pour):
    """Contenu .ics de l'entretien, du point de vue de l'utilisateur `pour`."""
    utc = lambda dt: timezone.localtime(dt, dt_timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    autre = entretien.candidat if pour == entretien.recruteur else entretien.recruteur
    lieu = entretien.lien_visio if entretien.type == Entretien.Type.VISIO else entretien.lieu
    description = f"Entretien avec {nom(autre)} — {entretien.candidature.offre.titre}"
    if entretien.notes:
        description += f"\n{entretien.notes}"
    lignes = [
        "BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//RecrutIA//Entretiens//FR", "CALSCALE:GREGORIAN",
        "METHOD:PUBLISH", "BEGIN:VEVENT",
        f"UID:entretien-{entretien.pk}@recrutia",
        f"DTSTAMP:{utc(timezone.now())}",
        f"DTSTART:{utc(entretien.debut)}", f"DTEND:{utc(entretien.fin)}",
        f"SUMMARY:{_echapper('Entretien RecrutIA — ' + nom(autre))}",
        f"DESCRIPTION:{_echapper(description)}",
        f"LOCATION:{_echapper(lieu)}",
        "STATUS:CONFIRMED" if entretien.statut in (Entretien.Statut.CONFIRME, Entretien.Statut.EN_COURS) else "STATUS:TENTATIVE",
        "BEGIN:VALARM", "ACTION:DISPLAY", "DESCRIPTION:Rappel entretien", "TRIGGER:-PT3H", "END:VALARM",
        "END:VEVENT", "END:VCALENDAR",
    ]
    return "\r\n".join(_plier(l) for l in lignes) + "\r\n"
