from django.test import TestCase
from django.urls import reverse

from accounts.models import CandidatProfile, RecruteurProfile, User
from candidatures.models import Candidature
from matching.models import MatchScore
from offres.models import Offre

MOT_DE_PASSE = "Mdp-solide-2026!"


class BaseDashboardTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.superuser = User.objects.create_superuser("super", "s@x.com", MOT_DE_PASSE)
        cls.staff = User.objects.create_user("staff", password=MOT_DE_PASSE, is_staff=True)
        cls.recruteur = User.objects.create_user(
            "recruteur", password=MOT_DE_PASSE, user_type="recruteur", email="r@x.com"
        )
        RecruteurProfile.objects.create(user=cls.recruteur, entreprise="Acme")
        cls.candidat = User.objects.create_user(
            "candidat", password=MOT_DE_PASSE, user_type="candidat", first_name="Hiba", last_name="Test"
        )
        CandidatProfile.objects.create(user=cls.candidat)
        cls.offre = Offre.objects.create(
            recruteur=cls.recruteur, titre="Développeur Django", description="API web",
            competences_requises="Python, Django", type_contrat="STAGE",
        )
        cls.candidature = Candidature.objects.create(candidat=cls.candidat, offre=cls.offre)

    def connecter(self, username):
        self.client.login(username=username, password=MOT_DE_PASSE)


class PermissionsTests(BaseDashboardTest):
    URLS = [
        "dashboard:accueil", "dashboard:utilisateurs", "dashboard:offres", "dashboard:candidatures",
        "dashboard:utilisateur_creer", "dashboard:offre_creer",
    ]

    def test_anonyme_redirige_vers_la_connexion(self):
        for nom in self.URLS:
            reponse = self.client.get(reverse(nom))
            self.assertEqual(reponse.status_code, 302, nom)
            self.assertIn("connexion", reponse.url, nom)

    def test_candidat_et_recruteur_refuses(self):
        for username in ("candidat", "recruteur"):
            self.connecter(username)
            for nom in self.URLS:
                reponse = self.client.get(reverse(nom))
                self.assertRedirects(
                    reponse, reverse("accounts:dashboard"), fetch_redirect_response=False
                )
            self.client.logout()

    def test_staff_acces_autorise(self):
        self.connecter("staff")
        for nom in self.URLS:
            self.assertEqual(self.client.get(reverse(nom)).status_code, 200, nom)

    def test_post_refuse_pour_un_non_admin(self):
        self.connecter("candidat")
        self.client.post(reverse("dashboard:offre_supprimer", args=[self.offre.pk]))
        self.assertTrue(Offre.objects.filter(pk=self.offre.pk).exists())

    def test_lien_administration_dans_le_menu_pour_le_staff_uniquement(self):
        url = reverse("dashboard:accueil")
        self.connecter("candidat")
        self.assertNotContains(self.client.get(reverse("offres:liste")), url)
        self.client.logout()
        self.connecter("staff")
        self.assertContains(self.client.get(reverse("offres:liste")), url)


class StatistiquesTests(BaseDashboardTest):
    def test_chiffres_et_donnees_des_graphiques(self):
        MatchScore.objects.update_or_create(
            candidat=self.candidat, offre=self.offre,
            defaults={'score': 80, 'score_semantique': 70, 'score_competences': 90},
        )
        self.connecter("super")
        reponse = self.client.get(reverse("dashboard:accueil"))
        self.assertEqual(reponse.status_code, 200)
        ctx = reponse.context
        self.assertEqual(ctx["nb_candidats"], 1)
        self.assertEqual(ctx["nb_recruteurs"], 1)
        self.assertEqual(ctx["nb_offres"], 1)
        self.assertEqual(ctx["nb_candidatures"], 1)
        self.assertEqual(float(ctx["match_moyen"]), 80.0)

        donnees = ctx["donnees_graphiques"]
        self.assertEqual(len(donnees["jours"]), 14)
        self.assertEqual(sum(donnees["candidatures"]), 1)
        # 4 comptes créés dans setUpTestData (super, staff, recruteur, candidat), tous aujourd'hui.
        self.assertEqual(sum(donnees["inscriptions"]), 4)
        self.assertEqual(donnees["inscriptions"][-1], 4)
        self.assertEqual(sum(donnees["statuts"]["valeurs"]), 1)
        self.assertEqual(donnees["top_offres"]["valeurs"], [1])

    def test_page_vide_ne_plante_pas(self):
        Candidature.objects.all().delete()
        Offre.objects.all().delete()
        self.connecter("super")
        reponse = self.client.get(reverse("dashboard:accueil"))
        self.assertEqual(reponse.status_code, 200)
        self.assertIsNone(reponse.context["match_moyen"])


