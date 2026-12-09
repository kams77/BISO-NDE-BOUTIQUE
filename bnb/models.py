"""Modèles de données de Boutique nde Biso."""
import hashlib
import json
import secrets
from datetime import timedelta
from decimal import Decimal

from django.contrib.auth.models import AbstractUser
from django.db import models
from django.db.models import Sum
from django.utils import timezone

from . import constants as C


def gen_id():
    """Identifiant court et non devinable (les données importées gardent leurs identifiants d'origine)."""
    return secrets.token_hex(6)


def money_field(**kw):
    kw.setdefault('default', Decimal('0'))
    return models.DecimalField(max_digits=12, decimal_places=2, **kw)


def split_serials(text):
    """Numéros de série ou IMEI saisis séparés par des virgules, des espaces ou des retours à la ligne."""
    import re
    out = []
    for x in re.split(r'[\s,;]+', text or ''):
        x = x.strip().upper()[:80]
        if x and x not in out:
            out.append(x)
    return out


def add_months(d, n):
    y, m = divmod(d.month - 1 + n, 12)
    y, m = d.year + y, m + 1
    import calendar
    return d.replace(year=y, month=m, day=min(d.day, calendar.monthrange(y, m)[1]))


# ---------------------------------------------------------------- plateforme

class PlatformConfig(models.Model):
    """Réglages de la plateforme (une seule ligne)."""
    rate = models.PositiveIntegerField('Taux FC pour 1 $', default=2260)
    grace_days = models.PositiveIntegerField('Délai de grâce (jours)', default=7)
    escrow_days = models.PositiveIntegerField('Sans livraison, remboursement après (jours)', default=14)
    announce_text = models.CharField('Message aux boutiques', max_length=300, blank=True)
    announce_active = models.BooleanField(default=False)
    support_phone = models.CharField(max_length=40, default='+243 81 555 0100')
    public_url = models.CharField('Adresse publique du site', max_length=200, blank=True)
    credit_mode = models.CharField('Ventes à crédit', max_length=10, choices=C.CREDIT_MODES, default='off',
                                   help_text='Désactivées par défaut ; seul le super-admin les active')
    require_2fa_console = models.BooleanField('Double vérification obligatoire pour l’équipe BNB', default=True)
    payout_daily_cap = models.DecimalField('Plafond de retrait par jour et par établissement ($)', max_digits=12, decimal_places=2,
                                           default=Decimal('1000'))
    payout_hold_hours = models.PositiveIntegerField('Délai avant le premier retrait vers un nouveau numéro (heures)', default=48)
    # livraison LivBNB : frais payés par le client, part du livreur, espèces encaissées
    delivery_base = models.DecimalField('Frais de livraison : prise en charge ($)', max_digits=8, decimal_places=2, default=Decimal('1.50'))
    delivery_per_km = models.DecimalField('Frais de livraison : par kilomètre ($)', max_digits=8, decimal_places=2, default=Decimal('0.40'))
    delivery_min = models.DecimalField('Frais de livraison minimum ($)', max_digits=8, decimal_places=2, default=Decimal('2'))
    delivery_max = models.DecimalField('Frais de livraison maximum ($)', max_digits=8, decimal_places=2, default=Decimal('15'))
    delivery_bulky = models.DecimalField('Supplément article encombrant ($)', max_digits=8, decimal_places=2, default=Decimal('5'))
    agent_share = models.PositiveIntegerField('Part du livreur BNB sur les frais de livraison (%)', default=80)
    cod_cap = models.DecimalField('Espèces qu’un livreur peut garder avant de les remettre ($)', max_digits=10, decimal_places=2,
                                  default=Decimal('150'))
    cash_due_hours = models.PositiveIntegerField('Délai de remise des espèces aux boutiques (heures)', default=24)
    agent_payout_min = models.DecimalField('Versement automatique aux livreurs à partir de ($)', max_digits=8, decimal_places=2,
                                           default=Decimal('5'))

    class Meta:
        verbose_name = 'Réglages de la plateforme'

    @classmethod
    def get(cls):
        obj, _ = cls.objects.get_or_create(pk=1)
        return obj

    @classmethod
    def cached(cls):
        """Réglages gardés 30 secondes en mémoire (lus sur presque toutes les pages)."""
        from django.core.cache import cache
        obj = cache.get('bnb_cfg')
        if obj is None:
            obj = cls.get()
            cache.set('bnb_cfg', obj, 30)
        return obj

    def save(self, *a, **kw):
        from django.core.cache import cache
        from django.db import DatabaseError
        super().save(*a, **kw)
        try:
            cache.delete('bnb_cfg')
        except DatabaseError:  # pendant la première migration, la table du cache n'existe pas encore
            pass


class Plan(models.Model):
    key = models.CharField(primary_key=True, max_length=20)
    name = models.CharField(max_length=40)
    price = money_field()
    commission = models.DecimalField(max_digits=5, decimal_places=2, default=Decimal('10'))
    max_shops = models.PositiveIntegerField(default=1, help_text='0 = sans limite')
    max_products = models.PositiveIntegerField(default=50, help_text='0 = sans limite')
    max_users = models.PositiveIntegerField(default=2, help_text='0 = sans limite')
    boosts = models.PositiveIntegerField(default=1)
    position = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ['position']

    def __str__(self):
        return self.name

    @property
    def rank(self):
        return C.PLAN_ORDER.index(self.key) if self.key in C.PLAN_ORDER else 0

    @classmethod
    def ensure_defaults(cls):
        for i, k in enumerate(C.PLAN_ORDER):
            cls.objects.get_or_create(key=k, defaults=dict(C.DEFAULT_PLANS[k], position=i))


# ---------------------------------------------------------------- comptes, boutiques

class Account(models.Model):
    """Compte d'une entreprise : un abonnement commun à ses établissements."""
    id = models.CharField(primary_key=True, max_length=40, default=gen_id)
    name = models.CharField(max_length=160)
    owner = models.CharField(max_length=160, blank=True)
    phone = models.CharField(max_length=40, blank=True)
    plan = models.ForeignKey(Plan, on_delete=models.PROTECT, default='essentiel')
    paid_until = models.DateTimeField(default=timezone.now)
    created = models.DateTimeField(default=timezone.now)
    # programme de fidélité (commun aux établissements du compte)
    ly_on = models.BooleanField('Fidélité active', default=False)
    ly_per = models.DecimalField(max_digits=6, decimal_places=2, default=Decimal('1'))
    ly_block = models.PositiveIntegerField(default=100)
    ly_val = money_field(default=Decimal('5'))
    ly_market = models.BooleanField(default=True)
    terms_version = models.CharField('Conditions des vendeurs acceptées (version)', max_length=10, blank=True)
    terms_at = models.DateTimeField('Conditions acceptées le', null=True, blank=True)
    phone_verified = models.BooleanField('Téléphone vérifié par SMS', default=False)

    def __str__(self):
        return self.name

    def sub_state(self):
        """Abonnement : active, grace (délai de grâce) ou lecture (impayé, consultation seule)."""
        left = (self.paid_until - timezone.now()).total_seconds() / 86400
        if left >= 0:
            return {'k': 'active', 'l': 'Active', 'c': 'ok', 'left': int(left) + 1}
        g = PlatformConfig.cached().grace_days + int(left)
        if g >= 0:
            return {'k': 'grace', 'l': f'Délai de grâce : {g} j', 'c': 'warn', 'left': int(left)}
        return {'k': 'lecture', 'l': 'Lecture seule : impayé', 'c': 'bad', 'left': int(left)}

    def loyalty_on(self):
        return self.ly_on and self.plan.rank >= 1


