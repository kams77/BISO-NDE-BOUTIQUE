"""Espace boutique : clôture de caisse et dépenses, ventes à crédit, retours et avoirs, inventaire, promotions,
factures normalisées, et réception des ventes faites sans connexion."""
import json
from datetime import timedelta

from django.contrib import messages
from django.db.models import Sum
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, render
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from django.views.decorators.http import require_POST

from .. import cash, credit, fiscal, promos, retours, stock
from .. import constants as C
from ..access import can_write, shop_view
from ..models import (CashSession, Debt, Expense, Invoice, Order, Product, Promo, Return, StockAdjust, StockCount, StoreCredit, Variant)
from ..services import BnbError, audit, pos_sale
from ..utils import dec, digits, fmt_money, to_int
from .shop import MODULES, back, ctx

MGR = ('proprietaire', 'gerant')


# ---------------------------------------------------------------- clôture de caisse et dépenses

@shop_view('cloture')
def cloture(request, shop):
    u = request.user
    if request.method == 'POST' and can_write(request, shop):
        P, act = request.POST, request.POST.get('act')
        try:
            if act == 'open':
                cash.open_session(shop, P.get('float', 0), u)
                messages.success(request, 'Caisse ouverte. Bonne journée de ventes !')
            elif act == 'expense':
                e = cash.add_expense(shop, P.get('cat'), P.get('label'), P.get('amount'), P.get('pay'), u)
                messages.success(request, f'Dépense de {fmt_money(e.amount)} enregistrée.')
            elif act == 'close':
                s = cash.current(shop)
                if not s:
                    raise BnbError('La caisse n’est pas ouverte.')
                s = cash.close(s, P.get('counted'), P.get('note', ''), u)
                messages.success(request, 'Caisse clôturée.' + (f' Écart de {fmt_money(s.diff)} noté.' if s.diff else ' Aucun écart.'))
                return back(request, 'cloture', z=s.id)
            elif act == 'del_expense' and u.role in MGR:
                e = get_object_or_404(Expense, pk=P.get('id'), shop=shop)
                if e.session_id and e.session.closed_at:
                    raise BnbError('Cette dépense appartient à une caisse déjà clôturée.')
                audit(u, 'Dépense supprimée', shop.name, f'{e.label} · {fmt_money(e.amount)}')
                e.delete()
        except BnbError as e:
            messages.error(request, str(e))
        return back(request, 'cloture')
    zid = request.GET.get('z')
    if zid:
        s = get_object_or_404(CashSession, pk=zid, shop=shop)
        t = {k: dec(v) for k, v in (s.totals or {}).items()} if s.closed_at else cash.summary(s)
        return render(request, 'bnb/shop/cloture_z.html', ctx(request, shop, s=s, t=t, expenses=s.expenses.all()))
    s = cash.current(shop)
    t = cash.summary(s) if s else None
    rows = [('Ventes en espèces', t['especes'], False), ('Crédits remboursés en espèces', t['credit_especes'], False),
            ('Ventes à crédit (non encaissées)', t['credit'], False), ('Payé avec des avoirs', t['avoirs'], False),
            ('Retours remboursés en espèces', t['retours_especes'], True), ('Remises (fidélité, codes promo)', t['remises'], False)] if t else []
    month = timezone.localdate().replace(day=1)
    exp = Expense.objects.filter(shop=shop)
    by_cat = exp.filter(at__date__gte=month).values('cat').annotate(t=Sum('amount')).order_by('-t')
    return render(request, 'bnb/shop/cloture.html', ctx(request, shop, s=s, t=t, rows=rows, history=shop.cash_sessions.filter(closed_at__isnull=False)[:15],
                                                      expenses=exp.select_related('session')[:30], cats=C.EXPENSE_CATS, epay=C.EXPENSE_PAY,
                                                      by_cat=[(dict(C.EXPENSE_CATS).get(x['cat'], x['cat']), x['t']) for x in by_cat],
                                                      month_total=sum(x['t'] for x in by_cat), alert=C.CASH_ALERT))


# ---------------------------------------------------------------- ventes à crédit