class UtilisateursTests(BaseDashboardTest):
    def donnees_creation(self, **extra):
        donnees = {
            "username": "nouveau", "first_name": "Nou", "last_name": "Veau", "email": "n@x.com",
            "user_type": "candidat", "is_active": "on",
            "password1": MOT_DE_PASSE, "password2": MOT_DE_PASSE,
        }
        donnees.update(extra)
        return donnees

    def test_creation_cree_le_profil_candidat(self):
        self.connecter("super")
        reponse = self.client.post(reverse("dashboard:utilisateur_creer"), self.donnees_creation())
        self.assertRedirects(reponse, reverse("dashboard:utilisateurs"))
        user = User.objects.get(username="nouveau")
        self.assertTrue(user.is_candidat)
        self.assertTrue(CandidatProfile.objects.filter(user=user).exists())
        self.assertTrue(user.check_password(MOT_DE_PASSE))

    def test_creation_recruteur_cree_le_profil_entreprise(self):
        self.connecter("super")
        self.client.post(
            reverse("dashboard:utilisateur_creer"),
            self.donnees_creation(username="rec2", user_type="recruteur"),
        )
        self.assertTrue(RecruteurProfile.objects.filter(user__username="rec2").exists())

    def test_staff_simple_ne_peut_pas_creer_un_admin(self):
        self.connecter("staff")
        self.client.post(reverse("dashboard:utilisateur_creer"), self.donnees_creation(is_staff="on"))
        self.assertFalse(User.objects.get(username="nouveau").is_staff)

    def test_modification_et_nouveau_mot_de_passe(self):
        self.connecter("super")
        reponse = self.client.post(
            reverse("dashboard:utilisateur_modifier", args=[self.candidat.pk]),
            {
                "username": "candidat", "first_name": "Nouveau", "last_name": "Nom",
                "email": "c@x.com", "user_type": "candidat", "is_active": "on",
                "nouveau_mot_de_passe": "Autre-mdp-2026!",
            },
        )
        self.assertRedirects(reponse, reverse("dashboard:utilisateurs"))
        self.candidat.refresh_from_db()
        self.assertEqual(self.candidat.first_name, "Nouveau")
        self.assertTrue(self.candidat.check_password("Autre-mdp-2026!"))

    def test_mot_de_passe_faible_refuse(self):
        self.connecter("super")
        reponse = self.client.post(
            reverse("dashboard:utilisateur_modifier", args=[self.candidat.pk]),
            {"username": "candidat", "user_type": "candidat", "is_active": "on", "nouveau_mot_de_passe": "123"},
        )
        self.assertEqual(reponse.status_code, 200)
        self.candidat.refresh_from_db()
        self.assertTrue(self.candidat.check_password(MOT_DE_PASSE))

    def test_changer_le_type_cree_le_profil_manquant(self):
        self.connecter("super")
        self.client.post(
            reverse("dashboard:utilisateur_modifier", args=[self.candidat.pk]),
            {"username": "candidat", "user_type": "recruteur", "is_active": "on"},
        )
        self.assertTrue(RecruteurProfile.objects.filter(user=self.candidat).exists())

    def test_on_ne_peut_pas_se_retirer_ses_droits(self):
        self.connecter("staff")
        self.client.post(
            reverse("dashboard:utilisateur_modifier", args=[self.staff.pk]),
            {"username": "staff", "user_type": ""},  # is_staff / is_active absents
        )
        self.staff.refresh_from_db()
        self.assertTrue(self.staff.is_staff)
        self.assertTrue(self.staff.is_active)

    def test_superuser_peut_creer_un_administrateur_via_le_type_admin(self):
        self.connecter("super")
        self.client.post(reverse("dashboard:utilisateur_creer"), self.donnees_creation(username="adm2", user_type="admin"))
        adm = User.objects.get(username="adm2")
        self.assertTrue(adm.is_staff and adm.is_admin)

    def test_admin_simple_ne_peut_pas_se_creer_un_collegue_admin(self):
        """Pas d'escalade de privilèges : le type « admin » est réservé aux super-utilisateurs."""
        self.connecter("staff")
        self.client.post(reverse("dashboard:utilisateur_creer"), self.donnees_creation(username="adm3", user_type="admin"))
        self.assertFalse(User.objects.filter(username="adm3").exists())  # choix invalide -> formulaire refusé

    def test_suppression_utilisateur(self):
        self.connecter("super")
        self.client.post(reverse("dashboard:utilisateur_supprimer", args=[self.candidat.pk]))
        self.assertFalse(User.objects.filter(pk=self.candidat.pk).exists())
        self.assertFalse(Candidature.objects.filter(pk=self.candidature.pk).exists())

    def test_on_ne_peut_pas_supprimer_son_propre_compte(self):
        self.connecter("super")
        self.client.post(reverse("dashboard:utilisateur_supprimer", args=[self.superuser.pk]))
        self.assertTrue(User.objects.filter(pk=self.superuser.pk).exists())

    def test_dernier_superuser_protege(self):
        autre = User.objects.create_superuser("super2", "s2@x.com", MOT_DE_PASSE)
        self.connecter("super2")
        # super2 supprime super : autorisé (il reste super2)...
        self.client.post(reverse("dashboard:utilisateur_supprimer", args=[self.superuser.pk]))
        self.assertFalse(User.objects.filter(pk=self.superuser.pk).exists())
        # ... mais le dernier superuser ne peut pas être supprimé (même par erreur d'URL)
        self.client.post(reverse("dashboard:utilisateur_supprimer", args=[autre.pk]))
        self.assertTrue(User.objects.filter(pk=autre.pk).exists())

    def test_staff_simple_ne_voit_pas_les_superusers(self):
        self.connecter("staff")
        reponse = self.client.get(reverse("dashboard:utilisateurs"))
        noms = [u.username for u in reponse.context["utilisateurs"]]
        self.assertNotIn("super", noms)
        reponse = self.client.get(reverse("dashboard:utilisateur_modifier", args=[self.superuser.pk]))
        self.assertEqual(reponse.status_code, 404)

    def test_recherche_et_filtre_par_type(self):
        self.connecter("super")
        reponse = self.client.get(reverse("dashboard:utilisateurs"), {"q": "hiba"})
        self.assertEqual([u.username for u in reponse.context["utilisateurs"]], ["candidat"])
        reponse = self.client.get(reverse("dashboard:utilisateurs"), {"type": "recruteur"})
        self.assertEqual([u.username for u in reponse.context["utilisateurs"]], ["recruteur"])
        reponse = self.client.get(reverse("dashboard:utilisateurs"), {"type": "admin"})
        self.assertEqual({u.username for u in reponse.context["utilisateurs"]}, {"super", "staff"})

    def test_pagination(self):
        for i in range(20):
            User.objects.create_user(f"bulk{i}", password=MOT_DE_PASSE)
        self.connecter("super")
        reponse = self.client.get(reverse("dashboard:utilisateurs"), {"q": "bulk"})
        self.assertEqual(len(reponse.context["utilisateurs"]), 15)
        reponse = self.client.get(reverse("dashboard:utilisateurs"), {"q": "bulk", "page": 2})
        self.assertEqual(len(reponse.context["utilisateurs"]), 5)
        self.assertContains(reponse, "q=bulk")  # filtre conservé dans la pagination


