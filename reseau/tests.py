import io
import os
import shutil
import tempfile

from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError, connection, transaction
from django.template import Context, Template
from django.test import TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from PIL import Image

from accounts.models import User
from notifications.models import Notification
from offres.models import Offre

from . import services
from .models import TAILLE_MAX_IMAGE, Amitie, Commentaire, Like, Publication, SuiviEntreprise, valider_taille_image
from .services import ReseauError

MEDIA_TEST = tempfile.mkdtemp(prefix="reseau_media_")


def creer(username, type_utilisateur="candidat", entreprise=""):
    user = User.objects.create_user(
        username, f"{username}@test.tn", "pass12345!", user_type=type_utilisateur,
        first_name=username.capitalize(), last_name="Test",
    )
    if type_utilisateur == "recruteur":
        user.recruteur_profile.entreprise = entreprise or f"Société {username}"
        user.recruteur_profile.save()
    return user


def devenir_amis(a, b):
    services.demander_ami(a, b)
    services.accepter_ami(b, Amitie.objects.get(demandeur=a, destinataire=b))


def png(nom="photo.png", taille=(8, 8)):
    tampon = io.BytesIO()
    Image.new("RGB", taille, "red").save(tampon, "PNG")
    return SimpleUploadedFile(nom, tampon.getvalue(), content_type="image/png")


def notifs(user, **filtre):
    return Notification.objects.filter(destinataire=user, type=Notification.Type.SOCIAL, **filtre)


def notifs_commentaire(user):
    return notifs(user, cle__startswith="reseau:commentaire")


def notifs_mention(user):
    return notifs(user, cle__startswith="reseau:mention")


