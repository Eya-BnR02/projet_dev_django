from django import forms
from django.contrib.auth.forms import AuthenticationForm, UserCreationForm

from .models import CandidatProfile, RecruteurProfile, User
from .telephone import normaliser_telephone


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
    def confirm_login_allowed(self, user):
        super().confirm_login_allowed(user)  # refuse les comptes désactivés
        if not user.email_verifie and not user.is_staff:
            raise forms.ValidationError(
                "Votre adresse e-mail n'est pas encore confirmée. Ouvrez le lien reçu par e-mail.",
                code="email_non_verifie",
            )


class InscriptionForm(BootstrapFormMixin, UserCreationForm):
    """
    Formulaire d'inscription unique : le champ user_type détermine si le compte
    créé est un candidat ou un recruteur (affiché comme deux boutons radio côté
    template).
    """

    first_name = forms.CharField(label="Prénom", max_length=150, required=True)
    last_name = forms.CharField(label="Nom", max_length=150, required=True)
    email = forms.EmailField(label="Email", required=True)
    telephone = forms.CharField(
        label="Téléphone", max_length=25,
        help_text="Un code de vérification vous sera envoyé par SMS. Ex : +216 20 123 456",
    )
    user_type = forms.ChoiceField(
        label="Je suis un",
        choices=[c for c in User.UserType.choices if c[0] != User.UserType.ADMIN],  # pas d'auto-inscription admin
        widget=forms.RadioSelect,
    )

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError("Un compte existe déjà avec cette adresse e-mail.")
        return email

    def clean_telephone(self):
        try:
            return normaliser_telephone(self.cleaned_data["telephone"])
        except ValueError as exc:
            raise forms.ValidationError(str(exc))

    class Meta:
        model = User
        fields = [
            "username",
            "first_name",
            "last_name",
            "email",
            "telephone",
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
        user.telephone = self.cleaned_data["telephone"]
        if commit:
            user.save()  # le signal accounts.signals crée le profil candidat / recruteur
        return user


class CompteForm(BootstrapFormMixin, forms.ModelForm):
    """Infos du compte (identité + coordonnées). Changer l'e-mail ou le téléphone retire la
    vérification correspondante : il faudra confirmer la nouvelle valeur."""

    telephone = forms.CharField(label="Téléphone", max_length=25)

    class Meta:
        model = User
        fields = ["first_name", "last_name", "email", "telephone"]
        labels = {"first_name": "Prénom", "last_name": "Nom", "email": "Email"}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["email"].required = True
        self.fields["first_name"].required = True
        self.fields["last_name"].required = True
        self.email_modifie = False
        self.telephone_modifie = False

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        if User.objects.filter(email__iexact=email).exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError("Un autre compte utilise déjà cette adresse e-mail.")
        return email

    def clean_telephone(self):
        try:
            numero = normaliser_telephone(self.cleaned_data["telephone"])
        except ValueError as exc:
            raise forms.ValidationError(str(exc))
        if User.objects.filter(telephone=numero, telephone_verifie=True).exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError("Ce numéro est déjà vérifié sur un autre compte.")
        return numero

    def save(self, commit=True):
        avant = User.objects.get(pk=self.instance.pk)
        user = super().save(commit=False)
        self.email_modifie = user.email != avant.email
        self.telephone_modifie = user.telephone != avant.telephone
        if self.email_modifie:
            user.email_verifie = False
        if self.telephone_modifie:
            user.telephone_verifie = False
        if commit:
            user.save()
        return user


class CandidatProfileForm(BootstrapFormMixin, forms.ModelForm):
    TAILLE_MAX_CV = 5 * 1024 * 1024

    def clean_cv(self):
        cv = self.cleaned_data.get("cv")
        if cv and hasattr(cv, "size") and not getattr(cv, "_committed", False):  # nouveau fichier envoyé
            if not cv.name.lower().endswith(".pdf"):
                raise forms.ValidationError("Le CV doit être un fichier PDF.")
            if cv.size > self.TAILLE_MAX_CV:
                raise forms.ValidationError("Le CV ne doit pas dépasser 5 Mo.")
        return cv

    class Meta:
        model = CandidatProfile
        fields = ["bio", "competences", "formation", "cv"]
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
