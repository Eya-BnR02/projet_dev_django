from django.contrib.auth import views as auth_views
from django.urls import path

from . import views
from .forms import ConnexionForm

app_name = "accounts"

urlpatterns = [
    path("inscription/", views.inscription, name="inscription"),
    path(
        "connexion/",
        auth_views.LoginView.as_view(
            template_name="accounts/connexion.html", authentication_form=ConnexionForm
        ),
        name="login",
    ),
    path("deconnexion/", auth_views.LogoutView.as_view(), name="logout"),
    path("tableau-de-bord/", views.dashboard, name="dashboard"),
    path("profil/", views.modifier_profil, name="modifier_profil"),
    path("profil/candidat/", views.modifier_profil_candidat, name="modifier_profil_candidat"),
    path("profil/recruteur/", views.modifier_profil_recruteur, name="modifier_profil_recruteur"),
]