@shop_view('credits')
def credits(request, shop):
    u = request.user
    if not shop.credit_active():
        messages.error(request, 'La vente à crédit n’est pas activée pour cet établissement.')
        return back(request, 'tableau')
    if request.method == 'POST' and can_write(request, shop):
        P, act = request.POST, request.POST.get('act')
        d = get_object_or_404(Debt, pk=P.get('id'), shop=shop) if P.get('id') else None
        try:
            if act == 'pay' and d:
                d = credit.pay(d, P.get('amount'), P.get('pay', 'especes'), u)
                messages.success(request, f'{d.client} : paiement enregistré. ' + ('Dette soldée.' if d.status == 'solde' else f'Reste {fmt_money(d.left)}.'))
            elif act == 'remind' and d:
                credit.remind(d, u)
                messages.success(request, f'Rappel envoyé à {d.client}.')
            elif act == 'cancel' and d:
                credit.cancel(d, u, P.get('note', ''))
                messages.success(request, 'Dette annulée.')
            elif act == 'settings' and u.role in MGR:
                shop.credit_limit = max(dec(P.get('limit'), shop.credit_limit), 0)
                shop.credit_days = max(1, min(180, to_int(P.get('days'), shop.credit_days)))
                shop.save(update_fields=['credit_limit', 'credit_days'])
                messages.success(request, 'Règles du crédit enregistrées.')
        except BnbError as e:
            messages.error(request, str(e))
        return back(request, 'credits', f=request.GET.get('f', ''))
    f = request.GET.get('f', 'ouvert')
    qs = Debt.objects.filter(shop=shop).select_related('sale').prefetch_related('payments')
    if f in ('ouvert', 'solde', 'annule'):
        qs = qs.filter(status=f)
    q = request.GET.get('q', '').strip()
    if q:
        d = digits(q)
        qs = qs.filter(client__icontains=q) if len(d) < 4 else qs.filter(phone__endswith=d[-4:])
    debts = list(qs[:200])
    open_ = Debt.objects.filter(shop=shop, status='ouvert')
    total_left = sum((x.left for x in open_), 0)
    late = [x for x in open_ if x.late]
    return render(request, 'bnb/shop/credits.html', ctx(request, shop, debts=debts, f=f, q=q, total_left=total_left, n_open=open_.count(),
                                                      n_late=len(late), late_left=sum((x.left for x in late), 0), pospay=C.POS_PAY,
                                                      mgr=u.role in MGR, today=timezone.localdate()))


# ---------------------------------------------------------------- retours, échanges et avoirs

@shop_view('retours')
def retours_view(request, shop):
    u = request.user
    src = retours.find(shop, request.GET.get('t', '')) if request.GET.get('t') else None
    if request.method == 'POST' and can_write(request, shop):
        P = request.POST
        src = retours.find(shop, P.get('t', ''))
        if not src:
            messages.error(request, 'Ticket ou commande introuvable.')
            return back(request, 'retours')
        picks = {}
        for x in retours.items(src):
            q = to_int(P.get(f'q_{x["it"].id}'), 0)
            if q:
                picks[x['it'].id] = (q, P.get(f'r_{x["it"].id}') == '1')
        try:
            ret = retours.create(shop, src, picks, P.get('reason', ''), P.get('kind', ''), u, P.get('note', ''), P.get('client', ''), P.get('phone', ''))
        except BnbError as e:
            messages.error(request, str(e))
            return back(request, 'retours', t=P.get('t', ''))
        if ret.kind == 'echange' and ret.credit:
            messages.success(request, f'{ret.num} : avoir {ret.credit.code} de {fmt_money(ret.amount)} prêt. Ajoutez les nouveaux articles, il est déjà saisi.')
            return back(request, 'caisse', avoir=ret.credit.code)
        messages.success(request, f'{ret.num} enregistré : ' + (f'avoir {ret.credit.code} de {fmt_money(ret.amount)}.' if ret.credit else f'{fmt_money(ret.amount)} remboursés.'))
        return back(request, 'retours')
    rets = Return.objects.filter(shop=shop).select_related('credit').prefetch_related('lines')[:30]
    acs = StoreCredit.objects.filter(account=shop.account, balance__gt=0, expires__gte=timezone.localdate())[:30]
    return render(request, 'bnb/shop/retours.html', ctx(request, shop, src=src, t=request.GET.get('t', ''), lines=retours.items(src) if src else [],
                                                      is_sale=src is not None and not isinstance(src, Order), reasons=C.RETURN_REASONS,
                                                      kinds=C.RETURN_KINDS, rets=rets, credits=acs, mgr=u.role in MGR,
                                                      old=src is not None and (timezone.now() - (getattr(src, 'delivered_at', None) or src.created)).days > shop.return_days))


