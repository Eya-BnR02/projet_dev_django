from django.contrib import admin

from .models import Entretien


@admin.register(Entretien)
class EntretienAdmin(admin.ModelAdmin):
    list_display = ("candidature", "date_prevue", "statut", "date_debut", "date_fin")
    list_filter = ("statut",)
    readonly_fields = ("room_id", "date_creation")
