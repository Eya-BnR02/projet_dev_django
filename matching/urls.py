from django.urls import path

from . import views

app_name = "matching"

urlpatterns = [
    path("offre/<int:offre_pk>/classement/", views.classement_offre, name="classement_offre"),
    path("recommandations/", views.recommandations, name="recommandations"),
]
