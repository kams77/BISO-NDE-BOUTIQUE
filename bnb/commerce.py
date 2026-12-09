"""Devis, fournisseurs et bons de commande, sur mesure, boosts, messages, avis, litiges, signalements et démos.
Toutes les règles (droits, stock, montants, délais) sont vérifiées ici, côté serveur."""
from datetime import timedelta
from decimal import Decimal

from django.db import transaction
from django.db.models import F
from django.utils import timezone

from . import constants as C
from . import notify
from .models import (Boost, DemoRequest, Dispute, Message, Order, Product, PurchaseLine, PurchaseOrder, Quote, QuoteLine, Recovery, Report,
                     Review, Sale, SaleItem, Supplier, Tailoring, Variant)
from .services import BnbError, _hist, _open_warranties, add_entry, audit, now
from .utils import dec, digits, fmt_money, phone9, plural, r2, to_int


def _next_num(model, prefix, width=4, start=1):
    last = model.objects.filter(num__startswith=prefix).order_by('-num').values_list('num', flat=True).first()
    n = start
    if last:
        tail = last[len(prefix):]
        n = int(tail) + 1 if tail.isdigit() else start
    return f'{prefix}{n:0{width}d}'


def _lines(shop, rows):
    """rows : [(variant_id, qty, price ou None)] → [(variant, qty, price)] des articles de la boutique."""
    out = []
    for vid, q, price in rows:
        q = to_int(q, 0)
        if q <= 0:
            continue
        v = Variant.objects.select_related('product').filter(pk=vid, product__shop=shop).first()
        if not v:
            raise BnbError('Article introuvable dans cet établissement.')
        out.append((v, q, price))
    if not out:
        raise BnbError('Ajoutez au moins un article.')
    return out


# ---------------------------------------------------------------- devis

def quote_create(shop, data, rows, user=None):
    client = (data.get('client') or '').strip()
    if not client:
        raise BnbError('Indiquez le client.')
    remise = max(Decimal('0'), min(Decimal('30'), dec(data.get('remise'), Decimal('0'))))
    days = max(1, min(90, to_int(data.get('days'), C.QUOTE_DAYS)))
    with transaction.atomic():
        q = Quote.objects.create(num=_next_num(Quote, 'DV-'), shop=shop, client=client[:160], phone=(data.get('phone') or '').strip()[:40],
                                 site=(data.get('site') or '').strip()[:200], remise=remise, valid_until=timezone.localdate() + timedelta(days=days),
                                 note=(data.get('note') or '').strip()[:400], created_by=getattr(user, 'label', ''))
        for v, n, price in _lines(shop, rows):
            u = v.product.unit_price(v, n)
            if price not in (None, ''):
                u = max(Decimal('0'), dec(price, u))
            QuoteLine.objects.create(quote=q, variant=v, product=v.product, name=v.product.name, spec=v.label[:120], unit=v.product.unit or '',
                                     qty=n, unit_price=r2(u))
    return q


def quote_status(q, st):
    if st not in ('accepte', 'refuse', 'en_attente') or q.status == 'converti':
        raise BnbError('Ce devis ne peut plus changer.')
    q.status = st
    q.save(update_fields=['status'])
    return q


def quote_convert(q, pay, user=None):
    """Devis accepté → vente en caisse au prix du devis, stock déduit."""
    if q.status == 'converti':
        raise BnbError('Ce devis est déjà converti en vente.')
    if q.status == 'refuse':
        raise BnbError('Ce devis a été refusé.')
    if pay not in dict(C.POS_PAY):
        raise BnbError('Choisissez le moyen de paiement.')
    k = (100 - q.remise) / 100
    with transaction.atomic():
        lines = list(q.lines.select_related('variant', 'product'))
        locked = {v.pk: v for v in Variant.objects.select_for_update().filter(pk__in=[ln.variant_id for ln in lines if ln.variant_id])}
        for ln in lines:
            v = locked.get(ln.variant_id)
            if not v:
                raise BnbError(f'{ln.name} n’existe plus dans le catalogue.')
            if v.qty < ln.qty:
                raise BnbError(f'Stock insuffisant : {ln.name} ({ln.spec}), {v.qty} disponible(s).')
        gross = q.sub
        sale = Sale.objects.create(shop=q.shop, pay=pay, gross=gross, discount=q.discount, total=q.total, client=q.client, phone=q.phone,
                                   seller=user if getattr(user, 'kind', '') == 'shop' else None)
        for ln in lines:
            v = locked[ln.variant_id]
            it = SaleItem.objects.create(sale=sale, product=ln.product, name=ln.name, size=v.size, color=v.color, qty=ln.qty,
                                         unit_price=r2(ln.unit_price * k))
            Variant.objects.filter(pk=v.pk).update(qty=F('qty') - ln.qty)
            _open_warranties(q.shop, it, [], q.client, q.phone, sale=sale)
        q.status, q.sale = 'converti', sale
        q.save(update_fields=['status', 'sale'])
    return sale


