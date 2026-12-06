"""
ASGI config for recrutement_ia project.

Point d'entrée ASGI : il gère à la fois
  * les requêtes HTTP normales (Django classique) ;
  * les connexions WebSocket de la visioconférence (Django Channels),
    authentifiées par la session Django (AuthMiddlewareStack) et limitées
    aux hôtes autorisés (AllowedHostsOriginValidator).

For more information on this file, see
https://docs.djangoproject.com/en/5.2/howto/deployment/asgi/
"""

import os

from django.core.asgi import get_asgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "recrutement_ia.settings")

# IMPORTANT : get_asgi_application() doit être appelé AVANT d'importer le code
# qui touche aux modèles (routing -> consumers -> models).
django_asgi_app = get_asgi_application()

from channels.auth import AuthMiddlewareStack  # noqa: E402
from channels.routing import ProtocolTypeRouter, URLRouter  # noqa: E402
from channels.security.websocket import AllowedHostsOriginValidator  # noqa: E402

from entretiens.routing import websocket_urlpatterns  # noqa: E402

application = ProtocolTypeRouter(
    {
        "http": django_asgi_app,
        "websocket": AllowedHostsOriginValidator(
            AuthMiddlewareStack(URLRouter(websocket_urlpatterns))
        ),
    }
)