class OffresTests(BaseDashboardTest):
    def donnees(self, **extra):
        donnees = {
            "recruteur": self.recruteur.pk, "titre": "Data Scientist", "description": "ML",
            "competences_requises": "Python, SQL", "type_contrat": "CDI",
            "localisation": "Tunis", "statut": "ouverte",
        }
        donnees.update(extra)
        return donnees

    def test_creation(self):
        self.connecter("staff")
        reponse = self.client.post(reverse("dashboard:offre_creer"), self.donnees())
        self.assertRedirects(reponse, reverse("dashboard:offres"))
        self.assertTrue(Offre.objects.filter(titre="Data Scientist", recruteur=self.recruteur).exists())

    def test_le_recruteur_doit_etre_un_recruteur(self):
        self.connecter("staff")
        reponse = self.client.post(
            reverse("dashboard:offre_creer"), self.donnees(recruteur=self.candidat.pk)
        )
        self.assertEqual(reponse.status_code, 200)
        self.assertFalse(Offre.objects.filter(titre="Data Scientist").exists())

    def test_modification_et_fermeture(self):
        self.connecter("staff")
        self.client.post(
            reverse("dashboard:offre_modifier", args=[self.offre.pk]),
            self.donnees(titre="Titre modifié", statut="fermee"),
        )
        self.offre.refresh_from_db()
        self.assertEqual(self.offre.titre, "Titre modifié")
        self.assertEqual(self.offre.statut, "fermee")

    def test_suppression_supprime_les_candidatures(self):
        self.connecter("staff")
        self.client.post(reverse("dashboard:offre_supprimer", args=[self.offre.pk]))
        self.assertFalse(Offre.objects.exists())
        self.assertFalse(Candidature.objects.exists())

    def test_liste_avec_nombre_de_candidatures_et_filtres(self):
        self.connecter("staff")
        reponse = self.client.get(reverse("dashboard:offres"), {"q": "acme"})
        self.assertEqual([o.nb_candidatures for o in reponse.context["offres"]], [1])
        reponse = self.client.get(reverse("dashboard:offres"), {"statut": "fermee"})
        self.assertEqual(len(reponse.context["offres"]), 0)


