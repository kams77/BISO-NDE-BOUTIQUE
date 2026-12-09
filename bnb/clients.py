"""Comptes clients du Market : connexion par code reçu par SMS ou WhatsApp, sans mot de passe.

Tout ce que BNB connaît déjà avec ce numéro (commandes, tickets de caisse avec fidélité, garanties, avoirs,
crédits) apparaît dès la première connexion. Le client peut télécharger ses données et supprimer son compte."""
import secrets

from django.core.cache import cache
from django.utils import timezone

from . import notify
from .models import Customer, CustomerAddress, Debt, Favorite, LoyaltyMember, Order, Review, StoreCredit, Warranty
from .services import BnbError
from .utils import login_key, phone9

SESSION = 'client_id'


def available():
    """Les comptes clients exigent un vrai fournisseur SMS ou WhatsApp : le code n'est jamais affiché à l'écran."""
    return bool(notify.channels())


def send_code(phone):
    key = login_key(phone)
    if len(phone9(phone)) < 9:
        raise BnbError('Numéro de téléphone invalide.')
    code = f'{secrets.randbelow(1000000):06d}'
    n = notify.send(phone, f'BNB : votre code de connexion est {code}. Il expire dans 10 minutes. Ne le donnez à personne, même à BNB.',
                    'code_compte', secret=code)
    if not n or n.status != 'envoye':
        raise BnbError('Le code n’a pas pu être envoyé par SMS ou WhatsApp. Vérifiez le numéro et réessayez dans un instant.')
    cache.set(f'client-otp:{key}', {'code': code, 'tries': 0}, 600)
    return code


def check_code(phone, code):
    key = f'client-otp:{login_key(phone)}'
    d = cache.get(key) or {}
    if d and d.get('tries', 0) < 5 and secrets.compare_digest(str(d.get('code')), (code or '').strip()):
        cache.delete(key)
        return True
    if d:
        d['tries'] = d.get('tries', 0) + 1
        cache.set(key, d, 600)
    return False


def sign_in(request, phone, name=''):
    key = login_key(phone)
    c, _ = Customer.objects.get_or_create(phone=key, defaults={'name': (name or '')[:160]})
    c.last_login = timezone.now()
    c.save(update_fields=['last_login'])
    request.session.cycle_key()  # nouvelle session : rien ne reste de la précédente
    request.session[SESSION] = c.id
    v = request.session.get('verified') or []
    if phone9(phone) not in v:
        request.session['verified'] = (v + [phone9(phone)])[-5:]
    request.session['track'] = phone
    return c


def current(request):
    cid = request.session.get(SESSION)
    return Customer.objects.filter(pk=cid).first() if cid else None


def sign_out(request):
    request.session.pop(SESSION, None)
    request.session.pop('verified', None)
    request.session.pop('track', None)


def _mine(qs, field, c):
    d = phone9(c.phone)
    return [x for x in qs.filter(**{f'{field}__endswith': d[-4:]}) if phone9(getattr(x, field)) == d]


def orders(c):
    return _mine(Order.objects.select_related('shop').prefetch_related('items').order_by('-created'), 'customer_phone', c)


def warranties(c):
    return _mine(Warranty.objects.select_related('shop').order_by('-start'), 'phone', c)


def loyalty(c):
    return _mine(LoyaltyMember.objects.select_related('account'), 'phone', c)


def debts(c):
    return _mine(Debt.objects.select_related('shop').exclude(status='annule'), 'phone', c)


def credits(c):
    return [x for x in _mine(StoreCredit.objects.select_related('shop'), 'phone', c) if x.usable]


def reviews(c):
    d = phone9(c.phone)
    return [r for r in Review.objects.filter(order__customer_phone__endswith=d[-4:]).select_related('shop', 'order')
            if phone9(r.order.customer_phone) == d]


def export(c):
    """Toutes les données du client, en un fichier JSON lisible."""
    from .utils import fmt_money

    def dt(v):
        return timezone.localtime(v).strftime('%d/%m/%Y %H:%M') if v else ''
    return {
        'compte': {'telephone': c.phone, 'nom': c.name, 'email': c.email, 'cree_le': dt(c.created), 'offres_acceptees': c.marketing},
        'adresses': [{'nom': a.label, 'commune': a.commune, 'adresse': a.addr} for a in c.addresses.all()],
        'favoris': [f.product.name for f in c.favorites.select_related('product')],
        'commandes': [{'numero': o.num, 'date': dt(o.created), 'boutique': o.shop.name, 'etat': o.get_status_display(), 'total': fmt_money(o.total),
                       'articles': [f'{i.qty} × {i.name} {i.size}'.strip() for i in o.items.all()], 'adresse': o.customer_addr} for o in orders(c)],
        'garanties': [{'appareil': w.name, 'numero_serie': w.serial, 'jusqu_au': w.end.strftime('%d/%m/%Y'), 'boutique': w.shop.name} for w in warranties(c)],
        'fidelite': [{'enseigne': m.account.name, 'points': m.points} for m in loyalty(c)],
        'credits': [{'boutique': d.shop.name, 'reste': fmt_money(d.left), 'echeance': d.due.strftime('%d/%m/%Y')} for d in debts(c)],
        'avoirs': [{'code': a.code, 'solde': fmt_money(a.balance), 'valable_jusqu_au': a.expires.strftime('%d/%m/%Y')} for a in credits(c)],
        'avis': [{'boutique': r.shop.name, 'note': r.stars, 'texte': r.text} for r in reviews(c)],
    }


def delete(request, c):
    """Supprime le compte, les adresses et les favoris. Les commandes et tickets restent chez les boutiques
    (obligations comptables et fiscales) mais ne sont plus reliés à un compte."""
    from .services import audit
    phone = c.phone
    c.delete()
    sign_out(request)
    audit(None, 'Compte client supprimé à sa demande', '•••' + phone[-4:], 'adresses et favoris effacés')


def add_address(c, label, commune, addr, lat=None, lng=None):
    from . import constants as C
    if commune not in C.COMMUNES or not (addr or '').strip():
        raise BnbError('Choisissez la commune et écrivez l’adresse.')
    if c.addresses.count() >= 6:
        raise BnbError('Six adresses au plus : supprimez-en une.')
    return CustomerAddress.objects.create(customer=c, label=(label or 'Adresse').strip()[:60], commune=commune, addr=addr.strip()[:240],
                                          lat=lat, lng=lng)


def toggle_favorite(c, product):
    f = Favorite.objects.filter(customer=c, product=product).first()
    if f:
        f.delete()
        return False
    Favorite.objects.create(customer=c, product=product)
    return True


def points_total(c):
    return sum(m.points for m in loyalty(c))


def spent(c):
    return sum((o.total for o in orders(c) if o.status == 'livree'), 0)

