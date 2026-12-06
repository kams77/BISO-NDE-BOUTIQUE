from django.apps import AppConfig
from django.db.models.signals import post_migrate


def _defaults(sender, **kwargs):
    """Après chaque migration : forfaits et réglages par défaut s'ils manquent."""
    from .models import Plan, PlatformConfig
    Plan.ensure_defaults()
    PlatformConfig.get()


class BnbConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'bnb'
    verbose_name = 'Boutique nde Biso'

    def ready(self):
        post_migrate.connect(_defaults, sender=self)