@override_settings(MEDIA_ROOT=MEDIA_TEST, PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class BaseReseau(TestCase):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(MEDIA_TEST, ignore_errors=True)

    def setUp(self):
        self.alice = creer("alice")
        self.bob = creer("bob")
        self.carla = creer("carla")
        self.acme = creer("acme", "recruteur", "Acme Tech")
        self.admin = User.objects.create_superuser("root", "root@test.tn", "pass12345!")


# =========================================================================== amis


class AmitieTests(BaseReseau):
    def test_demande_puis_acceptation_notifient_chacun(self):
        resultat, amitie = services.demander_ami(self.alice, self.bob)
        self.assertEqual(resultat, "envoyee")
        self.assertEqual(services.relation(self.alice, self.bob)[0], "envoyee")
        self.assertEqual(services.relation(self.bob, self.alice)[0], "recue")
        self.assertEqual(notifs(self.bob).count(), 1)
        self.assertIn("demande d'ami", notifs(self.bob).get().titre)

        services.accepter_ami(self.bob, amitie)
        self.assertEqual(services.relation(self.alice, self.bob)[0], "ami")
        self.assertEqual(services.relation(self.bob, self.alice)[0], "ami")
        self.assertEqual(notifs(self.alice).count(), 1)
        self.assertIn("accepté", notifs(self.alice).get().titre)
        self.assertEqual(set(services.amis_ids(self.alice)), {self.bob.pk})

    def test_seul_le_destinataire_peut_accepter(self):
        _, amitie = services.demander_ami(self.alice, self.bob)
        with self.assertRaises(ReseauError):
            services.accepter_ami(self.alice, amitie)
        with self.assertRaises(ReseauError):
            services.accepter_ami(self.carla, amitie)

    def test_demande_en_double_ne_cree_rien_de_plus(self):
        services.demander_ami(self.alice, self.bob)
        resultat, _ = services.demander_ami(self.alice, self.bob)
        self.assertEqual(resultat, "deja_envoyee")
        self.assertEqual(Amitie.objects.count(), 1)
        self.assertEqual(notifs(self.bob).count(), 1)

    def test_demande_croisee_vaut_acceptation(self):
        services.demander_ami(self.alice, self.bob)
        resultat, _ = services.demander_ami(self.bob, self.alice)
        self.assertEqual(resultat, "acceptee")
        self.assertEqual(Amitie.objects.count(), 1)
        self.assertEqual(services.relation(self.alice, self.bob)[0], "ami")

    def test_impossible_de_s_ajouter_soi_meme(self):
        with self.assertRaises(ReseauError):
            services.demander_ami(self.alice, self.alice)
        with self.assertRaises(ValueError):
            Amitie(demandeur=self.alice, destinataire=self.alice).save()

    def test_unicite_en_base(self):
        Amitie.objects.create(demandeur=self.alice, destinataire=self.bob)
        with self.assertRaises(IntegrityError), transaction.atomic():
            Amitie.objects.create(demandeur=self.alice, destinataire=self.bob)

    def test_les_administrateurs_ne_participent_pas(self):
        with self.assertRaises(ReseauError):
            services.demander_ami(self.alice, self.admin)
        with self.assertRaises(ReseauError):
            services.demander_ami(self.admin, self.alice)

    def test_refuser_annuler_retirer(self):
        _, amitie = services.demander_ami(self.alice, self.bob)
        self.assertEqual(services.retirer_relation(self.bob, amitie), "recue")
        self.assertEqual(Amitie.objects.count(), 0)

        _, amitie = services.demander_ami(self.alice, self.bob)
        self.assertEqual(services.retirer_relation(self.alice, amitie), "envoyee")

        devenir_amis(self.alice, self.bob)
        amitie = Amitie.objects.get()
        with self.assertRaises(ReseauError):
            services.retirer_relation(self.carla, amitie)
        self.assertEqual(services.retirer_relation(self.bob, amitie), "ami")
        self.assertEqual(services.amis_ids(self.alice), set())

    def test_vues_amis(self):
        self.client.force_login(self.alice)
        r = self.client.post(reverse("reseau:ami_demander", args=["bob"]), {"next": reverse("reseau:explorer")})
        self.assertRedirects(r, reverse("reseau:explorer"))
        amitie = Amitie.objects.get()

        # Carla ne peut ni accepter ni annuler la demande d'un autre.
        self.client.force_login(self.carla)
        self.assertEqual(self.client.post(reverse("reseau:ami_accepter", args=[amitie.pk])).status_code, 404)
        self.assertEqual(self.client.post(reverse("reseau:ami_retirer", args=[amitie.pk])).status_code, 404)
        # Alice (l'expéditrice) ne peut pas s'auto-accepter.
        self.client.force_login(self.alice)
        self.assertEqual(self.client.post(reverse("reseau:ami_accepter", args=[amitie.pk])).status_code, 404)

        self.client.force_login(self.bob)
        page = self.client.get(reverse("reseau:amis"))
        self.assertContains(page, "Demandes reçues")
        self.assertContains(page, "Alice Test")
        self.client.post(reverse("reseau:ami_accepter", args=[amitie.pk]))
        amitie.refresh_from_db()
        self.assertEqual(amitie.statut, Amitie.Statut.ACCEPTEE)

    def test_pastille_demandes_en_attente_dans_le_menu(self):
        services.demander_ami(self.alice, self.bob)
        self.client.force_login(self.bob)
        self.assertContains(self.client.get(reverse("reseau:explorer")), 'title="Demandes d\'ami en attente"')
        self.client.force_login(self.alice)
        self.assertNotContains(self.client.get(reverse("reseau:explorer")), 'title="Demandes d\'ami en attente"')


# =========================================================================== suivi d'entreprises


class SuiviTests(BaseReseau):
    def test_suivre_et_ne_plus_suivre(self):
        entreprise = self.acme.recruteur_profile
        self.assertTrue(services.basculer_suivi(self.alice, entreprise))
        self.assertTrue(SuiviEntreprise.objects.filter(abonne=self.alice, entreprise=entreprise).exists())
        self.assertEqual(notifs(self.acme).count(), 1)
        self.assertIn("Acme Tech", notifs(self.acme).get().titre)

        self.assertFalse(services.basculer_suivi(self.alice, entreprise))
        self.assertEqual(SuiviEntreprise.objects.count(), 0)

    def test_se_reabonner_ne_renotifie_pas(self):
        entreprise = self.acme.recruteur_profile
        services.basculer_suivi(self.alice, entreprise)
        services.basculer_suivi(self.alice, entreprise)
        services.basculer_suivi(self.alice, entreprise)
        self.assertEqual(notifs(self.acme).count(), 1)

    def test_on_ne_suit_pas_sa_propre_entreprise(self):
        with self.assertRaises(ReseauError):
            services.basculer_suivi(self.acme, self.acme.recruteur_profile)

    def test_un_admin_ne_suit_pas(self):
        with self.assertRaises(ReseauError):
            services.basculer_suivi(self.admin, self.acme.recruteur_profile)

    def test_vue_suivre(self):
        self.client.force_login(self.alice)
        url = reverse("reseau:suivre", args=[self.acme.recruteur_profile.pk])
        self.assertEqual(self.client.get(url).status_code, 405)  # POST uniquement
        r = self.client.post(url)
        self.assertRedirects(r, reverse("reseau:profil", args=["acme"]))
        self.assertEqual(SuiviEntreprise.objects.count(), 1)
        # Entreprise inexistante : 404. Sa propre entreprise : refusé avec un message, rien n'est créé.
        self.assertEqual(self.client.post(reverse("reseau:suivre", args=[99999])).status_code, 404)
        self.client.force_login(self.acme)
        self.client.post(url)
        self.assertEqual(SuiviEntreprise.objects.filter(abonne=self.acme).count(), 0)

    def test_publication_d_un_recruteur_notifie_les_abonnes_une_seule_fois(self):
        services.basculer_suivi(self.alice, self.acme.recruteur_profile)
        publication = services.publier(self.acme, "Venez travailler avec nous")
        self.assertEqual(notifs(self.alice).count(), 1)
        self.assertEqual(notifs(self.alice).get().lien, publication.get_absolute_url())
        self.assertEqual(notifs(self.bob).count(), 0)  # non abonné
        self.assertEqual(services._notifier_abonnes(publication, "bis"), 0)  # déjà prévenue
        self.assertEqual(notifs(self.alice).count(), 1)

    def test_publication_d_un_candidat_ne_notifie_pas_d_abonnes(self):
        services.publier(self.alice, "Je cherche un stage")
        self.assertEqual(Notification.objects.exclude(destinataire=self.alice).count(), 0)

    def test_nouvelle_offre_ouverte_est_publiee_automatiquement(self):
        services.basculer_suivi(self.alice, self.acme.recruteur_profile)
        offre = Offre.objects.create(
            recruteur=self.acme, titre="Développeur Django", description="…",
            competences_requises="Python, Django", type_contrat="STAGE", localisation="Tunis",
        )
        publication = Publication.objects.get(offre=offre)
        self.assertEqual(publication.auteur, self.acme)
        self.assertIn("Développeur Django", publication.contenu)
        self.assertEqual(notifs(self.alice).count(), 1)
        self.assertIn("nouvelle offre", notifs(self.alice).get().titre)
        # Modifier l'offre ne republie rien.
        offre.titre = "Développeur Django senior"
        offre.save()
        self.assertEqual(Publication.objects.filter(offre=offre).count(), 1)

    def test_offre_fermee_n_est_pas_publiee(self):
        Offre.objects.create(
            recruteur=self.acme, titre="Ancienne offre", description="…", competences_requises="x",
            type_contrat="CDI", statut=Offre.Statut.FERMEE,
        )
        self.assertEqual(Publication.objects.count(), 0)

    def test_supprimer_l_offre_supprime_sa_publication(self):
        offre = Offre.objects.create(
            recruteur=self.acme, titre="Temp", description="…", competences_requises="x", type_contrat="CDI",
        )
        self.assertEqual(Publication.objects.count(), 1)
        offre.delete()
        self.assertEqual(Publication.objects.count(), 0)


# =========================================================================== publications et tags


class PublicationTests(BaseReseau):
    def test_publier_texte(self):
        p = services.publier(self.alice, "  Bonjour tout le monde  ")
        self.assertEqual(p.contenu, "Bonjour tout le monde")
        self.assertEqual(p.get_absolute_url(), reverse("reseau:detail", args=[p.pk]))

    def test_publication_vide_refusee(self):
        with self.assertRaises(ValidationError):
            services.publier(self.alice, "   ")

    def test_texte_trop_long_refuse(self):
        with self.assertRaises(ValidationError):
            services.publier(self.alice, "x" * 2001)

    def test_un_admin_ne_publie_pas(self):
        with self.assertRaises(ReseauError):
            services.publier(self.admin, "Coucou")

    def test_on_ne_peut_identifier_que_ses_amis(self):
        devenir_amis(self.alice, self.bob)
        services.demander_ami(self.alice, self.carla)  # demande seulement envoyée : pas encore amie
        p = services.publier(self.alice, "Hackathon !", identifies=[self.bob, self.carla, self.acme])
        self.assertEqual(set(p.identifies.all()), {self.bob})
        self.assertEqual(notifs(self.bob, titre__contains="identifié").count(), 1)
        self.assertEqual(notifs(self.carla, titre__contains="identifié").count(), 0)
        self.assertEqual(notifs(self.acme, titre__contains="identifié").count(), 0)

    def test_notification_de_tag_pointe_vers_la_publication(self):
        devenir_amis(self.alice, self.bob)
        p = services.publier(self.alice, "Photo du hackathon", identifies=[self.bob])
        n = notifs(self.bob, titre__contains="identifié").get()
        self.assertEqual(n.lien, p.get_absolute_url())
        self.assertEqual(n.cle, f"reseau:tag:{p.pk}:{self.bob.pk}")

    def test_la_personne_identifiee_voit_la_publication_dans_mon_reseau(self):
        devenir_amis(self.alice, self.bob)
        p = services.publier(self.alice, "Tag", identifies=[self.bob])
        # Carla n'est amie avec personne : la publication est dans « Découvrir » mais pas dans son réseau.
        self.assertNotIn(p, list(services.fil_reseau(self.carla)))
        self.assertIn(p, list(services.fil_decouvrir(self.carla)))
        self.assertIn(p, list(services.fil_reseau(self.bob)))

    def test_formulaire_limite_la_liste_aux_amis(self):
        devenir_amis(self.alice, self.bob)
        self.client.force_login(self.alice)
        page = self.client.get(reverse("reseau:fil"))
        self.assertContains(page, "Bob Test")
        self.assertNotContains(page, 'value="%d"' % self.carla.pk)

        # Même en forgeant la requête, Carla (non amie) est refusée par le formulaire.
        r = self.client.post(reverse("reseau:fil"), {"contenu": "Test", "identifies": [self.carla.pk]})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(Publication.objects.count(), 0)

    def test_publier_via_la_page_avec_image_et_tag(self):
        devenir_amis(self.alice, self.bob)
        self.client.force_login(self.alice)
        r = self.client.post(
            reverse("reseau:fil"),
            {"contenu": "Regardez ça", "identifies": [self.bob.pk], "image": png()},
        )
        self.assertRedirects(r, reverse("reseau:fil"))
        p = Publication.objects.get()
        self.assertTrue(p.image.name.startswith("reseau/publications/"))
        self.assertNotIn("photo", p.image.name)  # le nom d'origine n'est pas conservé
        self.assertEqual(list(p.identifies.all()), [self.bob])
        self.assertContains(self.client.get(reverse("reseau:fil")), p.image.url)

    def test_image_trop_lourde_ou_mauvais_format_refuses(self):
        self.client.force_login(self.alice)
        faux = SimpleUploadedFile("script.html", b"<script>alert(1)</script>", content_type="text/html")
        r = self.client.post(reverse("reseau:fil"), {"contenu": "x", "image": faux})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(Publication.objects.count(), 0)

        # Fichier .png qui n'est pas une image.
        faux = SimpleUploadedFile("fausse.png", b"pas une image", content_type="image/png")
        r = self.client.post(reverse("reseau:fil"), {"contenu": "x", "image": faux})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(Publication.objects.count(), 0)

        gros = SimpleUploadedFile("gros.png", b"0" * (TAILLE_MAX_IMAGE + 1))
        with self.assertRaises(ValidationError):
            valider_taille_image(gros)

    def test_publication_sans_texte_mais_avec_image_acceptee(self):
        self.client.force_login(self.alice)
        r = self.client.post(reverse("reseau:fil"), {"contenu": "", "image": png()})
        self.assertRedirects(r, reverse("reseau:fil"))
        self.assertEqual(Publication.objects.count(), 1)

    def test_supprimer_publication_permissions_et_image(self):
        self.client.force_login(self.alice)
        self.client.post(reverse("reseau:fil"), {"contenu": "À supprimer", "image": png()})
        p = Publication.objects.get()
        chemin = p.image.path

        self.client.force_login(self.bob)
        self.assertEqual(self.client.post(reverse("reseau:supprimer_publication", args=[p.pk])).status_code, 403)
        self.assertTrue(Publication.objects.filter(pk=p.pk).exists())

        self.client.force_login(self.alice)
        r = self.client.post(reverse("reseau:supprimer_publication", args=[p.pk]), {"next": reverse("reseau:fil")})
        self.assertRedirects(r, reverse("reseau:fil"))
        self.assertFalse(Publication.objects.exists())
        self.assertFalse(os.path.exists(chemin))

    def test_un_admin_peut_moderer(self):
        p = services.publier(self.alice, "Contenu à modérer")
        self.client.force_login(self.admin)
        self.assertContains(self.client.get(reverse("reseau:fil")), "Supprimer")  # l'admin arrive sur « Découvrir »
        self.client.post(reverse("reseau:supprimer_publication", args=[p.pk]))
        self.assertFalse(Publication.objects.exists())

    def test_un_admin_ne_peut_pas_publier_depuis_la_page(self):
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(reverse("reseau:fil")).status_code, 200)
        self.assertEqual(self.client.post(reverse("reseau:fil"), {"contenu": "x"}).status_code, 403)

    def test_redirection_apres_suppression_ignore_les_sites_externes(self):
        p = services.publier(self.alice, "x")
        self.client.force_login(self.alice)
        r = self.client.post(reverse("reseau:supprimer_publication", args=[p.pk]), {"next": "https://evil.example/"})
        self.assertRedirects(r, reverse("reseau:fil"), fetch_redirect_response=False)

    def test_suppression_depuis_la_page_detail_ramene_au_fil(self):
        p = services.publier(self.alice, "x")
        self.client.force_login(self.alice)
        page = self.client.get(p.get_absolute_url())
        self.assertContains(page, f'name="next" value="{reverse("reseau:fil")}"')

    def test_connexion_requise(self):
        p = services.publier(self.alice, "x")
        for url in (reverse("reseau:fil"), reverse("reseau:amis"), reverse("reseau:explorer"),
                    p.get_absolute_url(), reverse("reseau:profil", args=["alice"])):
            r = self.client.get(url)
            self.assertEqual(r.status_code, 302, url)
            self.assertIn("/connexion", r["Location"])


