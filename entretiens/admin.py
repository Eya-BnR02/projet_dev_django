from django.contrib import admin

from .models import Disponibilite, Entretien


@admin.register(Disponibilite)
class DisponibiliteAdmin(admin.ModelAdmin):
    list_display = ("recruteur", "jour_semaine", "heure_debut", "heure_fin")
    list_filter = ("jour_semaine",)


@admin.register(Entretien)
class EntretienAdmin(admin.ModelAdmin):
    list_display = ("candidature", "debut", "duree_minutes", "type", "statut", "date_debut", "date_fin")
    list_filter = ("statut", "type")
    date_hierarchy = "debut"
    readonly_fields = ("fin", "room_id", "date_creation")
