from datetime import timedelta

from django import forms
from django.utils import timezone

from accounts.forms import BootstrapFormMixin

from . import services
from .models import Disponibilite, Entretien

DUREES = [(15, "15 min"), (20, "20 min"), (30, "30 min"), (45, "45 min"), (60, "1 h"), (90, "1 h 30"), (120, "2 h")]


class EntretienForm(BootstrapFormMixin, forms.ModelForm):
    """Planification / report d'un entretien, avec contrôle des conflits des DEUX participants."""

    debut = forms.DateTimeField(
        label="Date et heure de début",
        input_formats=["%Y-%m-%dT%H:%M", "%Y-%m-%d %H:%M"],
        widget=forms.DateTimeInput(attrs={"type": "datetime-local"}, format="%Y-%m-%dT%H:%M"),
    )
    duree_minutes = forms.TypedChoiceField(label="Durée", choices=DUREES, coerce=int, initial=30)

    class Meta:
        model = Entretien
        fields = ["debut", "duree_minutes", "type", "lieu", "notes"]
        widgets = {"notes": forms.Textarea(attrs={"rows": 3, "placeholder": "Ex : merci d'apporter votre portfolio…"})}

    def __init__(self, *args, candidature, **kwargs):
        super().__init__(*args, **kwargs)
        self.candidature = candidature
        self.hors_disponibilites = False
        # Le <select> du type garde le style Bootstrap des listes déroulantes.
        for nom in ("type", "duree_minutes"):
            self.fields[nom].widget.attrs["class"] = "form-select"

    def clean(self):
        data = super().clean()
        debut, duree, type_ = data.get("debut"), data.get("duree_minutes"), data.get("type")
        if debut and duree:
            fin = debut + timedelta(minutes=duree)
            if debut < timezone.now() + timedelta(minutes=30):
                self.add_error("debut", "Choisissez un créneau dans le futur (au moins 30 minutes à l'avance).")
            else:
                exclure = self.instance.pk
                recruteur, candidat = self.candidature.offre.recruteur, self.candidature.candidat
                gene = services.conflits(recruteur, debut, fin, exclure).first()
                if gene:
                    self.add_error("debut", f"Vous avez déjà un entretien le {services.quand(gene.debut)} "
                                            f"({services.nom(gene.candidature.candidat)}). "
                                            f"Prévoyez {int(services.pause().total_seconds() // 60)} min de pause.")
                elif services.conflits(candidat, debut, fin, exclure).exists():
                    self.add_error("debut", f"{services.nom(candidat)} a déjà un autre entretien à cette heure-là.")
                self.hors_disponibilites = not services.est_dans_disponibilites(recruteur, debut, fin)
        if type_ == Entretien.Type.PRESENTIEL and not (data.get("lieu") or "").strip():
            self.add_error("lieu", "Indiquez l'adresse de l'entretien sur place.")
        return data


class DisponibiliteForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = Disponibilite
        fields = ["jour_semaine", "heure_debut", "heure_fin"]
        widgets = {
            "heure_debut": forms.TimeInput(attrs={"type": "time"}, format="%H:%M"),
            "heure_fin": forms.TimeInput(attrs={"type": "time"}, format="%H:%M"),
        }

    def __init__(self, *args, recruteur, **kwargs):
        super().__init__(*args, **kwargs)
        self.instance.recruteur = recruteur  # nécessaire pour la validation de chevauchement
        self.fields["jour_semaine"].widget.attrs["class"] = "form-select"


class ReponseForm(forms.Form):
    motif = forms.CharField(required=False, max_length=500)