class Shop(models.Model):
    id = models.CharField(primary_key=True, max_length=40, default=gen_id)
    account = models.ForeignKey(Account, on_delete=models.CASCADE, related_name='shops')
    name = models.CharField(max_length=160)
    type = models.CharField(max_length=20, default='detail')
    sector = models.CharField(max_length=30, blank=True)
    theme = models.CharField(max_length=30, blank=True)
    commune = models.CharField(max_length=60, default='Gombe')
    lat = models.FloatField('Latitude', null=True, blank=True, help_text='Emplacement réel choisi sur la carte')
    lng = models.FloatField('Longitude', null=True, blank=True)
    phone = models.CharField(max_length=40)
    address = models.CharField('Adresse', max_length=240, blank=True, help_text='Avenue, numéro et repère, affichés aux clients')
    hours = models.CharField('Horaires d’ouverture', max_length=160, blank=True)
    color = models.CharField(max_length=9, default='#1f3fd6')
    desc = models.TextField(blank=True)
    status = models.CharField(max_length=12, choices=C.SHOP_STATUS, default='attente')
    listed = models.BooleanField('Visible sur le Market', default=True)
    pays = models.JSONField(default=list, blank=True, help_text='mobile, livraison, retrait')
    zones = models.JSONField(default=list, blank=True, help_text='communes livrées (vide = tout Kinshasa)')
    tva = models.BooleanField(default=False)
    kyc = models.JSONField(default=dict, blank=True)
    vchk = models.JSONField(default=dict, blank=True)
    reject_reason = models.CharField(max_length=160, blank=True)
    reject_step = models.CharField(max_length=4, blank=True)
    created = models.DateTimeField(default=timezone.now)
    report_freq = models.CharField('Résumé par SMS ou WhatsApp', max_length=8, choices=C.REPORT_FREQ, blank=True, default='')
    report_sent = models.DateField(null=True, blank=True)
    credit_on = models.BooleanField('Ventes à crédit autorisées par BNB', default=False)
    credit_limit = models.DecimalField('Plafond de crédit par client', max_digits=12, decimal_places=2, default=Decimal('100'))
    credit_days = models.PositiveSmallIntegerField('Délai de paiement (jours)', default=30)
    nif = models.CharField('NIF', max_length=40, blank=True)
    invoice_mode = models.CharField('Facture normalisée', max_length=6, choices=C.INVOICE_MODES, blank=True, default='')
    return_days = models.PositiveSmallIntegerField('Délai de retour (jours)', default=7)
    payout_phone = models.CharField('Numéro de retrait Mobile Money', max_length=20, blank=True)
    payout_op = models.CharField('Opérateur du numéro de retrait', max_length=20, blank=True)
    payout_since = models.DateTimeField('Numéro de retrait enregistré le', null=True, blank=True)

    class Meta:
        ordering = ['created']

    def __str__(self):
        return self.name

    @property
    def type_name(self):
        return C.ETYPES.get(self.type, C.TYPES['detail'])['n']

    @property
    def is_depot(self):
        return self.type == 'depot'

    @property
    def segments(self):
        """Rayons de l'établissement (un dépôt prend ceux des boutiques de son compte)."""
        if not self.is_depot:
            return [C.TYPE_SEG.get(self.type, 'mode')]
        segs = []
        for t in self.account.shops.exclude(type='depot').values_list('type', flat=True):
            sg = C.TYPE_SEG.get(t, 'mode')
            if sg not in segs:
                segs.append(sg)
        return segs or ['mode']

    @property
    def segment(self):
        return self.segments[0]

    @property
    def is_electro(self):
        return 'electro' in self.segments

    def state(self):
        if self.status == 'attente':
            return {'k': 'attente', 'l': 'En attente de validation', 'c': 'warn'}
        if self.status == 'suspendue':
            return {'k': 'suspendue', 'l': 'Suspendue par BNB', 'c': 'bad'}
        if self.status == 'refusee':
            return {'k': 'refusee', 'l': 'Inscription refusée', 'c': 'bad'}
        return self.account.sub_state()

    def visible(self):
        return self.listed and not self.is_depot and self.state()['k'] in ('active', 'grace')

    def credit_active(self):
        """Vente à crédit : désactivée par défaut, activée par le super-admin (pour toutes les boutiques ou celles qu'il choisit)."""
        mode = PlatformConfig.cached().credit_mode
        return not self.is_depot and (mode == 'toutes' or (mode == 'choisies' and self.credit_on))

    def writable(self):
        return self.state()['k'] not in ('lecture', 'suspendue', 'refusee')

    def accepts(self, pay):
        p = self.pays or ['mobile', 'livraison', 'retrait']
        return pay in p

    def delivers_to(self, commune):
        return not self.zones or commune in self.zones

    def balance(self):
        v = self.wallet.filter(counted=True).aggregate(s=Sum('amount'))['s']
        return v or Decimal('0')

    def current_step(self):
        done = {v.step for v in self.validations.filter(ok=True)}
        for s in C.STEPS:
            if s not in done:
                return s
        return None


class User(AbstractUser):
    """Accès à l'Espace boutique (propriétaire, gérant, caissier) ou à la Console (équipe BNB).
    L'identifiant (username) est le téléphone normalisé (243…) ou une adresse e-mail."""
    KIND = [('shop', 'Boutique'), ('admin', 'Équipe BNB')]
    kind = models.CharField(max_length=10, choices=KIND, default='shop')
    role = models.CharField(max_length=20, blank=True)
    account = models.ForeignKey(Account, null=True, blank=True, on_delete=models.SET_NULL, related_name='users')
    shop = models.ForeignKey(Shop, null=True, blank=True, on_delete=models.SET_NULL, related_name='users', help_text='Gérant ou caissier : son établissement')
    display_name = models.CharField(max_length=160, blank=True)
    phone = models.CharField(max_length=40, blank=True)
    totp_secret = models.TextField('Clé de double vérification (chiffrée)', blank=True)
    totp_on = models.BooleanField('Double vérification active', default=False)
    recovery = models.JSONField('Codes de secours (empreintes)', default=list, blank=True)

    @property
    def label(self):
        return self.display_name or self.get_full_name() or self.username

    @property
    def is_bnb(self):
        return self.kind == 'admin'

    def shops_allowed(self):
        if self.kind != 'shop':
            return Shop.objects.none()
        if self.shop_id and self.role != 'proprietaire':
            return Shop.objects.filter(pk=self.shop_id)
        if self.account_id:
            return Shop.objects.filter(account_id=self.account_id)
        return Shop.objects.none()


class ValidationStep(models.Model):
    """Une étape de la validation d'une boutique (modération, finance, administration)."""
    shop = models.ForeignKey(Shop, on_delete=models.CASCADE, related_name='validations')
    step = models.CharField(max_length=4)
    ok = models.BooleanField(default=True)
    user = models.ForeignKey(User, null=True, on_delete=models.SET_NULL)
    by_name = models.CharField(max_length=160)
    role = models.CharField(max_length=20)
    at = models.DateTimeField(default=timezone.now)
    note = models.CharField(max_length=300, blank=True)
    reason = models.CharField(max_length=160, blank=True)

    class Meta:
        unique_together = [('shop', 'step')]


class TeamMember(models.Model):
    id = models.CharField(primary_key=True, max_length=40, default=gen_id)
    shop = models.ForeignKey(Shop, on_delete=models.CASCADE, related_name='team')
    name = models.CharField(max_length=160)
    role = models.CharField(max_length=20, choices=C.SHOP_ROLES, default='caissier')
    phone = models.CharField(max_length=40, blank=True)
    user = models.OneToOneField(User, null=True, blank=True, on_delete=models.SET_NULL, related_name='member')


# ---------------------------------------------------------------- catalogue

class Product(models.Model):
    id = models.CharField(primary_key=True, max_length=40, default=gen_id)
    shop = models.ForeignKey(Shop, on_delete=models.CASCADE, related_name='products')
    name = models.CharField(max_length=200)
    ref = models.CharField(max_length=60, blank=True)
    cat = models.CharField(max_length=30, blank=True)
    kind = models.CharField(max_length=30, blank=True)
    color = models.CharField(max_length=9, default='#1f3fd6')
    wax = models.BooleanField(default=False)
    price = money_field()
    unit = models.CharField(max_length=20, blank=True)
    weight = models.DecimalField(max_digits=8, decimal_places=2, null=True, blank=True)
    min_stock = models.PositiveIntegerField('Seuil d’alerte', default=1)
    loc = models.CharField('Emplacement', max_length=60, blank=True)
    gros_min = models.PositiveIntegerField(null=True, blank=True)
    gros_price = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    gros_pct = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    desc = models.TextField(blank=True)
    published = models.BooleanField(default=True)
    blocked = models.BooleanField(default=False)
    block_reason = models.CharField(max_length=160, blank=True)
    created = models.DateTimeField(default=timezone.now)
    # électroménager et électronique
    brand = models.CharField('Marque', max_length=60, blank=True)
    model = models.CharField('Modèle', max_length=80, blank=True)
    condition = models.CharField('État', max_length=14, choices=C.CONDITIONS, default='neuf')
    warranty_months = models.PositiveSmallIntegerField('Garantie (mois)', default=0)
    serial_tracked = models.BooleanField('Suivi par numéro de série / IMEI', default=False)
    bulky = models.BooleanField('Encombrant : livré en voiture', default=False)
    specs = models.JSONField('Caractéristiques', default=list, blank=True, help_text='[[libellé, valeur], …]')
    # index du Market (tenus à jour à chaque enregistrement de l'article ou de ses variantes) : filtres et recherche en base
    search_text = models.TextField('Texte de recherche (minuscules, sans accents)', blank=True, default='')
    seg = models.CharField('Rayon', max_length=20, blank=True, default='', db_index=True)
    price_min = models.DecimalField('Prix le plus bas', max_digits=12, decimal_places=2, default=Decimal('0'), db_index=True)

    class Meta:
        ordering = ['-created']
        indexes = [models.Index(fields=['shop', 'published', 'blocked']), models.Index(fields=['published', 'blocked', 'seg', 'cat'])]

    def index_values(self):
        """Valeurs de l'index du Market : texte de recherche normalisé, rayon, prix le plus bas."""
        from .utils import norm
        vs = list(self.variants.all()) if self.pk else []
        cat = dict((k, n) for k, n, *_ in C.ALLCATS).get(self.cat, self.cat)
        words = [self.name, self.desc, self.shop.name, self.cat, cat, self.kind, self.brand, self.model, self.ref] + [v.color for v in vs] + [v.size for v in vs]
        return {'search_text': ' '.join(norm(' '.join(w for w in words if w)).split())[:4000],
                'seg': C.CAT_SEG.get(self.cat) or C.TYPE_SEG.get(self.shop.type, 'mode'),
                'price_min': min((self.vprice(v) for v in vs), default=self.price)}

    def reindex(self):
        vals = self.index_values()
        Product.objects.filter(pk=self.pk).update(**vals)
        for k, v in vals.items():
            setattr(self, k, v)

    def __str__(self):
        return self.name

    @property
    def is_hw(self):
        return self.kind in C.HW_KINDS

    @property
    def segment(self):
        return C.CAT_SEG.get(self.cat) or C.TYPE_SEG.get(self.shop.type, 'mode')

    @property
    def is_el(self):
        return self.kind in C.EL_KINDS or C.CAT_SEG.get(self.cat) == 'electro'

    @property
    def specs_text(self):
        return '\n'.join(f'{a} : {b}' if b else str(a) for a, b in (self.specs or []))

    @property
    def brand_model(self):
        return ' '.join(x for x in (self.brand, self.model) if x)

    def stock(self):
        return sum(v.qty for v in self.variants.all())

    def vprice(self, v):
        return v.price if v is not None and v.price is not None else self.price

    def min_price(self):
        vs = list(self.variants.all())
        return min((self.vprice(v) for v in vs), default=self.price)

    def varies(self):
        return len({self.vprice(v) for v in self.variants.all()}) > 1

    def unit_price(self, v, qty):
        """Prix unitaire, prix de gros compris (grossistes et quincailleries)."""
        base = self.vprice(v)
        if self.gros_min and self.shop.type in C.GROS_TYPES and qty >= self.gros_min:
            if self.gros_pct:
                return (base * (1 - self.gros_pct / 100)).quantize(Decimal('0.01'))
            if (v is None or v.price is None) and self.gros_price is not None:
                return self.gros_price
        return base

    def first_photo(self):
        ph = self.photos.all()
        return ph[0] if ph else None

    def art(self):
        return {'id': self.id, 'kind': self.kind, 'color': self.color, 'wax': self.wax}


