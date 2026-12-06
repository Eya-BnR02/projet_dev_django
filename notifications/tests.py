from datetime import timedelta
from unittest import mock

from django.core import mail
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import User

from .models import Notification
from .services import annuler_notifications, envoyer_emails_en_attente, notifier


class NotificationTests(TestCase):
    def setUp(self):
        self.a = User.objects.create_user("alice", "alice@test.tn", "pass12345!", user_type="candidat")
        self.b = User.objects.create_user("bob", "bob@test.tn", "pass12345!", user_type="recruteur")

    def test_notifier_immediate_est_visible(self):
        notifier(self.a, "Bonjour", lien="/x/")
        self.assertEqual(Notification.objects.filter(destinataire=self.a).non_lues().count(), 1)

    def test_notification_differee_cachee_jusqu_a_l_heure(self):
        n = notifier(self.a, "Rappel", envoyer_a=timezone.now() + timedelta(hours=3))
        self.assertFalse(n.est_visible)
        self.assertEqual(Notification.objects.filter(destinataire=self.a).non_lues().count(), 0)
        Notification.objects.update(envoyer_a=timezone.now() - timedelta(seconds=1))
        self.assertEqual(Notification.objects.filter(destinataire=self.a).non_lues().count(), 1)

    def test_annuler_ne_supprime_que_le_futur(self):
        notifier(self.a, "Passée", cle="rappel:entretien:1")
        notifier(self.a, "Future", cle="rappel:entretien:1", envoyer_a=timezone.now() + timedelta(hours=2))
        self.assertEqual(annuler_notifications("rappel:entretien:1"), 1)
        self.assertEqual(Notification.objects.count(), 1)

    def test_email_immediat_et_differe(self):
        notifier(self.a, "Maintenant", par_email=True)
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("alice@test.tn", mail.outbox[0].to)
        n = notifier(self.a, "Plus tard", par_email=True, envoyer_a=timezone.now() + timedelta(hours=1))
        self.assertEqual(len(mail.outbox), 1)
        Notification.objects.filter(pk=n.pk).update(envoyer_a=timezone.now() - timedelta(minutes=1))
        self.assertEqual(envoyer_emails_en_attente(), 1)
        self.assertEqual(len(mail.outbox), 2)
        self.assertEqual(envoyer_emails_en_attente(), 0)  # pas de doublon

    def test_echec_smtp_ne_plante_pas_et_reessaie(self):
        with mock.patch("notifications.services.send_mail", side_effect=OSError("smtp down")):
            n = notifier(self.a, "X", par_email=True)
        n.refresh_from_db()
        self.assertFalse(n.email_envoye)
        self.assertEqual(envoyer_emails_en_attente(), 1)

    def test_context_processor_et_api(self):
        notifier(self.a, "N1")
        notifier(self.a, "N2")
        notifier(self.b, "Pour bob")
        self.client.force_login(self.a)
        r = self.client.get(reverse("notifications:liste"))
        self.assertEqual(r.context["notif_non_lues"], 2)
        data = self.client.get(reverse("notifications:api")).json()
        self.assertEqual(data["non_lues"], 2)
        self.assertEqual(len(data["recentes"]), 2)

    def test_ouvrir_marque_lue_et_redirige(self):
        n = notifier(self.a, "Lien", lien="/offres/")
        self.client.force_login(self.a)
        r = self.client.get(reverse("notifications:ouvrir", args=[n.pk]))
        self.assertRedirects(r, "/offres/", fetch_redirect_response=False)
        n.refresh_from_db()
        self.assertTrue(n.lue)

    def test_ouvrir_refuse_la_notification_d_un_autre(self):
        n = notifier(self.b, "Privée")
        self.client.force_login(self.a)
        self.assertEqual(self.client.get(reverse("notifications:ouvrir", args=[n.pk])).status_code, 404)

    def test_lien_externe_non_suivi(self):
        n = notifier(self.a, "Piège", lien="https://evil.example/phish")
        self.client.force_login(self.a)
        r = self.client.get(reverse("notifications:ouvrir", args=[n.pk]))
        self.assertRedirects(r, reverse("notifications:liste"), fetch_redirect_response=False)

    def test_tout_lire_et_next_sur(self):
        notifier(self.a, "N1")
        self.client.force_login(self.a)
        r = self.client.post(reverse("notifications:tout_lire"), {"next": "https://evil.example"})
        self.assertRedirects(r, reverse("notifications:liste"), fetch_redirect_response=False)
        self.assertEqual(Notification.objects.filter(lue=False).count(), 0)

    def test_login_requis(self):
        r = self.client.get(reverse("notifications:liste"))
        self.assertEqual(r.status_code, 302)

    def test_api_il_y_a_lisible(self):
        notifier(self.a, "Neuve")
        vieille = notifier(self.a, "Vieille")
        Notification.objects.filter(pk=vieille.pk).update(envoyer_a=timezone.now() - timedelta(hours=5))
        self.client.force_login(self.a)
        textes = {n["titre"]: n["il_y_a"] for n in self.client.get(reverse("notifications:api")).json()["recentes"]}
        self.assertEqual(textes["Neuve"], "à l'instant")
        self.assertTrue(textes["Vieille"].startswith("il y a 5"))
