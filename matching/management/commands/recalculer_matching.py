from django.core.management.base import BaseCommand

from candidatures.models import Candidature
from matching.services.matcher import calculer_et_enregistrer


class Command(BaseCommand):
    help = "Recalcule le score de matching de toutes les candidatures (ou d'une seule offre)."

    def add_arguments(self, parser):
        parser.add_argument("--offre", type=int, help="Limiter le recalcul à l'offre portant cet id")

    def handle(self, *args, **options):
        candidatures = Candidature.objects.select_related("candidat", "offre")
        if options["offre"]:
            candidatures = candidatures.filter(offre_id=options["offre"])

        total = 0
        for candidature in candidatures:
            calculer_et_enregistrer(candidature.candidat, candidature.offre)
            total += 1
        self.stdout.write(self.style.SUCCESS(f"{total} score(s) recalculé(s)."))