# =========================================================================== likes


class LikeTests(BaseReseau):
    def setUp(self):
        super().setUp()
        self.p = services.publier(self.alice, "Un texte sur Django et sur Python")

    def test_like_puis_unlike(self):
        self.assertEqual(services.basculer_like(self.bob, self.p), (True, 1))
        self.assertEqual(services.basculer_like(self.carla, self.p), (True, 2))
        self.assertEqual(services.basculer_like(self.bob, self.p), (False, 1))
        self.assertEqual(Like.objects.count(), 1)

    def test_un_seul_like_par_membre_en_base(self):
        Like.objects.create(publication=self.p, utilisateur=self.bob)
        with self.assertRaises(IntegrityError), transaction.atomic():
            Like.objects.create(publication=self.p, utilisateur=self.bob)

    def test_notification_a_l_auteur_sans_doublon_et_pas_pour_soi(self):
        services.basculer_like(self.bob, self.p)
        services.basculer_like(self.bob, self.p)  # unlike
        services.basculer_like(self.bob, self.p)  # re-like
        self.assertEqual(notifs(self.alice).count(), 1)
        self.assertIn("Bob Test a aimé votre publication", notifs(self.alice).get().titre)
        services.basculer_like(self.alice, self.p)  # on s'aime soi-même
        self.assertEqual(notifs(self.alice).count(), 1)

    def test_un_admin_ne_peut_pas_aimer(self):
        with self.assertRaises(ReseauError):
            services.basculer_like(self.admin, self.p)

    def test_vue_ajax_renvoie_du_json(self):
        self.client.force_login(self.bob)
        url = reverse("reseau:aimer", args=[self.p.pk])
        self.assertEqual(self.client.get(url).status_code, 405)
        r = self.client.post(url, HTTP_X_REQUESTED_WITH="XMLHttpRequest")
        self.assertEqual(r.json(), {"aime": True, "nb": 1})
        r = self.client.post(url, HTTP_X_REQUESTED_WITH="XMLHttpRequest")
        self.assertEqual(r.json(), {"aime": False, "nb": 0})

    def test_vue_sans_javascript_redirige(self):
        self.client.force_login(self.bob)
        r = self.client.post(reverse("reseau:aimer", args=[self.p.pk]), {"next": reverse("reseau:fil")})
        self.assertRedirects(r, f"{reverse('reseau:fil')}#pub-{self.p.pk}", fetch_redirect_response=False)

    def test_admin_ajax_refuse_en_403(self):
        self.client.force_login(self.admin)
        r = self.client.post(reverse("reseau:aimer", args=[self.p.pk]), HTTP_X_REQUESTED_WITH="XMLHttpRequest")
        self.assertEqual(r.status_code, 403)

    def test_la_page_affiche_l_etat_du_like(self):
        services.basculer_like(self.bob, self.p)
        self.client.force_login(self.bob)
        self.assertContains(self.client.get(reverse("reseau:fil") + "?onglet=decouvrir"), "Vous aimez")
        self.client.force_login(self.carla)
        page = self.client.get(reverse("reseau:fil") + "?onglet=decouvrir")
        self.assertContains(page, "1 j'aime")
        self.assertNotContains(page, "Vous aimez")