class Variant(models.Model):
    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name='variants')
    size = models.CharField('Taille ou format', max_length=40, blank=True)
    color = models.CharField('Couleur', max_length=60, blank=True)
    qty = models.IntegerField(default=0)
    price = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    cost = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    position = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ['position', 'id']

    @property
    def label(self):
        c = (self.color or '').strip()
        return f'{self.size} · {c}' if c and c not in ('Unique', '—') else str(self.size or '—')


def photo_path(instance, filename):
    ext = (filename.rsplit('.', 1)[-1] if '.' in filename else 'jpg').lower()[:5]
    return f'produits/{instance.product.shop_id}/{secrets.token_hex(8)}.{ext}'


def thumb_path(instance, filename):
    return f'produits/{instance.product.shop_id}/v-{secrets.token_hex(8)}.jpg'


class Photo(models.Model):
    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name='photos')
    image = models.ImageField(upload_to=photo_path)
    thumb = models.ImageField(upload_to=thumb_path, blank=True, help_text='Vignette de 480 px pour les listes')
    position = models.PositiveSmallIntegerField(default=0)
    credit = models.CharField('Crédit photo', max_length=300, blank=True, help_text='Auteur et licence (photos libres de la démonstration)')
    credit_url = models.URLField(max_length=400, blank=True)

    @property
    def small_url(self):
        return (self.thumb or self.image).url

    class Meta:
        ordering = ['position', 'id']


# ---------------------------------------------------------------- livreurs

class Agent(models.Model):
    """Livreur LivBNB (de BNB ou d'un compte boutique)."""
    id = models.CharField(primary_key=True, max_length=40, default=gen_id)
    name = models.CharField(max_length=160)
    phone = models.CharField(max_length=40)
    vehicle = models.CharField(max_length=10, default='moto')
    commune = models.CharField(max_length=60, default='Gombe')
    owner = models.CharField(max_length=6, default='bnb', help_text='bnb ou acct')
    account = models.ForeignKey(Account, null=True, blank=True, on_delete=models.CASCADE, related_name='agents')
    shop = models.ForeignKey(Shop, null=True, blank=True, on_delete=models.SET_NULL)
    status = models.CharField(max_length=10, default='actif')
    online = models.BooleanField(default=False)
    code = models.CharField('Code LivBNB (empreinte)', max_length=128)
    token_gen = models.PositiveIntegerField('Génération des jetons GPS (révoqués à la déconnexion)', default=0)
    pay_phone = models.CharField('Numéro Mobile Money des gains', max_length=20, blank=True)
    pay_op = models.CharField('Opérateur des gains', max_length=20, blank=True)
    lat = models.FloatField(null=True, blank=True)
    lng = models.FloatField(null=True, blank=True)
    gps_at = models.DateTimeField(null=True, blank=True)
    acc = models.PositiveIntegerField(null=True, blank=True)
    created = models.DateTimeField(default=timezone.now)
    created_by = models.CharField(max_length=160, blank=True)

    def __str__(self):
        return self.name

    @property
    def owner_label(self):
        return 'Livreur BNB' if self.owner == 'bnb' else (self.account.name if self.account_id else 'Boutique')

    def gps_on(self):
        return bool(self.gps_at and self.lat is not None and (timezone.now() - self.gps_at).total_seconds() < C.GPS_FRESH_SECONDS)

    def set_code(self, raw):
        from django.contrib.auth.hashers import make_password
        self.code = make_password(raw)

    def check_code(self, raw):
        from django.contrib.auth.hashers import check_password
        return bool(raw) and bool(self.code) and check_password(raw.strip(), self.code)


# ---------------------------------------------------------------- commandes

class Order(models.Model):
    id = models.CharField(primary_key=True, max_length=40, default=gen_id)
    num = models.CharField(max_length=30, unique=True)
    shop = models.ForeignKey(Shop, on_delete=models.PROTECT, related_name='orders')
    customer_name = models.CharField(max_length=160)
    customer_phone = models.CharField(max_length=40)
    customer_commune = models.CharField(max_length=60)
    customer_addr = models.CharField(max_length=240, blank=True)
    dest_lat = models.FloatField(null=True, blank=True, help_text='Position de livraison partagée par le client')
    dest_lng = models.FloatField(null=True, blank=True)
    pay = models.CharField(max_length=10, choices=C.PAY_CHOICES)
    operator = models.CharField(max_length=20, blank=True)
    paid = models.BooleanField(default=False)
    pay_ref = models.CharField('Référence du paiement', max_length=60, blank=True)
    pay_state = models.CharField(max_length=10, choices=C.PAY_STATES, blank=True, default='')
    terms_version = models.CharField('Conditions de vente acceptées (version)', max_length=10, blank=True)
    lang = models.CharField('Langue du client (SMS)', max_length=5, default='fr', blank=True)
    payment = models.ForeignKey('Payment', null=True, blank=True, on_delete=models.SET_NULL, related_name='orders')
    status = models.CharField(max_length=10, choices=C.ORDER_STATUS, default='nouvelle')
    total = money_field()
    rate = models.DecimalField(max_digits=5, decimal_places=2, default=Decimal('10'))
    commission = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    created = models.DateTimeField(default=timezone.now)
    delivered_at = models.DateTimeField(null=True, blank=True)
    hist = models.JSONField(default=list, blank=True)
    # livraison LivBNB
    liv = models.CharField(max_length=10, choices=C.LIV_STATES, blank=True)
    agent = models.ForeignKey(Agent, null=True, blank=True, on_delete=models.SET_NULL, related_name='orders')
    offered_at = models.DateTimeField(null=True, blank=True)
    accepted_at = models.DateTimeField(null=True, blank=True)
    taken_at = models.DateTimeField(null=True, blank=True)
    rcv_at = models.DateTimeField(null=True, blank=True)
    validated_at = models.DateTimeField(null=True, blank=True)
    from_lat = models.FloatField(null=True, blank=True)
    from_lng = models.FloatField(null=True, blank=True)
    tried = models.JSONField(default=list, blank=True)
    liv_log = models.JSONField(default=list, blank=True)
    loyalty_points = models.PositiveIntegerField(default=0)
    discount = money_field(help_text='Réduction du code promo')
    promo_code = models.CharField(max_length=30, blank=True)
    delivery_fee = money_field(help_text='Frais de livraison payés par le client (en plus du total des articles)')
    delivery_km = models.DecimalField(max_digits=6, decimal_places=2, null=True, blank=True)
    agent_gain = models.DecimalField('Gain du livreur', max_digits=10, decimal_places=2, null=True, blank=True)
    handover_hash = models.CharField('Code de remise (empreinte)', max_length=128, blank=True)
    handover_tries = models.PositiveSmallIntegerField(default=0)
    pod_lat = models.FloatField('Preuve de livraison : latitude', null=True, blank=True)
    pod_lng = models.FloatField(null=True, blank=True)
    pod_acc = models.PositiveIntegerField(null=True, blank=True)
    pod_dist = models.PositiveIntegerField('Distance à l’adresse de livraison (m)', null=True, blank=True)
    pod_photo = models.CharField('Photo de remise (fichier privé)', max_length=120, blank=True)
    cash_remitted_at = models.DateTimeField('Espèces remises à la boutique', null=True, blank=True)
    agent_stars = models.PositiveSmallIntegerField('Note du livreur par le client', null=True, blank=True)
    agent_comment = models.CharField(max_length=300, blank=True)

    class Meta:
        ordering = ['-created']
        indexes = [models.Index(fields=['shop', 'status']), models.Index(fields=['status', 'delivered_at']), models.Index(fields=['liv'])]

    def __str__(self):
        return self.num

    @property
    def needs_delivery(self):
        return self.pay != 'retrait' and self.status != 'annulee'

    @property
    def hist_states(self):
        return [h.get('s') for h in (self.hist or [])]

    @property
    def in_escrow(self):
        return self.paid and self.status not in ('livree', 'annulee')

    @property
    def amount_due(self):
        return (self.total or Decimal('0')) + (self.delivery_fee or Decimal('0'))

    @property
    def awaiting_payment(self):
        return self.pay == 'mobile' and not self.paid and self.status == 'nouvelle'

    @property
    def bulky(self):
        return any(it.product and it.product.bulky for it in self.items.all())

    def log(self, text):
        self.liv_log = (self.liv_log or []) + [{'t': timezone.now().isoformat(), 'e': text}]


