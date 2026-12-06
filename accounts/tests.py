import re
from datetime import timedelta
from unittest import mock

from django.core import mail
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from . import telephone as tel
from . import verification
from .models import CandidatProfile, CodeTelephone, RecruteurProfile, User

MDP = "Zx9!secretPass"


def donnees_inscription(**extra):
    d = {"username": "nouveau", "first_name": "Nour", "last_name": "N", "email": "nour@test.tn",
         "telephone": "20 123 456", "user_type": "candidat", "password1": MDP, "password2": MDP}
    d.update(extra)
    return d


class NormalisationTelephone(TestCase):
    def test_formats_acceptes(self):
        for brut in ("20123456", "20 123 456", "+216 20 123 456", "00216 20123456", "216 20123456", "(20)-123.456"):
            self.assertEqual(tel.normaliser_telephone(brut), "+21620123456", brut)
        self.assertEqual(tel.normaliser_telephone("+33 6 12 34 56 78"), "+33612345678")

    def test_formats_refuses(self):
        for brut in ("", "abc", "123", "12345678", "+216 12345678", "+216 2012345", "+0 123456789", "+2161234567890123456"):
            with self.assertRaises(ValueError, msg=brut):
                tel.normaliser_telephone(brut)


class InscriptionEtVerificationEmail(TestCase):
    def setUp(self):
        cache.clear()

    def inscrire(self, **extra):
        return self.client.post(reverse("accounts:inscription"), donnees_inscription(**extra))

    def test_inscription_cree_compte_non_verifie_envoie_mail_sans_connecter(self):
        r = self.inscrire()
        self.assertRedirects(r, reverse("accounts:email_envoye"))
        u = User.objects.get(username="nouveau")
        self.assertFalse(u.email_verifie)
        self.assertFalse(u.telephone_verifie)
        self.assertEqual(u.telephone, "+21620123456")
        self.assertTrue(CandidatProfile.objects.filter(user=u).exists())  # profil créé par le signal
        self.assertNotIn("_auth_user_id", self.client.session)
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("/verifier-email/", mail.outbox[0].body)

    def test_inscription_recruteur_cree_profil_entreprise(self):
        self.inscrire(user_type="recruteur", username="rec1", email="r@t.tn")
        self.assertEqual(RecruteurProfile.objects.get(user__username="rec1").entreprise, "Entreprise de rec1")

    def test_email_deja_utilise_refuse_insensible_a_la_casse(self):
        self.inscrire()
        r = self.inscrire(username="autre", email="NOUR@test.tn")
        self.assertContains(r, "existe déjà")
        self.assertEqual(User.objects.filter(username="autre").count(), 0)

    def test_telephone_invalide_refuse(self):
        r = self.inscrire(telephone="123")
        self.assertContains(r, "invalide")
        self.assertFalse(User.objects.exists())

    def test_pas_d_inscription_admin(self):
        r = self.inscrire(user_type="admin")
        self.assertFalse(User.objects.exists())
        self.assertEqual(r.status_code, 200)

    def test_connexion_refusee_tant_que_email_non_confirme(self):
        self.inscrire()
        r = self.client.post(reverse("accounts:login"), {"username": "nouveau", "password": MDP})
        self.assertContains(r, "pas encore confirmée")
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_lien_de_verification_puis_connexion(self):
        self.inscrire()
        lien = re.search(r"http://[^\s]+/verifier-email/[^\s]+", mail.outbox[0].body).group(0)
        r = self.client.get(lien.replace("http://127.0.0.1:8000", ""))
        self.assertRedirects(r, reverse("accounts:login"))
        self.assertTrue(User.objects.get(username="nouveau").email_verifie)
        r = self.client.post(reverse("accounts:login"), {"username": "nouveau", "password": MDP})
        self.assertRedirects(r, reverse("accounts:dashboard"), fetch_redirect_response=False)

    def test_lien_falsifie_ou_expire_ou_perime(self):
        self.inscrire()
        u = User.objects.get(username="nouveau")
        self.assertEqual(self.client.get(reverse("accounts:verifier_email", args=["n-importe-quoi"])).status_code, 400)
        token = verification.creer_token(u)
        with mock.patch("django.core.signing.time.time", return_value=timezone.now().timestamp() + 4 * 86400):
            self.assertIsNone(verification.lire_token(token))
        u.email = "autre@test.tn"
        u.save()
        self.assertIsNone(verification.lire_token(token))  # l'e-mail a changé : ancien lien mort

    def test_renvoyer_lien_generique_et_limite(self):
        self.inscrire()
        mail.outbox.clear()
        url = reverse("accounts:renvoyer_verification")
        r = self.client.post(url, {"email": "nour@test.tn"})
        self.assertContains(r, "Si un compte")
        self.assertEqual(len(mail.outbox), 1)
        self.client.post(url, {"email": "nour@test.tn"})  # dans la minute : pas de 2e mail
        self.assertEqual(len(mail.outbox), 1)
        r = self.client.post(url, {"email": "inconnu@test.tn"})  # même réponse pour une adresse inconnue
        self.assertContains(r, "Si un compte")
        self.assertEqual(len(mail.outbox), 1)

    def test_staff_peut_se_connecter_sans_verification(self):
        User.objects.create_user("staff", "s@t.tn", MDP, is_staff=True)
        r = self.client.post(reverse("accounts:login"), {"username": "staff", "password": MDP})
        self.assertEqual(r.status_code, 302)


