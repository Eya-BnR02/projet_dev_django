from django.db.models.signals import post_delete, post_save
from django.dispatch import receiver

from offres.models import Offre

from . import services
from .models import Publication


@receiver(post_save, sender=Offre)
def publier_nouvelle_offre(sender, instance, created, **kwargs):
    """Quand un recruteur publie une offre, elle apparaît dans le fil et ses abonnés sont prévenus."""
    if created and instance.statut == Offre.Statut.OUVERTE:
        services.publier_offre(instance)


@receiver(post_delete, sender=Publication)
def supprimer_image(sender, instance, **kwargs):
    """Ne laisse pas d'image orpheline sur le disque (suppression directe ou en cascade)."""
    if instance.image:
        instance.image.delete(save=False)