class OrderItem(models.Model):
    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name='items')
    product = models.ForeignKey(Product, null=True, on_delete=models.SET_NULL)
    name = models.CharField(max_length=200)
    size = models.CharField(max_length=40, blank=True)
    color = models.CharField(max_length=60, blank=True)
    qty = models.PositiveIntegerField()
    unit_price = money_field()
    serials = models.TextField('Numéros de série / IMEI', blank=True)
    list_price = models.DecimalField('Prix avant promotion', max_digits=12, decimal_places=2, null=True, blank=True)
    promo = models.CharField('Promotion appliquée', max_length=80, blank=True)

    @property
    def line_total(self):
        return self.unit_price * self.qty

    @property
    def serial_list(self):
        return split_serials(self.serials)


# ---------------------------------------------------------------- livreurs : gains et espèces

class AgentEntry(models.Model):
    """Relevé d'un livreur. Gains : ce que BNB lui doit (gain, frais gardés en espèces, versement, versement échoué).
    Espèces : argent des clients encaissé à la livraison (encaisse) et remis à la boutique (remis)."""
    KINDS = [('gain', 'Gain de livraison'), ('frais', 'Frais de livraison gardés en espèces'), ('versement', 'Versement Mobile Money'),
             ('annulation', 'Versement échoué : montant rendu'), ('encaisse', 'Espèces encaissées'), ('remis', 'Espèces remises à la boutique')]
    agent = models.ForeignKey(Agent, on_delete=models.CASCADE, related_name='entries')
    kind = models.CharField(max_length=12, choices=KINDS)
    amount = money_field()
    label = models.CharField(max_length=200, blank=True)
    order = models.ForeignKey('Order', null=True, blank=True, on_delete=models.SET_NULL, related_name='agent_entries')
    shop = models.ForeignKey(Shop, null=True, blank=True, on_delete=models.SET_NULL, related_name='agent_cash')
    payment = models.ForeignKey('Payment', null=True, blank=True, on_delete=models.SET_NULL)
    created = models.DateTimeField(default=timezone.now)
    by = models.CharField(max_length=160, blank=True)

    class Meta:
        ordering = ['-created']
        indexes = [models.Index(fields=['agent', 'kind'])]


# ---------------------------------------------------------------- paiements Mobile Money (pawaPay)

class Payment(models.Model):
    """Opération Mobile Money réelle chez pawaPay : encaissement d'un client (dépôt), versement à une boutique ou à un
    livreur, remboursement d'un client. L'identifiant est celui envoyé à pawaPay (UUID v4), gardé avant l'appel."""
    id = models.CharField(primary_key=True, max_length=36)
    kind = models.CharField(max_length=14, choices=C.PAYMENT_KINDS)
    purpose = models.CharField(max_length=14, choices=C.PAYMENT_PURPOSES)
    status = models.CharField(max_length=10, choices=C.PAYMENT_STATES, default='cree')
    amount = money_field()
    currency = models.CharField(max_length=3, default='USD')
    provider = models.CharField(max_length=40, blank=True)
    phone = models.CharField(max_length=20, blank=True)
    label = models.CharField(max_length=200, blank=True)
    shop = models.ForeignKey(Shop, null=True, blank=True, on_delete=models.SET_NULL, related_name='payments')
    agent = models.ForeignKey(Agent, null=True, blank=True, on_delete=models.SET_NULL, related_name='payments')
    deposit = models.ForeignKey('self', null=True, blank=True, on_delete=models.SET_NULL, related_name='refunds')
    order = models.ForeignKey(Order, null=True, blank=True, on_delete=models.SET_NULL, related_name='refund_payments')
    failure = models.CharField(max_length=300, blank=True)
    provider_ref = models.CharField(max_length=120, blank=True)
    created = models.DateTimeField(default=timezone.now)
    updated = models.DateTimeField(auto_now=True)
    done_at = models.DateTimeField(null=True, blank=True)
    next_check = models.DateTimeField(null=True, blank=True)
    checks = models.PositiveIntegerField(default=0)
    applied = models.BooleanField(default=False)
    by = models.CharField(max_length=160, blank=True)

    class Meta:
        ordering = ['-created']
        indexes = [models.Index(fields=['status', 'next_check']), models.Index(fields=['kind', 'created'])]

    def __str__(self):
        return f'{self.get_kind_display()} {self.id}'

    @property
    def is_open(self):
        return self.status in C.PAYMENT_OPEN

    @property
    def ok(self):
        return self.status == 'reussi'


# ---------------------------------------------------------------- caisse

class Sale(models.Model):
    id = models.CharField(primary_key=True, max_length=40, default=gen_id)
    shop = models.ForeignKey(Shop, on_delete=models.CASCADE, related_name='sales')
    created = models.DateTimeField(default=timezone.now)
    pay = models.CharField(max_length=10, choices=C.POS_PAY, default='especes')
    total = money_field()
    gross = money_field()
    discount = money_field()
    client = models.CharField(max_length=160, blank=True)
    phone = models.CharField(max_length=40, blank=True)
    ly_gain = models.PositiveIntegerField(default=0)
    ly_used = models.PositiveIntegerField(default=0)
    seller = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL)
    promo_code = models.CharField(max_length=30, blank=True)
    promo_discount = money_field()
    avoir_code = models.CharField(max_length=20, blank=True)
    avoir_amount = money_field(help_text='Part payée avec un avoir')
    offline_uid = models.CharField('Vente faite hors connexion', max_length=40, null=True, blank=True, unique=True)

    class Meta:
        ordering = ['-created']


class SaleItem(models.Model):
    sale = models.ForeignKey(Sale, on_delete=models.CASCADE, related_name='items')
    product = models.ForeignKey(Product, null=True, on_delete=models.SET_NULL)
    name = models.CharField(max_length=200)
    size = models.CharField(max_length=40, blank=True)
    color = models.CharField(max_length=60, blank=True)
    qty = models.PositiveIntegerField()
    unit_price = money_field()
    serials = models.TextField('Numéros de série / IMEI', blank=True)
    list_price = models.DecimalField('Prix avant promotion', max_digits=12, decimal_places=2, null=True, blank=True)
    promo = models.CharField('Promotion appliquée', max_length=80, blank=True)

    @property
    def line_total(self):
        return self.unit_price * self.qty

    @property
    def serial_list(self):
        return split_serials(self.serials)


# ---------------------------------------------------------------- portefeuille (ce que BNB doit à l’établissement)

class WalletEntry(models.Model):
    """Mouvement du portefeuille d'un établissement : ce que BNB lui doit. Chaque ligne porte une empreinte (contrôle d'intégrité)."""
    id = models.CharField(primary_key=True, max_length=40, default=gen_id)
    shop = models.ForeignKey(Shop, on_delete=models.CASCADE, related_name='wallet')
    created = models.DateTimeField(default=timezone.now)
    type = models.CharField(max_length=20)
    label = models.CharField(max_length=200)
    amount = money_field()
    ref = models.CharField(max_length=80, blank=True)
    status = models.CharField(max_length=12, default='execute')
    counted = models.BooleanField(default=True)
    fp = models.CharField('Empreinte', max_length=64, blank=True)

    class Meta:
        ordering = ['-created']
        indexes = [models.Index(fields=['shop', 'created'])]

    def canon(self):
        return json.dumps([self.id, self.shop_id, int(self.created.timestamp() * 1000), self.type, str(self.amount.quantize(Decimal('0.01'))), self.ref or ''])

    def compute_fp(self):
        return hashlib.sha256(self.canon().encode()).hexdigest()

    def integrity(self):
        if not self.fp:
            return 'none'
        return 'ok' if self.fp == self.compute_fp() else 'bad'

    def save(self, *a, **kw):
        if not self.fp:
            self.fp = self.compute_fp()
        super().save(*a, **kw)


# ---------------------------------------------------------------- transferts de stock

class Transfer(models.Model):
    STATUS = [('envoye', 'En route'), ('recu', 'Reçu'), ('annule', 'Annulé')]
    id = models.CharField(primary_key=True, max_length=40, default=gen_id)
    account = models.ForeignKey(Account, on_delete=models.CASCADE, related_name='transfers')
    from_shop = models.ForeignKey(Shop, on_delete=models.CASCADE, related_name='transfers_out')
    to_shop = models.ForeignKey(Shop, on_delete=models.CASCADE, related_name='transfers_in')
    num = models.CharField(max_length=20)
    status = models.CharField(max_length=10, choices=STATUS, default='envoye')
    note = models.CharField(max_length=300, blank=True)
    created = models.DateTimeField(default=timezone.now)
    sent_by = models.CharField(max_length=160, blank=True)
    received_at = models.DateTimeField(null=True, blank=True)
    received_by = models.CharField(max_length=160, blank=True)
    closed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-created']

    def units(self):
        return sum(line.qty for line in self.lines.all())

    def gap(self):
        if self.status != 'recu':
            return 0
        return sum(line.qty - (line.qty_received or 0) for line in self.lines.all())


