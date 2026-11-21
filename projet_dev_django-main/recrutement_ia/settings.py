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
    # "daphne" DOIT être en premier : runserver devient alors compatible WebSocket (ASGI)
    # "daphne" MUST be first: runserver then supports WebSockets (ASGI)
    "daphne",
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    # Apps du projet
    "accounts",
    "offres",
    "candidatures",
    "channels",   # WebSockets (signalisation WebRTC)
    "entretiens",  # visioconférence / video interviews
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
            ],
        },
    },
]

WSGI_APPLICATION = "recrutement_ia.wsgi.application"

# --- Channels (WebSocket) ---
ASGI_APPLICATION = "recrutement_ia.asgi.application"

# Couche de messages en mémoire : parfaite en développement (1 seul processus).
# En production avec plusieurs processus : utiliser channels_redis (Redis).
# In-memory layer: fine for development (single process).
CHANNEL_LAYERS = {
    "default": {"BACKEND": "channels.layers.InMemoryChannelLayer"},
}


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

# Enregistrements des entretiens : stockage PRIVÉ (aucune URL publique).
# Interview recordings: PRIVATE storage (no public URL).
PRIVATE_MEDIA_ROOT = BASE_DIR / "private_media"

# Default primary key field type
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"


# Authentification : où rediriger après connexion / déconnexion
LOGIN_URL = "accounts:login"
LOGIN_REDIRECT_URL = "accounts:dashboard"
LOGOUT_REDIRECT_URL = "home"