# ---------------------------------------------------------------- inventaire et corrections

@shop_view('inventaire')
def inventaire(request, shop):
    u = request.user
    if request.method == 'POST' and can_write(request, shop):
        P, act = request.POST, request.POST.get('act')
        try:
            if act == 'adjust':
                a = stock.adjust(shop, to_int(P.get('v')), P.get('delta'), P.get('reason'), P.get('note', ''), u)
                messages.success(request, f'{a.name} : {a.delta:+d} enregistré.')
            elif act == 'start':
                c = stock.start(shop, P.get('cat', ''), u)
                messages.success(request, f'{c.num} commencé : comptez chaque version et saisissez la quantité trouvée.')
                return back(request, 'inventaire', c=c.id)
            elif act in ('save', 'validate', 'cancel'):
                c = get_object_or_404(StockCount, pk=P.get('id'), shop=shop)
                if act in ('save', 'validate'):
                    stock.save(c, P)
                if act == 'validate':
                    n = stock.validate(c, u)
                    messages.success(request, f'{c.num} validé : {n} écart(s) corrigé(s) dans le stock.')
                    return back(request, 'inventaire')
                if act == 'cancel':
                    stock.cancel(c, u)
                    messages.success(request, f'{c.num} annulé.')
                    return back(request, 'inventaire')
                messages.success(request, 'Comptage enregistré.')
                return back(request, 'inventaire', c=c.id)
        except BnbError as e:
            messages.error(request, str(e))
        return back(request, 'inventaire')
    cid = request.GET.get('c')
    cur = StockCount.objects.filter(shop=shop, pk=cid).first() if cid else StockCount.objects.filter(shop=shop, status='en_cours').first()
    lines = list(cur.lines.select_related('variant__product')) if cur else []
    month = timezone.localdate().replace(day=1)
    adj = StockAdjust.objects.filter(shop=shop)
    lost = adj.filter(at__date__gte=month, delta__lt=0).aggregate(s=Sum('value'))['s'] or 0
    variants = Variant.objects.filter(product__shop=shop).select_related('product').order_by('product__name', 'position')
    cats = sorted({p.cat for p in Product.objects.filter(shop=shop) if p.cat})
    from ..reports import CAT_NAME
    return render(request, 'bnb/shop/inventaire.html', ctx(request, shop, cur=cur, lines=lines, adj=adj.select_related('variant')[:40], lost=lost,
                                                         variants=variants, reasons=C.ADJUST_REASONS, counts=StockCount.objects.filter(shop=shop)[:10],
                                                         cats=[(c, CAT_NAME.get(c, c)) for c in cats],
                                                         n_done=sum(1 for x in lines if x.counted is not None),
                                                         n_diff=sum(1 for x in lines if x.diff)))


# ---------------------------------------------------------------- promotions