# =========================================================================== commentaires et mentions


class CommentaireTests(BaseReseau):
    def setUp(self):
        super().setUp()
        devenir_amis(self.alice, self.bob)
        self.p = services.publier(self.alice, "Qui a vu l'offre d'Acme ?")

    def test_commenter_notifie_l_auteur_une_fois_par_commentaire(self):
        c = services.commenter(self.bob, self.p, "Moi !")
        self.assertEqual(notifs_commentaire(self.alice).count(), 1)
        n = notifs_commentaire(self.alice).get()
        self.assertIn("a commenté", n.titre)
        self.assertEqual(n.lien, f"{self.p.get_absolute_url()}#commentaire-{c.pk}")
        services.commenter(self.bob, self.p, "Et un deuxième")
        self.assertEqual(notifs_commentaire(self.alice).count(), 2)

    def test_pas_de_notification_si_on_commente_sa_propre_publication(self):
        services.commenter(self.alice, self.p, "Je précise…")
        self.assertEqual(notifs_commentaire(self.alice).count(), 0)

    def test_commentaire_vide_ou_trop_long_refuse(self):
        with self.assertRaises((ReseauError, ValidationError)):
            services.commenter(self.bob, self.p, "   ")
        with self.assertRaises((ReseauError, ValidationError)):
            services.commenter(self.bob, self.p, "x" * 1001)
        self.assertEqual(Commentaire.objects.count(), 0)

    def test_mention_d_un_ami_notifie_et_enregistre(self):
        devenir_amis(self.bob, self.carla)
        c = services.commenter(self.bob, self.p, "@carla regarde ça !")
        self.assertEqual(list(c.identifies.all()), [self.carla])
        n = notifs_mention(self.carla).get()
        self.assertIn("mentionné", n.titre)
        self.assertEqual(n.cle, f"reseau:mention:{c.pk}:{self.carla.pk}")

    def test_mention_d_un_non_ami_reste_du_texte(self):
        c = services.commenter(self.bob, self.p, "@carla regarde ça !")  # Bob n'est pas ami avec Carla
        self.assertEqual(c.identifies.count(), 0)
        self.assertEqual(notifs_mention(self.carla).count(), 0)

    def test_mention_insensible_a_la_casse_et_sans_doublon(self):
        devenir_amis(self.bob, self.carla)
        c = services.commenter(self.bob, self.p, "@Carla et encore @carla, @CARLA !")
        self.assertEqual(c.identifies.count(), 1)
        self.assertEqual(notifs_mention(self.carla).count(), 1)

    def test_les_adresses_email_ne_sont_pas_des_mentions(self):
        devenir_amis(self.bob, self.carla)
        c = services.commenter(self.bob, self.p, "écris à bob@carla.tn")
        self.assertEqual(c.identifies.count(), 0)

    def test_auteur_mentionne_dans_son_post_n_a_qu_une_notification(self):
        c = services.commenter(self.bob, self.p, "Merci @alice")
        self.assertEqual(c.identifies.count(), 1)
        self.assertEqual(notifs_commentaire(self.alice).count(), 1)
        self.assertEqual(notifs_mention(self.alice).count(), 0)  # déjà prévenue par « a commenté »

    def test_filtre_avec_mentions_echappe_le_html(self):
        devenir_amis(self.bob, self.carla)
        c = services.commenter(self.bob, self.p, '<script>alert("x")</script> @carla <b>gras</b>')
        html = Template("{% load reseau_tags %}{{ c|avec_mentions }}").render(Context({"c": c}))
        self.assertNotIn("<script>", html)
        self.assertNotIn("<b>", html)
        self.assertIn("&lt;script&gt;", html)
        self.assertIn('<a class="rs-mention" href="/reseau/profil/carla/">@carla</a>', html)

    def test_vue_commenter_et_supprimer(self):
        self.client.force_login(self.bob)
        r = self.client.post(reverse("reseau:commenter", args=[self.p.pk]), {"contenu": "Super"})
        c = Commentaire.objects.get()
        self.assertRedirects(r, f"{self.p.get_absolute_url()}#commentaire-{c.pk}")

        # Carla (tierce) ne peut pas supprimer ; l'auteur du post et l'auteur du commentaire le peuvent.
        self.client.force_login(self.carla)
        self.assertEqual(self.client.post(reverse("reseau:supprimer_commentaire", args=[c.pk])).status_code, 403)
        self.client.force_login(self.alice)  # propriétaire de la publication
        self.client.post(reverse("reseau:supprimer_commentaire", args=[c.pk]))
        self.assertEqual(Commentaire.objects.count(), 0)

        self.client.force_login(self.bob)
        self.client.post(reverse("reseau:commenter", args=[self.p.pk]), {"contenu": "Encore"})
        self.client.post(reverse("reseau:supprimer_commentaire", args=[Commentaire.objects.get().pk]))
        self.assertEqual(Commentaire.objects.count(), 0)

    def test_commentaire_depuis_le_fil_ramene_au_fil(self):
        self.client.force_login(self.bob)
        r = self.client.post(
            reverse("reseau:commenter", args=[self.p.pk]), {"contenu": "Depuis le fil", "next": reverse("reseau:fil")}
        )
        self.assertRedirects(r, f"{reverse('reseau:fil')}#pub-{self.p.pk}", fetch_redirect_response=False)

    def test_un_admin_ne_peut_pas_commenter(self):
        self.client.force_login(self.admin)
        self.client.post(reverse("reseau:commenter", args=[self.p.pk]), {"contenu": "Hello"})
        self.assertEqual(Commentaire.objects.count(), 0)

    def test_la_page_detail_affiche_les_commentaires_avec_liens_de_mention(self):
        devenir_amis(self.bob, self.carla)
        services.commenter(self.bob, self.p, "@carla viens voir")
        self.client.force_login(self.alice)
        page = self.client.get(self.p.get_absolute_url())
        self.assertContains(page, 'class="rs-mention"')
        self.assertContains(page, "viens voir")


