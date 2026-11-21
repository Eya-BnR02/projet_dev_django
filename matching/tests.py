import shutil
import tempfile

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse

from accounts.models import CandidatProfile, User
from candidatures.models import Candidature
from offres.models import Offre

from .models import MatchScore
from .services import matcher
from .services.cv_text import extraire_texte_cv, texte_candidat
from .services.scoring import analyser_competences, calculer_matching


def creer_pdf_minimal(texte: str) -> bytes:
    """Construit à la main un PDF d'une page contenant `texte` (sans dépendance)."""
    flux = f"BT /F1 12 Tf 50 750 Td ({texte}) Tj ET".encode("latin-1")
    objets = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
        b"/Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length " + str(len(flux)).encode() + b" >>\nstream\n" + flux + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    sortie = b"%PDF-1.4\n"
    positions = []
    for i, contenu in enumerate(objets, start=1):
        positions.append(len(sortie))
        sortie += f"{i} 0 obj\n".encode() + contenu + b"\nendobj\n"
    debut_xref = len(sortie)
    sortie += f"xref\n0 {len(objets) + 1}\n".encode() + b"0000000000 65535 f \n"
    for pos in positions:
        sortie += f"{pos:010d} 00000 n \n".encode()
    sortie += (
        f"trailer\n<< /Size {len(objets) + 1} /Root 1 0 R >>\n"
        f"startxref\n{debut_xref}\n%%EOF"
    ).encode()
    return sortie


class DonneesDeTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.recruteur = User.objects.create_user("recruteur", password="x", user_type="recruteur")
        cls.autre_recruteur = User.objects.create_user("autre", password="x", user_type="recruteur")
        cls.offre = Offre.objects.create(
            recruteur=cls.recruteur,
            titre="Développeur Python Django",
            description="Nous cherchons un développeur backend pour construire des API web.",
            competences_requises="Python, Django, SQL, Docker",
            type_contrat="STAGE",
        )
        # Une offre sans rapport, qui alimente le corpus TF-IDF.
        Offre.objects.create(
            recruteur=cls.recruteur,
            titre="Comptable",
            description="Tenue de la comptabilité, bilans et déclarations fiscales.",
            competences_requises="Comptabilité, Excel",
            type_contrat="CDI",
        )
        cls.fort = User.objects.create_user("fort", password="x", user_type="candidat")
        CandidatProfile.objects.create(
            user=cls.fort,
            bio="Développeur backend, je construis des API web avec Python et Django.",
            competences="Python, Django, SQL, Docker",
            formation="Ingénieur informatique",
        )
        cls.faible = User.objects.create_user("faible", password="x", user_type="candidat")
        CandidatProfile.objects.create(
            user=cls.faible,
            bio="Comptable expérimenté, bilans et déclarations fiscales.",
            competences="Comptabilité, Excel",
            formation="Master en finance",
        )


class CompetencesTests(TestCase):
    def test_casse_et_accents_ignores(self):
        trouvees, manquantes = analyser_competences(["Développement", "SQL"], "DEVELOPPEMENT et sql")
        self.assertEqual(trouvees, ["Développement", "SQL"])
        self.assertEqual(manquantes, [])

    def test_c_n_est_pas_trouve_dans_cpp_ni_cloud(self):
        trouvees, _ = analyser_competences(["C"], "Je code en C++ et je travaille dans le cloud")
        self.assertEqual(trouvees, [])

    def test_cpp_et_node_js_sont_trouves(self):
        trouvees, manquantes = analyser_competences(
            ["C++", "Node.js", "Rust"], "Expérience en C++ et Node.js."
        )
        self.assertEqual(trouvees, ["C++", "Node.js"])
        self.assertEqual(manquantes, ["Rust"])

    def test_alias(self):
        trouvees, _ = analyser_competences(["JavaScript", "Intelligence artificielle"], "js et IA")
        self.assertEqual(len(trouvees), 2)


class ScoringTests(DonneesDeTest):
    def _score(self, user):
        texte, _ = texte_candidat(user)
        return calculer_matching(
            texte,
            f"{self.offre.titre}\n{self.offre.description}\n{self.offre.competences_requises}",
            self.offre.liste_competences,
            corpus=["Comptable\nTenue de la comptabilité, bilans et déclarations fiscales."],
        )

    def test_bon_candidat_bien_au_dessus_du_mauvais(self):
        fort, faible = self._score(self.fort), self._score(self.faible)
        self.assertGreater(fort.score, 70)
        self.assertLess(faible.score, 25)
        self.assertGreater(fort.score, faible.score + 40)

    def test_scores_dans_les_bornes(self):
        for user in (self.fort, self.faible):
            r = self._score(user)
            self.assertTrue(0 <= r.score <= 100)
            self.assertTrue(0 <= r.score_semantique <= 100)
            self.assertTrue(0 <= r.score_competences <= 100)

    def test_texte_vide_donne_zero(self):
        r = calculer_matching("", "Python Django", ["Python"])
        self.assertEqual(r.score, 0)
        self.assertEqual(r.details["competences_manquantes"], ["Python"])

    def test_offre_sans_competences_utilise_le_texte_seul(self):
        r = calculer_matching("Python Django API", "Python Django API web", [])
        self.assertIsNone(r.score_competences)
        self.assertEqual(r.score, r.score_semantique)


