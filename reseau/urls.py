from django.urls import path

from . import views

app_name = "reseau"

urlpatterns = [
    path("", views.fil, name="fil"),
    path("explorer/", views.explorer, name="explorer"),
    # Amis
    path("amis/", views.amis, name="amis"),
    path("amis/demander/<str:username>/", views.ami_demander, name="ami_demander"),
    path("amis/<int:pk>/accepter/", views.ami_accepter, name="ami_accepter"),
    path("amis/<int:pk>/retirer/", views.ami_retirer, name="ami_retirer"),
    # Entreprises
    path("entreprises/<int:pk>/suivre/", views.suivre, name="suivre"),
    # Profils
    path("profil/<str:username>/", views.profil, name="profil"),
    # Publications, likes, commentaires
    path("publication/<int:pk>/", views.detail, name="detail"),
    path("publication/<int:pk>/aimer/", views.aimer, name="aimer"),
    path("publication/<int:pk>/commenter/", views.commenter, name="commenter"),
    path("publication/<int:pk>/supprimer/", views.supprimer_publication, name="supprimer_publication"),
    path("commentaire/<int:pk>/supprimer/", views.supprimer_commentaire, name="supprimer_commentaire"),
]
