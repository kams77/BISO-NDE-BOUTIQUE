"""Balises de gabarit BNB : icônes, montants, dessins d'articles, carte."""
import json

from django import template
from django.utils.html import escape, format_html
from django.utils.safestring import mark_safe

from .. import constants as C
from .. import geo
from ..icons_gen import ICONS, LOGO
from ..models import PlatformConfig
from ..utils import fdate as _fdate, fdt as _fdt, fmt_fc, fmt_money, plural as _plural

register = template.Library()


@register.simple_tag
def icon(name, cls=''):
    d = ICONS.get(name, '')
    return mark_safe(f'<svg class="ic{(" " + cls) if cls else ""}" viewBox="0 0 24 24" aria-hidden="true"><path d="{d}" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/></svg>')


@register.simple_tag
def logo():
    return mark_safe(LOGO)


LOCK = '<svg class="lock" viewBox="0 0 16 16" aria-label="Verrouillé"><path d="M4 7V5a4 4 0 0 1 8 0v2h1v8H3V7zm2 0h4V5a2 2 0 0 0-4 0z" fill="currentColor"/></svg>'


@register.simple_tag
def lock():
    return mark_safe(LOCK)


@register.filter
def money(v):
    return fmt_money(v or 0)


@register.filter
def fc(v):
    return fmt_fc(v or 0, PlatformConfig.cached().rate)


@register.filter
def fdate(v):
    return _fdate(v)


@register.filter
def fdt(v):
    return _fdt(v)


@register.simple_tag
def plural(n, word, pl=None):
    """« 3 articles » ; le mot est traduit dans la langue de la page (Market et LivBNB)."""
    from django.utils.translation import gettext as _
    pl = pl or word + 's'
    return f'{n} {_(pl) if abs(n) > 1 else _(word)}'


@register.filter
def neg(v):
    return -v


@register.filter
def absval(v):
    return abs(v or 0)


@register.filter
def pct(v):
    s = f'{float(v or 0):.2f}'.rstrip('0').rstrip('.')
    return s.replace('.', ',')


@register.filter
def get(d, k):
    try:
        return d.get(k) if hasattr(d, 'get') else d[k]
    except Exception:
        return ''


@register.filter
def tr(v):
    """Libellé venant des constantes (rayons, catégories, motifs…) traduit dans la langue de la page."""
    from django.utils.translation import gettext as _
    return _(str(v)) if v else v


@register.filter
def ost(v):
    from django.utils.translation import gettext as _
    return _(dict(C.ORDER_STATUS).get(v, v))


@register.filter
def ostc(v):
    return C.OSTC.get(v, '')


@register.filter
def payname(v):
    from django.utils.translation import gettext as _
    return _(dict(C.PAY_CHOICES).get(v, dict(C.POS_PAY_ALL).get(v, v)))


@register.filter
def rolename(v):
    return dict(C.SHOP_ROLES).get(v) or dict(C.ADMIN_ROLES).get(v) or v


@register.filter
def typename(v):
    return C.ETYPES.get(v, C.TYPES['detail'])['n']


@register.filter
def fgcolor(c):
    try:
        c = c.lstrip('#')
        r, g, b = int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16)
        return '#0e1a2e' if (0.2126 * r + 0.7152 * g + 0.0722 * b) / 255 > .62 else '#fff'
    except Exception:
        return '#fff'


@register.simple_tag
def dot(shop, big=False):
    name = str(getattr(shop, 'name', '') or '?').strip()
    color = getattr(shop, 'color', '#1f3fd6') or '#1f3fd6'
    return format_html('<span class="dot{}" style="background:{};color:{}">{}</span>', ' lg' if big else '', color, fgcolor(color), (name[:1] or '?').upper())


@register.simple_tag
def art(p, cls=''):
    """Photo de l'article, ou son dessin (vêtement ou matériel) tracé par le navigateur."""
    ph = p.first_photo() if hasattr(p, 'first_photo') else None
    if ph:
        url = ph.image.url if cls in ('big', 'h') else ph.small_url  # vignette légère dans les listes
        return format_html('<span class="art {} isph"><img src="{}" alt="" loading="lazy" decoding="async"></span>', cls, url)
    data = p.art() if hasattr(p, 'art') else p
    return format_html('<span class="art {}" data-art="{}" data-cls="{}"></span>', cls, json.dumps(data), cls)


@register.simple_tag
def kmap(order=None, aria='Plan schématique de Kinshasa'):
    return mark_safe(geo.kin_map(order, aria))


@register.simple_tag
def livtxt(order, who='shop'):
    return geo.liv_txt(order, who)


@register.simple_tag
def livstate(order):
    return geo.liv_state(order)


@register.filter
def eta(m):
    return geo.eta_txt(m)


@register.filter
def jsonattr(v):
    return escape(json.dumps(v))


@register.filter
def times100(v):
    return int(round(float(v or 0) * 100))


