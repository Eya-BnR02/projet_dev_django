from django.urls import path

from . import views

app_name = "dashboard"

urlpatterns = [
    path("", views.AccueilView.as_view(), name="accueil"),
    # Utilisateurs
    path("utilisateurs/", views.UtilisateurListView.as_view(), name="utilisateurs"),
    path("utilisateurs/nouveau/", views.UtilisateurCreateView.as_view(), name="utilisateur_creer"),
    path("utilisateurs/<int:pk>/modifier/", views.UtilisateurUpdateView.as_view(), name="utilisateur_modifier"),
    path("utilisateurs/<int:pk>/supprimer/", views.UtilisateurDeleteView.as_view(), name="utilisateur_supprimer"),
    # Offres
    path("offres/", views.OffreListView.as_view(), name="offres"),
    path("offres/nouvelle/", views.OffreCreateView.as_view(), name="offre_creer"),
    path("offres/<int:pk>/modifier/", views.OffreUpdateView.as_view(), name="offre_modifier"),
    path("offres/<int:pk>/supprimer/", views.OffreDeleteView.as_view(), name="offre_supprimer"),
    # Candidatures
    path("candidatures/", views.CandidatureListView.as_view(), name="candidatures"),
    path("candidatures/<int:pk>/modifier/", views.CandidatureUpdateView.as_view(), name="candidature_modifier"),
    path("candidatures/<int:pk>/supprimer/", views.CandidatureDeleteView.as_view(), name="candidature_supprimer"),
]
