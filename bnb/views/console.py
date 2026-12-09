"""Console BNB : équipe de la plateforme (super-admin, finance, modération, support)."""
from datetime import timedelta
from decimal import Decimal

from django.contrib import messages
from django.db.models import Count, Q, Sum
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from .. import constants as C
from .. import documents as D
from .. import services as S
from .. import pawapay, payments
from ..access import console_view
from ..models import (Account, Agent, AuditLog, Boost, DemoRequest, Dispute, Order, Payment, Plan, PlatformConfig, Report, Shop, ShopDocument,
                      User, WalletEntry)
from ..utils import dec, to_int


def ctx(request, **kw):
    u = request.user
    badges = {
        'validations': sum(1 for s in Shop.objects.filter(status='attente') if C.STEP_ROLE.get(s.current_step()) == u.role),
        'livreurs': Order.objects.filter(liv='aucun').exclude(status__in=('livree', 'annulee')).count(),
        'litiges': Dispute.objects.filter(status='ouvert').count(),
        'boosts': Boost.objects.filter(status='demande').count(),
        'demos': DemoRequest.objects.filter(status='nouvelle').count(),
        'articles': Report.objects.filter(status='ouvert').count(),
    }
    m30 = timezone.now() - timedelta(days=30)
    d = {'space': 'Console BNB', 'badges': badges, 'rev30': revenues(m30), 'role_desc': C.ADMIN_ROLE_DESC.get(u.role, '')}
    d.update(kw)
    return d


def revenues(since=None, until=None):
    """Revenus de BNB : commissions sur les ventes livrées et abonnements, encaissés sur le compte pawaPay de BNB."""
    o = Order.objects.filter(status='livree')
    w = WalletEntry.objects.filter(type='abonnement')
    if since:
        o, w = o.filter(delivered_at__gte=since), w.filter(created__gte=since)
    if until:
        o, w = o.filter(delivered_at__lt=until), w.filter(created__lt=until)
    c = o.aggregate(s=Sum('commission'))['s'] or Decimal('0')
    s = -(w.aggregate(s=Sum('amount'))['s'] or Decimal('0'))
    return {'c': c, 's': s, 't': c + s}


def home(request):
    return redirect('bnb:console_module', module='apercu')


def module(request, module):
    fn = MODULES.get(module)
    if not fn:
        return redirect('bnb:console_module', module='apercu')
    return fn(request)


@console_view('apercu')
def apercu(request):
    now = timezone.now()
    d0 = timezone.localtime(now).replace(hour=0, minute=0, second=0, microsecond=0)
    days = []
    for i in range(13, -1, -1):
        a = d0 - timedelta(days=i)
        r = revenues(a, a + timedelta(days=1))
        days.append({'d': a, 'v': r['t']})
    mx = max([x['v'] for x in days] + [Decimal('1')])
    for x in days:
        x['h'] = int(x['v'] / mx * 100)
    shops = Shop.objects.select_related('account__plan')
    act = sum(1 for s in shops if s.state()['k'] in ('active', 'grace'))
    u = request.user
    todo = [
        ('validations', 'Validations à faire à votre étape', sum(1 for s in shops if s.status == 'attente' and C.STEP_ROLE.get(s.current_step()) == u.role)),
        ('livreurs', 'Commandes sans livreur disponible', Order.objects.filter(liv='aucun').exclude(status__in=('livree', 'annulee')).count()),
        ('portefeuille', 'Paiements pawaPay à surveiller (échecs, montants à vérifier)', Payment.objects.filter(status__in=('echoue', 'rejete'), kind__in=('versement', 'remboursement'), done_at__gte=now - timedelta(days=7)).count()),
        ('boutiques', 'Comptes en grâce ou impayés', sum(1 for s in shops if s.state()['k'] in ('grace', 'lecture'))),
    ]
    m30 = now - timedelta(days=30)
    gmv = Order.objects.filter(status='livree', delivered_at__gte=m30).aggregate(s=Sum('total'))['s'] or 0
    return render(request, 'bnb/console/apercu.html', ctx(request, days=days, act=act, n_shops=shops.count(), todo=todo, gmv=gmv,
                                                        r30=revenues(m30), open_orders=Order.objects.filter(status__in=('nouvelle', 'confirmee', 'expediee')).count()))


