from django import forms

from accounts.forms import BootstrapFormMixin

from .models import Offre


class OffreForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = Offre
        fields = [
            "titre",
            "description",
            "competences_requises",
            "type_contrat",
            "localisation",
            "statut",
        ]
        widgets = {
            "description": forms.Textarea(attrs={"rows": 6}),
            "competences_requises": forms.TextInput(
                attrs={"placeholder": "Python, Django, SQL, Git..."}
            ),
        }


class RechercheOffreForm(BootstrapFormMixin, forms.Form):
    q = forms.CharField(label="", required=False, widget=forms.TextInput(
        attrs={"placeholder": "Rechercher un poste, une compétence..."}
    ))
    type_contrat = forms.ChoiceField(
        label="",
        required=False,
        choices=[("", "Tous les contrats")] + list(Offre.TypeContrat.choices),
    )