class ComptesEtRoles(TestCase):
    def test_superuser_devient_admin_verifie(self):
        su = User.objects.create_superuser("root", "root@t.tn", MDP)
        su.refresh_from_db()
        self.assertEqual(su.user_type, User.UserType.ADMIN)
        self.assertTrue(su.email_verifie)
        self.assertTrue(su.is_admin)
        self.assertFalse(CandidatProfile.objects.filter(user=su).exists())

    def test_comptes_crees_hors_formulaire_ont_leur_profil(self):
        c = User.objects.create_user("c", "c@t.tn", MDP, user_type="candidat")
        r = User.objects.create_user("r", "r@t.tn", MDP, user_type="recruteur")
        self.assertTrue(hasattr(c, "candidat_profile"))
        self.assertTrue(hasattr(r, "recruteur_profile"))

    def test_dashboard_admin_redirige_vers_le_dashboard_d_amine(self):
        User.objects.create_superuser("root", "root@t.tn", MDP)
        self.client.login(username="root", password=MDP)
        r = self.client.get(reverse("accounts:dashboard"))
        self.assertRedirects(r, reverse("dashboard:accueil"), fetch_redirect_response=False)

    @override_settings(ADMIN_HOME_URL_NAME="home")
    def test_dashboard_admin_url_configurable(self):
        User.objects.create_superuser("root", "root@t.tn", MDP)
        self.client.login(username="root", password=MDP)
        self.assertRedirects(self.client.get(reverse("accounts:dashboard")), reverse("home"), fetch_redirect_response=False)

    def test_decorateur_admin_required(self):
        from django.http import HttpResponse
        from django.test import RequestFactory
        from django.contrib.messages.storage.fallback import FallbackStorage
        from .decorators import admin_required, telephone_verifie_required

        vue = admin_required(lambda request: HttpResponse("ok"))
        rf = RequestFactory()
        for user, attendu in ((User.objects.create_user("c", "c@t.tn", MDP, user_type="candidat"), 302),
                              (User.objects.create_superuser("root", "r@t.tn", MDP), 200)):
            req = rf.get("/x/")
            req.user = user
            req.session = {}
            req._messages = FallbackStorage(req)
            self.assertEqual(vue(req).status_code, attendu)
        vue_tel = telephone_verifie_required(lambda request: HttpResponse("ok"))
        c = User.objects.get(username="c")
        req = rf.get("/x/"); req.user = c; req.session = {}; req._messages = FallbackStorage(req)
        self.assertEqual(vue_tel(req).status_code, 302)
        c.telephone_verifie = True
        self.assertEqual(vue_tel(req).status_code, 200)

    def test_candidat_ne_voit_pas_le_dashboard_recruteur_et_inversement(self):
        User.objects.create_user("c", "c@t.tn", MDP, user_type="candidat", email_verifie=True)
        self.client.login(username="c", password=MDP)
        r = self.client.get(reverse("accounts:dashboard"))
        self.assertTemplateUsed(r, "accounts/dashboard_candidat.html")