@shop_view('promos')
def promos_view(request, shop):
    u = request.user
    if request.method == 'POST' and can_write(request, shop):
        P, act = request.POST, request.POST.get('act')
        try:
            if act == 'save':
                p = get_object_or_404(Promo, pk=P['id'], shop=shop) if P.get('id') else Promo(shop=shop)
                p.name = P.get('name', '').strip()[:120]
                p.kind = P.get('kind') if P.get('kind') in dict(C.PROMO_KINDS) else 'pct'
                p.value = dec(P.get('value'), 0)
                p.buy = max(1, to_int(P.get('buy'), 2))
                p.code = ''.join(ch for ch in P.get('code', '').upper() if ch.isalnum() or ch in '-_')[:30]
                p.channel = P.get('channel') if P.get('channel') in dict(C.PROMO_CHANNELS) else 'tous'
                p.cats = [c for c in P.getlist('cats') if c]
                p.min_amount = max(dec(P.get('min_amount'), 0), 0)
                p.max_uses = max(0, to_int(P.get('max_uses'), 0))
                try:
                    from datetime import date
                    p.start, p.end = date.fromisoformat(P.get('start', '')), date.fromisoformat(P.get('end', ''))
                except ValueError:
                    raise BnbError('Indiquez les dates de début et de fin.')
                if not p.name:
                    raise BnbError('Donnez un nom à la promotion (affiché aux clients).')
                if p.end < p.start:
                    raise BnbError('La fin doit venir après le début.')
                if p.kind == 'pct' and not (0 < p.value <= 90):
                    raise BnbError('Pourcentage entre 1 et 90 %.')
                if p.kind in ('montant', 'lot') and p.value <= 0:
                    raise BnbError('Indiquez la réduction.')
                if p.kind == 'lot' and p.code:
                    raise BnbError('Un lot s’applique tout seul : pas de code promo pour ce genre.')
                if p.code and Promo.objects.filter(shop=shop, code__iexact=p.code).exclude(pk=p.pk).exists():
                    raise BnbError(f'Le code {p.code} existe déjà.')
                p.save()
                p.products.set(Product.objects.filter(shop=shop, pk__in=P.getlist('products')))
                promos.forget(shop.id)
                audit(u, 'Promotion enregistrée', shop.name, f'{p.name} · {p.label}' + (f' · code {p.code}' if p.code else ''))
                messages.success(request, f'« {p.name} » enregistrée.')
            elif act in ('on', 'off', 'del'):
                p = get_object_or_404(Promo, pk=P.get('id'), shop=shop)
                if act == 'del':
                    p.delete()
                else:
                    p.active = act == 'on'
                    p.save(update_fields=['active'])
                promos.forget(shop.id)
        except BnbError as e:
            messages.error(request, str(e))
        return back(request, 'promos')
    from ..reports import CAT_NAME
    today = timezone.localdate()
    edit = Promo.objects.filter(shop=shop, pk=request.GET.get('id')).first() if request.GET.get('id') else None
    items = list(Promo.objects.filter(shop=shop).prefetch_related('products'))
    for p in items:
        p.is_live = p.live(today)
    return render(request, 'bnb/shop/promos.html', ctx(request, shop, items=items, edit=edit, new=request.GET.get('new') == '1' or edit is not None,
                                                     kinds=C.PROMO_KINDS, channels=C.PROMO_CHANNELS, today=today, end=today + timedelta(days=7),
                                                     cats=[(c, CAT_NAME.get(c, c)) for c in sorted({p.cat for p in shop.products.all() if p.cat})],
                                                     products=shop.products.order_by('name')))


# ---------------------------------------------------------------- factures normalisées

