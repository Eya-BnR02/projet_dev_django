from django.contrib.auth import views as auth_views
from django.urls import path, reverse_lazy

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
    # Vérifications
    path("email-envoye/", views.email_envoye, name="email_envoye"),
    path("verifier-email/<str:token>/", views.verifier_email, name="verifier_email"),
    path("renvoyer-verification/", views.renvoyer_verification, name="renvoyer_verification"),
    path("telephone/", views.verifier_telephone, name="telephone"),
    # Mot de passe
    path("mot-de-passe/changer/", auth_views.PasswordChangeView.as_view(
        template_name="accounts/mdp_changer.html", success_url=reverse_lazy("accounts:mdp_change_ok")), name="mdp_changer"),
    path("mot-de-passe/change/", auth_views.PasswordChangeDoneView.as_view(
        template_name="accounts/mdp_change_ok.html"), name="mdp_change_ok"),
    path("mot-de-passe/oublie/", auth_views.PasswordResetView.as_view(
        template_name="accounts/mdp_oublie.html", email_template_name="accounts/emails/reset_mdp.txt",
        subject_template_name="accounts/emails/reset_mdp_sujet.txt",
        success_url=reverse_lazy("accounts:mdp_oublie_envoye")), name="mdp_oublie"),
    path("mot-de-passe/oublie/envoye/", auth_views.PasswordResetDoneView.as_view(
        template_name="accounts/mdp_oublie_envoye.html"), name="mdp_oublie_envoye"),
    path("mot-de-passe/reinitialiser/<uidb64>/<token>/", auth_views.PasswordResetConfirmView.as_view(
        template_name="accounts/mdp_reinitialiser.html", success_url=reverse_lazy("accounts:mdp_reinitialise")), name="password_reset_confirm"),
    path("mot-de-passe/reinitialise/", auth_views.PasswordResetCompleteView.as_view(
        template_name="accounts/mdp_reinitialise.html"), name="mdp_reinitialise"),
    path("tableau-de-bord/", views.dashboard, name="dashboard"),
    path("mon-profil/", views.mon_profil, name="mon_profil"),
    path("supprimer-mon-compte/", views.supprimer_compte, name="supprimer_compte"),
    path("profil/", views.modifier_profil, name="modifier_profil"),
    path("profil/candidat/", views.modifier_profil_candidat, name="modifier_profil_candidat"),
    path("profil/recruteur/", views.modifier_profil_recruteur, name="modifier_profil_recruteur"),
]
