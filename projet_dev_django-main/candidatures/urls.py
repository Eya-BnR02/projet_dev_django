from django.urls import path

from . import views

app_name = "candidatures"

urlpatterns = [
    path("postuler/<int:offre_pk>/", views.postuler, name="postuler"),
    path("repondre/<int:candidature_pk>/", views.repondre_questions, name="repondre"),
    path("offre/<int:offre_pk>/candidats/", views.candidatures_offre, name="par_offre"),
    path("<int:candidature_pk>/", views.candidature_detail, name="detail"),
]
