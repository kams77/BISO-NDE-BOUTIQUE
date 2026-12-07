"""Le fichier chiffré d'un document est effacé du disque quand le document est supprimé (y compris avec sa boutique)."""
from django.db import transaction
from django.db.models.signals import post_delete
from django.dispatch import receiver

from .models import ShopDocument


@receiver(post_delete, sender=ShopDocument)
def _delete_blob(sender, instance, **kwargs):
    from . import vault
    rel = instance.blob
    transaction.on_commit(lambda: vault.delete(rel))
