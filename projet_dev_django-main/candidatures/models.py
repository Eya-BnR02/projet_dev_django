from django.conf import settings
from django.db import models

from offres.models import Offre


class Candidature(models.Model):
    """Le lien entre un candidat et une offre à laquelle il a postulé."""

    class Statut(models.TextChoices):
        EN_COURS = "en_cours", "En cours (questions non répondues)"
        EVALUEE = "evaluee", "Évaluée par l'IA"
        RETENUE = "retenue", "Retenue pour entretien"
        REFUSEE = "refusee", "Refusée"

    candidat = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="candidatures"
    )
    offre = models.ForeignKey(Offre, on_delete=models.CASCADE, related_name="candidatures")
    statut = models.CharField(max_length=20, choices=Statut.choices, default=Statut.EN_COURS)
    date_candidature = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ("candidat", "offre")
        ordering = ["-date_candidature"]

    def __str__(self):
        return f"{self.candidat} -> {self.offre}"

    @property
    def questions_repondues(self):
        return self.reponses.count() >= self.offre.questions.count() and self.offre.questions.exists()


class Question(models.Model):
    """
    Une question générée par le module IA pour une offre donnée.
    Les 10 questions sont générées une seule fois par offre (à la première
    candidature) puis réutilisées pour tous les candidats suivants.
    """

    offre = models.ForeignKey(Offre, on_delete=models.CASCADE, related_name="questions")
    texte = models.CharField(max_length=500)
    ordre = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["ordre"]

    def __str__(self):
        return f"Q{self.ordre} ({self.offre}) : {self.texte[:50]}"


class Reponse(models.Model):
    """La réponse d'un candidat à une question, pour une candidature donnée."""

    candidature = models.ForeignKey(Candidature, on_delete=models.CASCADE, related_name="reponses")
    question = models.ForeignKey(Question, on_delete=models.CASCADE, related_name="reponses")
    texte = models.TextField()

    class Meta:
        unique_together = ("candidature", "question")
        ordering = ["question__ordre"]

    def __str__(self):
        return f"Réponse à {self.question} ({self.candidature})"


class NoteIA(models.Model):
    """
    Résultat de l'évaluation IA d'une candidature : note globale + résumé,
    visibles uniquement par le recruteur (jamais par le candidat).
    """

    candidature = models.OneToOneField(
        Candidature, on_delete=models.CASCADE, related_name="note_ia"
    )
    note_globale = models.DecimalField(max_digits=5, decimal_places=2)
    resume = models.TextField()
    details = models.JSONField(
        default=dict, blank=True, help_text="Détail par critère (ex: {'technique': 8, 'motivation': 7})"
    )
    date_evaluation = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Note IA"
        verbose_name_plural = "Notes IA"

    def __str__(self):
        return f"Note {self.note_globale}/100 — {self.candidature}"
