from django import template
from django.db.models import Q
from django.utils import timezone

from entretiens.models import Entretien

register = template.Library()


@register.inclusion_tag("entretiens/_prochains.html")
def prochains_entretiens(user, limite=3):
    """Petit encart « Prochains entretiens » pour les tableaux de bord :
    {% load entretiens_tags %} puis {% prochains_entretiens user %}"""
    if not user.is_authenticated:
        return {"entretiens": []}
    qs = (Entretien.objects.filter(statut__in=Entretien.STATUTS_ACTIFS, fin__gt=timezone.now())
          .filter(Q(candidature__offre__recruteur=user) | Q(candidature__candidat=user))
          .select_related("candidature__offre__recruteur", "candidature__candidat")[:limite])
    return {"entretiens": list(qs), "user": user}
