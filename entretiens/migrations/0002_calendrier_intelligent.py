"""
Fusion du calendrier intelligent (Eya) avec le modèle `Entretien` de la visioconférence (Dhia).

Cette migration PRÉSERVE les entretiens déjà créés avec la version de Dhia :
  * `date_prevue` est renommé `debut` (les données sont conservées) ;
  * `fin` est calculée (début + 30 min par défaut) pour les anciens entretiens ;
  * l'ancien statut « planifie » devient « confirme » (à l'époque il n'y avait pas de
    confirmation par le candidat : l'entretien était directement valide).
"""

import django.db.models.deletion
from datetime import timedelta

from django.conf import settings
from django.db import migrations, models


def completer_fin_et_statuts(apps, schema_editor):
    Entretien = apps.get_model("entretiens", "Entretien")
    for e in Entretien.objects.all():
        e.fin = e.debut + timedelta(minutes=e.duree_minutes)
        if e.statut == "planifie":
            e.statut = "confirme"
        e.save(update_fields=["fin", "statut"])


def retour_arriere(apps, schema_editor):
    Entretien = apps.get_model("entretiens", "Entretien")
    Entretien.objects.filter(statut__in=["propose", "confirme", "refuse", "annule"]).update(statut="planifie")


class Migration(migrations.Migration):

    dependencies = [
        ("candidatures", "0001_initial"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ("entretiens", "0001_initial"),
    ]

    operations = [
        migrations.AlterModelOptions(
            name="entretien",
            options={"ordering": ["debut"], "verbose_name": "Entretien", "verbose_name_plural": "Entretiens"},
        ),
        migrations.RenameField(model_name="entretien", old_name="date_prevue", new_name="debut"),
        migrations.AlterField(
            model_name="entretien",
            name="debut",
            field=models.DateTimeField(verbose_name="Début prévu"),
        ),
        migrations.AddField(
            model_name="entretien",
            name="duree_minutes",
            field=models.PositiveSmallIntegerField(default=30, verbose_name="Durée (minutes)"),
        ),
        migrations.AddField(
            model_name="entretien",
            name="fin",
            field=models.DateTimeField(editable=False, null=True),
        ),
        migrations.AddField(
            model_name="entretien",
            name="type",
            field=models.CharField(
                choices=[("visio", "Visioconférence"), ("presentiel", "Sur place"), ("telephone", "Téléphone")],
                default="visio", max_length=12,
            ),
        ),
        migrations.AddField(
            model_name="entretien",
            name="lieu",
            field=models.CharField(
                blank=True, max_length=255, verbose_name="Lieu / numéro",
                help_text="Adresse pour un entretien sur place, numéro pour un entretien téléphonique.",
            ),
        ),
        migrations.AddField(
            model_name="entretien",
            name="notes",
            field=models.TextField(blank=True, verbose_name="Message au candidat"),
        ),
        migrations.AddField(
            model_name="entretien",
            name="motif",
            field=models.TextField(blank=True, verbose_name="Motif (refus / annulation)"),
        ),
        migrations.AlterField(
            model_name="entretien",
            name="statut",
            field=models.CharField(
                choices=[
                    ("propose", "En attente de confirmation"), ("confirme", "Confirmé"),
                    ("en_cours", "En cours"), ("termine", "Terminé"),
                    ("refuse", "Décliné par le candidat"), ("annule", "Annulé"),
                ],
                default="propose", max_length=20,
            ),
        ),
        migrations.AlterField(
            model_name="entretien",
            name="date_debut",
            field=models.DateTimeField(blank=True, null=True, verbose_name="Début réel"),
        ),
        migrations.AlterField(
            model_name="entretien",
            name="date_fin",
            field=models.DateTimeField(blank=True, null=True, verbose_name="Fin réelle"),
        ),
        migrations.RunPython(completer_fin_et_statuts, retour_arriere),
        migrations.AlterField(
            model_name="entretien",
            name="fin",
            field=models.DateTimeField(editable=False),
        ),
        migrations.CreateModel(
            name="Disponibilite",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("jour_semaine", models.PositiveSmallIntegerField(
                    choices=[(0, "Lundi"), (1, "Mardi"), (2, "Mercredi"), (3, "Jeudi"),
                             (4, "Vendredi"), (5, "Samedi"), (6, "Dimanche")],
                    verbose_name="Jour")),
                ("heure_debut", models.TimeField(verbose_name="De")),
                ("heure_fin", models.TimeField(verbose_name="À")),
                ("recruteur", models.ForeignKey(
                    on_delete=django.db.models.deletion.CASCADE,
                    related_name="disponibilites", to=settings.AUTH_USER_MODEL)),
            ],
            options={"ordering": ["jour_semaine", "heure_debut"]},
        ),
    ]
