"""
Django settings for recrutement_ia project.

Projet : plateforme de recrutement intelligente (réseau social recruteurs / candidats
avec pré-qualification des candidatures par IA).
"""

import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent

# Charge les variables depuis le fichier .env (voir .env.example) s'il existe.
load_dotenv(BASE_DIR / ".env")


# SECURITY WARNING: keep the secret key used in production secret!
# En développement, une valeur par défaut est fournie pour que le projet
# fonctionne "out of the box". Changez-la en production via le fichier .env.
SECRET_KEY = os.environ.get(
    "DJANGO_SECRET_KEY",
    "django-insecure-change-me-in-production-please-123456789",
)

# SECURITY WARNING: don't run with debug turned on in production!
DEBUG = os.environ.get("DJANGO_DEBUG", "True") == "True"

ALLOWED_HOSTS = os.environ.get("DJANGO_ALLOWED_HOSTS", "127.0.0.1,localhost").split(",")


# Application definition

INSTALLED_APPS = [
    # "daphne" doit être EN PREMIER : il remplace `runserver` par un serveur ASGI
    # qui comprend les WebSockets (indispensable pour la visioconférence).
    "daphne",
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "channels",
    # Apps du projet
    "accounts",
    "offres",
    "candidatures",
    "matching",     # Amine : matching CV / offre
    "dashboard",    # Amine : tableau de bord administrateur
    "notifications",  # Eya : notifications
    "entretiens",   # Eya (calendrier) + Dhia (visioconférence)
    "reseau",       # Sharaf : réseau social (publications, amis, suivi d'entreprises)
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "recrutement_ia.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "notifications.context_processors.notifications",
                "reseau.context_processors.reseau",
            ],
        },
    },
]

WSGI_APPLICATION = "recrutement_ia.wsgi.application"
# ASGI : nécessaire pour les WebSockets (visioconférence). Voir recrutement_ia/asgi.py.
ASGI_APPLICATION = "recrutement_ia.asgi.application"

# Couche de messages de Django Channels (relaie les messages entre les 2 participants d'une salle).
# En mémoire = parfait pour le développement (un seul processus). En production avec
# plusieurs processus : channels_redis (voir README).
CHANNEL_LAYERS = {"default": {"BACKEND": "channels.layers.InMemoryChannelLayer"}}


# Database
# SQLite par défaut pour démarrer immédiatement sans rien installer.
# Pour passer à PostgreSQL en production, voir le README.md (section "Aller plus loin").

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": BASE_DIR / "db.sqlite3",
    }
}


# Modèle utilisateur personnalisé (candidat / recruteur) — voir accounts/models.py
AUTH_USER_MODEL = "accounts.User"


# Password validation

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]


# Internationalization

LANGUAGE_CODE = "fr-fr"

TIME_ZONE = "Africa/Tunis"

USE_I18N = True

USE_TZ = True


# Static files (CSS, JavaScript, Images)
STATIC_URL = "static/"
STATICFILES_DIRS = [BASE_DIR / "static"]
STATIC_ROOT = BASE_DIR / "staticfiles"

# Fichiers uploadés par les utilisateurs (CV, etc.)
MEDIA_URL = "media/"
MEDIA_ROOT = BASE_DIR / "media"

# Enregistrements des entretiens vidéo : dossier PRIVÉ, hors de MEDIA_ROOT, donc sans URL publique.
# Seul le recruteur de l'offre peut les voir, via une vue protégée (entretiens/views.py).
PRIVATE_MEDIA_ROOT = BASE_DIR / "private_media"

# Default primary key field type
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"


# Authentification : où rediriger après connexion / déconnexion
LOGIN_URL = "accounts:login"
LOGIN_REDIRECT_URL = "accounts:dashboard"
LOGOUT_REDIRECT_URL = "home"


# ---------------------------------------------------------------------------
# E-mails (notifications, rappels, vérification de compte)
# En développement : les e-mails s'affichent dans le terminal (rien n'est envoyé).
# Pour envoyer de vrais e-mails (Gmail), voir .env.example.
# ---------------------------------------------------------------------------
EMAIL_BACKEND = os.environ.get("EMAIL_BACKEND", "django.core.mail.backends.console.EmailBackend")
EMAIL_HOST = os.environ.get("EMAIL_HOST", "smtp.gmail.com")
EMAIL_PORT = int(os.environ.get("EMAIL_PORT", "587"))
EMAIL_USE_TLS = os.environ.get("EMAIL_USE_TLS", "True") == "True"
EMAIL_HOST_USER = os.environ.get("EMAIL_HOST_USER", "")
EMAIL_HOST_PASSWORD = os.environ.get("EMAIL_HOST_PASSWORD", "")
DEFAULT_FROM_EMAIL = os.environ.get("DEFAULT_FROM_EMAIL", "RecrutIA <noreply@recrutia.local>")

# Adresse du site, utilisée dans les liens des e-mails.
SITE_URL = os.environ.get("SITE_URL", "http://127.0.0.1:8000")

# ---------------------------------------------------------------------------
# Calendrier intelligent
# ---------------------------------------------------------------------------
ENTRETIEN_PAUSE_MINUTES = 10  # pause imposée entre deux entretiens du même recruteur

# Visioconférence (module de Dhia : WebRTC + Django Channels).
# False (défaut) : la salle est accessible dès que l'entretien est confirmé -> pratique pour tester/démontrer.
# True (production) : la salle n'ouvre que 15 minutes avant le début et ferme à la fin prévue.
VISIO_FENETRE_STRICTE = os.environ.get("VISIO_FENETRE_STRICTE", "False") == "True"

# ---------------------------------------------------------------------------
# Vérification du téléphone par SMS
# Développement : "ConsoleSMS" écrit le SMS dans le terminal (aucun compte nécessaire).
# Production    : "accounts.sms.TwilioSMS" + les 3 variables TWILIO_* dans .env.
# ---------------------------------------------------------------------------
SMS_BACKEND = os.environ.get("SMS_BACKEND", "accounts.sms.ConsoleSMS")
TWILIO_ACCOUNT_SID = os.environ.get("TWILIO_ACCOUNT_SID", "")
TWILIO_AUTH_TOKEN = os.environ.get("TWILIO_AUTH_TOKEN", "")
TWILIO_FROM = os.environ.get("TWILIO_FROM", "")

# Où envoyer un administrateur après connexion : le tableau de bord d'Amine (dashboard/).
ADMIN_HOME_URL_NAME = "dashboard:accueil"
