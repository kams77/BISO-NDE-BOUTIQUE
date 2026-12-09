"""Console BNB : finances, abonnements, demandes de démo, boosts, litiges, modération des articles."""
from collections import defaultdict
from datetime import timedelta
from decimal import Decimal

from django.contrib import messages
from django.db.models import Count, Q, Sum
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from .. import commerce as K
from .. import constants as C
from .. import services as S
from ..access import console_view
from ..models import Account, Boost, DemoRequest, Dispute, Order, Plan, Product, Recovery, Report, WalletEntry
from .console import ctx, revenues


def _back(request):
    return redirect(request.get_full_path())


@console_view('finances')
def finances(request):
    days = 90 if request.GET.get('j') == '90' else 30
    d0 = timezone.localtime(timezone.now()).replace(hour=0, minute=0, second=0, microsecond=0)
    series = []
    for i in range(days - 1, -1, -1):
        a = d0 - timedelta(days=i)
        series.append((a, revenues(a, a + timedelta(days=1))))
    mx = max([r['t'] for _, r in series] + [Decimal('1')])
    bars = [{'d': a, 'c': r['c'], 's': r['s'], 't': r['t'], 'hc': float(r['c'] / mx * 100), 'hs': float(r['s'] / mx * 100)} for a, r in series]
    since = d0 - timedelta(days=days - 1)
    tot = revenues(since)
    by_plan = defaultdict(lambda: {'c': Decimal('0'), 's': Decimal('0')})
    for row in Order.objects.filter(status='livree', delivered_at__gte=since).values('shop__account__plan__name').annotate(c=Sum('commission')):
        by_plan[row['shop__account__plan__name'] or '—']['c'] += row['c'] or 0
    for row in WalletEntry.objects.filter(type='abonnement', created__gte=since).values('shop__account__plan__name').annotate(s=Sum('amount')):
        by_plan[row['shop__account__plan__name'] or '—']['s'] -= row['s'] or 0
    top = (Order.objects.filter(status='livree', delivered_at__gte=since).values('shop__name').annotate(c=Sum('commission'), n=Count('id'))
           .order_by('-c')[:10])
    escrow = Order.objects.filter(paid=True).exclude(status__in=('livree', 'annulee')).aggregate(s=Sum('total'))['s'] or Decimal('0')
    recov = sum((r.left for r in Recovery.objects.filter(status='en_cours')), Decimal('0'))
    return render(request, 'bnb/console/finances.html', ctx(request, bars=bars, days=days, tot=tot, by_plan=sorted(by_plan.items()), top=top,
                                                          escrow=escrow, recov=recov, mx=mx))


@console_view('abonnements')
def abonnements(request):
    if request.method == 'POST':
        a = get_object_or_404(Account, pk=request.POST.get('id'))
        act = request.POST.get('act')
        if act == 'extend':
            base = max(a.paid_until, timezone.now())
            a.paid_until = base + timedelta(days=30)
            a.save(update_fields=['paid_until'])
            S.audit(request.user, 'Abonnement prolongé de 30 jours', a.name, f'Payé jusqu’au {timezone.localtime(a.paid_until):%d/%m/%Y}')
            messages.success(request, f'{a.name} : abonnement prolongé jusqu’au {timezone.localtime(a.paid_until):%d/%m/%Y}.')
        elif act == 'plan':
            p = Plan.objects.filter(pk=request.POST.get('plan')).first()
            if p and p.key != a.plan_id:
                old = a.plan.name
                a.plan = p
                a.save(update_fields=['plan'])
                S.audit(request.user, 'Forfait changé', a.name, f'{old} → {p.name}')
                messages.success(request, f'{a.name} passe au forfait {p.name}.')
        return _back(request)
    f = request.GET.get('f', '')
    rows = []
    for a in Account.objects.select_related('plan').annotate(n=Count('shops')).order_by('paid_until'):
        st = a.sub_state()['k']
        if not f or st == f:
            a.st = st
            a.days_left = (a.paid_until - timezone.now()).days
            rows.append(a)
    counts = defaultdict(int)
    for a in Account.objects.all():
        counts[a.sub_state()['k']] += 1
    mrr = sum((a.plan.price for a in Account.objects.select_related('plan') if a.sub_state()['k'] != 'lecture'), Decimal('0'))
    return render(request, 'bnb/console/abonnements.html', ctx(request, rows=rows, f=f, counts=counts, plans=Plan.objects.all(), mrr=mrr))