@override_settings(DEBUG=True)
class VerificationTelephone(TestCase):
    def setUp(self):
        cache.clear()
        self.u = User.objects.create_user("c", "c@t.tn", MDP, user_type="candidat", email_verifie=True)
        self.client.force_login(self.u)
        self.url = reverse("accounts:telephone")

    def envoyer(self, numero="20 123 456"):
        return self.client.post(self.url, {"action": "envoyer", "telephone": numero}, follow=True)

    def code_envoye(self, r):
        return re.search(r"Votre code est (\d{6})", " ".join(str(m) for m in r.context["messages"])).group(1)

    def test_parcours_complet(self):
        r = self.envoyer()
        code = self.code_envoye(r)
        self.assertEqual(CodeTelephone.objects.count(), 1)
        self.assertNotIn(code, CodeTelephone.objects.get().code_hash)  # jamais en clair
        r = self.client.post(self.url, {"action": "verifier", "code": code}, follow=True)
        self.u.refresh_from_db()
        self.assertTrue(self.u.telephone_verifie)
        self.assertEqual(self.u.telephone, "+21620123456")
        self.assertContains(r, "vérifié")

    def test_mauvais_code_puis_blocage_apres_5_essais(self):
        code = self.code_envoye(self.envoyer())
        faux = "000000" if code != "000000" else "111111"
        for restant in (4, 3, 2, 1, 0):
            r = self.client.post(self.url, {"action": "verifier", "code": faux}, follow=True)
            self.assertContains(r, f"Il vous reste {restant} essai")
        # 6e essai avec le BON code : bloqué
        r = self.client.post(self.url, {"action": "verifier", "code": code}, follow=True)
        self.assertContains(r, "Trop d")
        self.u.refresh_from_db()
        self.assertFalse(self.u.telephone_verifie)

    def test_code_expire(self):
        code = self.code_envoye(self.envoyer())
        CodeTelephone.objects.update(expire_le=timezone.now() - timedelta(seconds=1))
        r = self.client.post(self.url, {"action": "verifier", "code": code}, follow=True)
        self.assertContains(r, "Aucun code valide")

    def test_anti_spam_renvoi_et_plafond_horaire(self):
        self.envoyer()
        r = self.envoyer()
        self.assertContains(r, "Patientez")
        CodeTelephone.objects.update(cree_le=timezone.now() - timedelta(minutes=5))
        for _ in range(4):  # 5 codes dans l'heure au total
            CodeTelephone.objects.create(user=self.u, telephone="+21620123456", code_hash="x",
                                         expire_le=timezone.now())
        CodeTelephone.objects.update(cree_le=timezone.now() - timedelta(minutes=5))
        self.assertContains(self.envoyer(), "Trop de codes")

    def test_nouveau_code_invalide_l_ancien(self):
        premier = self.code_envoye(self.envoyer())
        CodeTelephone.objects.update(cree_le=timezone.now() - timedelta(minutes=2))
        second = self.code_envoye(self.envoyer())
        if premier != second:
            r = self.client.post(self.url, {"action": "verifier", "code": premier}, follow=True)
            self.assertContains(r, "Code incorrect")

    def test_numero_invalide(self):
        self.assertContains(self.envoyer("123"), "Numéro invalide")
        self.assertFalse(CodeTelephone.objects.exists())

    def test_numero_deja_verifie_ailleurs(self):
        User.objects.create_user("autre", "a@t.tn", MDP, telephone="+21620123456", telephone_verifie=True)
        self.assertContains(self.envoyer(), "déjà vérifié")
        self.assertFalse(CodeTelephone.objects.exists())

    def test_changer_de_numero_retire_la_verification(self):
        self.u.telephone, self.u.telephone_verifie = "+21620123456", True
        self.u.save()
        self.client.post(self.url, {"action": "envoyer", "telephone": "+216 98 765 432"})
        self.u.refresh_from_db()
        self.assertFalse(self.u.telephone_verifie)
        self.assertEqual(self.u.telephone, "+21698765432")

    def test_le_code_est_lie_au_numero(self):
        code = self.code_envoye(self.envoyer())
        CodeTelephone.objects.update(telephone="+21698765432")  # numéro différent de celui haché
        r = self.client.post(self.url, {"action": "verifier", "code": code}, follow=True)
        self.assertContains(r, "Code incorrect")

    def test_login_requis(self):
        self.client.logout()
        self.assertEqual(self.client.get(self.url).status_code, 302)

    @override_settings(DEBUG=False)
    def test_hors_debug_le_code_n_est_jamais_affiche(self):
        r = self.envoyer()
        self.assertNotContains(r, "Votre code est")

    def test_bandeau_visible_tant_que_non_verifie(self):
        r = self.client.get(reverse("accounts:dashboard"))
        self.assertContains(r, "Vérifiez votre numéro")
        self.u.telephone_verifie = True
        self.u.save()
        self.assertNotContains(self.client.get(reverse("accounts:dashboard")), "Vérifiez votre numéro")


