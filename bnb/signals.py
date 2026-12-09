"""Le fichier chiffré d'un document est effacé du disque quand le document est supprimé (y compris avec sa boutique)."""
from django.db import transaction
from django.db.models.signals import post_delete, post_save
from django.dispatch import receiver

from .models import Product, Shop, ShopDocument, Variant


@receiver(post_delete, sender=ShopDocument)
def _delete_blob(sender, instance, **kwargs):
    from . import vault
    rel = instance.blob
    transaction.on_commit(lambda: vault.delete(rel))


# ---------------------------------------------------------------- index du Market

@receiver(post_save, sender=Product)
def _index_product(sender, instance, raw=False, **kwargs):
    if not raw:
        instance.reindex()


@receiver(post_save, sender=Variant)
@receiver(post_delete, sender=Variant)
def _index_variant(sender, instance, raw=False, **kwargs):
    if raw:
        return
    p = Product.objects.filter(pk=instance.product_id).select_related('shop').first()
    if p:
        p.reindex()


@receiver(post_save, sender=Shop)
def _index_shop(sender, instance, raw=False, created=False, update_fields=None, **kwargs):
    if raw or created or (update_fields is not None and not {'name', 'type'} & set(update_fields)):
        return
    for p in instance.products.select_related('shop'):
        p.reindex()

