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
        ADMIN = "admin", "Administrateur"

    user_type = models.CharField(
        max_length=20,
        choices=UserType.choices,
        verbose_name="Type de profil",
    )

    # --- Vérifications de compte ---
    email_verifie = models.BooleanField("E-mail vérifié", default=False)
    telephone = models.CharField(
        "Téléphone", max_length=20, blank=True,
        help_text="Format international, ex : +21620123456",
    )
    telephone_verifie = models.BooleanField("Téléphone vérifié", default=False)

    @property
    def is_candidat(self) -> bool:
        return self.user_type == self.UserType.CANDIDAT

    @property
    def is_recruteur(self) -> bool:
        return self.user_type == self.UserType.RECRUTEUR

    @property
    def is_admin(self) -> bool:
        return self.is_superuser or self.is_staff or self.user_type == self.UserType.ADMIN

    def __str__(self):
        return self.get_full_name() or self.username


class CodeTelephone(models.Model):
    """Code à 6 chiffres envoyé par SMS pour vérifier un numéro (stocké HACHÉ, jamais en clair)."""

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="codes_telephone")
    telephone = models.CharField(max_length=20)
    code_hash = models.CharField(max_length=64)
    cree_le = models.DateTimeField(auto_now_add=True)
    expire_le = models.DateTimeField()
    tentatives = models.PositiveSmallIntegerField(default=0)
    utilise = models.BooleanField(default=False)

    class Meta:
        ordering = ["-cree_le"]

    def __str__(self):
        return f"Code pour {self.user} ({self.telephone})"


class ProfilManager(models.Manager):
    """
    Les profils sont créés AUTOMATIQUEMENT à la création du compte (voir accounts/signals.py).

    Pour que le code de toute l'équipe continue de fonctionner (ex : un test qui fait
    `CandidatProfile.objects.create(user=u, bio="...")` juste après `create_user`),
    `create()` ne plante pas sur la contrainte « un seul profil par utilisateur » :
    si le profil existe déjà, il est simplement mis à jour avec les valeurs fournies.
    """

    def create(self, **kwargs):
        user_id = kwargs.get("user_id") or getattr(kwargs.get("user"), "pk", None)
        if user_id:
            existant = self.filter(user_id=user_id).first()
            if existant:
                for champ, valeur in kwargs.items():
                    setattr(existant, champ, valeur)
                existant.save()
                return existant
        return super().create(**kwargs)


class CandidatProfile(models.Model):
    """Informations complémentaires propres à un candidat."""

    objects = ProfilManager()

    user = models.OneToOneField(
        User, on_delete=models.CASCADE, related_name="candidat_profile"
    )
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

    @property
    def telephone(self):
        """Le numéro vit maintenant sur User (il est vérifié par SMS) ; cette propriété garde
        les anciens templates ({{ profil.telephone }}) fonctionnels."""
        return self.user.telephone


class RecruteurProfile(models.Model):
    """Informations complémentaires propres à un recruteur (son entreprise)."""

    objects = ProfilManager()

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