def _payout_ref(s):
    return f'{s.payout_op} {payments.masked(s.payout_phone)}' if s.payout_phone else 'Aucun numéro de retrait'


def late_escrow():
    lim = timezone.now() - timedelta(days=S.cfg().escrow_days)
    return Order.objects.filter(paid=True, created__lt=lim).exclude(status__in=('livree', 'annulee'))


@console_view('boutiques')
def boutiques(request):
    if request.method == 'POST' and request.POST.get('act') in ('credit_on', 'credit_off'):
        s = get_object_or_404(Shop, pk=request.POST.get('id'))
        if request.user.role != 'super':
            messages.error(request, 'Seul le super-admin active la vente à crédit.')
        else:
            s.credit_on = request.POST['act'] == 'credit_on'
            s.save(update_fields=['credit_on'])
            S.audit(request.user, 'Vente à crédit ' + ('activée' if s.credit_on else 'désactivée'), s.name, '')
            messages.success(request, f'{s.name} : vente à crédit ' + ('activée.' if s.credit_on else 'désactivée.'))
        return redirect('bnb:console_fiche', sid=s.id)
    if request.method == 'POST':
        s = get_object_or_404(Shop, pk=request.POST.get('id'))
        try:
            act = request.POST.get('act')
            if act in ('active', 'suspendue'):
                S.set_shop_status(s, request.user, act)
            elif act == 'reexam':
                S.reexamine(s, request.user)
            elif act == 'gift' and request.user.role == 'super':
                a = s.account
                a.paid_until = max(a.paid_until, timezone.now()) + timedelta(days=30)
                a.save(update_fields=['paid_until'])
                S.audit(request.user, '30 jours offerts', a.name)
            messages.success(request, f'{s.name} : modification enregistrée.')
        except S.BnbError as e:
            messages.error(request, str(e))
        nxt = request.POST.get('next', '')
        return redirect(nxt) if nxt.startswith('/console/') else redirect('bnb:console_module', module='boutiques')
    q, st, tp = request.GET.get('q', '').strip(), request.GET.get('st', ''), request.GET.get('type', '')
    shops = Shop.objects.select_related('account__plan').annotate(n_orders=Count('orders'))
    if q:
        shops = shops.filter(Q(name__icontains=q) | Q(commune__icontains=q) | Q(phone__icontains=q) | Q(account__name__icontains=q))
    if tp:
        shops = shops.filter(type=tp)
    rows = [{'s': s, 'st': s.state()} for s in shops]
    if st:
        rows = [r for r in rows if r['st']['k'] == st]
    return render(request, 'bnb/console/boutiques.html', ctx(request, rows=rows, q=q, st=st, tp=tp, etypes=C.ETYPES))


@console_view('boutiques')
def fiche(request, sid):
    s = get_object_or_404(Shop.objects.select_related('account__plan'), pk=sid)
    orders = s.orders.all()
    return render(request, 'bnb/console/fiche.html', ctx(request, s=s, st=s.state(), n_orders=orders.count(),
                                                       delivered=orders.filter(status='livree').aggregate(s=Sum('total'))['s'] or 0,
                                                       n_products=s.products.count(), balance=s.balance(), ref=_payout_ref(s),
                                                       vals={v.step: v for v in s.validations.all()}, steps=C.STEPS, kyc=C.KYC,
                                                       siblings=s.account.shops.exclude(pk=s.pk), step_names=C.STEP_NAME,
                                                       docs=_doc_rows(s), can_docs=request.user.role in C.DOC_VIEW_ROLES,
                                                       credit_mode=PlatformConfig.cached().credit_mode))


def _doc_rows(shop):
    rows = D.checklist(shop)
    for r in rows:
        for d in r['docs']:
            d.dups = list(D.duplicates(d)[:3])
    return rows


