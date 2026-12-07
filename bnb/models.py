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
        super().save(*a, **kw)
        cache.delete('bnb_cfg')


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

    class Meta:
        ordering = ['-created']
        indexes = [models.Index(fields=['shop', 'published', 'blocked'])]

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
    code = models.CharField(max_length=6)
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
    vippi_ref = models.CharField(max_length=60, blank=True)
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

    @property
    def line_total(self):
        return self.unit_price * self.qty

    @property
    def serial_list(self):
        return split_serials(self.serials)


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

    @property
    def line_total(self):
        return self.unit_price * self.qty

    @property
    def serial_list(self):
        return split_serials(self.serials)


# ---------------------------------------------------------------- portefeuille Vippi (copie du relevé)

class WalletEntry(models.Model):
    """Mouvement du portefeuille Vippi d'un établissement. BNB n'en garde qu'une copie, avec une empreinte."""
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
    """Réclamation d'un client ; le support BNB décide : remboursement par Vippi ou rejet."""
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
    """Message SMS ou WhatsApp envoyé (ou simulé) à un client, une boutique ou un livreur."""
    id = models.CharField(primary_key=True, max_length=40, default=gen_id)
    channel = models.CharField(max_length=10, default='sms')
    to = models.CharField(max_length=40)
    text = models.TextField(max_length=1000)
    event = models.CharField(max_length=40, blank=True)
    status = models.CharField(max_length=10, default='simule')
    provider = models.CharField(max_length=20, blank=True)
    error = models.CharField(max_length=300, blank=True)
    ref = models.CharField(max_length=120, blank=True)
    created = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ['-created']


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