@console_view('demos')
def demos(request):
    if request.method == 'POST':
        d = get_object_or_404(DemoRequest, pk=request.POST.get('id'))
        try:
            K.demo_update(d, request.POST.get('status'), request.POST.get('note', ''), request.user)
            messages.success(request, f'{d.name} : {d.get_status_display().lower()}.')
        except S.BnbError as e:
            messages.error(request, str(e))
        return _back(request)
    f = request.GET.get('f', '')
    qs = DemoRequest.objects.all()
    rows = qs.filter(status=f) if f else qs
    return render(request, 'bnb/console/demos.html', ctx(request, rows=rows, f=f, dstatus=C.DEMO_STATUS, dclass=C.DEMO_CLASS,
                                                       types=C.ETYPES, sizes=dict(C.DSIZES), countries={c: n for c, n, _ in C.COUNTRIES},
                                                       counts={k: qs.filter(status=k).count() for k, _ in C.DEMO_STATUS}))


@console_view('boosts')
def boosts(request):
    can = request.user.role != 'finance'
    if request.method == 'POST' and can:
        b = get_object_or_404(Boost, pk=request.POST.get('id'))
        try:
            K.boost_decide(b, request.POST.get('act'), request.POST.get('note', ''), request.user)
            messages.success(request, f'{b.target_name} : {b.get_status_display().lower()}.')
        except S.BnbError as e:
            messages.error(request, str(e))
        return _back(request)
    rows = sorted(Boost.objects.select_related('shop', 'product'), key=lambda b: (b.status != 'demande', -b.created.timestamp()))
    m30 = timezone.now() - timedelta(days=30)
    return render(request, 'bnb/console/boosts.html', ctx(request, rows=rows, can=can, bclass=C.BOOST_CLASS, bstatus=dict(C.BOOST_STATUS),
                                                        nets=dict(C.BOOST_NETWORKS), n_wait=sum(1 for b in rows if b.status == 'demande'),
                                                        n_live=sum(1 for b in rows if b.live),
                                                        n30=sum(1 for b in rows if b.created >= m30 and b.status not in ('refuse', 'annule'))))


@console_view('litiges')
def litiges(request):
    if request.method == 'POST':
        d = get_object_or_404(Dispute, pk=request.POST.get('id'))
        try:
            K.dispute_decide(d, request.POST.get('resolution'), request.POST.get('refund'), request.POST.get('note', ''), request.user)
            messages.success(request, f'Litige {d.order.num} : ' + ('client remboursé.' if d.resolution == 'rembourse' else 'réclamation rejetée.'))
        except S.BnbError as e:
            messages.error(request, str(e))
        return _back(request)
    qs = Dispute.objects.select_related('order', 'shop').prefetch_related('order__items')
    open_d = [d for d in qs if d.is_open]
    closed = [d for d in qs if not d.is_open][:20]
    recs = Recovery.objects.filter(status='en_cours').select_related('shop', 'order')
    return render(request, 'bnb/console/litiges.html', ctx(request, open_d=open_d, closed=closed, recs=recs, recover_pct=C.RECOVER_PCT))


@console_view('articles')
def articles(request):
    if request.method == 'POST':
        act = request.POST.get('act')
        try:
            if act == 'block':
                p = get_object_or_404(Product, pk=request.POST.get('id'))
                K.product_block(p, request.POST.get('reason', ''), request.user)
                messages.success(request, f'{p.name} est bloqué : il n’apparaît plus sur le Market.')
            elif act == 'unblock':
                p = get_object_or_404(Product, pk=request.POST.get('id'))
                K.product_unblock(p, request.user)
                messages.success(request, f'{p.name} est de nouveau visible.')
            elif act == 'dismiss':
                r = get_object_or_404(Report, pk=request.POST.get('id'))
                K.report_dismiss(r, request.user)
                messages.success(request, 'Signalement classé sans suite.')
        except S.BnbError as e:
            messages.error(request, str(e))
        return _back(request)
    q = request.GET.get('q', '').strip()
    found = (Product.objects.filter(Q(name__icontains=q) | Q(shop__name__icontains=q)).select_related('shop')[:30]) if q else []
    return render(request, 'bnb/console/articles.html', ctx(request, reports=Report.objects.filter(status='ouvert').select_related('product', 'product__shop'),
                                                          blocked=Product.objects.filter(blocked=True).select_related('shop'), found=found, q=q,
                                                          breasons=C.BREASONS,
                                                          handled=Report.objects.exclude(status='ouvert').select_related('product')[:15]))