@console_view('validations')
def validations(request):
    u = request.user
    if request.method == 'POST':
        s = get_object_or_404(Shop, pk=request.POST.get('id'))
        act = request.POST.get('act')
        try:
            if act == 'check':
                S.toggle_check(s, u, request.POST.get('kind'), request.POST.get('key'), request.POST.get('on') == '1')
            elif act == 'ok':
                step = S.sign_step(s, u, request.POST.get('note', ''))
                messages.success(request, f'{s.name} est activée et visible sur le Market.' if step == 'adm' else
                                 f'{C.STEP_NAME[step]} : étape validée. ' + ('La finance prend le relais.' if step == 'mod' else 'L’administrateur peut activer la boutique.'))
            elif act == 'no':
                step = S.refuse_step(s, u, request.POST.get('reason', ''), request.POST.get('note', ''))
                messages.success(request, f'Inscription de {s.name} refusée à l’étape {C.STEP_NAME[step].lower()}.')
            elif act == 'reexam':
                S.reexamine(s, u)
                messages.success(request, f'{s.name} : inscription réexaminée.')
            elif act in ('doc_ok', 'doc_no'):
                doc = get_object_or_404(ShopDocument, pk=request.POST.get('doc'), account_id=s.account_id)
                D.review(doc, u, act == 'doc_ok', request.POST.get('note', ''))
                messages.success(request, f'{doc.kind_name} : ' + ('document conforme.' if act == 'doc_ok' else 'à refaire, la boutique est prévenue.'))
        except S.BnbError as e:
            messages.error(request, str(e))
        return redirect(f"{request.path}?f={request.GET.get('f', '')}")
    pending = list(Shop.objects.filter(status='attente').select_related('account__plan').order_by('created'))
    cards = []
    for s in pending:
        cur = s.current_step()
        vals = {v.step: v for v in s.validations.all()}
        cards.append({'s': s, 'cur': cur, 'vals': vals, 'mine': C.STEP_ROLE.get(cur) == u.role, 'checks': S.step_checks(s, cur) if cur else [],
                      'ready': S.step_ready(s, cur) if cur else False, 'signed': any(v.ok and v.user_id == u.id for v in vals.values()),
                      'ref': _payout_ref(s), 'n_shops': s.account.shops.count(), 'docs': _doc_rows(s), 'missing': D.missing(s)})
    mine = [c for c in cards if c['mine']]
    f = request.GET.get('f') or ('mine' if mine else 'all')
    steps = [{'k': k, 'n': C.STEP_NAME[k], 'd': C.STEP_DESC[k], 'role': dict(C.ADMIN_ROLES)[C.STEP_ROLE[k]], 'me': C.STEP_ROLE[k] == u.role,
              'count': sum(1 for c in cards if c['cur'] == k)} for k in C.STEPS]
    refused = Shop.objects.filter(status='refusee').prefetch_related('validations')
    return render(request, 'bnb/console/validations.html', ctx(request, cards=mine if f == 'mine' else cards, n_mine=len(mine), n_all=len(cards), f=f,
                                                             steps=steps, refused=refused, reasons=C.REJECT_REASONS, step_names=C.STEP_NAME,
                                                             can_review=u.role in C.DOC_REVIEW_ROLES,
                                                             step_roles={k: dict(C.ADMIN_ROLES)[r] for k, r in C.STEP_ROLE.items()}))


@console_view('commandes')
def commandes(request):
    S.expire_offers()
    if request.method == 'POST':
        o = get_object_or_404(Order, pk=request.POST.get('id'))
        try:
            if request.POST.get('act') == 'cancel':
                S.order_step(o, 'annulee', request.user)
                messages.success(request, f'{o.num} annulée' + (' ; remboursement du client demandé à pawaPay.' if o.paid else '.'))
        except S.BnbError as e:
            messages.error(request, str(e))
        return redirect('bnb:console_module', module='commandes')
    q, st = request.GET.get('q', '').strip(), request.GET.get('st', '')
    qs = Order.objects.select_related('shop', 'agent').prefetch_related('items')
    if q:
        qs = qs.filter(Q(num__icontains=q) | Q(customer_name__icontains=q) | Q(customer_phone__icontains=q) | Q(shop__name__icontains=q))
    if st:
        qs = qs.filter(status=st)
    return render(request, 'bnb/console/commandes.html', ctx(request, orders=qs[:100], q=q, st=st, statuses=C.ORDER_STATUS))


