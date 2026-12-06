from datetime import datetime, time, timedelta
from datetime import timezone as dt_timezone
from io import StringIO

from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from accounts.models import RecruteurProfile, User
from candidatures.models import Candidature
from notifications.models import Notification
from offres.models import Offre

from . import services
from .models import Disponibilite, Entretien


def prochain(jour_semaine, heure, minute=0, min_jours=3):
    """Prochaine date (heure locale) tombant un `jour_semaine` donné, à au moins `min_jours` jours."""
    d = timezone.localdate() + timedelta(days=min_jours)
    while d.weekday() != jour_semaine:
        d += timedelta(days=1)
    return timezone.make_aware(datetime.combine(d, time(heure, minute)))


def champ(dt):
    return timezone.localtime(dt).strftime("%Y-%m-%dT%H:%M")


class Base(TestCase):
    def setUp(self):
        self.rec = User.objects.create_user("rec", "rec@t.tn", "pass12345!", user_type="recruteur",
                                            first_name="Rania", last_name="R")
        RecruteurProfile.objects.filter(user=self.rec).update(entreprise="Acme")  # profil créé par le signal
        self.cand = User.objects.create_user("cand", "cand@t.tn", "pass12345!", user_type="candidat",
                                             first_name="Yassine", last_name="Y")
        self.autre_cand = User.objects.create_user("cand2", "c2@t.tn", "pass12345!", user_type="candidat")
        self.autre_rec = User.objects.create_user("rec2", "r2@t.tn", "pass12345!", user_type="recruteur")
        self.offre = Offre.objects.create(recruteur=self.rec, titre="Dev Django", description="d",
                                          competences_requises="Python", type_contrat="CDI")
        self.offre2 = Offre.objects.create(recruteur=self.autre_rec, titre="Autre", description="d",
                                           competences_requises="Java", type_contrat="CDI")
        self.candidature = Candidature.objects.create(candidat=self.cand, offre=self.offre,
                                                      statut=Candidature.Statut.EVALUEE)
        self.candidature2 = Candidature.objects.create(candidat=self.autre_cand, offre=self.offre)

    def creer(self, debut=None, statut=Entretien.Statut.PROPOSE, candidature=None, duree=30):
        return Entretien.objects.create(candidature=candidature or self.candidature,
                                        debut=debut or prochain(0, 10), duree_minutes=duree, statut=statut)

    def poster(self, debut, follow=False, **extra):
        data = {"debut": champ(debut), "duree_minutes": 30, "type": "visio", "lieu": "", "notes": "Bienvenue"}
        data.update(extra)
        return self.client.post(reverse("entretiens:planifier", args=[self.candidature.pk]), data, follow=follow)