@shop_view('factures')
def factures(request, shop):
    u = request.user
    if request.method == 'POST' and can_write(request, shop):
        P, act = request.POST, request.POST.get('act')
        try:
            if act == 'settings':
                shop.nif = P.get('nif', '').strip()[:40]
                shop.invoice_mode = P.get('mode') if P.get('mode') in dict(C.INVOICE_MODES) else ''
                shop.tva = bool(shop.invoice_mode) or P.get('tva') == '1'
                shop.save(update_fields=['nif', 'invoice_mode', 'tva'])
                messages.success(request, 'Réglages de facturation enregistrés.')
            elif act in ('normalize', 'cancel', 'retry'):
                inv = get_object_or_404(Invoice, pk=P.get('id'), shop=shop)
                if act == 'normalize':
                    fiscal.normalize(inv, P, u)
                    audit(u, 'Facture normalisée', shop.name, f'{inv.num} · DEF {inv.def_code or "—"} · n° {inv.def_num}')
                    messages.success(request, f'{inv.num} normalisée.')
                elif act == 'retry':
                    fiscal.submit(inv)
                    messages.success(request, f'{inv.num} envoyée au connecteur.')
                else:
                    fiscal.cancel(inv, u, P.get('note', ''))
                    audit(u, 'Facture annulée', shop.name, inv.num)
                    messages.success(request, f'{inv.num} annulée.')
        except (BnbError, fiscal.FiscalError) as e:
            messages.error(request, str(e))
        return back(request, 'factures', f=request.GET.get('f', ''))
    if fiscal.enabled(shop):  # commandes livrées des 90 derniers jours encore sans facture
        since = timezone.now() - timedelta(days=90)
        for o in Order.objects.filter(shop=shop, status='livree', delivered_at__gte=since, invoice__isnull=True)[:200]:
            fiscal.issue(shop, order=o)
    pid = request.GET.get('imprimer')
    if pid:
        inv = get_object_or_404(Invoice.objects.select_related('sale', 'order'), pk=pid, shop=shop)
        return render(request, 'bnb/shop/facture_print.html', {'inv': inv, 'shop': shop, 'lines': fiscal.lines(inv), 'qr': fiscal.qr_svg(inv.def_qr, 110),
                                                               'tva_rate': C.TVA_RATE})
    f = request.GET.get('f', 'a_normaliser')
    qs = Invoice.objects.filter(shop=shop).select_related('sale', 'order')
    if f in dict(C.INVOICE_STATUS):
        qs = qs.filter(status=f)
    counts = {k: Invoice.objects.filter(shop=shop, status=k).count() for k, _ in C.INVOICE_STATUS}
    return render(request, 'bnb/shop/factures.html', ctx(request, shop, invs=qs[:100], f=f, counts=counts, modes=C.INVOICE_MODES,
                                                       statuses=C.INVOICE_STATUS, enabled=fiscal.enabled(shop), tva_rate=C.TVA_RATE))


# ---------------------------------------------------------------- ventes faites sans connexion

@require_POST
@shop_view('caisse')
def caisse_sync(request, shop):
    """Reçoit les ventes enregistrées sur l'appareil pendant une coupure. Chaque vente a un identifiant unique :
    une vente envoyée deux fois n'est comptée qu'une fois. Les prix et le stock sont recalculés ici."""
    if not shop.writable():
        return JsonResponse({'results': [], 'error': 'Consultation seule : abonnement à régler.'}, status=403)
    try:
        data = json.loads(request.body or b'{}')
    except ValueError:
        return JsonResponse({'error': 'Données illisibles.'}, status=400)
    out = []
    for s in (data.get('sales') or [])[:100]:
        uid = str(s.get('uid') or '')[:40]
        if not uid.startswith('off-'):
            out.append({'uid': uid, 'ok': False, 'error': 'Vente sans identifiant.'})
            continue
        at = parse_datetime(str(s.get('at') or ''))
        now = timezone.now()
        if not at or at > now + timedelta(minutes=5) or at < now - timedelta(days=7):
            at = now
        try:
            lines = [(int(v), int(q)) for v, q in (s.get('lines') or [])]
            sale = pos_sale(shop, lines, s.get('pay') if s.get('pay') in dict(C.POS_PAY) else 'especes', str(s.get('client') or '')[:160],
                            str(s.get('phone') or '')[:40], False, request.user, serials={int(k): str(v) for k, v in (s.get('serials') or {}).items()},
                            offline_uid=uid, offline_at=at)
            out.append({'uid': uid, 'ok': True, 'sale': sale.id, 'total': str(sale.total)})
        except (BnbError, ValueError, TypeError) as e:
            out.append({'uid': uid, 'ok': False, 'error': str(e)[:200]})
    n = sum(1 for x in out if x['ok'])
    if n:
        audit(request.user, 'Ventes faites sans connexion reçues', shop.name, f'{n} vente(s)')
    return JsonResponse({'results': out})


MODULES.update({'cloture': cloture, 'credits': credits, 'retours': retours_view, 'inventaire': inventaire, 'promos': promos_view,
                'factures': factures})
