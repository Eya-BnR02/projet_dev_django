"""
Serveur de SIGNALISATION WebRTC (via Django Channels / WebSocket).

Important : la vidéo et l'audio ne passent PAS par Django. Ils circulent
directement entre les 2 navigateurs (peer-to-peer). Django sert seulement à
faire « la mise en relation » : il relaie les messages SDP (offer/answer) et
ICE entre les deux participants de la salle.

Important: video and audio do NOT go through Django. They flow directly between
the two browsers (peer-to-peer). Django only does the "introduction": it relays
the SDP (offer/answer) and ICE messages between the two participants.
"""

import json

from channels.db import database_sync_to_async
from channels.generic.websocket import AsyncWebsocketConsumer

from .models import Entretien

# Seuls ces types de messages sont relayés (liste blanche) / whitelist of relayed messages
TYPES_AUTORISES = {"hello", "offer", "answer", "candidate", "recording", "end"}
# Ces messages ne peuvent venir que du recruteur / only the recruiter may send these
TYPES_RECRUTEUR_SEUL = {"recording", "end"}


class VisioConsumer(AsyncWebsocketConsumer):
    async def connect(self):
        self.user = self.scope["user"]  # fourni par AuthMiddlewareStack (session Django)
        self.room_id = self.scope["url_route"]["kwargs"]["room_id"]
        self.group_name = f"visio_{self.room_id}"  # 1 « groupe » Channels par salle
        self.dans_le_groupe = False

        # 1) Authentification / authentication
        if not self.user.is_authenticated:
            await self.close(code=4401)
            return

        # 2) Autorisation : recruteur ou candidat de CET entretien, salle ouverte
        #    Authorization: recruiter or candidate of THIS interview, room open
        if not await self.acces_autorise():
            await self.close(code=4403)
            return

        await self.channel_layer.group_add(self.group_name, self.channel_name)
        self.dans_le_groupe = True
        await self.accept()

    async def disconnect(self, code):
        if self.dans_le_groupe:
            # Prévient l'autre participant que celui-ci est parti
            await self.channel_layer.group_send(
                self.group_name,
                {"type": "relay", "sender": self.channel_name, "payload": {"type": "bye"}},
            )
            await self.channel_layer.group_discard(self.group_name, self.channel_name)

    async def receive(self, text_data=None, bytes_data=None):
        """Message venu du navigateur → on le relaie à l'autre participant."""
        if not text_data:
            return
        try:
            data = json.loads(text_data)
        except json.JSONDecodeError:
            return

        type_message = data.get("type")
        if type_message not in TYPES_AUTORISES:
            return
        if type_message in TYPES_RECRUTEUR_SEUL and not self.user.is_recruteur:
            return

        await self.channel_layer.group_send(
            self.group_name,
            {"type": "relay", "sender": self.channel_name, "payload": data},
        )

    async def relay(self, event):
        """Appelé pour chaque membre du groupe ; on ignore l'expéditeur lui-même."""
        if event["sender"] == self.channel_name:
            return
        await self.send(text_data=json.dumps(event["payload"]))

    @database_sync_to_async
    def acces_autorise(self):
        try:
            entretien = Entretien.objects.select_related(
                "candidature__offre__recruteur", "candidature__candidat"
            ).get(room_id=self.room_id)
        except Entretien.DoesNotExist:
            return False
        # Participant de CET entretien + salle ouverte (confirmé / en cours, fenêtre horaire si stricte)
        return entretien.peut_entrer_dans_la_salle(self.user)
