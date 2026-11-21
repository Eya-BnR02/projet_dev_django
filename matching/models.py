from django.conf import settings
from django.db import models


class MatchScore(models.Model):
    """
    Score de correspondance (0-100) entre le profil/CV d'un candidat et une offre.

    Il est calculé pour un couple (candidat, offre), indépendamment de
    l'existence d'une candidature : cela permet aussi de recommander des offres
    à un candidat qui n'a pas encore postulé.
    """

    candidat = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="match_scores"
    )
    offre = models.ForeignKey(
        "offres.Offre", on_delete=models.CASCADE, related_name="match_scores"
    )
    score = models.DecimalField(
        max_digits=5, decimal_places=2, help_text="Score global sur 100"
    )
    score_semantique = models.DecimalField(
        max_digits=5, decimal_places=2, help_text="Similarité de texte CV / offre, sur 100"
    )
    score_competences = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        null=True,
        blank=True,
        help_text="Part des compétences requises retrouvées, sur 100 (vide si l'offre n'en liste aucune)",
    )
    details = models.JSONField(
        default=dict,
        blank=True,
        help_text="Compétences trouvées / manquantes, source du texte, méthode utilisée",
    )
    date_calcul = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ("candidat", "offre")
        ordering = ["-score"]
        verbose_name = "Score de matching"
        verbose_name_plural = "Scores de matching"

    def __str__(self):
        return f"{self.candidat} ↔ {self.offre} : {self.score}/100"

    @property
    def competences_trouvees(self):
        return self.details.get("competences_trouvees", [])

    @property
    def competences_manquantes(self):
        return self.details.get("competences_manquantes", [])
