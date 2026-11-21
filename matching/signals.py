import logging

from django.db.models.signals import post_save
from django.dispatch import receiver

from accounts.models import CandidatProfile
from candidatures.models import Candidature

from .services import matcher

logger = logging.getLogger(__name__)


@receiver(post_save, sender=Candidature)
def calculer_score_a_la_candidature(sender, instance, created, **kwargs):
    """Calcule automatiquement le score dès qu'un candidat postule."""
    if not created:
        return
    try:
        matcher.calculer_et_enregistrer(instance.candidat, instance.offre)
    except Exception:
        # Le matching est un bonus : il ne doit jamais empêcher de postuler.
        logger.exception("Échec du calcul de matching pour %s", instance)


@receiver(post_save, sender=CandidatProfile)
def recalculer_scores_apres_modification_profil(sender, instance, created, **kwargs):
    """Met à jour les scores existants quand le candidat modifie son profil ou son CV."""
    if created:
        return
    try:
        matcher.recalculer_pour_candidat(instance.user)
    except Exception:
        logger.exception("Échec du recalcul de matching pour %s", instance.user)