class ModelesEtConflits(Base):
    def test_fin_calculee(self):
        e = self.creer(duree=45)
        self.assertEqual(e.fin - e.debut, timedelta(minutes=45))

    def test_disponibilite_chevauchement_refuse(self):
        Disponibilite.objects.create(recruteur=self.rec, jour_semaine=1, heure_debut=time(9), heure_fin=time(12))
        d = Disponibilite(recruteur=self.rec, jour_semaine=1, heure_debut=time(11), heure_fin=time(13))
        with self.assertRaises(ValidationError):
            d.full_clean()
        d2 = Disponibilite(recruteur=self.rec, jour_semaine=1, heure_debut=time(12), heure_fin=time(13))
        d2.full_clean()  # bout à bout : accepté
        with self.assertRaises(ValidationError):
            Disponibilite(recruteur=self.rec, jour_semaine=2, heure_debut=time(12), heure_fin=time(11)).full_clean()

    def test_conflit_avec_pause(self):
        debut = prochain(0, 10)
        e = self.creer(debut)
        fin = e.fin
        # 5 min après la fin : gêne (pause de 10 min) ; 10 min après : libre
        self.assertTrue(services.conflits(self.rec, fin + timedelta(minutes=5), fin + timedelta(minutes=35)).exists())
        self.assertFalse(services.conflits(self.rec, fin + timedelta(minutes=10), fin + timedelta(minutes=40)).exists())

    def test_conflit_cote_candidat_et_entretiens_inactifs_ignores(self):
        debut = prochain(0, 10)
        e = self.creer(debut)
        self.assertTrue(services.conflits(self.cand, debut, e.fin).exists())
        e.statut = Entretien.Statut.ANNULE
        e.save()
        self.assertFalse(services.conflits(self.cand, debut, e.fin).exists())

    def test_exclure_son_propre_entretien(self):
        e = self.creer()
        self.assertFalse(services.conflits(self.rec, e.debut, e.fin, exclure_pk=e.pk).exists())

    @override_settings(VISIO_FENETRE_STRICTE=True)
    def test_peut_rejoindre_fenetre_stricte(self):
        maintenant = timezone.now()
        e = self.creer(maintenant + timedelta(minutes=10), statut=Entretien.Statut.CONFIRME)
        self.assertTrue(e.peut_rejoindre)
        e2 = self.creer(maintenant + timedelta(hours=2), statut=Entretien.Statut.CONFIRME, candidature=self.candidature2)
        self.assertFalse(e2.peut_rejoindre)
        self.assertIn("15 minutes", e2.raison_salle_fermee)
        e.statut = Entretien.Statut.PROPOSE
        self.assertFalse(e.peut_rejoindre)

    @override_settings(VISIO_FENETRE_STRICTE=False)
    def test_peut_rejoindre_mode_souple_des_la_confirmation(self):
        e = self.creer(timezone.now() + timedelta(days=5), statut=Entretien.Statut.CONFIRME)
        self.assertTrue(e.peut_rejoindre)  # pratique pour tester / démontrer
        e.statut = Entretien.Statut.PROPOSE
        self.assertFalse(e.peut_rejoindre)  # mais jamais avant la confirmation du candidat
        e.statut = Entretien.Statut.ANNULE
        self.assertFalse(e.peut_rejoindre)

    def test_salle_fermee_pour_telephone_et_presentiel(self):
        e = self.creer(statut=Entretien.Statut.CONFIRME)
        e.type = Entretien.Type.TELEPHONE
        self.assertFalse(e.peut_rejoindre)


class Suggestions(Base):
    def setUp(self):
        super().setUp()
        Disponibilite.objects.create(recruteur=self.rec, jour_semaine=0, heure_debut=time(9), heure_fin=time(12))
        self.lundi = prochain(0, 7)  # un lundi, 07:00 : avant la plage
        self.maintenant = self.lundi - timedelta(minutes=1)

    def sugg(self, **kw):
        return services.suggerer_creneaux(self.rec, self.cand, maintenant=self.maintenant, **kw)

    def test_deux_creneaux_par_jour_espaces(self):
        res = self.sugg()
        jours = [timezone.localtime(t).date() for t in res]
        self.assertTrue(all(timezone.localtime(t).weekday() == 0 for t in res))  # que des lundis
        self.assertEqual(len(res), 6)  # 3 lundis dans la fenêtre de 14 jours x 2 créneaux
        premier_jour = [t for t in res if timezone.localtime(t).date() == jours[0]]
        self.assertEqual(len(premier_jour), 2)
        self.assertGreaterEqual((premier_jour[1] - premier_jour[0]).total_seconds(), 90 * 60)
        self.assertEqual(res, sorted(res))

    def test_evite_les_conflits_recruteur(self):
        self.creer(self.lundi.replace(hour=9, minute=0))  # 09:00-09:30 -> bloque jusqu'à 09:40
        premier = [timezone.localtime(t) for t in self.sugg() if timezone.localtime(t).date() == timezone.localdate(self.lundi)]
        self.assertEqual([f"{t:%H:%M}" for t in premier], ["10:00", "11:30"])

    def test_evite_les_conflits_candidat_chez_un_autre_recruteur(self):
        autre = Candidature.objects.create(candidat=self.cand, offre=self.offre2)
        Entretien.objects.create(candidature=autre, debut=self.lundi.replace(hour=9), duree_minutes=30)
        premier = [timezone.localtime(t) for t in self.sugg() if timezone.localtime(t).date() == timezone.localdate(self.lundi)]
        self.assertNotIn("09:00", [f"{t:%H:%M}" for t in premier])

    def test_respecte_le_delai_minimum_d_une_heure(self):
        self.maintenant = self.lundi.replace(hour=9, minute=15)
        res = self.sugg()
        self.assertTrue(all(t >= self.maintenant + timedelta(hours=1) for t in res))

    def test_horaires_par_defaut_sans_configuration(self):
        Disponibilite.objects.all().delete()
        res = services.suggerer_creneaux(self.rec, self.cand, maintenant=self.maintenant, jours=7)
        self.assertTrue(res)
        self.assertTrue(all(timezone.localtime(t).weekday() < 5 for t in res))

    def test_duree_trop_longue_aucun_creneau(self):
        self.assertEqual(self.sugg(duree=240), [])

    def test_api_json(self):
        self.client.force_login(self.rec)
        r = self.client.get(reverse("entretiens:suggestions"), {"candidature": self.candidature.pk, "duree": 45})
        self.assertEqual(r.status_code, 200)
        c = r.json()["creneaux"]
        self.assertTrue(c)
        self.assertRegex(c[0]["valeur"], r"^\d{4}-\d\d-\d\dT\d\d:\d\d$")
        self.assertEqual(self.client.get(reverse("entretiens:suggestions"), {"candidature": self.candidature.pk, "duree": "abc"}).status_code, 400)

    def test_api_refusee_a_un_autre_recruteur(self):
        self.client.force_login(self.autre_rec)
        r = self.client.get(reverse("entretiens:suggestions"), {"candidature": self.candidature.pk})
        self.assertEqual(r.status_code, 404)


