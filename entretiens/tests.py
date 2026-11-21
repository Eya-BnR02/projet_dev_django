"""
Tests du module visioconférence : `python manage.py test entretiens`
Tests for the video module.
"""

import shutil
import tempfile
from datetime import timedelta

from channels.routing import URLRouter
from channels.testing import WebsocketCommunicator
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase, TransactionTestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from accounts.models import CandidatProfile, RecruteurProfile
from candidatures.models import Candidature
from offres.models import Offre

from .models import Entretien
from .routing import websocket_urlpatterns

User = get_user_model()
PRIVATE = tempfile.mkdtemp()  # dossier temporaire pour les enregistrements de test


def creer_donnees():
    """Un recruteur, un candidat, un intrus, une offre, une candidature, un entretien."""
    recruteur = User.objects.create_user("rec", password="x", user_type="recruteur")
    RecruteurProfile.objects.create(user=recruteur, entreprise="ACME")
    candidat = User.objects.create_user("cand", password="x", user_type="candidat")
    CandidatProfile.objects.create(user=candidat)
    intrus = User.objects.create_user("intrus", password="x", user_type="candidat")
    CandidatProfile.objects.create(user=intrus)
    offre = Offre.objects.create(
        recruteur=recruteur, titre="Dev Django", description="d",
        competences_requises="Python", type_contrat="CDI",
    )
    candidature = Candidature.objects.create(candidat=candidat, offre=offre)
    entretien = Entretien.objects.create(
        candidature=candidature, date_prevue=timezone.now() + timedelta(days=1)
    )
    return recruteur, candidat, intrus, candidature, entretien


@override_settings(PRIVATE_MEDIA_ROOT=PRIVATE)
class VuesTests(TestCase):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(PRIVATE, ignore_errors=True)

    def setUp(self):
        self.rec, self.cand, self.intrus, self.candidature, self.e = creer_donnees()

    def test_planification_reservee_au_recruteur_de_l_offre(self):
        url = reverse("entretiens:planifier", args=[self.candidature.pk])
        c = Client(); c.force_login(self.cand)
        self.assertEqual(c.get(url).status_code, 302)  # redirigé (pas recruteur)
        c = Client(); c.force_login(self.rec)
        self.assertEqual(c.get(url).status_code, 200)
        date = (timezone.localtime() + timedelta(days=2)).strftime("%Y-%m-%dT%H:%M")
        r = c.post(url, {"date_prevue": date})
        self.assertEqual(r.status_code, 302)
        self.assertEqual(Entretien.objects.count(), 2)

    def test_date_passee_refusee(self):
        url = reverse("entretiens:planifier", args=[self.candidature.pk])
        c = Client(); c.force_login(self.rec)
        date = (timezone.localtime() - timedelta(days=1)).strftime("%Y-%m-%dT%H:%M")
        r = c.post(url, {"date_prevue": date})
        self.assertEqual(r.status_code, 200)  # réaffiche le formulaire avec l'erreur
        self.assertEqual(Entretien.objects.count(), 1)

    def test_salle_acces(self):
        url = reverse("entretiens:salle", args=[self.e.room_id])
        c = Client(); c.force_login(self.intrus)
        self.assertEqual(c.get(url).status_code, 403)
        for u in (self.rec, self.cand):
            c = Client(); c.force_login(u)
            self.assertEqual(c.get(url).status_code, 200)
        self.e.refresh_from_db()
        self.assertEqual(self.e.statut, Entretien.Statut.EN_COURS)

    def test_upload_voir_terminer(self):
        up = reverse("entretiens:enregistrement_upload", args=[self.e.room_id])
        voir = reverse("entretiens:enregistrement_voir", args=[self.e.room_id])
        fin = reverse("entretiens:terminer", args=[self.e.room_id])
        fichier = lambda n="entretien.webm": SimpleUploadedFile(n, b"fake-video", content_type="video/webm")

        # le candidat ne peut ni envoyer, ni voir, ni terminer
        c = Client(); c.force_login(self.cand)
        self.assertEqual(c.post(up, {"enregistrement": fichier()}).status_code, 302)
        self.assertEqual(c.get(voir).status_code, 302)

        c = Client(); c.force_login(self.rec)
        self.assertEqual(c.post(up, {"enregistrement": fichier("virus.exe")}).status_code, 400)
        self.assertEqual(c.post(up, {}).status_code, 400)
        self.assertEqual(c.post(up, {"enregistrement": fichier()}).json(), {"ok": True})
        r = c.get(voir)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(b"".join(r.streaming_content), b"fake-video")
        self.assertEqual(c.post(fin).json(), {"ok": True})
        self.e.refresh_from_db()
        self.assertEqual(self.e.statut, Entretien.Statut.TERMINE)
        self.assertIsNotNone(self.e.date_fin)
        # entretien terminé : la salle redirige
        self.assertEqual(c.get(reverse("entretiens:salle", args=[self.e.room_id])).status_code, 302)


def communicator(entretien, user):
    app = URLRouter(websocket_urlpatterns)
    comm = WebsocketCommunicator(app, f"/ws/entretien/{entretien.room_id}/")
    comm.scope["user"] = user  # (en vrai : AuthMiddlewareStack met la session ici)
    return comm


class SignalisationTests(TransactionTestCase):
    def setUp(self):
        self.rec, self.cand, self.intrus, self.candidature, self.e = creer_donnees()

    async def test_relais_et_droits(self):
        from asgiref.sync import sync_to_async
        rec, cand, intrus, e = [await sync_to_async(lambda x=x: x)(x) for x in (self.rec, self.cand, self.intrus, self.e)]

        # un intrus est refusé
        c_intrus = communicator(e, intrus)
        connecte, _ = await c_intrus.connect()
        self.assertFalse(connecte)

        c_rec, c_cand = communicator(e, rec), communicator(e, cand)
        self.assertTrue((await c_rec.connect())[0])
        self.assertTrue((await c_cand.connect())[0])

        # hello du candidat -> reçu par le recruteur seulement
        await c_cand.send_json_to({"type": "hello"})
        self.assertEqual(await c_rec.receive_json_from(), {"type": "hello"})
        self.assertTrue(await c_cand.receive_nothing())  # pas d'écho

        # offer / answer / candidate relayés
        await c_rec.send_json_to({"type": "offer", "sdp": {"type": "offer", "sdp": "v=0"}})
        self.assertEqual((await c_cand.receive_json_from())["type"], "offer")
        await c_cand.send_json_to({"type": "answer", "sdp": {"type": "answer", "sdp": "v=0"}})
        self.assertEqual((await c_rec.receive_json_from())["type"], "answer")
        await c_cand.send_json_to({"type": "candidate", "candidate": {"candidate": "x"}})
        self.assertEqual((await c_rec.receive_json_from())["type"], "candidate")

        # le candidat ne peut PAS déclencher « recording » ni « end » ; type inconnu ignoré
        await c_cand.send_json_to({"type": "recording", "active": True})
        await c_cand.send_json_to({"type": "end"})
        await c_cand.send_json_to({"type": "nimporte-quoi"})
        self.assertTrue(await c_rec.receive_nothing())

        # le recruteur peut
        await c_rec.send_json_to({"type": "recording", "active": True})
        self.assertEqual(await c_cand.receive_json_from(), {"type": "recording", "active": True})

        # départ du candidat -> « bye » pour le recruteur
        await c_cand.disconnect()
        self.assertEqual(await c_rec.receive_json_from(), {"type": "bye"})
        await c_rec.disconnect()
