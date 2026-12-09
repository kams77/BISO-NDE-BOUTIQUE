from django.apps import AppConfig
from django.db.models.signals import post_migrate


def _defaults(sender, **kwargs):
    """Après chaque migration : forfaits et réglages par défaut s'ils manquent."""
    from django.core.management import call_command
    from .models import Plan, PlatformConfig
    call_command('createcachetable', verbosity=0)  # cache partagé en base : table créée avec la base
    Plan.ensure_defaults()
    PlatformConfig.get()


def _check_docs_key(app_configs, **kwargs):
    """Avertit si les documents sont chiffrés avec une clé dérivée de BNB_SECRET_KEY en production."""
    from django.conf import settings
    from django.core.checks import Warning
    from . import vault
    if settings.DEBUG or not vault.using_derived_key():
        return []
    return [Warning('BNB_DOCS_KEY absente : les documents des établissements sont chiffrés avec une clé dérivée de BNB_SECRET_KEY.',
                    hint='Créez une clé avec « python manage.py bnb_cle_documents », placez-la dans .env et gardez-en une copie hors du serveur.',
                    id='bnb.W001')]


def _check_services(app_configs, **kwargs):
    from django.conf import settings
    from django.core.checks import Warning
    from .checks import warnings
    if settings.DEBUG:
        return []
    return [Warning(w, id=f'bnb.W1{i:02d}') for i, w in enumerate(warnings())]


class BnbConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'bnb'
    verbose_name = 'Boutique nde Biso'

    def ready(self):
        from django.conf import settings
        if getattr(settings, 'PRODUCTION', False):
            from django.core.exceptions import ImproperlyConfigured
            from .checks import problems
            missing = problems()
            if missing:
                raise ImproperlyConfigured('BNB refuse de démarrer en production, réglages manquants :\n- ' + '\n- '.join(missing))
        post_migrate.connect(_defaults, sender=self)
        from django.core.checks import register
        register(_check_docs_key, 'security')
        register(_check_services, 'bnb')
        from . import signals  # noqa: F401  (fichiers chiffrés supprimés avec leur document)
