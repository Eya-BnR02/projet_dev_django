"""Routes WebSocket (équivalent de urls.py, mais pour les WebSockets)."""

from django.urls import path

from . import consumers

websocket_urlpatterns = [
    path("ws/entretien/<uuid:room_id>/", consumers.VisioConsumer.as_asgi()),
]