class Planification(Base):
    def test_planifier_cree_notifie_et_programme_les_rappels(self):
        self.client.force_login(self.rec)
        debut = prochain(0, 10)
        r = self.poster(debut)
        e = Entretien.objects.get()
        self.assertRedirects(r, e.get_absolute_url())
        self.assertEqual(e.statut, Entretien.Statut.PROPOSE)
        self.candidature.refresh_from_db()
        self.assertEqual(self.candidature.statut, Candidature.Statut.RETENUE)
        # candidat : invitation visible tout de suite
        self.assertEqual(Notification.objects.filter(destinataire=self.cand).non_lues().count(), 1)
        # deux rappels différés exactement 3 h avant
        rappels = Notification.objects.filter(cle__startswith=f"rappel:entretien:{e.pk}:")
        self.assertEqual(rappels.count(), 2)
        self.assertEqual({r.destinataire_id for r in rappels}, {self.rec.pk, self.cand.pk})
        for rp in rappels:
            self.assertEqual(rp.envoyer_a, debut - timedelta(hours=3))
            self.assertFalse(rp.est_visible)
            self.assertTrue(rp.par_email)

    def test_rappel_devient_visible_a_h_moins_3(self):
        self.client.force_login(self.rec)
        self.poster(prochain(0, 10))
        Notification.objects.filter(cle__startswith="rappel:").update(envoyer_a=timezone.now() - timedelta(seconds=1))
        self.assertEqual(Notification.objects.filter(destinataire=self.rec).non_lues().count(), 1)

    def test_entretien_dans_moins_de_3h_pas_de_rappel_en_double(self):
        e = self.creer(timezone.now() + timedelta(hours=2))
        services.proposer(e)
        self.assertEqual(Notification.objects.filter(cle__startswith="rappel:").count(), 0)
        self.assertEqual(Notification.objects.filter(destinataire=self.cand).count(), 1)

    def test_conflit_recruteur_refuse(self):
        self.creer(prochain(0, 10), candidature=self.candidature2)
        self.client.force_login(self.rec)
        r = self.poster(prochain(0, 10, 35))  # 5 min après la fin du précédent : dans la pause
        self.assertEqual(r.status_code, 200)
        self.assertIn("déjà un entretien", r.content.decode())
        self.assertEqual(Entretien.objects.count(), 1)

    def test_conflit_candidat_refuse(self):
        autre = Candidature.objects.create(candidat=self.cand, offre=self.offre2)
        Entretien.objects.create(candidature=autre, debut=prochain(0, 10), duree_minutes=30)
        self.client.force_login(self.rec)
        r = self.poster(prochain(0, 10))
        self.assertIn("a déjà un autre entretien", r.content.decode())

    def test_passe_ou_trop_proche_refuse(self):
        self.client.force_login(self.rec)
        r = self.poster(timezone.now() + timedelta(minutes=5))
        self.assertIn("dans le futur", r.content.decode())
        self.assertFalse(Entretien.objects.exists())

    def test_presentiel_exige_un_lieu(self):
        self.client.force_login(self.rec)
        r = self.poster(prochain(0, 10), type="presentiel")
        self.assertIn("adresse", r.content.decode())
        r = self.poster(prochain(0, 10), type="presentiel", lieu="12 rue X, Tunis")
        self.assertEqual(Entretien.objects.get().lieu, "12 rue X, Tunis")

    def test_hors_disponibilites_avertit_sans_bloquer(self):
        Disponibilite.objects.create(recruteur=self.rec, jour_semaine=0, heure_debut=time(9), heure_fin=time(12))
        self.client.force_login(self.rec)
        r = self.poster(prochain(0, 15), follow=True)
        self.assertEqual(Entretien.objects.count(), 1)
        self.assertIn("en dehors de vos disponibilités", r.content.decode())

    def test_deuxieme_planification_redirige_vers_l_existant(self):
        e = self.creer()
        self.client.force_login(self.rec)
        r = self.client.get(reverse("entretiens:planifier", args=[self.candidature.pk]))
        self.assertRedirects(r, e.get_absolute_url())

    def test_reprogrammer(self):
        e = self.creer(prochain(0, 10), statut=Entretien.Statut.CONFIRME)
        services.programmer_rappels(e)
        self.client.force_login(self.rec)
        nouveau = prochain(1, 14)
        r = self.client.post(reverse("entretiens:modifier", args=[e.pk]),
                             {"debut": champ(nouveau), "duree_minutes": 45, "type": "visio", "lieu": "", "notes": ""})
        self.assertRedirects(r, e.get_absolute_url())
        e.refresh_from_db()
        self.assertEqual(e.debut, nouveau)
        self.assertEqual(e.statut, Entretien.Statut.PROPOSE)  # le candidat doit reconfirmer
        rappels = Notification.objects.filter(cle__startswith=f"rappel:entretien:{e.pk}:")
        self.assertEqual(rappels.count(), 2)  # anciens supprimés, nouveaux créés (pas de doublon)
        self.assertTrue(all(r.envoyer_a == nouveau - timedelta(hours=3) for r in rappels))
        self.assertTrue(Notification.objects.filter(destinataire=self.cand, titre="Entretien reprogrammé").exists())

    def test_reprogrammer_sur_son_propre_creneau_n_est_pas_un_conflit(self):
        e = self.creer(prochain(0, 10))
        self.client.force_login(self.rec)
        r = self.client.post(reverse("entretiens:modifier", args=[e.pk]),
                             {"debut": champ(e.debut + timedelta(minutes=15)), "duree_minutes": 30, "type": "visio", "lieu": "", "notes": ""})
        self.assertRedirects(r, e.get_absolute_url())

    def test_annuler(self):
        e = self.creer()
        services.programmer_rappels(e)
        self.client.force_login(self.rec)
        self.client.post(reverse("entretiens:annuler", args=[e.pk]), {"motif": "Poste pourvu"})
        e.refresh_from_db()
        self.assertEqual(e.statut, Entretien.Statut.ANNULE)
        self.assertEqual(Notification.objects.filter(cle__startswith="rappel:").count(), 0)
        n = Notification.objects.get(destinataire=self.cand, titre="Entretien annulé")
        self.assertIn("Poste pourvu", n.message)

    def test_annuler_exige_post(self):
        e = self.creer()
        self.client.force_login(self.rec)
        self.assertEqual(self.client.get(reverse("entretiens:annuler", args=[e.pk])).status_code, 405)