@console_view('livreurs')
def livreurs(request):
    S.expire_offers()
    if request.method == 'POST':
        P = request.POST
        act = P.get('act')
        if act == 'add':
            try:
                a, code = S.create_agent(P.get('name', ''), P.get('phone', ''), P.get('vehicle', 'moto'), P.get('commune', 'Gombe'),
                                         owner='bnb', by=request.user.label)
                S.audit(request.user, 'Livreur ajouté', a.name, 'Livreur BNB')
                messages.success(request, f'{a.name} est ajouté. Son code LivBNB lui est envoyé par SMS (à lui remettre en main propre si besoin : {code}).')
            except S.BnbError as e:
                messages.error(request, str(e))
        elif act == 'pay':
            from .. import delivery
            a = get_object_or_404(Agent, pk=P.get('id'))
            try:
                p = delivery.pay_agent(a, request.user)
                S.audit(request.user, 'Gains versés au livreur', a.name, f'{p.amount} $ · {p.id}')
                messages.success(request, f'Versement de {p.amount} $ envoyé à pawaPay pour {a.name}.')
            except S.BnbError as e:
                messages.error(request, str(e))
        elif act in ('suspend', 'resume', 'code'):
            a = get_object_or_404(Agent, pk=P.get('id'))
            if act == 'code':
                code = S.new_agent_code(a)
                messages.info(request, f'Nouveau code de {a.name} envoyé par SMS : {code}. Les connexions en cours sont fermées.')
            else:
                a.status = 'suspendu' if act == 'suspend' else 'actif'
                if act == 'suspend':
                    a.online = False
            a.save()
            S.audit(request.user, {'code': 'Nouveau code livreur', 'suspend': 'Livreur suspendu', 'resume': 'Livreur réactivé'}[act], a.name)
            messages.success(request, f'{a.name} : modification enregistrée.')
        elif act == 'retry':
            o = get_object_or_404(Order, pk=P.get('id'))
            o.tried = []
            S.dispatch(o)
            messages.success(request, f'{o.num} : ' + ('mission proposée.' if o.liv == 'proposee' else 'aucun livreur disponible.'))
        return redirect('bnb:console_module', module='livreurs')
    S.expire_offers()
    agents = Agent.objects.select_related('account')
    active = Order.objects.filter(liv__in=C.ACTIVE_LIV).exclude(status='annulee').select_related('shop', 'agent')
    if request.GET.get('carte') == '1':  # carte rafraîchie toutes les 8 secondes
        return render(request, 'bnb/partials/fleet.html', {'fleet': agents, 'active': active, 'shops': ()})
    none = Order.objects.filter(liv='aucun').exclude(status__in=('livree', 'annulee')).select_related('shop')
    from .. import delivery
    agents = list(agents)
    for a in agents:
        a.st, a.cash, a.earn, a.late = delivery.agent_stats(a), delivery.cash_held(a), delivery.earnings(a), delivery.cash_late(a)
    return render(request, 'bnb/console/livreurs.html', ctx(request, agents=agents, active=active, none=none, veh=C.VEH, communes=C.COMMUNES,
                                                          online=sum(1 for a in agents if a.online and a.status == 'actif'),
                                                          fleet=agents, shops=()))


