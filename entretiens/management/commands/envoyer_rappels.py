import time

from django.core.management.base import BaseCommand

from entretiens.services import maintenance
from notifications.services import envoyer_emails_en_attente


class Command(BaseCommand):
    help = ("Envoie les e-mails de rappel arrivés à échéance (3 h avant les entretiens) et fait le ménage "
            "(entretiens terminés / propositions expirées). À lancer dans un 2e terminal : "
            "python manage.py envoyer_rappels --loop")

    def add_arguments(self, parser):
        parser.add_argument("--loop", action="store_true", help="Tourne en continu (Ctrl+C pour arrêter).")
        parser.add_argument("--interval", type=int, default=60, help="Secondes entre deux passages (défaut : 60).")

    def passage(self):
        envoyes = envoyer_emails_en_attente()
        termines, expires = maintenance()
        self.stdout.write(f"{envoyes} e-mail(s) envoyé(s) · {termines} entretien(s) terminé(s) · {expires} proposition(s) expirée(s)")

    def handle(self, *args, **options):
        if not options["loop"]:
            return self.passage()
        self.stdout.write(self.style.SUCCESS(f"Rappels actifs (toutes les {options['interval']} s). Ctrl+C pour arrêter."))
        try:
            while True:
                self.passage()
                time.sleep(options["interval"])
        except KeyboardInterrupt:
            self.stdout.write("Arrêt.")
