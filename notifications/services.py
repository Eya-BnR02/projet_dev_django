"""
Service de notifications — C'EST LE SEUL POINT D'ENTRÉE à utiliser par tous les modules
(calendrier, candidatures, réseau social de Sharaf : likes, commentaires, tags...).

    from notifications.services import notifier

    notifier(
        destinataire=post.auteur,
        titre="Sharaf a aimé votre publication",
        lien=post.get_absolute_url(),
        type="social",
    )
"""
import logging
from datetime import timedelta

from django.conf import settings
from django.core.mail import send_mail
from django.utils import timezone

from .models import Notification

logger = logging.getLogger(__name__)


def _url_complete(lien):
    base = getattr(settings, "SITE_URL", "http://127.0.0.1:8000").rstrip("/")
    return f"{base}{lien}" if lien.startswith("/") else lien


def envoyer_email(notif):
    """Envoie l'e-mail d'une notification. Retourne True si c'est fait (ou inutile)."""
    email = notif.destinataire.email
    if not email:
        notif.email_envoye = True
        notif.save(update_fields=["email_envoye"])
        return True
    corps = notif.message or notif.titre
    if notif.lien:
        corps += f"\n\nOuvrir : {_url_complete(notif.lien)}"
    try:
        send_mail(
            subject=f"[RecrutIA] {notif.titre}",
            message=corps,
            from_email=None,  # DEFAULT_FROM_EMAIL
            recipient_list=[email],
        )
    except Exception:  # SMTP indisponible : on réessaiera au prochain passage de la commande
        logger.exception("Échec d'envoi d'e-mail pour la notification %s", notif.pk)
        return False
    notif.email_envoye = True
    notif.save(update_fields=["email_envoye"])
    return True


def notifier(destinataire, titre, message="", lien="", type=Notification.Type.INFO,
             envoyer_a=None, cle="", par_email=False):
    """
    Crée une notification pour `destinataire`.

    - envoyer_a : datetime (aware). None = maintenant. Dans le futur = notification différée.
    - cle       : identifiant libre pour pouvoir l'annuler plus tard (voir annuler_notifications).
    - par_email : envoie aussi un e-mail (immédiatement si l'heure est atteinte, sinon via la
                  commande `python manage.py envoyer_rappels`).
    """
    notif = Notification.objects.create(
        destinataire=destinataire,
        titre=titre[:150],
        message=message,
        lien=lien,
        type=type,
        cle=cle,
        envoyer_a=envoyer_a or timezone.now(),
        par_email=par_email,
    )
    if par_email and notif.est_visible:
        envoyer_email(notif)
    return notif


def annuler_notifications(prefixe_cle):
    """Supprime les notifications PAS ENCORE ENVOYÉES dont la clé commence par `prefixe_cle`."""
    qs = Notification.objects.filter(cle__startswith=prefixe_cle, envoyer_a__gt=timezone.now())
    nb = qs.count()
    qs.delete()
    return nb


def envoyer_emails_en_attente():
    """
    Envoie les e-mails des notifications dont l'heure est arrivée.
    Appelée par la commande `envoyer_rappels`. On ignore ce qui date de plus de 24 h
    (un rappel d'entretien envoyé le lendemain n'a plus de sens).
    """
    maintenant = timezone.now()
    en_attente = Notification.objects.filter(
        par_email=True, email_envoye=False,
        envoyer_a__lte=maintenant, envoyer_a__gte=maintenant - timedelta(hours=24),
    ).select_related("destinataire")
    return sum(1 for n in en_attente if envoyer_email(n))