@console_view('portefeuille')
def portefeuille(request):
    P = request.POST
    if request.method == 'POST':
        act = P.get('act')
        try:
            if act == 'refund':
                o = get_object_or_404(Order, pk=P.get('id'))
                S.order_step(o, 'annulee', request.user)
                messages.success(request, f'{o.num} annulée : remboursement du client demandé à pawaPay.')
            elif act in ('check', 'retry'):
                p = get_object_or_404(Payment, pk=P.get('id'))
                if act == 'check':
                    payments.refresh(p, force=True)
                    messages.success(request, f'État demandé à pawaPay : {p.get_status_display().lower()}.')
                else:
                    n = payments.retry(p, request.user)
                    S.audit(request.user, 'Opération pawaPay relancée', p.id, f'{p.label} · nouvelle opération {n.id}')
                    messages.success(request, 'Opération relancée chez pawaPay.')
        except S.BnbError as e:
            messages.error(request, str(e))
        return redirect('bnb:console_module', module='portefeuille')
    now = timezone.now()
    m0 = timezone.localtime(now).replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    escrow = Order.objects.filter(paid=True).exclude(status__in=('livree', 'annulee')).select_related('shop').order_by('created')
    esc_days = S.cfg().escrow_days
    rows = [{'o': o, 'due': o.created + timedelta(days=esc_days), 'late': o.created + timedelta(days=esc_days) < now} for o in escrow]
    entries = WalletEntry.objects.all()
    bad = sum(1 for e in entries[:2000] if e.integrity() == 'bad')
    f = P.get('f') or request.GET.get('f', '')
    ops = Payment.objects.select_related('shop', 'agent', 'order')
    if f == 'attente':
        ops = ops.filter(status__in=C.PAYMENT_OPEN)
    elif f == 'echec':
        ops = ops.filter(status__in=('echoue', 'rejete'))
    m30 = now - timedelta(days=30)
    flows = {k: Payment.objects.filter(kind=k, status='reussi', done_at__gte=m30).aggregate(s=Sum('amount'))['s'] or 0 for k, _n in C.PAYMENT_KINDS}
    owed = WalletEntry.objects.filter(counted=True).aggregate(s=Sum('amount'))['s'] or 0
    return render(request, 'bnb/console/portefeuille.html', ctx(
        request, rv=revenues(), rm=revenues(m0), rows=rows, escrow_total=sum((r['o'].total for r in rows), Decimal('0')), n_entries=entries.count(),
        bad=bad, esc_days=esc_days, ops=ops[:100], f=f, flows=flows, owed=owed, live=pawapay.configured(), env=pawapay.base_url(),
        conf=pawapay.active_conf('DEPOSIT') if pawapay.configured() else {},
        n_open=Payment.objects.filter(status__in=C.PAYMENT_OPEN).count(), n_fail=Payment.objects.filter(status__in=('echoue', 'rejete')).count()))


@console_view('reglages')
def reglages(request):
    cfg = PlatformConfig.get()
    if request.method == 'POST' and request.POST.get('act') == 'credit':
        P = request.POST
        mode = P.get('credit_mode') if P.get('credit_mode') in dict(C.CREDIT_MODES) else 'off'
        changed = mode != cfg.credit_mode
        cfg.credit_mode = mode
        cfg.save()
        if changed:
            S.audit(request.user, 'Ventes à crédit : ' + dict(C.CREDIT_MODES)[mode].lower(), 'Plateforme', '')
        messages.success(request, 'Réglages enregistrés.')
        return redirect('bnb:console_module', module='reglages')
    if request.method == 'POST':
        P = request.POST
        cfg.rate = max(1, to_int(P.get('rate'), cfg.rate))
        cfg.grace_days = max(0, to_int(P.get('grace_days'), cfg.grace_days))
        cfg.escrow_days = max(1, to_int(P.get('escrow_days'), cfg.escrow_days))
        cfg.announce_text = P.get('announce_text', '').strip()[:300]
        cfg.announce_active = P.get('announce_active') == '1'
        cfg.support_phone = P.get('support_phone', cfg.support_phone).strip()[:40]
        cfg.public_url = P.get('public_url', '').strip()[:200]
        for f in ('payout_daily_cap', 'delivery_base', 'delivery_per_km', 'delivery_min', 'delivery_max', 'delivery_bulky', 'cod_cap', 'agent_payout_min'):
            if P.get(f) not in (None, ''):
                setattr(cfg, f, max(Decimal('0'), dec(P.get(f), getattr(cfg, f))))
        for f, lo, hi in (('payout_hold_hours', 0, 720), ('agent_share', 0, 100), ('cash_due_hours', 1, 720)):
            if P.get(f) not in (None, ''):
                setattr(cfg, f, max(lo, min(hi, to_int(P.get(f), getattr(cfg, f)))))
        cfg.delivery_max = max(cfg.delivery_max, cfg.delivery_min)
        cfg.save()
        for p in Plan.objects.all():
            p.price = dec(P.get(f'{p.key}_price'), p.price)
            p.commission = dec(P.get(f'{p.key}_commission'), p.commission)
            for f in ('max_shops', 'max_products', 'max_users', 'boosts'):
                setattr(p, f, max(0, to_int(P.get(f'{p.key}_{f}'), getattr(p, f))))
            p.save()
        S.audit(request.user, 'Réglages modifiés', 'Plateforme', ', '.join(f'{p.name} {p.commission.normalize()} %' for p in Plan.objects.all()))
        messages.success(request, 'Réglages enregistrés.')
        return redirect('bnb:console_module', module='reglages')
    return render(request, 'bnb/console/reglages.html', ctx(request, c=cfg, plans=Plan.objects.all(), credit_modes=C.CREDIT_MODES,
                                                          n_credit=Shop.objects.filter(credit_on=True).count()))


