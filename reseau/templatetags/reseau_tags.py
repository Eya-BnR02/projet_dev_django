import re

from django import template
from django.urls import reverse
from django.utils import timezone
from django.utils.html import escape, format_html
from django.utils.safestring import mark_safe
from django.utils.timesince import timesince

from ..services import MENTION_RE

register = template.Library()


@register.filter
def initiales(user):
    """« EB » pour Eya Ben Rebah ; les deux premières lettres de l'identifiant à défaut de nom."""
    lettres = f"{(user.first_name or '')[:1]}{(user.last_name or '')[:1]}".upper()
    return lettres or (user.username or "?")[:2].upper()


@register.filter
def nom_membre(user):
    return user.get_full_name() or user.username


@register.filter
def depuis(date):
    """« à l'instant », « il y a 3 heures »…"""
    if (timezone.now() - date).total_seconds() < 60:
        return "à l'instant"
    return f"il y a {timesince(date).split(',')[0].replace(chr(160), ' ')}"


@register.filter
def avec_mentions(commentaire):
    """
    Texte d'un commentaire en HTML SÛR : tout est d'abord échappé (aucune balise ne passe), puis seuls
    les @identifiants des amis réellement identifiés deviennent des liens vers leur profil.
    """
    identifies = {u.username.lower(): u.username for u in commentaire.identifies.all()}
    texte = str(escape(commentaire.contenu))

    def lien(m):
        nom = identifies.get(m.group(1).lower())
        if not nom:
            return m.group(0)
        return str(format_html(
            '<a class="rs-mention" href="{}">@{}</a>', reverse("reseau:profil", args=[nom]), m.group(1)
        ))

    return mark_safe(MENTION_RE.sub(lien, texte).replace("\n", "<br>"))