class TransferLine(models.Model):
    transfer = models.ForeignKey(Transfer, on_delete=models.CASCADE, related_name='lines')
    product = models.ForeignKey(Product, null=True, on_delete=models.SET_NULL, related_name='+')
    to_product = models.ForeignKey(Product, null=True, blank=True, on_delete=models.SET_NULL, related_name='+')
    name = models.CharField(max_length=200)
    ref = models.CharField(max_length=60, blank=True)
    kind = models.CharField(max_length=30, blank=True)
    size = models.CharField(max_length=40, blank=True)
    color = models.CharField(max_length=60, blank=True)
    price = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    cost = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    qty = models.PositiveIntegerField()
    qty_received = models.PositiveIntegerField(null=True, blank=True)

    @property
    def missing(self):
        return self.qty - self.qty_received if self.qty_received is not None else 0

    @property
    def label(self):
        c = (self.color or '').strip()
        return f'{self.size} · {c}' if c and c not in ('Unique', '—') else str(self.size or '—')


# ---------------------------------------------------------------- fidélité

class LoyaltyMember(models.Model):
    account = models.ForeignKey(Account, on_delete=models.CASCADE, related_name='loyalty')
    phone9 = models.CharField(max_length=9)
    phone = models.CharField(max_length=40)
    name = models.CharField(max_length=60, blank=True)
    points = models.IntegerField(default=0)
    earned = models.IntegerField(default=0)
    spent = models.IntegerField(default=0)
    visits = models.IntegerField(default=0)
    created = models.DateTimeField(default=timezone.now)
    last_at = models.DateTimeField(default=timezone.now)

    class Meta:
        unique_together = [('account', 'phone9')]
        ordering = ['-last_at']


class LoyaltyEvent(models.Model):
    member = models.ForeignKey(LoyaltyMember, on_delete=models.CASCADE, related_name='events')
    t = models.DateTimeField(default=timezone.now)
    gain = models.IntegerField(default=0)
    used = models.IntegerField(default=0)
    adj = models.IntegerField(default=0)
    ref = models.CharField(max_length=80, blank=True)
    note = models.CharField(max_length=120, blank=True)
    shop = models.ForeignKey(Shop, null=True, blank=True, on_delete=models.SET_NULL)

    class Meta:
        ordering = ['-t', '-id']


# ---------------------------------------------------------------- journal et données à reprendre

class AuditLog(models.Model):
    t = models.DateTimeField(default=timezone.now)
    role = models.CharField(max_length=20, blank=True)
    actor = models.CharField(max_length=200, blank=True)
    action = models.CharField(max_length=160)
    target = models.CharField(max_length=200, blank=True)
    detail = models.CharField(max_length=400, blank=True)

    class Meta:
        ordering = ['-t', '-id']


class LegacyDoc(models.Model):
    """Données de l'ancienne version (avis, litiges, messages, boosts, devis…) gardées telles quelles
    à l'import, en attendant leurs écrans dans la version Django."""
    col = models.CharField(max_length=32)
    doc_id = models.CharField(max_length=64)
    data = models.JSONField(default=dict)

    class Meta:
        unique_together = [('col', 'doc_id')]


def days_ago(n):
    return timezone.now() - timedelta(days=n)


# ---------------------------------------------------------------- garanties et service après-vente

class Warranty(models.Model):
    """Garantie d'un appareil vendu (caisse ou commande livrée), retrouvée par son numéro de série ou le téléphone du client."""
    id = models.CharField(primary_key=True, max_length=40, default=gen_id)
    shop = models.ForeignKey(Shop, on_delete=models.CASCADE, related_name='warranties')
    product = models.ForeignKey(Product, null=True, blank=True, on_delete=models.SET_NULL)
    name = models.CharField(max_length=200)
    variant = models.CharField(max_length=110, blank=True)
    serial = models.CharField('Numéro de série / IMEI', max_length=80, blank=True, db_index=True)
    client = models.CharField(max_length=160, blank=True)
    phone = models.CharField(max_length=40, blank=True)
    sale = models.ForeignKey(Sale, null=True, blank=True, on_delete=models.SET_NULL, related_name='warranties')
    order = models.ForeignKey(Order, null=True, blank=True, on_delete=models.SET_NULL, related_name='warranties')
    start = models.DateField(default=timezone.localdate)
    months = models.PositiveSmallIntegerField(default=12)
    created = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ['-start', '-created']

    def __str__(self):
        return f'{self.name} {self.serial}'.strip()

    @property
    def end(self):
        return add_months(self.start, self.months)

    def active(self, today=None):
        return (today or timezone.localdate()) <= self.end

    @property
    def is_active(self):
        return self.active()

    @property
    def days_left(self):
        return (self.end - timezone.localdate()).days

    @property
    def source(self):
        if self.order_id:
            return f'Commande {self.order.num}'
        if self.sale_id:
            return 'Ticket ' + self.sale_id[-6:].upper()
        return 'Saisie manuelle'


class Repair(models.Model):
    """Prise en charge au service après-vente : appareil déposé par le client, réparé, échangé ou refusé."""
    id = models.CharField(primary_key=True, max_length=40, default=gen_id)
    num = models.CharField(max_length=30, unique=True)
    shop = models.ForeignKey(Shop, on_delete=models.CASCADE, related_name='repairs')
    warranty = models.ForeignKey(Warranty, null=True, blank=True, on_delete=models.SET_NULL, related_name='repairs')
    name = models.CharField('Appareil', max_length=200)
    serial = models.CharField(max_length=80, blank=True)
    client = models.CharField(max_length=160)
    phone = models.CharField(max_length=40)
    problem = models.TextField('Panne décrite par le client')
    under_warranty = models.BooleanField(default=False)
    quote = money_field(help_text='Devis accepté par le client (hors garantie)')
    status = models.CharField(max_length=12, choices=C.SAV_STATUS, default='recu')
    note = models.CharField('Dernière note', max_length=300, blank=True)
    hist = models.JSONField(default=list, blank=True)
    created = models.DateTimeField(default=timezone.now)
    updated = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ['-created']

    def __str__(self):
        return self.num

    @property
    def is_open(self):
        return self.status in C.SAV_OPEN

    @property
    def next_steps(self):
        names = dict(C.SAV_STATUS)
        return [(k, names[k]) for k in C.SAV_NEXT.get(self.status, ())]


# ---------------------------------------------------------------- devis (quincaillerie, électro)

class Quote(models.Model):
    """Devis pour un chantier ou une entreprise, converti en vente en caisse quand le client accepte."""
    id = models.CharField(primary_key=True, max_length=40, default=gen_id)
    num = models.CharField(max_length=30, unique=True)
    shop = models.ForeignKey(Shop, on_delete=models.CASCADE, related_name='quotes')
    client = models.CharField(max_length=160)
    phone = models.CharField(max_length=40, blank=True)
    site = models.CharField('Chantier ou objet', max_length=200, blank=True)
    remise = models.DecimalField('Remise (%)', max_digits=5, decimal_places=2, default=Decimal('0'))
    valid_until = models.DateField()
    status = models.CharField(max_length=12, choices=C.QUOTE_STATUS, default='en_attente')
    note = models.CharField(max_length=400, blank=True)
    sale = models.ForeignKey(Sale, null=True, blank=True, on_delete=models.SET_NULL, related_name='quotes')
    created = models.DateTimeField(default=timezone.now)
    created_by = models.CharField(max_length=160, blank=True)

    class Meta:
        ordering = ['-created']

    def __str__(self):
        return self.num

    @property
    def sub(self):
        return sum((ln.line_total for ln in self.lines.all()), Decimal('0'))

    @property
    def discount(self):
        return (self.sub * self.remise / 100).quantize(Decimal('0.01'))

    @property
    def total(self):
        return self.sub - self.discount

    @property
    def expired(self):
        return self.status == 'en_attente' and self.valid_until < timezone.localdate()

    @property
    def state(self):
        return 'expire' if self.expired else self.status


class QuoteLine(models.Model):
    quote = models.ForeignKey(Quote, on_delete=models.CASCADE, related_name='lines')
    variant = models.ForeignKey(Variant, null=True, blank=True, on_delete=models.SET_NULL)
    product = models.ForeignKey(Product, null=True, blank=True, on_delete=models.SET_NULL)
    name = models.CharField(max_length=200)
    spec = models.CharField(max_length=120, blank=True)
    unit = models.CharField(max_length=20, blank=True)
    qty = models.PositiveIntegerField(default=1)
    unit_price = money_field()

    @property
    def line_total(self):
        return self.unit_price * self.qty


# ---------------------------------------------------------------- fournisseurs et bons de commande

class Supplier(models.Model):
    id = models.CharField(primary_key=True, max_length=40, default=gen_id)
    shop = models.ForeignKey(Shop, on_delete=models.CASCADE, related_name='suppliers')
    name = models.CharField(max_length=160)
    phone = models.CharField(max_length=40, blank=True)
    commune = models.CharField(max_length=60, blank=True)
    delay = models.PositiveSmallIntegerField('Délai de livraison (jours)', default=2)
    note = models.CharField(max_length=300, blank=True)
    created = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ['name']

    def __str__(self):
        return self.name