# =========================================================================== fils et profils


class FilTests(BaseReseau):
    def test_mon_reseau_contient_moi_mes_amis_et_les_entreprises_suivies(self):
        devenir_amis(self.alice, self.bob)
        moi = services.publier(self.alice, "Moi")
        ami = services.publier(self.bob, "Mon ami")
        inconnu = services.publier(self.carla, "Un inconnu")
        entreprise = services.publier(self.acme, "Une entreprise")

        fil = list(services.fil_reseau(self.alice))
        self.assertIn(moi, fil)
        self.assertIn(ami, fil)
        self.assertNotIn(inconnu, fil)
        self.assertNotIn(entreprise, fil)

        services.basculer_suivi(self.alice, self.acme.recruteur_profile)
        fil = list(services.fil_reseau(self.alice))
        self.assertIn(entreprise, fil)
        self.assertNotIn(inconnu, fil)

    def test_decouvrir_montre_tout_le_monde(self):
        a = services.publier(self.bob, "Bob")
        b = services.publier(self.acme, "Acme")
        self.assertEqual({p.pk for p in services.fil_decouvrir(self.alice)}, {a.pk, b.pk})

    def test_compteurs_corrects_meme_avec_plusieurs_likes_et_commentaires(self):
        p = services.publier(self.alice, "Compteurs")
        for u in (self.bob, self.carla, self.acme):
            services.basculer_like(u, p)
        for _ in range(3):
            services.commenter(self.bob, p, "salut")
        annotee = services.publications_annotees(self.bob).get(pk=p.pk)
        self.assertEqual(annotee.nb_likes, 3)
        self.assertEqual(annotee.nb_commentaires, 3)
        self.assertTrue(annotee.a_aime)
        self.assertFalse(services.publications_annotees(self.alice).get(pk=p.pk).a_aime)

    def test_apercu_des_commentaires_limite_et_chronologique(self):
        p = services.publier(self.alice, "Beaucoup de commentaires")
        for i in range(5):
            services.commenter(self.bob, p, f"commentaire {i}")
        page = services.preparer_pour_affichage(services.publications_annotees(self.alice, Publication.objects.filter(pk=p.pk)))
        apercu = [c.contenu for c in page[0].apercu_commentaires]
        self.assertEqual(len(apercu), services.NB_COMMENTAIRES_APERCU)
        self.assertEqual(apercu, sorted(apercu))  # du plus ancien au plus récent
        self.assertEqual(apercu[-1], "commentaire 4")

    def test_le_nombre_de_requetes_ne_depend_pas_du_nombre_de_publications(self):
        devenir_amis(self.alice, self.bob)
        self.client.force_login(self.alice)

        def mesurer():
            with CaptureQueriesContext(connection) as c:
                self.client.get(reverse("reseau:fil"))
            return len(c.captured_queries)

        for i in range(2):
            p = services.publier(self.bob, f"Post {i}", identifies=[self.alice])
            services.commenter(self.alice, p, f"@bob un {i}")
            services.basculer_like(self.alice, p)
        avant = mesurer()
        for i in range(2, 8):
            p = services.publier(self.bob, f"Post {i}", identifies=[self.alice])
            services.commenter(self.alice, p, f"@bob un {i}")
            services.basculer_like(self.alice, p)
        self.assertLessEqual(mesurer(), avant)

    def test_pagination(self):
        for i in range(12):
            services.publier(self.alice, f"Post {i}")
        self.client.force_login(self.alice)
        page1 = self.client.get(reverse("reseau:fil"))
        self.assertContains(page1, "Plus anciennes")
        self.assertContains(page1, "Post 11")
        self.assertNotContains(page1, "Post 0<")
        page2 = self.client.get(reverse("reseau:fil") + "?page=2")
        self.assertContains(page2, "Post 0")
        self.assertEqual(self.client.get(reverse("reseau:fil") + "?page=abc").status_code, 200)
        self.assertEqual(self.client.get(reverse("reseau:fil") + "?onglet=nimportequoi").status_code, 200)

    def test_pages_du_reseau_s_affichent_pour_chaque_type_de_compte(self):
        devenir_amis(self.alice, self.bob)
        p = services.publier(self.bob, "Salut", identifies=[self.alice])
        services.commenter(self.alice, p, "Hello @bob")
        Offre.objects.create(
            recruteur=self.acme, titre="Stage IA", description="…", competences_requises="Python", type_contrat="STAGE"
        )
        urls = [
            reverse("reseau:fil"), reverse("reseau:fil") + "?onglet=decouvrir", reverse("reseau:amis"),
            reverse("reseau:explorer"), reverse("reseau:explorer") + "?q=acme", p.get_absolute_url(),
            reverse("reseau:profil", args=["alice"]), reverse("reseau:profil", args=["acme"]),
        ]
        for u in (self.alice, self.acme, self.admin):
            self.client.force_login(u)
            for url in urls:
                self.assertEqual(self.client.get(url).status_code, 200, (u.username, url))


