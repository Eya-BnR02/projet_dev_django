from django.db.models.signals import post_save
from django.dispatch import receiver

from .models import CandidatProfile, RecruteurProfile, User


@receiver(post_save, sender=User)
def preparer_compte(sender, instance, created, **kwargs):
    """
    À la création de TOUT compte (inscription, admin Django, createsuperuser, shell) :
      - un superuser devient « admin » avec e-mail considéré vérifié ;
      - un candidat / recruteur reçoit automatiquement son profil (plus d'erreur
        « User has no candidat_profile » pour les comptes créés depuis /admin).
    """
    if not created:
        return
    if instance.is_superuser and instance.user_type != User.UserType.ADMIN:
        User.objects.filter(pk=instance.pk).update(user_type=User.UserType.ADMIN, email_verifie=True)
        instance.user_type, instance.email_verifie = User.UserType.ADMIN, True
    if instance.user_type == User.UserType.CANDIDAT:
        CandidatProfile.objects.get_or_create(user=instance)
    elif instance.user_type == User.UserType.RECRUTEUR:
        RecruteurProfile.objects.get_or_create(user=instance, defaults={"entreprise": f"Entreprise de {instance.username}"})