class SmsEtMotDePasse(TestCase):
    def test_backend_twilio_non_configure(self):
        from .sms import SMSError, TwilioSMS
        with override_settings(TWILIO_ACCOUNT_SID="", TWILIO_AUTH_TOKEN="", TWILIO_FROM=""):
            with self.assertRaises(SMSError):
                TwilioSMS().envoyer("+21620123456", "x")

    def test_backend_twilio_appel_http(self):
        from .sms import TwilioSMS
        with override_settings(TWILIO_ACCOUNT_SID="ACx", TWILIO_AUTH_TOKEN="tok", TWILIO_FROM="+1555"):
            with mock.patch("accounts.sms.urllib.request.urlopen") as m:
                m.return_value.__enter__.return_value.read.return_value = b"{}"
                TwilioSMS().envoyer("+21620123456", "Code 123456")
            requete = m.call_args[0][0]
            self.assertTrue(requete.full_url.endswith("/Accounts/ACx/Messages.json"))
            self.assertIn(b"Code+123456", requete.data)
            self.assertTrue(requete.get_header("Authorization").startswith("Basic "))

    def test_mot_de_passe_oublie_de_bout_en_bout(self):
        User.objects.create_user("c", "c@t.tn", MDP, user_type="candidat", email_verifie=True)
        r = self.client.post(reverse("accounts:mdp_oublie"), {"email": "c@t.tn"})
        self.assertRedirects(r, reverse("accounts:mdp_oublie_envoye"))
        lien = re.search(r"http://testserver(/comptes/mot-de-passe/reinitialiser/[^\s]+)", mail.outbox[0].body).group(1)
        r = self.client.get(lien, follow=True)
        post_url = r.redirect_chain[-1][0]
        nouveau = "NouveauMdp!2026x"
        r = self.client.post(post_url, {"new_password1": nouveau, "new_password2": nouveau})
        self.assertRedirects(r, reverse("accounts:mdp_reinitialise"))
        self.assertTrue(self.client.login(username="c", password=nouveau))

    def test_changer_mot_de_passe(self):
        User.objects.create_user("c", "c@t.tn", MDP, user_type="candidat", email_verifie=True)
        self.client.login(username="c", password=MDP)
        r = self.client.post(reverse("accounts:mdp_changer"),
                             {"old_password": MDP, "new_password1": "Autre!Mdp2026", "new_password2": "Autre!Mdp2026"})
        self.assertRedirects(r, reverse("accounts:mdp_change_ok"))