@console_view('alertes')
def alertes(request):
    from django.conf import settings
    from .. import notify
    from ..models import Notice
    if request.method == 'POST' and request.POST.get('act') == 'test':
        n = notify.send(request.POST.get('phone', ''), request.POST.get('text', '').strip() or 'BNB : message de test.', 'test')
        if n:
            if not getattr(settings, 'NOTIFY_SYNC', False) and n.status == 'attente' and notify.channels():
                notify.deliver(n.id)  # le test part tout de suite, pour voir le résultat
                n.refresh_from_db()
            S.audit(request.user, 'Alerte de test envoyée', n.to, n.status)
            if n.status == 'envoye':
                messages.success(request, f'Message de test envoyé vers {n.to} par {n.provider}.')
            else:
                messages.error(request, f'Message de test non envoyé vers {n.to} : {n.error or "en file d’attente"}.')
        else:
            messages.error(request, 'Numéro de téléphone invalide.')
        return _back(request)
    f, ev = request.GET.get('f', ''), request.GET.get('e', '')
    qs = Notice.objects.all()
    rows = qs.filter(status=f) if f else qs
    rows = rows.filter(event=ev) if ev else rows
    m7 = timezone.now() - timedelta(days=7)
    stats = {k: qs.filter(created__gte=m7, status=k).count() for k in ('envoye', 'echec', 'attente')}
    events = qs.values_list('event', flat=True).distinct().order_by('event')
    return render(request, 'bnb/console/alertes.html', ctx(request, rows=rows[:150], f=f, ev=ev, stats=stats, events=events,
                                                         sms=settings.SMS_PROVIDER, sms2=settings.SMS_FALLBACK, wa=settings.WHATSAPP_PROVIDER,
                                                         first=settings.NOTIFY_FIRST, live=notify.configured(),
                                                         public_url=settings.PUBLIC_URL))


@console_view('rapports')
def rapports(request):
    """Rapports de la plateforme et export des données (CSV, Excel, PDF)."""
    from .. import exports as X
    from .. import reports as R
    G, u = request.GET, request.user
    if G.get('donnees') in ('xlsx', 'zip'):
        fmt = G['donnees']
        S.audit(u, 'Export des données de la plateforme', 'BNB', 'Classeur Excel' if fmt == 'xlsx' else 'Archive ZIP (CSV)')
        return X.tables_response(R.console_tables(u), fmt, f'bnb-plateforme-donnees-{timezone.localdate().isoformat()}', 'Données de la plateforme BNB',
                                 [('Exporté par', u.label, 'text'), ('Rôle', dict(C.ADMIN_ROLES).get(u.role, u.role), 'text')])
    key = G.get('r') if G.get('r') in dict((k, n) for k, n, _ in R.CONSOLE_REPORTS) else 'activite'
    p = R.period(G)
    rep = R.console_report(key, p)
    fmt = G.get('format')
    if fmt in ('csv', 'xlsx', 'pdf'):
        S.audit(u, f'Export du rapport {rep.title}', 'BNB', f'{fmt.upper()} · {p.label}')
        return X.report_response(rep, fmt)
    return render(request, 'bnb/console/rapports.html', ctx(request, rep=rep, tabs=R.CONSOLE_REPORTS, key=key, periods=R.PERIODS, p=p, base=p.qs(),
                                                          chart=R.chart_bars(rep), shown=rep.rows[:300], more=max(0, len(rep.rows) - 300),
                                                          multi=False, every=False))


@console_view('supervision')
def supervision(request):
    """Tâches du planificateur, erreurs techniques, santé du service et réglages manquants."""
    from .. import checks, worker
    from .. import supervision as SV
    from ..models import ErrorEvent, Job
    if request.method == 'POST':
        act, name = request.POST.get('act'), request.POST.get('job', '')
        if act == 'run' and name in [j[0] for j in worker.JOBS]:
            res = worker.tick(only=name, force=True).get(name)
            S.audit(request.user, 'Tâche lancée à la main', name, str(res)[:200])
            if isinstance(res, Exception):
                messages.error(request, f'Tâche {name} en échec : {res}')
            else:
                messages.success(request, f'Tâche {name} : {res}')
        elif act == 'clear':
            ErrorEvent.objects.all().delete()
            S.audit(request.user, 'Journal des erreurs vidé', 'Supervision')
            messages.success(request, 'Journal des erreurs vidé.')
        return _back(request)
    jobs = {j.name: j for j in Job.objects.all()}
    rows = [{'name': n, 'every': e, 'at': at, 'j': jobs.get(n)} for n, e, _f, at in worker.JOBS]
    return render(request, 'bnb/console/supervision.html', ctx(request, rows=rows, h=SV.health(), errors=ErrorEvent.objects.all()[:60],
                                                             missing=checks.problems(), warns=checks.warnings()))