class PurchaseOrder(models.Model):
    """Bon de commande à un fournisseur ; sa réception ajoute la marchandise au stock."""
    id = models.CharField(primary_key=True, max_length=40, default=gen_id)
    num = models.CharField(max_length=30, unique=True)
    shop = models.ForeignKey(Shop, on_delete=models.CASCADE, related_name='purchases')
    supplier = models.ForeignKey(Supplier, null=True, blank=True, on_delete=models.SET_NULL, related_name='purchases')
    status = models.CharField(max_length=10, choices=C.PO_STATUS, default='envoye')
    note = models.CharField(max_length=300, blank=True)
    created = models.DateTimeField(default=timezone.now)
    created_by = models.CharField(max_length=160, blank=True)
    received_at = models.DateTimeField(null=True, blank=True)
    received_by = models.CharField(max_length=160, blank=True)

    class Meta:
        ordering = ['-created']

    def __str__(self):
        return self.num

    @property
    def total(self):
        return sum((ln.cost * ln.qty for ln in self.lines.all()), Decimal('0'))


class PurchaseLine(models.Model):
    po = models.ForeignKey(PurchaseOrder, on_delete=models.CASCADE, related_name='lines')
    variant = models.ForeignKey(Variant, null=True, blank=True, on_delete=models.SET_NULL)
    product = models.ForeignKey(Product, null=True, blank=True, on_delete=models.SET_NULL)
    name = models.CharField(max_length=200)
    spec = models.CharField(max_length=120, blank=True)
    qty = models.PositiveIntegerField(default=1)
    cost = money_field(help_text='Prix d’achat unitaire')
    qty_received = models.PositiveIntegerField(default=0)


# ---------------------------------------------------------------- sur mesure (atelier de couture)

class Tailoring(models.Model):
    id = models.CharField(primary_key=True, max_length=40, default=gen_id)
    shop = models.ForeignKey(Shop, on_delete=models.CASCADE, related_name='tailorings')
    client = models.CharField(max_length=160)
    phone = models.CharField(max_length=40, blank=True)
    garment = models.CharField('Vêtement', max_length=200)
    measures = models.JSONField(default=dict, blank=True, help_text='{poitrine: 92, taille: 74, …} en centimètres')
    price = money_field()
    deposit = money_field(help_text='Acompte versé')
    due = models.DateField('Date d’essayage ou de remise', null=True, blank=True)
    status = models.CharField(max_length=12, choices=C.TAILOR_STATUS, default='mesures')
    note = models.CharField(max_length=400, blank=True)
    created = models.DateTimeField(default=timezone.now)
    delivered_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['due', '-created']

    @property
    def balance(self):
        return max(Decimal('0'), self.price - self.deposit)

    @property
    def late(self):
        return self.status != 'livree' and self.due and self.due < timezone.localdate()


# ---------------------------------------------------------------- boosts (inclus dans le forfait)

class Boost(models.Model):
    """Demande de mise en avant : l'équipe BNB publie la boutique ou l'article sur ses pages et la rubrique « Sponsorisé »."""
    id = models.CharField(primary_key=True, max_length=40, default=gen_id)
    shop = models.ForeignKey(Shop, on_delete=models.CASCADE, related_name='boosts')
    product = models.ForeignKey(Product, null=True, blank=True, on_delete=models.SET_NULL, related_name='boosts')
    pack = models.CharField(max_length=6, default='w1')
    days = models.PositiveSmallIntegerField(default=7)
    networks = models.JSONField(default=list, blank=True)
    status = models.CharField(max_length=10, choices=C.BOOST_STATUS, default='demande')
    start = models.DateTimeField(null=True, blank=True)
    end = models.DateTimeField(null=True, blank=True)
    note = models.CharField(max_length=300, blank=True)
    created = models.DateTimeField(default=timezone.now)
    created_by = models.CharField(max_length=160, blank=True)
    decided_by = models.CharField(max_length=160, blank=True)

    class Meta:
        ordering = ['-created']

    @property
    def target_name(self):
        return self.product.name if self.product_id else f'Boutique {self.shop.name}'

    @property
    def live(self):
        return self.status == 'en_cours' and self.end and timezone.now() < self.end

    @property
    def pack_name(self):
        return next((n for k, n, d in C.BOOST_PACKS if k == self.pack), self.pack)


# ---------------------------------------------------------------- messages, avis, litiges, signalements

class Message(models.Model):
    """Question d'un client sur un article, et réponses de la boutique (fil par boutique et téléphone)."""
    id = models.CharField(primary_key=True, max_length=40, default=gen_id)
    shop = models.ForeignKey(Shop, on_delete=models.CASCADE, related_name='messages')
    product = models.ForeignKey(Product, null=True, blank=True, on_delete=models.SET_NULL)
    thread = models.CharField(max_length=80, db_index=True)
    cname = models.CharField(max_length=160)
    cphone = models.CharField(max_length=40)
    sender = models.CharField(max_length=8, default='client')
    text = models.TextField(max_length=1500)
    read = models.BooleanField(default=False)
    created = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ['created']

    @staticmethod
    def thread_key(shop_id, phone):
        from .utils import phone9
        return f'{shop_id}:{phone9(phone)}'


class Review(models.Model):
    """Avis vérifié : seul un client livré peut noter sa commande, une fois."""
    id = models.CharField(primary_key=True, max_length=40, default=gen_id)
    shop = models.ForeignKey(Shop, on_delete=models.CASCADE, related_name='reviews')
    order = models.OneToOneField(Order, null=True, blank=True, on_delete=models.SET_NULL, related_name='review')
    products = models.ManyToManyField(Product, blank=True, related_name='reviews')
    name = models.CharField(max_length=160)
    stars = models.PositiveSmallIntegerField(default=5)
    text = models.TextField(max_length=1500, blank=True)
    reply = models.TextField(max_length=1500, blank=True)
    reply_at = models.DateTimeField(null=True, blank=True)
    hidden = models.BooleanField(default=False)
    created = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ['-created']


class Dispute(models.Model):
    """Réclamation d'un client ; le support BNB décide : remboursement par pawaPay ou rejet."""
    id = models.CharField(primary_key=True, max_length=40, default=gen_id)
    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name='disputes')
    shop = models.ForeignKey(Shop, on_delete=models.CASCADE, related_name='disputes')
    reason = models.CharField(max_length=80)
    text = models.TextField(max_length=2000)
    name = models.CharField(max_length=160)
    phone = models.CharField(max_length=40)
    status = models.CharField(max_length=10, default='ouvert')
    resolution = models.CharField(max_length=12, blank=True)
    refund = money_field()
    note = models.CharField(max_length=500, blank=True)
    shop_reply = models.TextField(max_length=1500, blank=True)
    created = models.DateTimeField(default=timezone.now)
    closed_at = models.DateTimeField(null=True, blank=True)
    decided_by = models.CharField(max_length=160, blank=True)

    class Meta:
        ordering = ['-created']

    @property
    def is_open(self):
        return self.status == 'ouvert'


class Recovery(models.Model):
    """Remboursement d'un litige déjà versé à la boutique : BNB le récupère sur ses prochains versements."""
    id = models.CharField(primary_key=True, max_length=40, default=gen_id)
    shop = models.ForeignKey(Shop, on_delete=models.CASCADE, related_name='recoveries')
    dispute = models.ForeignKey(Dispute, null=True, blank=True, on_delete=models.SET_NULL, related_name='recoveries')
    order = models.ForeignKey(Order, null=True, blank=True, on_delete=models.SET_NULL)
    amount = money_field()
    recovered = money_field()
    status = models.CharField(max_length=10, default='en_cours')
    created = models.DateTimeField(default=timezone.now)
    closed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-created']

    @property
    def left(self):
        return max(Decimal('0'), self.amount - self.recovered)


class Report(models.Model):
    """Signalement d'un article par un visiteur, traité par la modération."""
    id = models.CharField(primary_key=True, max_length=40, default=gen_id)
    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name='reports')
    shop = models.ForeignKey(Shop, on_delete=models.CASCADE, related_name='reports')
    reason = models.CharField(max_length=80)
    text = models.TextField(max_length=1500, blank=True)
    phone = models.CharField(max_length=40, blank=True)
    status = models.CharField(max_length=10, default='ouvert')
    note = models.CharField(max_length=300, blank=True)
    handled_by = models.CharField(max_length=160, blank=True)
    created = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ['-created']


class DemoRequest(models.Model):
    """Demande de démonstration envoyée depuis « Vendre sur BNB »."""
    id = models.CharField(primary_key=True, max_length=40, default=gen_id)
    name = models.CharField(max_length=160)
    email = models.EmailField(blank=True)
    country = models.CharField(max_length=2, default='CD')
    phone = models.CharField(max_length=40)
    type = models.CharField(max_length=20, default='detail')
    size = models.CharField(max_length=6, default='1')
    plan = models.CharField(max_length=20, default='essentiel')
    status = models.CharField(max_length=10, choices=C.DEMO_STATUS, default='nouvelle')
    note = models.CharField(max_length=500, blank=True)
    created = models.DateTimeField(default=timezone.now)
    updated = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ['-created']


# ---------------------------------------------------------------- alertes SMS et WhatsApp

