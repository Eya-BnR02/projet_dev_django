from django.urls import path

from . import views

app_name = "entretiens"

urlpatterns = [
    # --- Calendrier intelligent (Eya) ---
    path("", views.liste, name="liste"),
    path("calendrier/", views.calendrier, name="calendrier"),
    path("api/evenements/", views.evenements, name="evenements"),
    path("api/suggestions/", views.api_suggestions, name="suggestions"),
    path("disponibilites/", views.disponibilites, name="disponibilites"),
    path("disponibilites/modele/", views.disponibilites_modele, name="disponibilites_modele"),
    path("disponibilites/<int:pk>/supprimer/", views.disponibilite_supprimer, name="disponibilite_supprimer"),
    path("nouveau/", views.nouveau, name="nouveau"),
    path("planifier/<int:candidature_id>/", views.planifier, name="planifier"),
    path("<int:pk>/", views.detail, name="detail"),
    path("<int:pk>/modifier/", views.modifier, name="modifier"),
    path("<int:pk>/annuler/", views.annuler, name="annuler"),
    path("<int:pk>/repondre/", views.repondre, name="repondre"),
    path("<int:pk>/ics/", views.export_ics, name="ics"),
    # --- Visioconférence (Dhia) ---
    path("salle/<uuid:room_id>/", views.salle, name="salle"),
    path("salle/<uuid:room_id>/terminer/", views.terminer, name="terminer"),
    path("salle/<uuid:room_id>/enregistrement/upload/", views.enregistrement_upload, name="enregistrement_upload"),
    path("salle/<uuid:room_id>/enregistrement/", views.enregistrement_voir, name="enregistrement_voir"),
]
