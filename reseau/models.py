"""
Modèles du réseau social (partie de Sharaf).

  Publication  : un message (texte + image optionnelle) ; peut identifier (« taguer ») des amis ;
                 peut être la publication automatique d'une offre d'emploi.
  Like         : « j'aime » d'un membre sur une publication (un seul par membre).
  Commentaire  : réponse à une publication ; peut mentionner des amis avec @identifiant.
  Amitie       : relation d'amitié à DEUX sens (demande -> acceptation).
  SuiviEntreprise : abonnement d'un membre à une entreprise (profil recruteur), à UN sens.

Tous les modèles sont rattachés à `settings.AUTH_USER_MODEL` ; les profils « candidat » /
« recruteur » restent ceux de l'app `accounts` (rien n'est dupliqué).
"""

import os
import uuid

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import FileExtensionValidator, MaxLengthValidator
from django.db import models
from django.urls import reverse

TAILLE_MAX_IMAGE = 5 * 1024 * 1024  # 5 Mo
EXTENSIONS_IMAGE = ["jpg", "jpeg", "png", "gif", "webp"]


def chemin_image(instance, filename):
    """Nom de fichier ALÉATOIRE : on ne garde ni le nom d'origine ni rien de deviné."""
    extension = os.path.splitext(filename)[1].lower() or ".jpg"
    return f"reseau/publications/{uuid.uuid4().hex}{extension}"


def valider_taille_image(fichier):
    if fichier and fichier.size > TAILLE_MAX_IMAGE:
        raise ValidationError("L'image est trop lourde (5 Mo maximum).")


class Publication(models.Model):
    auteur = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="publications"
    )
    contenu = models.TextField("Texte", blank=True, max_length=2000, validators=[MaxLengthValidator(2000)])
    image = models.ImageField(
        upload_to=chemin_image, blank=True,
        validators=[FileExtensionValidator(EXTENSIONS_IMAGE), valider_taille_image],
    )
    # Renseigné pour la publication automatique d'une offre (voir signals.py).
    offre = models.ForeignKey(
        "offres.Offre", null=True, blank=True, on_delete=models.CASCADE, related_name="publications"
    )
    identifies = models.ManyToManyField(
        settings.AUTH_USER_MODEL, blank=True, related_name="publications_identifie",
        verbose_name="Amis identifiés",
    )
    cree_le = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-cree_le", "-id"]
        verbose_name = "Publication"
        verbose_name_plural = "Publications"

    def __str__(self):
        return f"Publication de {self.auteur} — {(self.contenu or 'image / offre')[:40]}"

    def get_absolute_url(self):
        return reverse("reseau:detail", args=[self.pk])

    def clean(self):
        if not (self.contenu.strip() or self.image or self.offre_id):
            raise ValidationError("Une publication doit contenir du texte, une image ou une offre.")


class Like(models.Model):
    publication = models.ForeignKey(Publication, on_delete=models.CASCADE, related_name="likes")
    utilisateur = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="likes_reseau"
    )
    cree_le = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["publication", "utilisateur"], name="reseau_like_unique"),
        ]

    def __str__(self):
        return f"{self.utilisateur} aime #{self.publication_id}"


class Commentaire(models.Model):
    publication = models.ForeignKey(Publication, on_delete=models.CASCADE, related_name="commentaires")
    auteur = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="commentaires_reseau"
    )
    contenu = models.TextField(max_length=1000, validators=[MaxLengthValidator(1000)])
    identifies = models.ManyToManyField(
        settings.AUTH_USER_MODEL, blank=True, related_name="commentaires_identifie"
    )
    cree_le = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["cree_le", "id"]

    def __str__(self):
        return f"Commentaire de {self.auteur} sur #{self.publication_id}"


class Amitie(models.Model):
    """Une demande d'ami (EN_ATTENTE) qui devient une amitié (ACCEPTEE) quand le destinataire accepte."""

    class Statut(models.TextChoices):
        EN_ATTENTE = "en_attente", "En attente"
        ACCEPTEE = "acceptee", "Acceptée"

    demandeur = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="demandes_envoyees"
    )
    destinataire = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="demandes_recues"
    )
    statut = models.CharField(max_length=12, choices=Statut.choices, default=Statut.EN_ATTENTE)
    cree_le = models.DateTimeField(auto_now_add=True)
    repondu_le = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["demandeur", "destinataire"], name="reseau_amitie_unique"),
        ]

    def __str__(self):
        return f"{self.demandeur} → {self.destinataire} ({self.get_statut_display()})"

    def save(self, *args, **kwargs):
        # (pas de CheckConstraint : son argument s'appelle `check` en Django 5.0 et `condition` en 5.1+)
        if self.demandeur_id == self.destinataire_id:
            raise ValueError("On ne peut pas devenir son propre ami.")
        super().save(*args, **kwargs)

    def autre(self, user):
        """L'autre personne de la relation, vue depuis `user`."""
        return self.destinataire if self.demandeur_id == user.pk else self.demandeur


class SuiviEntreprise(models.Model):
    """Un membre suit une entreprise (= le profil recruteur) : il voit ses publications dans son fil."""

    abonne = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="entreprises_suivies"
    )
    entreprise = models.ForeignKey(
        "accounts.RecruteurProfile", on_delete=models.CASCADE, related_name="abonnes"
    )
    cree_le = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["abonne", "entreprise"], name="reseau_suivi_unique"),
        ]

    def __str__(self):
        return f"{self.abonne} suit {self.entreprise}"
