from django.urls import path

from . import views

app_name = "entretiens"

urlpatterns = [
    path("", views.liste, name="liste"),
    path("planifier/<int:candidature_pk>/", views.planifier, name="planifier"),
    path("salle/<uuid:room_id>/", views.salle, name="salle"),
    path("salle/<uuid:room_id>/terminer/", views.terminer, name="terminer"),
    path(
        "salle/<uuid:room_id>/enregistrement/upload/",
        views.enregistrement_upload,
        name="enregistrement_upload",
    ),
    path(
        "salle/<uuid:room_id>/enregistrement/",
        views.enregistrement_voir,
        name="enregistrement_voir",
    ),
]