# ---------------------------------------------------------------- fournisseurs et bons de commande

def supplier_save(shop, data, sup=None):
    name = (data.get('name') or '').strip()
    if not name:
        raise BnbError('Indiquez le nom du fournisseur.')
    sup = sup or Supplier(shop=shop)
    sup.name, sup.phone = name[:160], (data.get('phone') or '').strip()[:40]
    sup.commune = data.get('commune') if data.get('commune') in C.COMMUNES else ''
    sup.delay = max(0, min(90, to_int(data.get('delay'), 2)))
    sup.note = (data.get('note') or '').strip()[:300]
    sup.save()
    return sup


def po_create(shop, supplier, rows, note='', user=None):
    if not supplier or supplier.shop_id != shop.id:
        raise BnbError('Choisissez un fournisseur.')
    with transaction.atomic():
        po = PurchaseOrder.objects.create(num=_next_num(PurchaseOrder, 'BC-'), shop=shop, supplier=supplier, note=note.strip()[:300],
                                          created_by=getattr(user, 'label', ''))
        for v, n, cost in _lines(shop, rows):
            PurchaseLine.objects.create(po=po, variant=v, product=v.product, name=v.product.name, spec=v.label[:120], qty=n,
                                        cost=r2(max(Decimal('0'), dec(cost, Decimal('0')))))
    return po


def po_receive(po, received, user=None):
    """received : {ligne: quantité reçue}. La marchandise reçue s'ajoute au stock de l'établissement."""
    if po.status != 'envoye':
        raise BnbError('Ce bon de commande est déjà clos.')
    with transaction.atomic():
        po = PurchaseOrder.objects.select_for_update().get(pk=po.pk)
        if po.status != 'envoye':
            raise BnbError('Ce bon de commande est déjà clos.')
        n = 0
        for ln in po.lines.all():
            q = max(0, min(10 * ln.qty, to_int(received.get(ln.pk, ln.qty), ln.qty)))
            ln.qty_received = q
            ln.save(update_fields=['qty_received'])
            if q and ln.variant_id:
                Variant.objects.filter(pk=ln.variant_id).update(qty=F('qty') + q, **({'cost': ln.cost} if ln.cost else {}))
                n += q
        po.status, po.received_at, po.received_by = 'recu', now(), getattr(user, 'label', '')
        po.save(update_fields=['status', 'received_at', 'received_by'])
    return n


def po_cancel(po):
    if po.status != 'envoye':
        raise BnbError('Ce bon de commande est déjà clos.')
    po.status = 'annule'
    po.save(update_fields=['status'])


# ---------------------------------------------------------------- sur mesure

def tailoring_save(shop, data, t=None):
    client, garment = (data.get('client') or '').strip(), (data.get('garment') or '').strip()
    if not client or not garment:
        raise BnbError('Indiquez le client et le vêtement.')
    price = max(Decimal('0'), dec(data.get('price'), Decimal('0')))
    deposit = max(Decimal('0'), dec(data.get('deposit'), Decimal('0')))
    if deposit > price:
        raise BnbError('L’acompte dépasse le prix.')
    t = t or Tailoring(shop=shop)
    t.client, t.garment, t.phone = client[:160], garment[:200], (data.get('phone') or '').strip()[:40]
    t.measures = {k: max(0, min(400, to_int(data.get('m_' + k), 0))) for k, _ in C.MKEYS}
    t.price, t.deposit = r2(price), r2(deposit)
    try:
        from datetime import date
        t.due = date.fromisoformat(data.get('due')) if data.get('due') else None
    except ValueError:
        raise BnbError('Date d’essayage invalide.')
    t.note = (data.get('note') or '').strip()[:400]
    t.save()
    return t


