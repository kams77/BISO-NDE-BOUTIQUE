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

    class Meta:
        ordering = ['-created']

    def __str__(self):
        return self.name

    @property
    def is_hw(self):
        return self.kind in C.HW_KINDS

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


class Photo(models.Model):
    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name='photos')
    image = models.ImageField(upload_to=photo_path)
    position = models.PositiveSmallIntegerField(default=0)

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

    @property
    def line_total(self):
        return self.unit_price * self.qty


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

    @property
    def line_total(self):
        return self.unit_price * self.qty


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
