from django.db import migrations


class Migration(migrations.Migration):
    """Vippi (simulé) remplacé par pawaPay (paiements réels) : la référence de paiement change de nom."""

    dependencies = [('bnb', '0008_shop_address_shop_hours')]

    operations = [migrations.RenameField('order', 'vippi_ref', 'pay_ref')]