class CreationDepuisLeCalendrier(Base):
    """Le calendrier n'est pas qu'un affichage : le recruteur y crée des entretiens."""

    def url(self):
        return reverse("entretiens:nouveau")

    def test_la_page_calendrier_propose_la_creation_au_recruteur_seulement(self):
        self.client.force_login(self.rec)
        page = self.client.get(reverse("entretiens:calendrier"))
        self.assertContains(page, self.url())               # bouton + data-nouveau (clic sur créneau)
        self.client.force_login(self.cand)
        self.assertNotContains(self.client.get(reverse("entretiens:calendrier")), self.url())

    def test_reserve_aux_recruteurs(self):
        self.client.force_login(self.cand)
        self.assertNotEqual(self.client.get(self.url()).status_code, 200)

    def test_liste_des_candidats_du_recruteur_uniquement(self):
        autre = Candidature.objects.create(candidat=self.autre_cand, offre=self.offre2)  # offre d'un AUTRE recruteur
        self.client.force_login(self.rec)
        page = self.client.get(self.url())
        self.assertEqual(page.status_code, 200)
        choix = list(page.context["candidats"])
        self.assertIn(self.candidature, choix)
        self.assertIn(self.candidature2, choix)
        self.assertNotIn(autre, choix)

    def test_clic_sur_un_creneau_prerempli_date_et_duree(self):
        self.client.force_login(self.rec)
        debut = prochain(1, 14, 30)
        page = self.client.get(self.url(), {"debut": champ(debut), "duree": 60})
        self.assertEqual(page.context["form"].initial["debut"], champ(debut))
        self.assertEqual(page.context["form"].initial["duree_minutes"], 60)
        # une durée absurde est ignorée au lieu de planter
        page = self.client.get(self.url(), {"debut": champ(debut), "duree": 7})
        self.assertNotIn("duree_minutes", page.context["form"].initial)

    def test_creation_complete_depuis_le_calendrier(self):
        self.client.force_login(self.rec)
        debut = prochain(2, 10)
        rep = self.client.post(self.url(), {
            "candidature": self.candidature.pk, "debut": champ(debut), "duree_minutes": 30,
            "type": "visio", "lieu": "", "notes": "À bientôt"})
        e = Entretien.objects.get(candidature=self.candidature)
        self.assertRedirects(rep, e.get_absolute_url(), fetch_redirect_response=False)
        self.assertEqual(e.statut, Entretien.Statut.PROPOSE)
        self.assertTrue(Notification.objects.filter(destinataire=self.cand).exists())  # le candidat est prévenu

    def test_sans_choisir_de_candidat_rien_n_est_cree(self):
        self.client.force_login(self.rec)
        rep = self.client.post(self.url(), {"debut": champ(prochain(2, 10)), "duree_minutes": 30, "type": "visio"})
        self.assertEqual(rep.status_code, 200)
        self.assertEqual(Entretien.objects.count(), 0)

    def test_impossible_de_convoquer_le_candidat_d_un_autre_recruteur(self):
        autre = Candidature.objects.create(candidat=self.autre_cand, offre=self.offre2)
        self.client.force_login(self.rec)
        rep = self.client.post(self.url(), {
            "candidature": autre.pk, "debut": champ(prochain(2, 10)), "duree_minutes": 30, "type": "visio"})
        self.assertEqual(rep.status_code, 200)
        self.assertEqual(Entretien.objects.count(), 0)

    def test_les_conflits_sont_aussi_controles_depuis_le_calendrier(self):
        debut = prochain(3, 9)
        self.creer(debut=debut, candidature=self.candidature2)          # le recruteur est déjà pris à cette heure
        self.client.force_login(self.rec)
        rep = self.client.post(self.url(), {
            "candidature": self.candidature.pk, "debut": champ(debut), "duree_minutes": 30, "type": "visio"})
        self.assertEqual(rep.status_code, 200)
        self.assertFalse(Entretien.objects.filter(candidature=self.candidature).exists())

    def test_candidat_deja_planifie_ou_refuse_absent_de_la_liste(self):
        self.creer(candidature=self.candidature)                       # entretien actif
        Candidature.objects.filter(pk=self.candidature2.pk).update(statut=Candidature.Statut.REFUSEE)
        self.client.force_login(self.rec)
        rep = self.client.get(self.url())
        self.assertRedirects(rep, reverse("entretiens:calendrier"), fetch_redirect_response=False)  # plus personne à convoquer

    def test_message_clair_quand_aucune_candidature(self):
        self.client.force_login(self.autre_rec)                         # aucune candidature sur ses offres
        rep = self.client.get(self.url(), follow=True)
        self.assertContains(rep, "Aucun candidat à convoquer")