class ProfilTests(BaseReseau):
    def test_profil_recruteur_montre_l_entreprise_et_ses_offres(self):
        Offre.objects.create(
            recruteur=self.acme, titre="Data Scientist", description="…", competences_requises="Python", type_contrat="CDI"
        )
        self.acme.recruteur_profile.secteur = "Informatique"
        self.acme.recruteur_profile.save()
        self.client.force_login(self.alice)
        page = self.client.get(reverse("reseau:profil", args=["acme"]))
        self.assertContains(page, "Acme Tech")
        self.assertContains(page, "Informatique")
        self.assertContains(page, "Offres ouvertes")
        self.assertContains(page, "Data Scientist")
        self.assertContains(page, "+ Suivre")
        services.basculer_suivi(self.alice, self.acme.recruteur_profile)
        page = self.client.get(reverse("reseau:profil", args=["acme"]))
        self.assertContains(page, "✓ Suivie")
        self.assertContains(page, "1</b><span>abonné")

    def test_profil_candidat_ne_montre_ni_email_ni_telephone_ni_cv(self):
        self.bob.telephone = "+21620123456"
        self.bob.save()
        self.bob.candidat_profile.bio = "Passionné d'IA"
        self.bob.candidat_profile.competences = "Python, Django"
        self.bob.candidat_profile.save()
        self.client.force_login(self.alice)
        page = self.client.get(reverse("reseau:profil", args=["bob"]))
        self.assertContains(page, "Passionné d&#x27;IA")
        self.assertContains(page, "Django")
        self.assertNotContains(page, "bob@test.tn")
        self.assertNotContains(page, "20123456")

    def test_profil_d_un_administrateur_est_introuvable_pour_les_membres(self):
        self.client.force_login(self.alice)
        self.assertEqual(self.client.get(reverse("reseau:profil", args=["root"])).status_code, 404)
        self.assertEqual(self.client.get(reverse("reseau:profil", args=["inconnu"])).status_code, 404)

    def test_mon_profil_propose_modifier_et_pas_ajouter(self):
        self.client.force_login(self.alice)
        page = self.client.get(reverse("reseau:profil", args=["alice"]))
        self.assertContains(page, "Modifier mon profil")
        self.assertNotContains(page, "+ Ajouter")

    def test_bouton_ami_suit_l_etat_de_la_relation(self):
        self.client.force_login(self.alice)
        url = reverse("reseau:profil", args=["bob"])
        self.assertContains(self.client.get(url), "+ Ajouter")
        services.demander_ami(self.alice, self.bob)
        self.assertContains(self.client.get(url), "Demande envoyée")
        self.client.force_login(self.bob)
        self.assertContains(self.client.get(reverse("reseau:profil", args=["alice"])), "Accepter")
        services.accepter_ami(self.bob, Amitie.objects.get())
        self.assertContains(self.client.get(reverse("reseau:profil", args=["alice"])), "✓ Amis")

    def test_les_publications_du_profil_sont_celles_de_la_personne(self):
        services.publier(self.bob, "Message de Bob")
        services.publier(self.carla, "Message de Carla")
        self.client.force_login(self.alice)
        page = self.client.get(reverse("reseau:profil", args=["bob"]))
        self.assertContains(page, "Message de Bob")
        self.assertNotContains(page, "Message de Carla")

    def test_statistiques(self):
        devenir_amis(self.alice, self.bob)
        services.publier(self.alice, "x")
        services.basculer_suivi(self.alice, self.acme.recruteur_profile)
        self.assertEqual(
            services.statistiques(self.alice),
            {"nb_amis": 1, "nb_publications": 1, "nb_suivies": 1, "nb_abonnes": None},
        )
        self.assertEqual(services.statistiques(self.acme)["nb_abonnes"], 1)


class ExplorerTests(BaseReseau):
    def test_recherche_entreprises_et_personnes(self):
        self.client.force_login(self.alice)
        page = self.client.get(reverse("reseau:explorer") + "?q=acme")
        self.assertContains(page, "Acme Tech")
        self.assertNotContains(page, "Bob Test")
        page = self.client.get(reverse("reseau:explorer") + "?q=bob")
        self.assertContains(page, "Bob Test")
        self.assertContains(page, "Aucune entreprise ne correspond")

    def test_l_administrateur_n_apparait_jamais(self):
        self.client.force_login(self.alice)
        page = self.client.get(reverse("reseau:explorer") + "?q=root")
        self.assertNotContains(page, "@root")

    def test_on_ne_se_voit_pas_soi_meme(self):
        self.client.force_login(self.alice)
        self.assertNotContains(self.client.get(reverse("reseau:explorer")), "@alice")

    def test_la_recherche_est_echappee(self):
        self.client.force_login(self.alice)
        page = self.client.get(reverse("reseau:explorer"), {"q": "<script>alert(1)</script>"})
        self.assertNotContains(page, "<script>alert(1)</script>")
