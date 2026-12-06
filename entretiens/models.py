"""
Modèles du module « Entretiens ».

Ce module réunit deux parties de l'équipe sur UN SEUL modèle `Entretien` :
  * le calendrier intelligent (Eya) : créneau, durée, type, confirmation du candidat,
    conflits, rappels, disponibilités du recruteur ;
  * la visioconférence (Dhia) : salle WebRTC (`room_id`), début/fin réels,
    enregistrement privé.

Cycle de vie d'un entretien :

    PROPOSE ──(candidat confirme)──► CONFIRME ──(1er arrivé dans la salle)──► EN_COURS ──► TERMINE
       │                                │
       ├──(candidat refuse)──► REFUSE   └──(recruteur annule)──► ANNULE
       └──(recruteur annule / délai dépassé)──► ANNULE
"""

import os
import uuid
from datetime import timedelta

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.files.storage import FileSystemStorage
from django.db import models
from django.urls import reverse
from django.utils import timezone


class StockagePrive(FileSystemStorage):
    """FileSystemStorage dont le dossier est relu dans les réglages À CHAQUE utilisation
    (et non figé à l'import) : ainsi `override_settings(PRIVATE_MEDIA_ROOT=...)` fonctionne
    dans les tests et les enregistrements de test n'atterrissent pas dans le vrai dossier."""

    @property
    def base_location(self):
        return settings.PRIVATE_MEDIA_ROOT

    @property
    def location(self):
        return os.path.abspath(self.base_location)


def stockage_prive():
    """
    Stockage PRIVÉ pour les enregistrements : hors de MEDIA_ROOT, donc jamais
    accessible par une URL publique (/media/...). Seule la vue protégée
    `enregistrement_voir` peut servir le fichier (réservée au recruteur).

    (Fonction « callable » pour que la migration ne contienne pas un chemin
    absolu propre à une machine.)
    """
    return StockagePrive()


def chemin_enregistrement(instance, filename):
    """Nom du fichier sur le disque : enregistrements/entretien_<id>.webm"""
    extension = os.path.splitext(filename)[1].lower() or ".webm"
    return f"enregistrements/entretien_{instance.pk}{extension}"


class Disponibilite(models.Model):
    """Une plage horaire HEBDOMADAIRE pendant laquelle le recruteur accepte des entretiens
    (ex : tous les mardis de 09:00 à 12:00)."""

    class Jour(models.IntegerChoices):
        LUNDI = 0, "Lundi"
        MARDI = 1, "Mardi"
        MERCREDI = 2, "Mercredi"
        JEUDI = 3, "Jeudi"
        VENDREDI = 4, "Vendredi"
        SAMEDI = 5, "Samedi"
        DIMANCHE = 6, "Dimanche"

    recruteur = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="disponibilites"
    )
    jour_semaine = models.PositiveSmallIntegerField("Jour", choices=Jour.choices)
    heure_debut = models.TimeField("De")
    heure_fin = models.TimeField("À")

    class Meta:
        ordering = ["jour_semaine", "heure_debut"]

    def __str__(self):
        return f"{self.get_jour_semaine_display()} {self.heure_debut:%H:%M}-{self.heure_fin:%H:%M}"

    def clean(self):
        if self.heure_debut and self.heure_fin and self.heure_fin <= self.heure_debut:
            raise ValidationError("L'heure de fin doit être après l'heure de début.")
        if self.recruteur_id and self.heure_debut and self.heure_fin:
            chevauche = Disponibilite.objects.filter(
                recruteur_id=self.recruteur_id, jour_semaine=self.jour_semaine,
                heure_debut__lt=self.heure_fin, heure_fin__gt=self.heure_debut,
            ).exclude(pk=self.pk)
            if chevauche.exists():
                raise ValidationError("Cette plage chevauche une disponibilité existante ce jour-là.")