class CandidaturesTests(BaseDashboardTest):
    def test_liste_avec_score_de_matching(self):
        MatchScore.objects.update_or_create(
            candidat=self.candidat, offre=self.offre,
            defaults={'score': 72, 'score_semantique': 60, 'score_competences': 80},
        )
        self.connecter("staff")
        reponse = self.client.get(reverse("dashboard:candidatures"))
        self.assertEqual(float(reponse.context["candidatures"][0].score_matching), 72.0)
        self.assertContains(reponse, "72/100")

    def test_liste_sans_score_de_matching(self):
        MatchScore.objects.all().delete()
        self.connecter("staff")
        reponse = self.client.get(reverse("dashboard:candidatures"))
        self.assertIsNone(reponse.context["candidatures"][0].score_matching)

    def test_filtres(self):
        self.connecter("staff")
        url = reverse("dashboard:candidatures")
        self.assertEqual(len(self.client.get(url, {"statut": "retenue"}).context["candidatures"]), 0)
        self.assertEqual(len(self.client.get(url, {"statut": "en_cours"}).context["candidatures"]), 1)
        self.assertEqual(len(self.client.get(url, {"offre": self.offre.pk}).context["candidatures"]), 1)
        self.assertEqual(len(self.client.get(url, {"offre": "abc"}).context["candidatures"]), 1)
        self.assertEqual(len(self.client.get(url, {"q": "introuvable"}).context["candidatures"]), 0)

    def test_modification_du_statut(self):
        self.connecter("staff")
        reponse = self.client.post(
            reverse("dashboard:candidature_modifier", args=[self.candidature.pk]), {"statut": "retenue"}
        )
        self.assertRedirects(reponse, reverse("dashboard:candidatures"))
        self.candidature.refresh_from_db()
        self.assertEqual(self.candidature.statut, "retenue")

    def test_statut_invalide_refuse(self):
        self.connecter("staff")
        self.client.post(
            reverse("dashboard:candidature_modifier", args=[self.candidature.pk]), {"statut": "nimporte"}
        )
        self.candidature.refresh_from_db()
        self.assertEqual(self.candidature.statut, "en_cours")

    def test_suppression(self):
        self.connecter("staff")
        self.client.post(reverse("dashboard:candidature_supprimer", args=[self.candidature.pk]))
        self.assertFalse(Candidature.objects.exists())
