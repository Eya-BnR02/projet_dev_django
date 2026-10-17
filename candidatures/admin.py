from django.contrib import admin

from .models import Candidature, NoteIA, Question, Reponse


class ReponseInline(admin.TabularInline):
    model = Reponse
    extra = 0
    readonly_fields = ("question", "texte")
    can_delete = False


@admin.register(Candidature)
class CandidatureAdmin(admin.ModelAdmin):
    list_display = ("candidat", "offre", "statut", "date_candidature")
    list_filter = ("statut",)
    search_fields = ("candidat__username", "offre__titre")
    inlines = [ReponseInline]


@admin.register(Question)
class QuestionAdmin(admin.ModelAdmin):
    list_display = ("offre", "ordre", "texte")
    list_filter = ("offre",)


@admin.register(NoteIA)
class NoteIAAdmin(admin.ModelAdmin):
    list_display = ("candidature", "note_globale", "date_evaluation")
    readonly_fields = ("date_evaluation",)