class Notice(models.Model):
    """Message SMS ou WhatsApp à un client, une boutique ou un livreur (file d'envoi durable, avec reprises)."""
    id = models.CharField(primary_key=True, max_length=40, default=gen_id)
    channel = models.CharField(max_length=10, default='sms')
    to = models.CharField(max_length=40)
    text = models.TextField(max_length=1000)
    event = models.CharField(max_length=40, blank=True)
    status = models.CharField(max_length=10, default='attente')
    provider = models.CharField(max_length=20, blank=True)
    tries = models.PositiveSmallIntegerField(default=0)
    next_try = models.DateTimeField(null=True, blank=True)
    sent_at = models.DateTimeField(null=True, blank=True)
    error = models.CharField(max_length=300, blank=True)
    ref = models.CharField(max_length=120, blank=True)
    created = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ['-created']
        indexes = [models.Index(fields=['status', 'next_try'])]


# ---------------------------------------------------------------- documents des établissements (chiffrés)

class ShopDocument(models.Model):
    """Pièce justificative d'un compte (RCCM, NIF…) ou d'un établissement (patente, bail, devanture).

    Le fichier est chiffré (AES-256-GCM, voir vault.py) dans un dossier privé que le site ne sert jamais.
    Seule l'équipe de validation de la Console peut l'ouvrir ; chaque ouverture est inscrite au journal.
    La boutique voit l'état de ses documents mais ne peut plus les télécharger."""
    id = models.CharField(primary_key=True, max_length=40, default=gen_id)
    account = models.ForeignKey(Account, on_delete=models.CASCADE, related_name='documents')
    shop = models.ForeignKey(Shop, null=True, blank=True, on_delete=models.CASCADE, related_name='documents',
                             help_text='Établissement concerné (vide : document commun au compte)')
    kind = models.CharField(max_length=12, choices=[(k, n) for k, n, _ in C.DOC_KINDS])
    name_enc = models.TextField('Nom d’origine (chiffré)')
    ext = models.CharField(max_length=6)
    size = models.PositiveIntegerField(default=0)
    fingerprint = models.CharField(max_length=64, db_index=True)
    blob = models.CharField(max_length=200, help_text='Fichier chiffré, relatif au dossier privé')
    status = models.CharField(max_length=10, choices=C.DOC_STATUS, default='attente')
    note = models.CharField(max_length=300, blank=True)
    uploaded_by = models.CharField(max_length=160, blank=True)
    created = models.DateTimeField(default=timezone.now)
    reviewed_by = models.CharField(max_length=160, blank=True)
    reviewed_at = models.DateTimeField(null=True, blank=True)
    views = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ['-created']
        indexes = [models.Index(fields=['account', 'kind', 'status'])]

    @property
    def kind_name(self):
        return C.DOC_NAME.get(self.kind, self.kind)

    @property
    def status_name(self):
        return dict(C.DOC_STATUS).get(self.status, self.status)

    @property
    def status_class(self):
        return C.DOC_CLASS.get(self.status, '')

    @property
    def name(self):
        from . import vault
        try:
            return vault.decrypt_text(self.name_enc, self.id + ':nom')
        except Exception:
            return f'document.{self.ext}'

    @property
    def size_txt(self):
        return f'{self.size / 1024 / 1024:.1f} Mo'.replace('.', ',') if self.size >= 1024 * 1024 else f'{max(1, self.size // 1024)} Ko'

    @property
    def format_name(self):
        from .vault import FORMATS
        return FORMATS.get(self.ext, ('', self.ext.upper()))[1]


# ---------------------------------------------------------------- ventes à crédit

class Debt(models.Model):
    """Vente à crédit : ce que le client doit encore à la boutique."""
    id = models.CharField(primary_key=True, max_length=40, default=gen_id)
    shop = models.ForeignKey(Shop, on_delete=models.CASCADE, related_name='debts')
    sale = models.OneToOneField('Sale', null=True, blank=True, on_delete=models.SET_NULL, related_name='debt')
    client = models.CharField(max_length=160)
    phone = models.CharField(max_length=40)
    amount = money_field(help_text='Montant à crédit (total moins acompte)')
    paid = money_field()
    due = models.DateField('À payer avant le')
    status = models.CharField(max_length=8, choices=C.DEBT_STATUS, default='ouvert')
    note = models.CharField(max_length=200, blank=True)
    created = models.DateTimeField(default=timezone.now)
    created_by = models.CharField(max_length=160, blank=True)
    reminded_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['status', 'due']
        indexes = [models.Index(fields=['shop', 'status'])]

    @property
    def left(self):
        return max(self.amount - self.paid, Decimal('0'))

    @property
    def late(self):
        return self.status == 'ouvert' and self.due < timezone.localdate()


class DebtPayment(models.Model):
    debt = models.ForeignKey(Debt, on_delete=models.CASCADE, related_name='payments')
    amount = money_field()
    pay = models.CharField(max_length=10, choices=C.POS_PAY, default='especes')
    deposit = models.BooleanField('Acompte versé à la vente', default=False)
    at = models.DateTimeField(default=timezone.now)
    by = models.CharField(max_length=160, blank=True)

    class Meta:
        ordering = ['at']


# ---------------------------------------------------------------- caisse : ouverture, clôture, dépenses

class CashSession(models.Model):
    """Journée de caisse : fond à l'ouverture, argent attendu, argent compté à la clôture, écart."""
    id = models.CharField(primary_key=True, max_length=40, default=gen_id)
    shop = models.ForeignKey(Shop, on_delete=models.CASCADE, related_name='cash_sessions')
    opened_at = models.DateTimeField(default=timezone.now)
    opened_by = models.CharField(max_length=160, blank=True)
    float_open = money_field(help_text='Fond de caisse à l’ouverture')
    closed_at = models.DateTimeField(null=True, blank=True)
    closed_by = models.CharField(max_length=160, blank=True)
    expected = money_field()
    counted = money_field()
    diff = money_field()
    totals = models.JSONField(default=dict, blank=True, help_text='Totaux de la journée, figés à la clôture')
    note = models.CharField(max_length=300, blank=True)

    class Meta:
        ordering = ['-opened_at']

    @property
    def is_open(self):
        return self.closed_at is None


class Expense(models.Model):
    id = models.CharField(primary_key=True, max_length=40, default=gen_id)
    shop = models.ForeignKey(Shop, on_delete=models.CASCADE, related_name='expenses')
    session = models.ForeignKey(CashSession, null=True, blank=True, on_delete=models.SET_NULL, related_name='expenses')
    cat = models.CharField(max_length=20, choices=C.EXPENSE_CATS, default='autre')
    label = models.CharField(max_length=200)
    amount = money_field()
    pay = models.CharField(max_length=10, choices=C.EXPENSE_PAY, default='especes')
    at = models.DateTimeField(default=timezone.now)
    by = models.CharField(max_length=160, blank=True)

    class Meta:
        ordering = ['-at']


# ---------------------------------------------------------------- inventaire et ajustements

class StockCount(models.Model):
    id = models.CharField(primary_key=True, max_length=40, default=gen_id)
    shop = models.ForeignKey(Shop, on_delete=models.CASCADE, related_name='stock_counts')
    num = models.CharField(max_length=20)
    cat = models.CharField('Catégorie comptée (vide : tout)', max_length=30, blank=True)
    status = models.CharField(max_length=10, default='en_cours')  # en_cours, valide, annule
    created = models.DateTimeField(default=timezone.now)
    created_by = models.CharField(max_length=160, blank=True)
    validated_at = models.DateTimeField(null=True, blank=True)
    validated_by = models.CharField(max_length=160, blank=True)
    note = models.CharField(max_length=300, blank=True)

    class Meta:
        ordering = ['-created']


class StockCountLine(models.Model):
    count = models.ForeignKey(StockCount, on_delete=models.CASCADE, related_name='lines')
    variant = models.ForeignKey('Variant', on_delete=models.CASCADE)
    expected = models.IntegerField(help_text='Quantité en stock au début du comptage')
    counted = models.IntegerField(null=True, blank=True)

    class Meta:
        ordering = ['variant__product__name', 'variant__position']

    @property
    def diff(self):
        return None if self.counted is None else self.counted - self.expected


class StockAdjust(models.Model):
    """Correction de stock motivée (casse, vol, perte, inventaire…), toujours tracée."""
    shop = models.ForeignKey(Shop, on_delete=models.CASCADE, related_name='adjustments')
    variant = models.ForeignKey('Variant', null=True, on_delete=models.SET_NULL)
    name = models.CharField(max_length=240)
    delta = models.IntegerField()
    reason = models.CharField(max_length=20, choices=C.ADJUST_REASONS)
    note = models.CharField(max_length=200, blank=True)
    value = money_field(help_text='Valeur au prix d’achat (ou de vente si inconnu)')
    count = models.ForeignKey(StockCount, null=True, blank=True, on_delete=models.SET_NULL, related_name='adjustments')
    at = models.DateTimeField(default=timezone.now)
    by = models.CharField(max_length=160, blank=True)

    class Meta:
        ordering = ['-at']


# ---------------------------------------------------------------- retours, échanges et avoirs

