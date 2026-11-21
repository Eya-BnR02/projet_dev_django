"""
ASGI config for recrutement_ia project.

ASGI = la version « asynchrone » de WSGI. Elle gère à la fois :
  - le HTTP classique (pages Django habituelles)
  - les WebSockets (signalisation de la visioconférence)

ASGI = the "async" successor of WSGI. It serves both regular HTTP and WebSockets.
"""

import os

from django.core.asgi import get_asgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "recrutement_ia.settings")

# IMPORTANT : initialiser Django AVANT d'importer le routing (qui importe des modèles)
# IMPORTANT: initialize Django BEFORE importing routing (which imports models)
django_asgi_app = get_asgi_application()

from channels.auth import AuthMiddlewareStack  # noqa: E402
from channels.routing import ProtocolTypeRouter, URLRouter  # noqa: E402
from channels.security.websocket import AllowedHostsOriginValidator  # noqa: E402

from entretiens.routing import websocket_urlpatterns  # noqa: E402

application = ProtocolTypeRouter(
    {
        # Requêtes HTTP normales → Django comme d'habitude
        "http": django_asgi_app,
        # WebSockets → vérif. de l'origine + session Django (request.user) + routes
        "websocket": AllowedHostsOriginValidator(
            AuthMiddlewareStack(URLRouter(websocket_urlpatterns))
        ),
    }
)
