from django.contrib.auth.models import AbstractUser
from django.db import models


class User(AbstractUser):
    """
    Utilisateur personnalisé : chaque compte est soit un Candidat, soit un Recruteur.
    Le type est fixé à l'inscription et conditionne tout le reste de l'application
    (menus, tableaux de bord, permissions sur les vues).
    """

    class UserType(models.TextChoices):
        CANDIDAT = "candidat", "Candidat"
        RECRUTEUR = "recruteur", "Recruteur"

    user_type = models.CharField(
        max_length=20,
        choices=UserType.choices,
        verbose_name="Type de profil",
    )

    @property
    def is_candidat(self) -> bool:
        return self.user_type == self.UserType.CANDIDAT

    @property
    def is_recruteur(self) -> bool:
        return self.user_type == self.UserType.RECRUTEUR

    def __str__(self):
        return self.get_full_name() or self.username


class CandidatProfile(models.Model):
    """Informations complémentaires propres à un candidat."""

    user = models.OneToOneField(
        User, on_delete=models.CASCADE, related_name="candidat_profile"
    )
    telephone = models.CharField(max_length=30, blank=True)
    bio = models.TextField(blank=True, help_text="Courte présentation du candidat")
    competences = models.TextField(
        blank=True, help_text="Compétences séparées par des virgules (ex : Python, Django, SQL)"
    )
    formation = models.CharField(max_length=255, blank=True)
    cv = models.FileField(upload_to="cv/", blank=True, null=True, verbose_name="CV (PDF)")

    class Meta:
        verbose_name = "Profil candidat"
        verbose_name_plural = "Profils candidats"

    def __str__(self):
        return f"Profil candidat — {self.user}"

    @property
    def liste_competences(self):
        return [c.strip() for c in self.competences.split(",") if c.strip()]


class RecruteurProfile(models.Model):
    """Informations complémentaires propres à un recruteur (son entreprise)."""

    user = models.OneToOneField(
        User, on_delete=models.CASCADE, related_name="recruteur_profile"
    )
    entreprise = models.CharField(max_length=255)
    secteur = models.CharField(max_length=255, blank=True)
    description = models.TextField(blank=True)
    site_web = models.URLField(blank=True)

    class Meta:
        verbose_name = "Profil recruteur"
        verbose_name_plural = "Profils recruteurs"

    def __str__(self):
        return f"{self.entreprise} ({self.user})"