@console_view('equipe')
def equipe(request):
    if request.method == 'POST':
        P = request.POST
        act = P.get('act')
        try:
            if act == 'add':
                role = P.get('role') if P.get('role') in dict(C.ADMIN_ROLES) else 'support'
                if not P.get('name', '').strip():
                    raise S.BnbError('Indiquez le nom du membre.')
                u = S.create_staff_login(P['name'], role, P.get('phone', ''), P.get('password', ''))
                S.audit(request.user, 'Membre ajouté', u.label, dict(C.ADMIN_ROLES)[role] + ' · accès Console ouvert')
                messages.success(request, f'{u.label} peut se connecter avec {P.get("phone")} et le mot de passe provisoire.')
            elif act == 'remove':
                u = get_object_or_404(User, pk=P.get('id'), kind='admin')
                if u.pk == request.user.pk:
                    raise S.BnbError('Vous ne pouvez pas retirer votre propre accès.')
                if u.role == 'super' and User.objects.filter(kind='admin', role='super', is_active=True).count() < 2:
                    raise S.BnbError('Gardez au moins un super-admin.')
                u.is_active = False
                u.save(update_fields=['is_active'])
                S.audit(request.user, 'Membre retiré', u.label, dict(C.ADMIN_ROLES).get(u.role, ''))
                messages.success(request, f'Accès de {u.label} coupé.')
        except S.BnbError as e:
            messages.error(request, str(e))
        return redirect('bnb:console_module', module='equipe')
    team = User.objects.filter(kind='admin', is_active=True).order_by('role', 'display_name')
    matrix = [(n, [r in roles for r, _ in C.ADMIN_ROLES]) for k, n, i, g, roles in C.CONSOLE_MODULES]
    return render(request, 'bnb/console/equipe.html', ctx(request, team=team, roles=C.ADMIN_ROLES, matrix=matrix))


@console_view('journal')
def journal(request):
    q = request.GET.get('q', '').strip()
    logs = AuditLog.objects.all()
    if q:
        logs = logs.filter(Q(action__icontains=q) | Q(target__icontains=q) | Q(actor__icontains=q) | Q(detail__icontains=q))
    return render(request, 'bnb/console/journal.html', ctx(request, logs=logs[:300], q=q))


MODULES = {
    'apercu': apercu, 'boutiques': boutiques, 'validations': validations, 'commandes': commandes, 'livreurs': livreurs,
    'portefeuille': portefeuille, 'reglages': reglages, 'equipe': equipe, 'journal': journal,
}

from . import console_more as _more  # noqa: E402  (modules ajoutés : ils réutilisent ctx et revenues définis plus haut)

MODULES.update({'finances': _more.finances, 'abonnements': _more.abonnements, 'demos': _more.demos, 'boosts': _more.boosts,
                'litiges': _more.litiges, 'articles': _more.articles, 'alertes': _more.alertes, 'rapports': _more.rapports,
                'supervision': _more.supervision})
