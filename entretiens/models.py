"""
Modèle de l'entretien vidéo (classe « Entretien » du diagramme de classes).
Model of the video interview (the « Entretien » class of the UML diagram).
"""

import os
import uuid

from django.conf import settings
from django.core.files.storage import FileSystemStorage
from django.db import models

from candidatures.models import Candidature


def stockage_prive():
    """
    Stockage PRIVÉ pour les enregistrements : hors de MEDIA_ROOT, donc jamais
    accessible par une URL publique (/media/...). Seule la vue protégée
    `enregistrement_voir` peut servir le fichier (réservée au recruteur).

    Private storage for recordings: outside MEDIA_ROOT, so no public URL exists.
    (Fonction « callable » pour que la migration ne contienne pas un chemin
    absolu propre à ta machine / callable so the migration holds no absolute path.)
    """
    return FileSystemStorage(location=settings.PRIVATE_MEDIA_ROOT)


def chemin_enregistrement(instance, filename):
    """Nom du fichier sur le disque : enregistrements/entretien_<id>.webm"""
    extension = os.path.splitext(filename)[1].lower() or ".webm"
    return f"enregistrements/entretien_{instance.pk}{extension}"


class Entretien(models.Model):
    """Un entretien vidéo entre le recruteur d'une offre et un candidat."""

    class Statut(models.TextChoices):
        PLANIFIE = "planifie", "Planifié"
        EN_COURS = "en_cours", "En cours"
        TERMINE = "termine", "Terminé"

    candidature = models.ForeignKey(
        Candidature, on_delete=models.CASCADE, related_name="entretiens"
    )
    # Identifiant public de la « salle » : un UUID impossible à deviner
    # (on évite d'exposer l'id numérique dans l'URL).
    # Public room id: an unguessable UUID (we avoid exposing the numeric id).
    room_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    date_prevue = models.DateTimeField(verbose_name="Date et heure prévues")
    statut = models.CharField(
        max_length=20, choices=Statut.choices, default=Statut.PLANIFIE
    )
    date_debut = models.DateTimeField(null=True, blank=True)
    date_fin = models.DateTimeField(null=True, blank=True)
    enregistrement = models.FileField(
        upload_to=chemin_enregistrement,
        storage=stockage_prive,
        blank=True,
        null=True,
    )
    date_creation = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-date_prevue"]
        verbose_name = "Entretien"
        verbose_name_plural = "Entretiens"

    def __str__(self):
        return f"Entretien {self.candidature} ({self.date_prevue:%d/%m/%Y %H:%M})"

    @property
    def recruteur(self):
        return self.candidature.offre.recruteur

    @property
    def candidat(self):
        return self.candidature.candidat

    def peut_acceder(self, user):
        """Seuls le recruteur de l'offre et le candidat concerné ont accès."""
        return user.is_authenticated and user.pk in (self.recruteur.pk, self.candidat.pk)

    @property
    def duree(self):
        if self.date_debut and self.date_fin:
            return self.date_fin - self.date_debut
        return None
