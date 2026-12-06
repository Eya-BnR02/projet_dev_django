"""
Backends d'envoi de SMS. On en choisit un dans settings.py :

    SMS_BACKEND = "accounts.sms.ConsoleSMS"   # développement : le SMS s'affiche dans le terminal
    SMS_BACKEND = "accounts.sms.TwilioSMS"    # production : nécessite un compte Twilio (variables .env)
"""
import base64
import json
import logging
import urllib.parse
import urllib.request

from django.conf import settings

logger = logging.getLogger(__name__)


class SMSError(Exception):
    pass


class ConsoleSMS:
    """N'envoie rien : écrit le SMS dans le terminal (et dans les messages du site en mode DEBUG)."""

    affiche_code_en_dev = True

    def envoyer(self, telephone, message):
        print(f"\n===== SMS pour {telephone} =====\n{message}\n=================================\n")


class TwilioSMS:
    """Envoi réel via l'API REST de Twilio (aucune bibliothèque à installer)."""

    affiche_code_en_dev = False

    def envoyer(self, telephone, message):
        sid = getattr(settings, "TWILIO_ACCOUNT_SID", "")
        token = getattr(settings, "TWILIO_AUTH_TOKEN", "")
        expediteur = getattr(settings, "TWILIO_FROM", "")
        if not (sid and token and expediteur):
            raise SMSError("Twilio n'est pas configuré (TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN, TWILIO_FROM).")
        data = urllib.parse.urlencode({"To": telephone, "From": expediteur, "Body": message}).encode()
        requete = urllib.request.Request(
            f"https://api.twilio.com/2010-04-01/Accounts/{sid}/Messages.json", data=data, method="POST")
        requete.add_header("Authorization", "Basic " + base64.b64encode(f"{sid}:{token}".encode()).decode())
        try:
            with urllib.request.urlopen(requete, timeout=10) as r:
                json.load(r)
        except Exception as exc:
            logger.exception("Échec d'envoi SMS Twilio")
            raise SMSError("L'envoi du SMS a échoué. Réessayez dans un instant.") from exc