@register.filter
def navseg(f, fallback=''):
    """Rayon actif dans la barre des catégories : choisi, déduit de la catégorie, ou celui de l'article affiché."""
    f = f or {}
    return f.get('seg') or C.CAT_SEG.get(f.get('cat') or '') or fallback or ''


@register.filter
def condname(v):
    from django.utils.translation import gettext as _
    return _(dict(C.CONDITIONS).get(v, '')) if v in dict(C.CONDITIONS) else ''


@register.filter
def savname(v):
    return dict(C.SAV_STATUS).get(v, v)


@register.filter
def savc(v):
    return C.SAV_CLASS.get(v, '')


@register.filter
def snitems(o):
    """Lignes d'une commande dont l'appareil a une garantie ou un numéro de série à noter."""
    return [it for it in o.items.all() if it.product and (it.product.serial_tracked or it.product.warranty_months)]


@register.filter
def isofdt(v):
    """Date enregistrée en texte ISO dans un historique (JSON) → « 6 déc., 14:32 »."""
    from datetime import datetime
    try:
        return _fdt(datetime.fromisoformat(str(v)))
    except (TypeError, ValueError):
        return ''


def _mapdiv(data, cls, aria, fallback=''):
    import json
    from django.utils.html import escape
    return mark_safe(f'<div class="lmap {cls}" role="region" aria-label="{escape(aria)}" data-map="{escape(json.dumps(data, ensure_ascii=False))}">'
                     f'{fallback}</div>')


@register.simple_tag
def livemap(order, who='client', aria='Carte de la livraison'):
    """Vraie carte (MapTiler) de la livraison ; le plan schématique reste affiché si la carte ne peut pas se charger."""
    return _mapdiv(geo.map_order(order, who), 'lmap-' + who, aria, geo.kin_map(order, aria))


@register.simple_tag
def fleetmap(agents, orders=(), shops=(), aria='Carte des livreurs'):
    agents = list(agents)
    return _mapdiv(geo.map_fleet(agents, orders, shops), 'lmap-fleet', aria, geo.kin_map(None, aria, agents=agents))


@register.simple_tag
def pickmap(lat, lng, commune='Gombe', key='', name_lat='lat', name_lng='lng', aria='Choisir l’emplacement sur la carte'):
    """Carte où l'on place un repère (boutique, adresse de livraison) ; remplit les champs cachés name_lat et name_lng."""
    try:
        p, ok = {'lat': float(lat), 'lng': float(lng)}, True
    except (TypeError, ValueError):
        p, ok = geo.ll_of(commune, key or commune), False
    data = {'id': 'pick-' + name_lat, 'kind': 'pick', 'lat': round(p['lat'], 6), 'lng': round(p['lng'], 6), 'set': ok,
            'in_lat': name_lat, 'in_lng': name_lng}
    return _mapdiv(data, 'lmap-pick', aria, '<p class="lmap-off">La carte se charge avec une connexion Internet.</p>')


@register.simple_tag
def navlink(order, target='shop'):
    """Attributs du bouton d'itinéraire vers la boutique ou le client : lien « geo: » (application de cartes du téléphone)
    et data-nav, que l'application LivBNB ouvre en navigation guidée adaptée au véhicule du livreur."""
    if target == 'shop':
        p, label = geo.shop_ll(order.shop), order.shop.name
    else:
        p, label = geo.dest_ll(order), order.customer_name
    vehicle = order.agent.vehicle if order.agent else 'moto'
    return format_html('href="{}" data-nav="{}" data-mode="{}" data-label="{}"', geo.nav_url(p, vehicle, label),
                       f'{p["lat"]:.6f},{p["lng"]:.6f}', geo.NAV_MODE.get(vehicle, 'd'), label)


@register.simple_tag
def shopnav(shop):
    """Lien « geo: » vers la boutique : ouvre l'application de cartes du téléphone."""
    return geo.nav_url(geo.shop_ll(shop), 'voiture', shop.name)


@register.simple_tag
def shopmap(shop):
    p = geo.shop_ll(shop)
    data = {'id': 'shop-' + shop.id, 'kind': 'fleet', 'agents': [], 'missions': [], 'shops': [geo._pt(p, shop.name, shop.commune)]}
    return _mapdiv(data, 'lmap-shop', 'Emplacement de ' + shop.name, '')


@register.filter
def rfmt(v, kind):
    """Valeur d'un rapport mise en forme selon sa colonne (argent, nombre, %, date…)."""
    from ..exports import fmt
    return fmt(v, kind)


@register.filter
def kindat(cols, i):
    try:
        return cols[int(i)][1]
    except (IndexError, ValueError, TypeError):
        return 'text'


@register.filter
def pairs(s):
    """'a:Libellé A|b:Libellé B' → [('a', 'Libellé A'), ('b', 'Libellé B')] (onglets écrits dans le gabarit)."""
    return [tuple(x.split(':', 1)) for x in str(s).split('|') if ':' in x]


@register.filter
def catname(k):
    return {c[0]: c[1] for c in C.ALLCATS if c[0]}.get(k, k)
