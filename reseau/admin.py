from django.contrib import admin

from .models import Amitie, Commentaire, Like, Publication, SuiviEntreprise


@admin.register(Publication)
class PublicationAdmin(admin.ModelAdmin):
    list_display = ("id", "auteur", "extrait", "offre", "cree_le")
    list_filter = ("cree_le",)
    search_fields = ("contenu", "auteur__username", "auteur__first_name", "auteur__last_name")
    raw_id_fields = ("auteur", "offre", "identifies")

    @admin.display(description="Texte")
    def extrait(self, obj):
        return (obj.contenu or "—")[:60]


@admin.register(Commentaire)
class CommentaireAdmin(admin.ModelAdmin):
    list_display = ("id", "auteur", "publication", "extrait", "cree_le")
    search_fields = ("contenu", "auteur__username")
    raw_id_fields = ("auteur", "publication", "identifies")

    @admin.display(description="Texte")
    def extrait(self, obj):
        return obj.contenu[:60]


@admin.register(Like)
class LikeAdmin(admin.ModelAdmin):
    list_display = ("id", "utilisateur", "publication", "cree_le")
    raw_id_fields = ("utilisateur", "publication")


@admin.register(Amitie)
class AmitieAdmin(admin.ModelAdmin):
    list_display = ("demandeur", "destinataire", "statut", "cree_le", "repondu_le")
    list_filter = ("statut",)
    raw_id_fields = ("demandeur", "destinataire")


@admin.register(SuiviEntreprise)
class SuiviEntrepriseAdmin(admin.ModelAdmin):
    list_display = ("abonne", "entreprise", "cree_le")
    raw_id_fields = ("abonne", "entreprise")
