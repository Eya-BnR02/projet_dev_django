from django import forms
from django.utils import timezone

from .models import Entretien


class EntretienForm(forms.ModelForm):
    """Formulaire de planification (le recruteur choisit la date et l'heure)."""

    class Meta:
        model = Entretien
        fields = ["date_prevue"]
        widgets = {
            # <input type="datetime-local"> : sélecteur natif date + heure du navigateur
            "date_prevue": forms.DateTimeInput(
                attrs={"type": "datetime-local", "class": "form-control"},
                format="%Y-%m-%dT%H:%M",
            ),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Le widget datetime-local envoie ce format précis / the exact format sent
        self.fields["date_prevue"].input_formats = ["%Y-%m-%dT%H:%M"]

    def clean_date_prevue(self):
        date = self.cleaned_data["date_prevue"]
        if date < timezone.now():
            raise forms.ValidationError("La date de l'entretien doit être dans le futur.")
        return date
