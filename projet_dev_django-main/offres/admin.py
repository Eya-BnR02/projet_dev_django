from django.contrib import admin

from .models import Offre


@admin.register(Offre)
class OffreAdmin(admin.ModelAdmin):
    list_display = ("titre", "recruteur", "type_contrat", "statut", "date_publication")
    list_filter = ("statut", "type_contrat")
    search_fields = ("titre", "description", "competences_requises")
