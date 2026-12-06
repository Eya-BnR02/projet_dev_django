"""Numéros de téléphone : normalisation, génération / vérification des codes SMS."""
import re
import secrets
from datetime import timedelta

from django.conf import settings
from django.utils import timezone
from django.utils.crypto import constant_time_compare, salted_hmac
from django.utils.module_loading import import_string

from .models import CodeTelephone

DUREE_CODE = timedelta(minutes=10)
DELAI_RENVOI = timedelta(seconds=60)
MAX_ENVOIS_PAR_HEURE = 5
MAX_TENTATIVES = 5


class CodeError(Exception):
    """Erreur affichable à l'utilisateur (message en français)."""


def normaliser_telephone(valeur, indicatif="+216"):
    """
    Retourne le numéro au format international (+21620123456) ou lève ValueError.
      "20 123 456"  -> +21620123456   (8 chiffres = numéro tunisien)
      "0021620123456" -> +21620123456
      "+33 6 12 34 56 78" -> +33612345678 (autres pays acceptés)
    """
    v = re.sub(r"[\s.\-()]", "", valeur or "")
    if v.startswith("00"):
        v = "+" + v[2:]
    if v and not v.startswith("+"):
        if len(v) == 8:
            v = indicatif + v
        elif v.startswith(indicatif.lstrip("+")) and len(v) == len(indicatif) - 1 + 8:
            v = "+" + v
    if not re.fullmatch(r"\+[1-9]\d{7,14}", v):
        raise ValueError("Numéro invalide. Exemple : +216 20 123 456 (ou 20 123 456 pour la Tunisie).")
    if v.startswith("+216") and not re.fullmatch(r"\+216[234579]\d{7}", v):
        raise ValueError("Numéro tunisien invalide : 8 chiffres commençant par 2, 3, 4, 5, 7 ou 9.")
    return v


def _hacher(code, user_id, telephone):
    return salted_hmac("recrutia.code-tel", f"{user_id}:{telephone}:{code}").hexdigest()


def creer_code(user, telephone):
    """Génère un code, l'enregistre haché et retourne le code EN CLAIR (à envoyer par SMS)."""
    maintenant = timezone.now()
    recents = CodeTelephone.objects.filter(user=user, cree_le__gte=maintenant - timedelta(hours=1))
    if recents.count() >= MAX_ENVOIS_PAR_HEURE:
        raise CodeError("Trop de codes demandés. Réessayez dans une heure.")
    dernier = recents.first()
    if dernier and maintenant - dernier.cree_le < DELAI_RENVOI:
        reste = int((DELAI_RENVOI - (maintenant - dernier.cree_le)).total_seconds()) + 1
        raise CodeError(f"Patientez {reste} s avant de redemander un code.")
    CodeTelephone.objects.filter(user=user, utilise=False).update(utilise=True)  # invalide les anciens
    code = f"{secrets.randbelow(10**6):06d}"
    CodeTelephone.objects.create(
        user=user, telephone=telephone, code_hash=_hacher(code, user.pk, telephone),
        expire_le=maintenant + DUREE_CODE,
    )
    return code


def code_en_attente(user):
    return CodeTelephone.objects.filter(user=user, utilise=False, expire_le__gt=timezone.now()).first()


def verifier_code(user, code):
    """Valide le code saisi. Succès : marque le téléphone comme vérifié. Sinon lève CodeError."""
    from .models import User  # évite un import circulaire au chargement

    attente = code_en_attente(user)
    if not attente:
        raise CodeError("Aucun code valide. Demandez-en un nouveau.")
    if attente.tentatives >= MAX_TENTATIVES:
        attente.utilise = True
        attente.save(update_fields=["utilise"])
        raise CodeError("Trop d'essais. Demandez un nouveau code.")
    attente.tentatives += 1
    attente.save(update_fields=["tentatives"])
    code = (code or "").strip()
    if not constant_time_compare(attente.code_hash, _hacher(code, user.pk, attente.telephone)):
        restants = MAX_TENTATIVES - attente.tentatives
        raise CodeError(f"Code incorrect. Il vous reste {restants} essai(s).")
    if User.objects.filter(telephone=attente.telephone, telephone_verifie=True).exclude(pk=user.pk).exists():
        raise CodeError("Ce numéro est déjà vérifié sur un autre compte.")
    attente.utilise = True
    attente.save(update_fields=["utilise"])
    user.telephone = attente.telephone
    user.telephone_verifie = True
    user.save(update_fields=["telephone", "telephone_verifie"])


def envoyer_sms(telephone, message):
    """Envoie un SMS via le backend configuré (settings.SMS_BACKEND). Retourne le backend utilisé."""
    backend = import_string(getattr(settings, "SMS_BACKEND", "accounts.sms.ConsoleSMS"))()
    backend.envoyer(telephone, message)
    return backend
