from django.apps import AppConfig


class ReseauConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "reseau"
    verbose_name = "Réseau social"

    def ready(self):
        from . import signals  # noqa: F401  (branche la publication automatique des offres)
