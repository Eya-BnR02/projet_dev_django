"""Vérification de l'adresse e-mail par lien signé (aucune table supplémentaire nécessaire)."""
from django.conf import settings
from django.core import signing
from django.core.mail import send_mail
from django.urls import reverse

from .models import User

SEL = "recrutia.verification-email"
VALIDITE = 3 * 24 * 3600  # 3 jours


def creer_token(user):
    # On y glisse l'e-mail : si l'adresse change plus tard, l'ancien lien devient inutilisable.
    return signing.dumps({"u": user.pk, "e": user.email}, salt=SEL)


def lire_token(token):
    """Retourne l'utilisateur correspondant ou None (lien invalide, expiré ou périmé)."""
    try:
        data = signing.loads(token, salt=SEL, max_age=VALIDITE)
    except signing.BadSignature:  # inclut SignatureExpired
        return None
    return User.objects.filter(pk=data.get("u"), email=data.get("e")).first()


def envoyer_email_verification(user):
    lien = settings.SITE_URL.rstrip("/") + reverse("accounts:verifier_email", args=[creer_token(user)])
    send_mail(
        subject="[RecrutIA] Confirmez votre adresse e-mail",
        message=(f"Bonjour {user.get_full_name() or user.username},\n\n"
                 f"Bienvenue sur RecrutIA ! Cliquez sur ce lien pour confirmer votre adresse e-mail "
                 f"(valable 3 jours) :\n\n{lien}\n\n"
                 f"Si vous n'êtes pas à l'origine de cette inscription, ignorez simplement ce message."),
        from_email=None,
        recipient_list=[user.email],
    )