def tailoring_step(t, pay='especes', user=None):
    """Étape suivante ; à la remise, la commande devient une vente de caisse (acompte compris)."""
    order = [k for k, _ in C.TAILOR_STATUS]
    if t.status == 'livree':
        raise BnbError('Cette commande est déjà livrée.')
    new = order[order.index(t.status) + 1]
    with transaction.atomic():
        if new == 'livree':
            sale = Sale.objects.create(shop=t.shop, pay=pay if pay in dict(C.POS_PAY) else 'especes', gross=t.price, discount=Decimal('0'),
                                       total=t.price, client=t.client, phone=t.phone,
                                       seller=user if getattr(user, 'kind', '') == 'shop' else None)
            SaleItem.objects.create(sale=sale, product=None, name=f'Sur mesure : {t.garment}', size='', color='', qty=1, unit_price=t.price)
            t.delivered_at = now()
        t.status = new
        t.save()
    return t


# ---------------------------------------------------------------- boosts

def boost_quota(acct):
    p = acct.plan
    return p.boosts if p and p.boosts is not None else C.BOOST_QUOTA.get(acct.plan_id, 0)


def boosts_used(acct):
    return Boost.objects.filter(shop__account=acct, created__gte=now() - timedelta(days=30)).exclude(status__in=('refuse', 'annule')).count()


def boost_request(shop, product_id, pack, networks, user=None):
    if not shop.visible():
        raise BnbError('Votre établissement doit être visible sur le Market pour demander un boost.')
    acct = shop.account
    if boosts_used(acct) >= boost_quota(acct):
        raise BnbError('Plus de boost disponible sur cette période de 30 jours : passez à un forfait supérieur ou attendez la fin de la période.')
    packs = {k: d for k, n, d in C.BOOST_PACKS}
    if pack not in packs:
        raise BnbError('Choisissez une durée.')
    nets = [x for x in networks if x in dict(C.BOOST_NETWORKS)]
    if not nets:
        raise BnbError('Choisissez au moins un réseau.')
    p = None
    if product_id:
        p = Product.objects.filter(pk=product_id, shop=shop, published=True, blocked=False).first()
        if not p:
            raise BnbError('Article introuvable ou non publié.')
    return Boost.objects.create(shop=shop, product=p, pack=pack, days=packs[pack], networks=nets, created_by=getattr(user, 'label', ''))


def boost_cancel(b):
    if b.status != 'demande':
        raise BnbError('Ce boost est déjà lancé ou clos.')
    b.status = 'annule'
    b.save(update_fields=['status'])


def boost_decide(b, act, note='', user=None):
    if act == 'launch':
        if b.status != 'demande':
            raise BnbError('Ce boost n’est plus en attente.')
        b.status, b.start, b.end = 'en_cours', now(), now() + timedelta(days=b.days)
    elif act == 'refuse':
        if b.status != 'demande':
            raise BnbError('Ce boost n’est plus en attente.')
        if len(note.strip()) < 3:
            raise BnbError('Indiquez la raison du refus.')
        b.status = 'refuse'
    elif act == 'close':
        if b.status != 'en_cours':
            raise BnbError('Ce boost n’est pas en cours.')
        b.status = 'termine'
    else:
        raise BnbError('Action inconnue.')
    b.note, b.decided_by = note.strip()[:300], getattr(user, 'label', '')
    b.save()
    if user is not None:
        audit(user, {'launch': 'Boost lancé', 'refuse': 'Boost refusé', 'close': 'Boost terminé'}[act], b.target_name, b.shop.name)
    if act == 'launch':
        notify.event('boost_live', boost=b)
    return b


def live_boosts():
    return Boost.objects.filter(status='en_cours', end__gt=now()).select_related('shop', 'product')


# ---------------------------------------------------------------- messages

def ask(shop, product, name, phone, text):
    name, text = (name or '').strip(), (text or '').strip()
    if not name or len(digits(phone)) < 9:
        raise BnbError('Indiquez votre nom et votre téléphone : la boutique vous répond par ce numéro.')
    if len(text) < 4:
        raise BnbError('Écrivez votre question.')
    return Message.objects.create(shop=shop, product=product, thread=Message.thread_key(shop.id, phone), cname=name[:160], cphone=phone.strip()[:40],
                                  sender='client', text=text[:1500])


def reply(shop, thread, text, user=None):
    text = (text or '').strip()
    first = Message.objects.filter(shop=shop, thread=thread).order_by('created').first()
    if not first:
        raise BnbError('Conversation introuvable.')
    if len(text) < 2:
        raise BnbError('Écrivez votre réponse.')
    last_p = Message.objects.filter(shop=shop, thread=thread).exclude(product=None).order_by('-created').first()
    m = Message.objects.create(shop=shop, product=last_p.product if last_p else None, thread=thread, cname=first.cname, cphone=first.cphone,
                               sender='shop', text=text[:1500], read=True)
    Message.objects.filter(shop=shop, thread=thread, sender='client', read=False).update(read=True)
    notify.event('reply', msg=m)
    return m