class ReponseCandidat(Base):
    def test_confirmer(self):
        e = self.creer()
        self.client.force_login(self.cand)
        self.client.post(reverse("entretiens:repondre", args=[e.pk]), {"action": "confirmer"})
        e.refresh_from_db()
        self.assertEqual(e.statut, Entretien.Statut.CONFIRME)
        self.assertTrue(Notification.objects.filter(destinataire=self.rec, titre__contains="a confirmé").exists())

    def test_decliner_libere_le_creneau_et_supprime_les_rappels(self):
        e = self.creer()
        services.programmer_rappels(e)
        self.client.force_login(self.cand)
        self.client.post(reverse("entretiens:repondre", args=[e.pk]), {"action": "decliner", "motif": "Déjà pris"})
        e.refresh_from_db()
        self.assertEqual(e.statut, Entretien.Statut.REFUSE)
        self.assertEqual(Notification.objects.filter(cle__startswith="rappel:").count(), 0)
        self.assertFalse(services.conflits(self.rec, e.debut, e.fin).exists())
        self.assertIn("Déjà pris", Notification.objects.get(destinataire=self.rec, titre__contains="décliné").message)

    def test_un_autre_candidat_ne_voit_pas_l_entretien(self):
        e = self.creer()
        self.client.force_login(self.autre_cand)
        self.assertEqual(self.client.get(e.get_absolute_url()).status_code, 404)
        self.assertEqual(self.client.post(reverse("entretiens:repondre", args=[e.pk]), {"action": "confirmer"}).status_code, 404)

    def test_un_autre_recruteur_ne_voit_pas_l_entretien(self):
        e = self.creer()
        self.client.force_login(self.autre_rec)
        self.assertEqual(self.client.get(e.get_absolute_url()).status_code, 404)
        self.assertEqual(self.client.post(reverse("entretiens:annuler", args=[e.pk])).status_code, 404)

    def test_le_recruteur_ne_peut_pas_repondre_a_la_place_du_candidat(self):
        e = self.creer()
        self.client.force_login(self.rec)
        self.assertEqual(self.client.post(reverse("entretiens:repondre", args=[e.pk]), {"action": "confirmer"}).status_code, 403)

    def test_le_candidat_ne_peut_pas_planifier(self):
        self.client.force_login(self.cand)
        r = self.client.get(reverse("entretiens:planifier", args=[self.candidature.pk]))
        self.assertRedirects(r, reverse("accounts:dashboard"), fetch_redirect_response=False)

    def test_un_autre_recruteur_ne_peut_pas_planifier_sur_cette_candidature(self):
        self.client.force_login(self.autre_rec)
        self.assertEqual(self.client.get(reverse("entretiens:planifier", args=[self.candidature.pk])).status_code, 404)


