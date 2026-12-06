from django.conf import settings
from django.db import models
from django.utils import timezone


class NotificationQuerySet(models.QuerySet):
    def visibles(self):
        """Notifications dont l'heure d'envoi est atteinte (les rappels futurs restent cachés)."""
        return self.filter(envoyer_a__lte=timezone.now())

    def non_lues(self):
        return self.visibles().filter(lue=False)


class Notification(models.Model):
    """
    Une notification interne (cloche du site) + e-mail optionnel.

    Le champ `envoyer_a` permet d'ENVOYER PLUS TARD : un rappel d'entretien
    créé aujourd'hui avec envoyer_a = début - 3 h n'apparaît qu'à ce moment-là.
    Aucun serveur de tâches (Celery/Redis) n'est nécessaire pour l'affichage :
    on compare simplement envoyer_a à l'heure actuelle.
    """

    class Type(models.TextChoices):
        INFO = "info", "Information"
        ENTRETIEN = "entretien", "Entretien"
        RAPPEL = "rappel", "Rappel"
        CANDIDATURE = "candidature", "Candidature"
        SOCIAL = "social", "Réseau social"
        COMPTE = "compte", "Compte"

    destinataire = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="notifications"
    )
    type = models.CharField(max_length=20, choices=Type.choices, default=Type.INFO)
    titre = models.CharField(max_length=150)
    message = models.TextField(blank=True)
    lien = models.CharField(
        max_length=255, blank=True, help_text="URL relative vers laquelle mène la notification"
    )
    cle = models.CharField(
        max_length=100, blank=True, db_index=True,
        help_text="Identifiant technique (ex : rappel:entretien:12) pour retrouver / annuler une notification",
    )
    lue = models.BooleanField(default=False)
    cree_le = models.DateTimeField(auto_now_add=True)
    envoyer_a = models.DateTimeField(default=timezone.now, db_index=True)
    par_email = models.BooleanField(default=False)
    email_envoye = models.BooleanField(default=False)

    objects = NotificationQuerySet.as_manager()

    class Meta:
        ordering = ["-envoyer_a", "-id"]
        indexes = [models.Index(fields=["destinataire", "lue", "envoyer_a"])]

    def __str__(self):
        return f"[{self.destinataire}] {self.titre}"

    @property
    def est_visible(self):
        return self.envoyer_a <= timezone.now()

    @property
    def icone(self):
        return {
            "entretien": "📅",
            "rappel": "⏰",
            "candidature": "📄",
            "social": "💬",
            "compte": "🔐",
        }.get(self.type, "🔔")