# ---------------------------------------------------------------- avis

def review_create(order, phone, stars, text):
    if phone9(order.customer_phone) != phone9(phone):
        raise BnbError('Commande introuvable.')
    if order.status != 'livree':
        raise BnbError('Vous pourrez donner votre avis une fois la commande livrée.')
    if Review.objects.filter(order=order).exists():
        raise BnbError('Vous avez déjà donné votre avis sur cette commande.')
    stars = to_int(stars, 0)
    if not 1 <= stars <= 5:
        raise BnbError('Choisissez une note de 1 à 5 étoiles.')
    r = Review.objects.create(shop=order.shop, order=order, name=order.customer_name[:160], stars=stars, text=(text or '').strip()[:1500])
    r.products.set([it.product_id for it in order.items.all() if it.product_id])
    return r


def review_reply(r, text):
    r.reply, r.reply_at = (text or '').strip()[:1500], now() if (text or '').strip() else None
    r.save(update_fields=['reply', 'reply_at'])
    return r


def rating(qs):
    """(moyenne, nombre) des avis visibles."""
    vals = list(qs.filter(hidden=False).values_list('stars', flat=True))
    return (round(sum(vals) / len(vals), 1), len(vals)) if vals else (None, 0)


# ---------------------------------------------------------------- litiges

def can_dispute(order):
    if order.status == 'annulee' or order.disputes.exists():  # une réclamation par commande : la décision du support est définitive
        return False
    if order.status == 'livree':
        return bool(order.delivered_at and now() - order.delivered_at <= timedelta(days=C.DISPUTE_DAYS))
    return order.paid or order.status == 'expediee'


def dispute_open(order, phone, reason, text):
    if phone9(order.customer_phone) != phone9(phone):
        raise BnbError('Commande introuvable.')
    if not can_dispute(order):
        raise BnbError(f'Réclamation impossible pour cette commande (déjà ouverte, annulée, ou livrée il y a plus de {C.DISPUTE_DAYS} jours).')
    if reason not in C.DREASONS:
        raise BnbError('Choisissez le motif de la réclamation.')
    if len((text or '').strip()) < 8:
        raise BnbError('Expliquez le problème en quelques mots.')
    d = Dispute.objects.create(order=order, shop=order.shop, reason=reason, text=text.strip()[:2000], name=order.customer_name, phone=order.customer_phone)
    order.log(f'Réclamation ouverte : {reason}')
    order.save()
    return d


def dispute_shop_reply(d, text):
    if not d.is_open:
        raise BnbError('Ce litige est clos.')
    d.shop_reply = (text or '').strip()[:1500]
    d.save(update_fields=['shop_reply'])


def dispute_decide(d, resolution, refund, note, user):
    """Décision du support : rejet, ou remboursement réel du client par pawaPay.
    Commande payée par Mobile Money : remboursement du paiement ; payée en espèces : versement sur le Mobile Money du client.
    Pas encore livrée : rien n'est crédité à la boutique.
    Déjà versée à la boutique (ou payée en espèces) : BNB rembourse et récupère la somme sur les prochains versements."""
    if not d.is_open:
        raise BnbError('Ce litige est déjà clos.')
    note = (note or '').strip()
    if len(note) < 3:
        raise BnbError('Expliquez la décision : le client et la boutique la verront.')
    o = d.order
    with transaction.atomic():
        if resolution == 'rembourse':
            amount = r2(dec(refund, Decimal('0')))
            most = o.total if o.status == 'livree' else o.amount_due
            if amount <= 0 or amount > most:
                raise BnbError(f'Montant à rembourser entre 0 et {fmt_money(most)}.')
            from . import payments
            if not o.paid and o.status != 'livree':
                raise BnbError('Le client n’a encore rien payé pour cette commande : aucun remboursement à faire.')
            if payments.refund_order(o, f'Litige {d.reason}', amount, by=user.label) is None:
                raise BnbError('Aucun paiement pawaPay n’est enregistré pour cette commande : remboursement impossible depuis BNB.')
            d.refund = amount
            o.log(f'Litige : remboursement de {fmt_money(amount)} demandé à pawaPay')
            if o.status == 'livree':
                share = r2(amount * (100 - o.rate) / 100)  # BNB rend aussi sa commission sur la part remboursée
                Recovery.objects.create(shop=o.shop, dispute=d, order=o, amount=share)
                o.log(f'{fmt_money(share)} récupérés sur les prochains versements de la boutique ({C.RECOVER_PCT} % de chaque versement)')
                if o.commission:
                    o.commission = max(Decimal('0'), r2(o.commission - (amount - share)))
            elif o.status != 'annulee' and amount >= o.amount_due:
                # remboursement complet avant livraison : la commande est annulée et le stock revient en boutique
                for it in o.items.all():
                    v = Variant.objects.filter(product_id=it.product_id, size=it.size, color=it.color).first() if it.product_id else None
                    if v:
                        Variant.objects.filter(pk=v.pk).update(qty=F('qty') + it.qty)
                o.status = 'annulee'
                _hist(o, 'annulee')
                if o.liv in ('proposee', 'acceptee', 'aucun'):
                    o.liv, o.agent = '', None
        elif resolution != 'rejete':
            raise BnbError('Choisissez la décision.')
        d.status, d.resolution, d.note, d.closed_at, d.decided_by = 'resolu', resolution, note[:500], now(), user.label
        d.save()
        o.save()
    audit(user, 'Litige remboursé' if resolution == 'rembourse' else 'Litige rejeté', o.num, f'{d.reason} · {note[:120]}')
    notify.event('dispute_closed', dispute=d)
    return d