class StoreCredit(models.Model):
    """Avoir : bon d'achat remis au client, utilisable en caisse dans tous les établissements du compte."""
    code = models.CharField(primary_key=True, max_length=20)
    account = models.ForeignKey(Account, on_delete=models.CASCADE, related_name='store_credits')
    shop = models.ForeignKey(Shop, on_delete=models.CASCADE, related_name='store_credits')
    client = models.CharField(max_length=160, blank=True)
    phone = models.CharField(max_length=40, blank=True)
    amount = money_field()
    balance = money_field()
    expires = models.DateField()
    created = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ['-created']

    @property
    def usable(self):
        return self.balance > 0 and self.expires >= timezone.localdate()


class Return(models.Model):
    id = models.CharField(primary_key=True, max_length=40, default=gen_id)
    shop = models.ForeignKey(Shop, on_delete=models.CASCADE, related_name='returns')
    num = models.CharField(max_length=20)
    sale = models.ForeignKey('Sale', null=True, blank=True, on_delete=models.SET_NULL, related_name='returns')
    order = models.ForeignKey('Order', null=True, blank=True, on_delete=models.SET_NULL, related_name='returns')
    client = models.CharField(max_length=160, blank=True)
    phone = models.CharField(max_length=40, blank=True)
    reason = models.CharField(max_length=120)
    kind = models.CharField(max_length=10, choices=C.RETURN_KINDS)
    amount = money_field()
    credit = models.ForeignKey(StoreCredit, null=True, blank=True, on_delete=models.SET_NULL, related_name='returns')
    note = models.CharField(max_length=300, blank=True)
    created = models.DateTimeField(default=timezone.now)
    by = models.CharField(max_length=160, blank=True)

    class Meta:
        ordering = ['-created']


class ReturnLine(models.Model):
    ret = models.ForeignKey(Return, on_delete=models.CASCADE, related_name='lines')
    variant = models.ForeignKey('Variant', null=True, blank=True, on_delete=models.SET_NULL)
    name = models.CharField(max_length=240)
    qty = models.PositiveIntegerField()
    unit_price = money_field()
    restock = models.BooleanField(default=True)
    serials = models.TextField(blank=True)


# ---------------------------------------------------------------- promotions et codes promo

class Promo(models.Model):
    id = models.CharField(primary_key=True, max_length=40, default=gen_id)
    shop = models.ForeignKey(Shop, on_delete=models.CASCADE, related_name='promos')
    name = models.CharField(max_length=120)
    kind = models.CharField(max_length=10, choices=C.PROMO_KINDS, default='pct')
    value = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal('10'), help_text='% ou montant ; pour un lot : Y offerts')
    buy = models.PositiveSmallIntegerField('Lot : X achetés', default=2)
    code = models.CharField('Code promo (vide : promotion automatique)', max_length=30, blank=True)
    cats = models.JSONField(default=list, blank=True, help_text='Catégories concernées (vide : toutes)')
    products = models.ManyToManyField('Product', blank=True, related_name='promos')
    channel = models.CharField(max_length=8, choices=C.PROMO_CHANNELS, default='tous')
    start = models.DateField()
    end = models.DateField()
    min_amount = money_field(help_text='Code promo : montant minimum du panier')
    max_uses = models.PositiveIntegerField('Utilisations au plus (0 : sans limite)', default=0)
    uses = models.PositiveIntegerField(default=0)
    given = money_field(help_text='Réductions accordées')
    active = models.BooleanField(default=True)
    created = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ['-created']

    def live(self, today=None):
        d = today or timezone.localdate()
        return self.active and self.start <= d <= self.end and (not self.max_uses or self.uses < self.max_uses)

    @property
    def label(self):
        if self.kind == 'pct':
            return f'−{self.value.normalize():f} %'.replace('.', ',')
        if self.kind == 'montant':
            from .utils import fmt_money
            return f'−{fmt_money(self.value)}'
        return f'{self.buy} achetés, {int(self.value)} offert{"s" if self.value > 1 else ""}'


# ---------------------------------------------------------------- comptes clients

class Customer(models.Model):
    """Compte client du Market : identifié par son téléphone, connexion par code SMS ou WhatsApp (sans mot de passe)."""
    id = models.CharField(primary_key=True, max_length=40, default=gen_id)
    phone = models.CharField(max_length=40, unique=True, help_text='Numéro normalisé (243…)')
    name = models.CharField(max_length=160, blank=True)
    email = models.EmailField(blank=True)
    marketing = models.BooleanField('Accepte les offres par SMS ou WhatsApp', default=False)
    marketing_at = models.DateTimeField(null=True, blank=True)
    created = models.DateTimeField(default=timezone.now)
    last_login = models.DateTimeField(null=True, blank=True)

    def __str__(self):
        return self.name or self.phone

    @property
    def phone_display(self):
        d = self.phone
        return f'+{d[:3]} {d[3:5]} {d[5:8]} {d[8:]}' if len(d) == 12 and d.startswith('243') else d


class CustomerAddress(models.Model):
    customer = models.ForeignKey(Customer, on_delete=models.CASCADE, related_name='addresses')
    label = models.CharField(max_length=60, default='Maison')
    commune = models.CharField(max_length=60)
    addr = models.CharField(max_length=240)
    lat = models.FloatField(null=True, blank=True)
    lng = models.FloatField(null=True, blank=True)

    class Meta:
        ordering = ['id']


class Favorite(models.Model):
    customer = models.ForeignKey(Customer, on_delete=models.CASCADE, related_name='favorites')
    product = models.ForeignKey('Product', on_delete=models.CASCADE, related_name='favorited')
    created = models.DateTimeField(default=timezone.now)

    class Meta:
        unique_together = [('customer', 'product')]
        ordering = ['-created']


# ---------------------------------------------------------------- factures normalisées (DGI)

class Invoice(models.Model):
    """Facture d'une vente ou d'une commande livrée, avec les références du dispositif électronique fiscal (DEF)."""
    id = models.CharField(primary_key=True, max_length=40, default=gen_id)
    shop = models.ForeignKey(Shop, on_delete=models.CASCADE, related_name='invoices')
    num = models.CharField(max_length=30)
    sale = models.OneToOneField('Sale', null=True, blank=True, on_delete=models.SET_NULL, related_name='invoice')
    order = models.OneToOneField('Order', null=True, blank=True, on_delete=models.SET_NULL, related_name='invoice')
    client = models.CharField(max_length=160, blank=True)
    client_nif = models.CharField(max_length=40, blank=True)
    total_ttc = money_field()
    total_ht = money_field()
    tva = money_field()
    status = models.CharField(max_length=14, choices=C.INVOICE_STATUS, default='a_normaliser')
    created = models.DateTimeField(default=timezone.now)
    def_code = models.CharField('Code ou n° du DEF', max_length=60, blank=True)
    def_num = models.CharField('N° de la facture normalisée', max_length=60, blank=True)
    def_counter = models.CharField('Compteur', max_length=40, blank=True)
    def_sig = models.CharField('Code de sécurité ou signature', max_length=200, blank=True)
    def_qr = models.CharField('Contenu du QR code', max_length=500, blank=True)
    def_at = models.DateTimeField(null=True, blank=True)
    normalized_by = models.CharField(max_length=160, blank=True)
    error = models.CharField(max_length=300, blank=True)

    class Meta:
        ordering = ['-created']
        unique_together = [('shop', 'num')]


# ---------------------------------------------------------------- sécurité des accès

class UserDevice(models.Model):
    """Appareil connecté à un accès boutique ou Console (session), pour les déconnecter à distance."""
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='devices')
    session_key = models.CharField(max_length=60, unique=True)
    ua = models.CharField(max_length=300, blank=True)
    ip = models.CharField(max_length=60, blank=True)
    created = models.DateTimeField(default=timezone.now)
    last_seen = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ['-last_seen']

    @property
    def label(self):
        u = self.ua.lower()
        sys = 'Android' if 'android' in u else 'iPhone' if 'iphone' in u else 'Windows' if 'windows' in u else 'Mac' if 'mac os' in u else 'Linux' if 'linux' in u else 'Appareil'
        nav = 'Edge' if 'edg/' in u else 'Chrome' if 'chrome' in u else 'Firefox' if 'firefox' in u else 'Safari' if 'safari' in u else 'navigateur'
        if 'livbnb' in u:
            nav = 'application LivBNB'
        return f'{nav} sur {sys}'


# ---------------------------------------------------------------- supervision et planificateur

class ErrorEvent(models.Model):
    """Erreur technique notée par le journal (pages en erreur 500, échecs de paiement, tâches en échec)."""
    created = models.DateTimeField(default=timezone.now)
    source = models.CharField(max_length=80)
    message = models.CharField(max_length=500)
    detail = models.TextField(blank=True)
    path = models.CharField(max_length=300, blank=True)
    count = models.PositiveIntegerField(default=1)
    last = models.DateTimeField(default=timezone.now)
    fingerprint = models.CharField(max_length=64, db_index=True)

    class Meta:
        ordering = ['-last']


class Job(models.Model):
    """Tâche du planificateur (bnb_worker) : dernier passage, réussite ou erreur."""
    name = models.CharField(primary_key=True, max_length=40)
    every = models.PositiveIntegerField('Intervalle (secondes)', default=60)
    last_run = models.DateTimeField(null=True, blank=True)
    last_ok = models.DateTimeField(null=True, blank=True)
    last_error = models.TextField(blank=True)
    last_result = models.CharField(max_length=200, blank=True)
    runs = models.PositiveIntegerField(default=0)
    failures = models.PositiveIntegerField(default=0)
    running_until = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['name']
