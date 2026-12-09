from django import forms

from . import services
from .models import Commentaire, Publication


class PublicationForm(forms.ModelForm):
    """Écrire une publication. On ne peut identifier QUE ses amis (la liste est limitée côté serveur)."""

    contenu = forms.CharField(
        required=False, max_length=2000, strip=True,
        widget=forms.Textarea(attrs={
            "rows": 3, "class": "form-control rs-textarea", "maxlength": 2000,
            "placeholder": "Partagez une actualité, un projet, une recherche de stage…",
        }),
    )

    class Meta:
        model = Publication
        fields = ["contenu", "image", "identifies"]
        widgets = {
            "image": forms.ClearableFileInput(attrs={
                "class": "d-none", "accept": "image/png,image/jpeg,image/gif,image/webp", "id": "rs-image",
            }),
            "identifies": forms.CheckboxSelectMultiple(),
        }

    def __init__(self, *args, auteur, **kwargs):
        super().__init__(*args, **kwargs)
        self.auteur = auteur
        self.fields["identifies"].queryset = services.amis(auteur)
        self.fields["identifies"].required = False
        self.fields["identifies"].label = "Identifier des amis"
        self.fields["image"].required = False
        self.fields["image"].label = "Image"

    def clean(self):
        donnees = super().clean()
        if not (donnees.get("contenu") or donnees.get("image")):
            raise forms.ValidationError("Écrivez quelque chose ou ajoutez une image.")
        return donnees


class CommentaireForm(forms.ModelForm):
    contenu = forms.CharField(
        max_length=1000, strip=True,
        widget=forms.TextInput(attrs={
            "class": "form-control", "maxlength": 1000, "autocomplete": "off",
            "placeholder": "Écrire un commentaire… (@identifiant pour identifier un ami)",
        }),
    )

    class Meta:
        model = Commentaire
        fields = ["contenu"]