def withhold_recovery(shop, paid, ref):
    """À chaque versement, retient une part pour les litiges remboursés par BNB (Recovery)."""
    budget = r2(Decimal(paid) * C.RECOVER_PCT / 100)
    for rec in Recovery.objects.select_for_update().filter(shop=shop, status='en_cours').order_by('created'):
        if budget <= 0:
            break
        x = min(budget, rec.left)
        if x <= 0:
            continue
        add_entry(shop, 'retenue', f'Retenue litige {rec.order.num if rec.order else ""} · sur {ref}', -x, ref=rec.id)
        rec.recovered = r2(rec.recovered + x)
        budget -= x
        if rec.left <= 0:
            rec.status, rec.closed_at = 'solde', now()
        rec.save()


# ---------------------------------------------------------------- signalements et modération des articles

def report_create(product, reason, text, phone=''):
    if reason not in C.RREASONS:
        raise BnbError('Choisissez le motif du signalement.')
    return Report.objects.create(product=product, shop=product.shop, reason=reason, text=(text or '').strip()[:1500], phone=(phone or '').strip()[:40])


def product_block(p, reason, user):
    if reason not in C.BREASONS:
        raise BnbError('Choisissez le motif du blocage.')
    p.blocked, p.block_reason = True, reason
    p.save(update_fields=['blocked', 'block_reason'])
    Report.objects.filter(product=p, status='ouvert').update(status='traite', note=f'Article bloqué : {reason}', handled_by=user.label)
    audit(user, 'Article bloqué', p.name, f'{p.shop.name} · {reason}')


def product_unblock(p, user):
    p.blocked, p.block_reason = False, ''
    p.save(update_fields=['blocked', 'block_reason'])
    audit(user, 'Article débloqué', p.name, p.shop.name)


def report_dismiss(r, user):
    r.status, r.handled_by, r.note = 'rejete', user.label, 'Signalement non retenu'
    r.save(update_fields=['status', 'handled_by', 'note'])
    audit(user, 'Signalement non retenu', r.product.name, r.reason)


# ---------------------------------------------------------------- demandes de démo

def demo_create(data):
    name, phone = (data.get('name') or '').strip(), (data.get('phone') or '').strip()
    if not name or len(digits(phone)) < 8:
        raise BnbError('Indiquez votre nom et votre téléphone.')
    t = data.get('type') if data.get('type') in C.ETYPES and data.get('type') != 'depot' else 'detail'
    size = data.get('size') if data.get('size') in dict(C.DSIZES) else '1'
    country = data.get('country') if data.get('country') in {c for c, _, _ in C.COUNTRIES} else 'CD'
    return DemoRequest.objects.create(name=name[:160], email=(data.get('email') or '').strip()[:254], country=country, phone=phone[:40], type=t,
                                      size=size, plan=C.DPLAN.get(size, 'essentiel'))


def demo_update(d, status, note, user):
    if status not in dict(C.DEMO_STATUS):
        raise BnbError('État inconnu.')
    d.status, d.note, d.updated = status, (note or '').strip()[:500], now()
    d.save()
    audit(user, 'Demande de démo : ' + dict(C.DEMO_STATUS)[status].lower(), d.name, d.phone)
    return d


# ---------------------------------------------------------------- chiffres

def plural_s(n, w):
    return plural(n, w)
