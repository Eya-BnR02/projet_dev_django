from django.urls import path

from . import views

app_name = "notifications"

urlpatterns = [
    path("", views.liste, name="liste"),
    path("api/", views.api_recentes, name="api"),
    path("tout-lire/", views.marquer_toutes_lues, name="tout_lire"),
    path("<int:pk>/ouvrir/", views.ouvrir, name="ouvrir"),
]