class Entretien(models.Model):
    """Un entretien entre le recruteur d'une offre et un candidat (visio, sur place ou téléphone)."""

    class Type(models.TextChoices):
        VISIO = "visio", "Visioconférence"
        PRESENTIEL = "presentiel", "Sur place"
        TELEPHONE = "telephone", "Téléphone"

    class Statut(models.TextChoices):
        PROPOSE = "propose", "En attente de confirmation"
        CONFIRME = "confirme", "Confirmé"
        EN_COURS = "en_cours", "En cours"
        TERMINE = "termine", "Terminé"
        REFUSE = "refuse", "Décliné par le candidat"
        ANNULE = "annule", "Annulé"

    # Les entretiens qui « occupent » un créneau dans l'agenda.
    STATUTS_ACTIFS = (Statut.PROPOSE, Statut.CONFIRME, Statut.EN_COURS)
    # Ouverture de la salle avant l'heure prévue quand VISIO_FENETRE_STRICTE = True.
    OUVERTURE_AVANT = timedelta(minutes=15)
    TOLERANCE_APRES = timedelta(minutes=30)

    candidature = models.ForeignKey(
        "candidatures.Candidature", on_delete=models.CASCADE, related_name="entretiens"
    )

    # --- Planification (calendrier) ---
    debut = models.DateTimeField("Début prévu")
    duree_minutes = models.PositiveSmallIntegerField("Durée (minutes)", default=30)
    fin = models.DateTimeField(editable=False)
    type = models.CharField(max_length=12, choices=Type.choices, default=Type.VISIO)
    lieu = models.CharField(
        "Lieu / numéro", max_length=255, blank=True,
        help_text="Adresse pour un entretien sur place, numéro pour un entretien téléphonique.",
    )
    notes = models.TextField("Message au candidat", blank=True)
    statut = models.CharField(max_length=20, choices=Statut.choices, default=Statut.PROPOSE)
    motif = models.TextField("Motif (refus / annulation)", blank=True)

    # --- Visioconférence ---
    # Identifiant public de la « salle » : un UUID impossible à deviner
    # (on évite d'exposer l'id numérique dans l'URL).
    room_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    date_debut = models.DateTimeField("Début réel", null=True, blank=True)
    date_fin = models.DateTimeField("Fin réelle", null=True, blank=True)
    enregistrement = models.FileField(
        upload_to=chemin_enregistrement,
        storage=stockage_prive,
        blank=True,
        null=True,
    )

    date_creation = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["debut"]
        verbose_name = "Entretien"
        verbose_name_plural = "Entretiens"

    def __str__(self):
        return f"Entretien {self.candidature} — {timezone.localtime(self.debut):%d/%m/%Y %H:%M}"

    def save(self, *args, **kwargs):
        self.fin = self.debut + timedelta(minutes=self.duree_minutes)
        super().save(*args, **kwargs)

    # Ancien nom du champ (module de Dhia) : conservé pour ne pas casser son code.
    @property
    def date_prevue(self):
        return self.debut

    @date_prevue.setter
    def date_prevue(self, valeur):
        self.debut = valeur

    # --- Les deux participants, déduits de la candidature (pas de duplication en base) ---
    @property
    def recruteur(self):
        return self.candidature.offre.recruteur

    @property
    def candidat(self):
        return self.candidature.candidat

    def peut_acceder(self, user):
        """Seuls le recruteur de l'offre et le candidat concerné ont accès."""
        return user.is_authenticated and user.pk in (self.recruteur.pk, self.candidat.pk)

    def get_absolute_url(self):
        return reverse("entretiens:detail", args=[self.pk])

    @property
    def est_actif(self):
        return self.statut in self.STATUTS_ACTIFS

    @property
    def est_a_venir(self):
        return self.est_actif and self.fin > timezone.now()

    @property
    def est_modifiable(self):
        """Le recruteur peut reprogrammer/annuler, le candidat peut répondre : pas une fois commencé."""
        return self.statut in (self.Statut.PROPOSE, self.Statut.CONFIRME) and self.fin > timezone.now()

    @property
    def heure_rappel(self):
        return self.debut - timedelta(hours=3)

    @property
    def duree(self):
        """Durée RÉELLE de l'entretien (timedelta) une fois terminé."""
        if self.date_debut and self.date_fin:
            return self.date_fin - self.date_debut
        return None

    # --- Salle de visioconférence ---
    @property
    def lien_visio(self):
        """Lien ABSOLU de la salle (pour l'e-mail / le fichier .ics)."""
        return settings.SITE_URL.rstrip("/") + reverse("entretiens:salle", args=[self.room_id])

    @property
    def raison_salle_fermee(self):
        """Texte expliquant pourquoi la salle n'est pas utilisable ; chaîne vide si elle l'est."""
        if self.type != self.Type.VISIO:
            return "Cet entretien n'a pas lieu en visioconférence."
        if self.statut == self.Statut.PROPOSE:
            return "Le candidat doit d'abord confirmer l'entretien."
        if self.statut == self.Statut.TERMINE:
            return "Cet entretien est terminé."
        if self.statut in (self.Statut.REFUSE, self.Statut.ANNULE):
            return "Cet entretien n'a plus lieu."
        if getattr(settings, "VISIO_FENETRE_STRICTE", False):
            maintenant = timezone.now()
            if maintenant < self.debut - self.OUVERTURE_AVANT:
                heure = timezone.localtime(self.debut)
                return f"La salle ouvre 15 minutes avant le début ({heure:%d/%m à %H:%M})."
            if maintenant > self.fin + self.TOLERANCE_APRES:
                return "Le créneau de cet entretien est dépassé."
        return ""

    @property
    def peut_rejoindre(self):
        return not self.raison_salle_fermee

    def peut_entrer_dans_la_salle(self, user):
        """Participant de CET entretien ET salle ouverte (utilisé par la vue et par le WebSocket)."""
        return self.peut_acceder(user) and self.peut_rejoindre