class PagesEtExports(Base):
    def test_pages_se_rendent_pour_les_deux_roles(self):
        e = self.creer(statut=Entretien.Statut.CONFIRME)
        for user in (self.rec, self.cand):
            self.client.force_login(user)
            for nom, args in (("calendrier", []), ("liste", []), ("detail", [e.pk])):
                r = self.client.get(reverse(f"entretiens:{nom}", args=args))
                self.assertEqual(r.status_code, 200, (user, nom))
        self.client.force_login(self.rec)
        for nom in ("disponibilites",):
            self.assertEqual(self.client.get(reverse(f"entretiens:{nom}")).status_code, 200)
        self.assertEqual(self.client.get(reverse("entretiens:planifier", args=[self.candidature2.pk])).status_code, 200)
        self.assertEqual(self.client.get(reverse("entretiens:modifier", args=[e.pk])).status_code, 200)

    def test_evenements_json(self):
        e = self.creer(statut=Entretien.Statut.CONFIRME)
        Disponibilite.objects.create(recruteur=self.rec, jour_semaine=0, heure_debut=time(9), heure_fin=time(12))
        self.client.force_login(self.rec)
        debut = (e.debut - timedelta(days=3)).isoformat()
        fin = (e.debut + timedelta(days=3)).isoformat()
        data = self.client.get(reverse("entretiens:evenements"), {"start": debut, "end": fin}).json()
        titres = [x.get("title") for x in data if "title" in x]
        self.assertEqual(len(titres), 1)
        self.assertIn("Yassine Y", titres[0])
        dispo = [x for x in data if x.get("display") == "background"]
        self.assertEqual(dispo[0]["daysOfWeek"], [1])  # lundi = 1 chez FullCalendar
        # côté candidat : pas de bandes de disponibilité, et le titre cite le recruteur
        self.client.force_login(self.cand)
        data = self.client.get(reverse("entretiens:evenements"), {"start": debut, "end": fin}).json()
        self.assertEqual(len(data), 1)
        self.assertIn("Rania R", data[0]["title"])

    def test_evenements_masque_annules_et_refuses(self):
        self.creer(statut=Entretien.Statut.ANNULE)
        self.client.force_login(self.rec)
        data = self.client.get(reverse("entretiens:evenements")).json()
        self.assertEqual(data, [])

    def test_ics(self):
        e = self.creer(prochain(0, 10), statut=Entretien.Statut.CONFIRME)
        e.notes = "Apportez, svp; votre portfolio très complet " * 3
        e.save()
        self.client.force_login(self.cand)
        r = self.client.get(reverse("entretiens:ics", args=[e.pk]))
        self.assertEqual(r["Content-Type"], "text/calendar; charset=utf-8")
        corps = r.content.decode()
        self.assertTrue(corps.startswith("BEGIN:VCALENDAR\r\n"))
        self.assertIn("TRIGGER:-PT3H", corps)
        self.assertIn("STATUS:CONFIRMED", corps)
        utc = e.debut.astimezone(dt_timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        self.assertIn(f"DTSTART:{utc}", corps)
        self.assertIn("Entretien RecrutIA — Rania R", corps)
        self.assertIn("\\,", corps)  # virgules échappées
        for ligne in corps.split("\r\n"):
            self.assertLessEqual(len(ligne.encode()), 75, ligne)
        # lignes repliées : dépliées, la description est complète
        self.assertIn("très complet", corps.replace("\r\n ", ""))

    def test_ics_refuse_a_un_etranger(self):
        e = self.creer()
        self.client.force_login(self.autre_cand)
        self.assertEqual(self.client.get(reverse("entretiens:ics", args=[e.pk])).status_code, 404)

    def test_prochains_entretiens_tag(self):
        self.creer()
        from django.template import Context, Template
        html = Template("{% load entretiens_tags %}{% prochains_entretiens u %}").render(Context({"u": self.cand}))
        self.assertIn("Prochains entretiens", html)
        self.assertIn("Dev Django", html)


class Disponibilites(Base):
    def test_ajouter_supprimer_modele(self):
        self.client.force_login(self.rec)
        r = self.client.post(reverse("entretiens:disponibilites"), {"jour_semaine": 2, "heure_debut": "09:00", "heure_fin": "12:00"})
        self.assertRedirects(r, reverse("entretiens:disponibilites"))
        d = Disponibilite.objects.get()
        r = self.client.post(reverse("entretiens:disponibilites"), {"jour_semaine": 2, "heure_debut": "11:00", "heure_fin": "13:00"})
        self.assertContains(r, "chevauche")
        self.assertEqual(Disponibilite.objects.count(), 1)
        self.client.post(reverse("entretiens:disponibilites_modele"))
        self.assertEqual(Disponibilite.objects.filter(recruteur=self.rec).count(), 10)
        d_autre = Disponibilite.objects.create(recruteur=self.autre_rec, jour_semaine=0, heure_debut=time(9), heure_fin=time(10))
        self.assertEqual(self.client.post(reverse("entretiens:disponibilite_supprimer", args=[d_autre.pk])).status_code, 404)


class Maintenance(Base):
    def test_termine_et_expire(self):
        passe = timezone.now() - timedelta(days=1)
        confirme = self.creer(passe, statut=Entretien.Statut.CONFIRME)
        propose = self.creer(passe + timedelta(hours=3), statut=Entretien.Statut.PROPOSE, candidature=self.candidature2)
        self.assertEqual(services.maintenance(), (1, 1))
        confirme.refresh_from_db(); propose.refresh_from_db()
        self.assertEqual(confirme.statut, Entretien.Statut.TERMINE)
        self.assertEqual(propose.statut, Entretien.Statut.ANNULE)
        self.assertTrue(Notification.objects.filter(destinataire=self.rec, titre__contains="expirée").exists())

    def test_commande_envoie_les_emails_de_rappel_arrives_a_echeance(self):
        from django.core import mail
        e = self.creer(prochain(0, 10))
        services.programmer_rappels(e)
        Notification.objects.filter(cle__startswith="rappel:").update(envoyer_a=timezone.now() - timedelta(minutes=1))
        out = StringIO()
        call_command("envoyer_rappels", stdout=out)
        self.assertEqual(len(mail.outbox), 2)
        self.assertIn("2 e-mail(s) envoyé(s)", out.getvalue())
        call_command("envoyer_rappels", stdout=StringIO())
        self.assertEqual(len(mail.outbox), 2)  # pas de doublon
