from django.conf import settings
from django.db import models
from django.urls import reverse


class Offre(models.Model):
    """Une offre d'emploi publiée par un recruteur."""

    class TypeContrat(models.TextChoices):
        CDI = "CDI", "CDI"
        CDD = "CDD", "CDD"
        STAGE = "STAGE", "Stage"
        ALTERNANCE = "ALTERNANCE", "Alternance"
        FREELANCE = "FREELANCE", "Freelance"

    class Statut(models.TextChoices):
        OUVERTE = "ouverte", "Ouverte"
        FERMEE = "fermee", "Fermée"

    recruteur = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="offres"
    )
    titre = models.CharField(max_length=255)
    description = models.TextField()
    competences_requises = models.TextField(
        help_text="Compétences séparées par des virgules (ex : Python, Django, SQL)"
    )
    type_contrat = models.CharField(max_length=20, choices=TypeContrat.choices)
    localisation = models.CharField(max_length=255, blank=True)
    statut = models.CharField(max_length=20, choices=Statut.choices, default=Statut.OUVERTE)
    date_publication = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-date_publication"]

    def __str__(self):
        return self.titre

    def get_absolute_url(self):
        return reverse("offres:detail", args=[self.pk])

    @property
    def liste_competences(self):
        return [c.strip() for c in self.competences_requises.split(",") if c.strip()]

    def a_postule(self, user):
        if not user.is_authenticated:
            return False
        return self.candidatures.filter(candidat=user).exists()
