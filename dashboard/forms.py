from django import forms
from django.contrib.auth.forms import UserCreationForm
from django.contrib.auth.password_validation import validate_password

from accounts.forms import BootstrapFormMixin
from accounts.models import CandidatProfile, RecruteurProfile, User
from candidatures.models import Candidature
from offres.models import Offre

# Candidat / Recruteur / Administrateur. (« admin » a été ajouté au modèle User par le module comptes.)
TYPES_UTILISATEUR = list(User.UserType.choices)
TYPES_SANS_ADMIN = [c for c in TYPES_UTILISATEUR if c[0] != User.UserType.ADMIN]


class DashboardFormMixin(BootstrapFormMixin):
    """Style Bootstrap, y compris pour les cases à cocher."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for champ in self.fields.values():
            if isinstance(champ.widget, forms.CheckboxInput):
                champ.widget.attrs["class"] = "form-check-input"


def harmoniser_type_admin(user, acteur):
    """Garde `user_type` et `is_staff` cohérents (un administrateur = type « admin » + accès staff)."""
    if user.user_type == User.UserType.ADMIN:
        user.is_staff = True
    elif not user.user_type:                       # type laissé vide
        user.user_type = User.UserType.ADMIN if user.is_staff else User.UserType.CANDIDAT


def restreindre_types(form, acteur):
    """Seul un super-utilisateur peut créer / promouvoir un administrateur."""
    if acteur is not None and not acteur.is_superuser:
        if form.instance.pk and form.instance.user_type == User.UserType.ADMIN:
            form.fields["user_type"].disabled = True       # on ne rétrograde pas un admin
        else:
            form.fields["user_type"].choices = TYPES_SANS_ADMIN


def assurer_profil(user):
    """Crée le profil lié au type du compte s'il n'existe pas encore."""
    if user.user_type == User.UserType.CANDIDAT:
        CandidatProfile.objects.get_or_create(user=user)
    elif user.user_type == User.UserType.RECRUTEUR:
        RecruteurProfile.objects.get_or_create(
            user=user, defaults={"entreprise": f"Entreprise de {user.username}"}
        )


class UtilisateurCreationForm(DashboardFormMixin, UserCreationForm):
    user_type = forms.ChoiceField(label="Type de profil", choices=TYPES_UTILISATEUR, required=False)

    class Meta:
        model = User
        fields = [
            "username", "first_name", "last_name", "email",
            "user_type", "is_active", "is_staff", "password1", "password2",
        ]

    def __init__(self, *args, acteur=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["is_active"].initial = True
        if acteur is not None and not acteur.is_superuser:
            self.fields["is_staff"].disabled = True  # seul un superuser crée des admins
        restreindre_types(self, acteur)
        self.acteur = acteur

    def save(self, commit=True):
        user = super().save(commit=False)
        harmoniser_type_admin(user, self.acteur)
        if commit:
            user.save()
            assurer_profil(user)
        return user


class UtilisateurModificationForm(DashboardFormMixin, forms.ModelForm):
    user_type = forms.ChoiceField(label="Type de profil", choices=TYPES_UTILISATEUR, required=False)
    nouveau_mot_de_passe = forms.CharField(
        label="Nouveau mot de passe",
        required=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
        help_text="Laisser vide pour conserver le mot de passe actuel.",
    )

    class Meta:
        model = User
        fields = ["username", "first_name", "last_name", "email", "user_type", "is_active", "is_staff"]

    def __init__(self, *args, acteur=None, **kwargs):
        super().__init__(*args, **kwargs)
        if acteur is not None:
            if acteur.pk == self.instance.pk:
                # Évite de se retirer ses propres droits ou de désactiver son compte.
                self.fields["is_active"].disabled = True
                self.fields["is_staff"].disabled = True
            elif not acteur.is_superuser:
                self.fields["is_staff"].disabled = True
        restreindre_types(self, acteur)
        self.acteur = acteur

    def clean_nouveau_mot_de_passe(self):
        mot_de_passe = self.cleaned_data.get("nouveau_mot_de_passe")
        if mot_de_passe:
            validate_password(mot_de_passe, self.instance)
        return mot_de_passe

    def save(self, commit=True):
        user = super().save(commit=False)
        if self.cleaned_data.get("nouveau_mot_de_passe"):
            user.set_password(self.cleaned_data["nouveau_mot_de_passe"])
        harmoniser_type_admin(user, self.acteur)
        if commit:
            user.save()
            assurer_profil(user)
        return user


class OffreForm(DashboardFormMixin, forms.ModelForm):
    class Meta:
        model = Offre
        fields = [
            "recruteur", "titre", "description", "competences_requises",
            "type_contrat", "localisation", "statut",
        ]
        widgets = {"description": forms.Textarea(attrs={"rows": 5})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["recruteur"].queryset = User.objects.filter(
            user_type=User.UserType.RECRUTEUR
        ).order_by("username")
        self.fields["recruteur"].label_from_instance = (
            lambda u: f"{u.get_full_name() or u.username} ({u.username})"
        )


class CandidatureStatutForm(DashboardFormMixin, forms.ModelForm):
    class Meta:
        model = Candidature
        fields = ["statut"]