class CrudProfils(TestCase):
    def setUp(self):
        self.c = User.objects.create_user("c", "c@t.tn", MDP, user_type="candidat", first_name="Cam", last_name="C",
                                          email_verifie=True, telephone="+21620123456", telephone_verifie=True)
        self.r = User.objects.create_user("r", "r@t.tn", MDP, user_type="recruteur", first_name="Rim", last_name="R", email_verifie=True)

    def donnees_candidat(self, **extra):
        d = {"first_name": "Cam", "last_name": "C", "email": "c@t.tn", "telephone": "+216 20 123 456",
             "bio": "Dev", "competences": "Python, Django", "formation": "TEK-UP"}
        d.update(extra)
        return d

    def test_mon_profil_s_affiche_pour_chaque_role(self):
        for user in (self.c, self.r):
            self.client.force_login(user)
            r = self.client.get(reverse("accounts:mon_profil"))
            self.assertContains(r, user.first_name)
        self.client.force_login(self.c)
        self.assertContains(self.client.get(reverse("accounts:mon_profil")), "✔ vérifié")

    def test_modifier_profil_candidat_sans_changer_les_coordonnees_garde_les_verifications(self):
        self.client.force_login(self.c)
        r = self.client.post(reverse("accounts:modifier_profil_candidat"), self.donnees_candidat(bio="Nouvelle bio"))
        self.assertRedirects(r, reverse("accounts:mon_profil"))
        self.c.refresh_from_db()
        self.assertEqual(self.c.candidat_profile.bio, "Nouvelle bio")
        self.assertTrue(self.c.email_verifie and self.c.telephone_verifie)
        self.assertEqual(len(mail.outbox), 0)

    def test_changer_email_retire_la_verification_et_renvoie_un_lien(self):
        self.client.force_login(self.c)
        self.client.post(reverse("accounts:modifier_profil_candidat"), self.donnees_candidat(email="NEW@t.tn"))
        self.c.refresh_from_db()
        self.assertEqual(self.c.email, "new@t.tn")
        self.assertFalse(self.c.email_verifie)
        self.assertEqual(mail.outbox[0].to, ["new@t.tn"])
        self.assertIsNotNone(verification.lire_token(verification.creer_token(self.c)))

    def test_changer_telephone_retire_la_verification_et_envoie_vers_la_page_sms(self):
        self.client.force_login(self.c)
        r = self.client.post(reverse("accounts:modifier_profil_candidat"), self.donnees_candidat(telephone="98 765 432"))
        self.assertRedirects(r, reverse("accounts:telephone"))
        self.c.refresh_from_db()
        self.assertEqual(self.c.telephone, "+21698765432")
        self.assertFalse(self.c.telephone_verifie)

    def test_email_deja_pris_refuse(self):
        self.client.force_login(self.c)
        r = self.client.post(reverse("accounts:modifier_profil_candidat"), self.donnees_candidat(email="R@t.tn"))
        self.assertContains(r, "utilise déjà")
        self.c.refresh_from_db()
        self.assertEqual(self.c.email, "c@t.tn")

    def test_modifier_profil_recruteur(self):
        self.client.force_login(self.r)
        r = self.client.post(reverse("accounts:modifier_profil_recruteur"), {
            "first_name": "Rim", "last_name": "R", "email": "r@t.tn", "telephone": "+216 98 765 432",
            "entreprise": "Acme", "secteur": "IT", "description": "Super", "site_web": "https://acme.tn"})
        self.assertRedirects(r, reverse("accounts:telephone"))
        self.assertEqual(self.r.recruteur_profile.__class__.objects.get(user=self.r).entreprise, "Acme")

    def test_cv_doit_etre_un_pdf_de_moins_de_5mo(self):
        from django.core.files.uploadedfile import SimpleUploadedFile
        self.client.force_login(self.c)
        r = self.client.post(reverse("accounts:modifier_profil_candidat"),
                             {**self.donnees_candidat(), "cv": SimpleUploadedFile("cv.exe", b"MZ")})
        self.assertContains(r, "fichier PDF")
        gros = SimpleUploadedFile("cv.pdf", b"%PDF" + b"0" * (5 * 1024 * 1024 + 1))
        r = self.client.post(reverse("accounts:modifier_profil_candidat"), {**self.donnees_candidat(), "cv": gros})
        self.assertContains(r, "5 Mo")

    def test_un_recruteur_n_accede_pas_au_formulaire_candidat(self):
        self.client.force_login(self.r)
        r = self.client.get(reverse("accounts:modifier_profil_candidat"), follow=True)
        self.assertEqual(r.redirect_chain[-1][0], reverse("accounts:modifier_profil_recruteur"))

    def test_suppression_de_compte_exige_le_bon_mot_de_passe(self):
        self.client.force_login(self.c)
        r = self.client.post(reverse("accounts:supprimer_compte"), {"mot_de_passe": "faux"})
        self.assertContains(r, "incorrect")
        self.assertTrue(User.objects.filter(pk=self.c.pk).exists())

    def test_suppression_en_cascade(self):
        from candidatures.models import Candidature
        from entretiens.models import Entretien
        from notifications.services import notifier
        from offres.models import Offre
        offre = Offre.objects.create(recruteur=self.r, titre="T", description="d", competences_requises="x", type_contrat="CDI")
        cand = Candidature.objects.create(candidat=self.c, offre=offre)
        Entretien.objects.create(candidature=cand, debut=timezone.now() + timedelta(days=2))
        notifier(self.c, "Salut")
        self.client.force_login(self.c)
        r = self.client.post(reverse("accounts:supprimer_compte"), {"mot_de_passe": MDP})
        self.assertRedirects(r, reverse("home"), fetch_redirect_response=False)
        self.assertFalse(User.objects.filter(pk=self.c.pk).exists())
        self.assertFalse(Candidature.objects.exists() or Entretien.objects.exists())
        self.assertTrue(Offre.objects.exists())  # l'offre du recruteur reste
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_suppression_compte_recruteur_supprime_ses_offres(self):
        from offres.models import Offre
        Offre.objects.create(recruteur=self.r, titre="T", description="d", competences_requises="x", type_contrat="CDI")
        self.client.force_login(self.r)
        self.client.post(reverse("accounts:supprimer_compte"), {"mot_de_passe": MDP})
        self.assertFalse(Offre.objects.exists())

    def test_superuser_ne_peut_pas_se_supprimer(self):
        su = User.objects.create_superuser("root", "root@t.tn", MDP)
        self.client.force_login(su)
        self.client.post(reverse("accounts:supprimer_compte"), {"mot_de_passe": MDP})
        self.assertTrue(User.objects.filter(pk=su.pk).exists())

    def test_recruteur_voit_le_telephone_du_candidat_sur_la_fiche(self):
        """Régression : l'ancien template lit profil.telephone (désormais une propriété)."""
        from candidatures.models import Candidature
        from offres.models import Offre
        offre = Offre.objects.create(recruteur=self.r, titre="T", description="d", competences_requises="x", type_contrat="CDI")
        cand = Candidature.objects.create(candidat=self.c, offre=offre)
        self.client.force_login(self.r)
        r = self.client.get(reverse("candidatures:detail", args=[cand.pk]))
        self.assertContains(r, "+21620123456")
        self.assertContains(r, "Planifier un entretien")
