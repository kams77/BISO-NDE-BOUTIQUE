"""Documents légaux : dépôt par la boutique (sans relecture possible), ouverture par l'équipe de validation."""
from django.contrib import messages
from django.http import HttpResponse, HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.http import content_disposition_header

from .. import constants as C
from .. import documents as D
from ..access import shop_view
from ..models import ShopDocument
from ..services import BnbError
from ..vault import FORMATS
from .shop import MODULES, back, ctx


@shop_view('documents')
def documents_view(request, shop):
    if request.method == 'POST':
        kind = request.POST.get('kind', '')
        files = request.FILES.getlist('file')
        if kind not in C.DOC_NAME or not files:
            messages.error(request, 'Choisissez le fichier à envoyer.')
        else:
            sent = 0
            for f in files[:5] if kind == 'autre' else files[:1]:
                try:
                    D.upload(shop.account, shop, kind, f, request.user)
                    sent += 1
                except BnbError as e:
                    messages.error(request, str(e))
            if sent:
                messages.success(request, f'{C.DOC_NAME[kind]} : document chiffré et transmis à l’équipe de validation BNB.')
        return back(request, 'documents')
    rows = D.checklist(shop)
    history = D.for_shop(shop, with_replaced=True).filter(status='remplace')[:20]
    return render(request, 'bnb/shop/documents.html', ctx(request, shop, rows=rows, missing=D.missing(shop), history=history,
                                                        formats=C.DOC_FORMATS, accept=C.DOC_ACCEPT, max_mb=C.DOC_MAX_MB))


MODULES['documents'] = documents_view  # module « Documents légaux » de l'Espace boutique


def console_document(request, did):
    """Ouvre un document pour l'équipe de validation (super-admin, modération, finance). Chaque ouverture est journalisée."""
    u = request.user
    if not u.is_authenticated:
        return redirect('/connexion/?espace=console&next=' + request.path)
    if not u.is_bnb or u.role not in C.DOC_VIEW_ROLES:
        return HttpResponseForbidden('Documents réservés à l’équipe de validation BNB.')
    doc = get_object_or_404(ShopDocument.objects.select_related('account', 'shop'), pk=did)
    try:
        data = D.open_for(doc, u, request)
    except BnbError as e:
        return HttpResponse(str(e), status=410, content_type='text/plain; charset=utf-8')
    mime, _, inline = FORMATS.get(doc.ext, ('application/octet-stream', '', False))
    download = request.GET.get('telecharger') == '1' or not inline
    resp = HttpResponse(data, content_type=mime)
    resp['Content-Disposition'] = content_disposition_header(download, f'{doc.kind}-{doc.account.name}.{doc.ext}'.replace(' ', '-'))
    resp['Cache-Control'] = 'no-store, private, max-age=0'
    resp['X-Content-Type-Options'] = 'nosniff'
    resp['Referrer-Policy'] = 'no-referrer'
    resp['X-Frame-Options'] = 'DENY'
    if doc.ext in ('jpg', 'png', 'webp'):
        resp['Content-Security-Policy'] = "default-src 'none'; img-src 'self'; style-src 'unsafe-inline'; sandbox"
    return resp