class ServiceEtSignauxTests(DonneesDeTest):
    def test_enregistrement_du_score(self):
        match = matcher.calculer_et_enregistrer(self.fort, self.offre)
        self.assertEqual(MatchScore.objects.count(), 1)
        self.assertEqual(match.competences_manquantes, [])
        self.assertFalse(match.details["cv_utilise"])

    def test_calculer_deux_fois_met_a_jour_sans_doublon(self):
        matcher.calculer_et_enregistrer(self.fort, self.offre)
        matcher.calculer_et_enregistrer(self.fort, self.offre)
        self.assertEqual(MatchScore.objects.count(), 1)

    def test_score_calcule_automatiquement_a_la_candidature(self):
        Candidature.objects.create(candidat=self.fort, offre=self.offre)
        self.assertTrue(MatchScore.objects.filter(candidat=self.fort, offre=self.offre).exists())

    def test_modification_du_profil_recalcule_les_scores(self):
        Candidature.objects.create(candidat=self.faible, offre=self.offre)
        avant = MatchScore.objects.get(candidat=self.faible, offre=self.offre).score

        profil = self.faible.candidat_profile
        profil.competences = "Python, Django, SQL, Docker"
        profil.bio = "Développeur backend, API web avec Python et Django."
        profil.save()

        apres = MatchScore.objects.get(candidat=self.faible, offre=self.offre).score
        self.assertGreater(apres, avant)

    def test_candidat_sans_profil_ne_casse_pas(self):
        sans_profil = User.objects.create_user("vide", password="x", user_type="candidat")
        match = matcher.calculer_et_enregistrer(sans_profil, self.offre)
        self.assertEqual(match.score, 0)


class CvTests(DonneesDeTest):
    def setUp(self):
        self.media = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.media, ignore_errors=True)

    def test_extraction_texte_pdf_et_utilisation_dans_le_score(self):
        with override_settings(MEDIA_ROOT=self.media):
            profil = self.faible.candidat_profile
            profil.cv = SimpleUploadedFile(
                "cv.pdf", creer_pdf_minimal("Python Django SQL Docker backend"), "application/pdf"
            )
            profil.save()

            self.assertIn("Django", extraire_texte_cv(profil))
            match = matcher.calculer_et_enregistrer(self.faible, self.offre)

        self.assertTrue(match.details["cv_utilise"])
        self.assertEqual(match.competences_manquantes, [])

    def test_cv_corrompu_retombe_sur_le_profil(self):
        with override_settings(MEDIA_ROOT=self.media):
            profil = self.fort.candidat_profile
            profil.cv = SimpleUploadedFile("cv.pdf", b"ceci n'est pas un pdf", "application/pdf")
            profil.save()
            texte, cv_utilise = texte_candidat(self.fort)
        self.assertFalse(cv_utilise)
        self.assertIn("Python", texte)


class VuesTests(DonneesDeTest):
    def setUp(self):
        Candidature.objects.create(candidat=self.faible, offre=self.offre)
        Candidature.objects.create(candidat=self.fort, offre=self.offre)

    def test_classement_trie_par_score_decroissant(self):
        self.client.login(username="recruteur", password="x")
        reponse = self.client.get(reverse("matching:classement_offre", args=[self.offre.pk]))
        self.assertEqual(reponse.status_code, 200)
        ordre = [ligne["candidature"].candidat.username for ligne in reponse.context["lignes"]]
        self.assertEqual(ordre, ["fort", "faible"])

    def test_un_autre_recruteur_ne_voit_pas_le_classement(self):
        self.client.login(username="autre", password="x")
        reponse = self.client.get(reverse("matching:classement_offre", args=[self.offre.pk]))
        self.assertEqual(reponse.status_code, 404)

    def test_un_candidat_est_redirige(self):
        self.client.login(username="fort", password="x")
        reponse = self.client.get(reverse("matching:classement_offre", args=[self.offre.pk]))
        self.assertEqual(reponse.status_code, 302)

    def test_anonyme_redirige_vers_la_connexion(self):
        reponse = self.client.get(reverse("matching:recommandations"))
        self.assertEqual(reponse.status_code, 302)

    def test_recommandations_classent_l_offre_pertinente_en_premier(self):
        self.client.login(username="fort", password="x")
        reponse = self.client.get(reverse("matching:recommandations"))
        self.assertEqual(reponse.status_code, 200)
        titres = [m.offre.titre for m in reponse.context["scores"]]
        self.assertEqual(titres[0], "Développeur Python Django")
