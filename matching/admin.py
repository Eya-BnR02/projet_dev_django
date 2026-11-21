from django.contrib import admin

from .models import MatchScore


@admin.register(MatchScore)
class MatchScoreAdmin(admin.ModelAdmin):
    list_display = ("candidat", "offre", "score", "score_semantique", "score_competences", "date_calcul")
    list_filter = ("offre",)
    search_fields = ("candidat__username", "candidat__email", "offre__titre")
    readonly_fields = ("date_calcul",)
