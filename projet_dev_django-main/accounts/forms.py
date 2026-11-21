from django import forms
from django.contrib.auth.forms import AuthenticationForm, UserCreationForm

from .models import CandidatProfile, RecruteurProfile, User


class BootstrapFormMixin:
    """Ajoute automatiquement la classe Bootstrap `form-control` à chaque champ
    (sauf les boutons radio/checkbox, stylés différemment)."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for name, field in self.fields.items():
            if isinstance(field.widget, (forms.RadioSelect, forms.CheckboxInput)):
                continue
            existing = field.widget.attrs.get("class", "")
            field.widget.attrs["class"] = (existing + " form-control").strip()


class ConnexionForm(BootstrapFormMixin, AuthenticationForm):
    pass


class InscriptionForm(BootstrapFormMixin, UserCreationForm):
    """
    Formulaire d'inscription unique : le champ user_type détermine si le compte
    créé est un candidat ou un recruteur (affiché comme deux boutons radio côté
    template).
    """

    first_name = forms.CharField(label="Prénom", max_length=150, required=True)
    last_name = forms.CharField(label="Nom", max_length=150, required=True)
    email = forms.EmailField(label="Email", required=True)
    user_type = forms.ChoiceField(
        label="Je suis un",
        choices=User.UserType.choices,
        widget=forms.RadioSelect,
    )

    class Meta:
        model = User
        fields = [
            "username",
            "first_name",
            "last_name",
            "email",
            "user_type",
            "password1",
            "password2",
        ]

    def save(self, commit=True):
        user = super().save(commit=False)
        user.email = self.cleaned_data["email"]
        user.first_name = self.cleaned_data["first_name"]
        user.last_name = self.cleaned_data["last_name"]
        user.user_type = self.cleaned_data["user_type"]
        if commit:
            user.save()
            # Crée automatiquement le profil associé au type choisi.
            if user.is_candidat:
                CandidatProfile.objects.create(user=user)
            else:
                RecruteurProfile.objects.create(user=user, entreprise=f"Entreprise de {user.username}")
        return user


class CandidatProfileForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = CandidatProfile
        fields = ["telephone", "bio", "competences", "formation", "cv"]
        widgets = {
            "bio": forms.Textarea(attrs={"rows": 4}),
            "competences": forms.TextInput(
                attrs={"placeholder": "Python, Django, SQL, Angular..."}
            ),
        }


class RecruteurProfileForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = RecruteurProfile
        fields = ["entreprise", "secteur", "description", "site_web"]
        widgets = {"description": forms.Textarea(attrs={"rows": 4})}
