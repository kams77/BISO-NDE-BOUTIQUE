"""Positions, trajets et carte schématique de Kinshasa (suivi des livraisons LivBNB)."""
import math
from urllib.parse import quote

from django.utils import timezone
from django.utils.html import escape

from . import constants as C


def _r2(v):
    return round(v + 0.0, 2)


def jit(key, r):
    """Petit décalage stable pour ne pas superposer deux points de la même commune."""
    h = 7
    for ch in str(key):
        h = (h * 31 + ord(ch)) & 0xFFFFFFFF
    if h >= 0x80000000:
        h -= 0x100000000
    u = h & 0xFFFFFFFF
    return [((u & 255) / 255 - .5) * r, (((u >> 8) & 255) / 255 - .5) * r]


def ll_of(commune, key=None):
    base = C.KLL.get(commune) or C.KLL['Gombe']
    j = jit(key or commune, .012)
    return {'lat': base[0] + j[0], 'lng': base[1] + j[1]}


def km_between(a, b):
    t = math.pi / 180
    dl = (b['lat'] - a['lat']) * t
    dg = (b['lng'] - a['lng']) * t
    x = math.sin(dl / 2) ** 2 + math.cos(a['lat'] * t) * math.cos(b['lat'] * t) * math.sin(dg / 2) ** 2
    return 2 * 6371 * math.asin(math.sqrt(x))


def road_km(a, b):
    return km_between(a, b) * 1.35


def lerp(a, b, k):
    return {'lat': a['lat'] + (b['lat'] - a['lat']) * k, 'lng': a['lng'] + (b['lng'] - a['lng']) * k}


def agent_pos(a):
    if a.lat is not None and a.lng is not None:
        return {'lat': a.lat, 'lng': a.lng}
    return ll_of(a.commune, a.id)


def shop_ll(s):
    if s.lat is not None and s.lng is not None:
        return {'lat': s.lat, 'lng': s.lng}
    return ll_of(s.commune, s.id)


def dest_ll(o):
    if o.dest_lat is not None and o.dest_lng is not None:
        return {'lat': o.dest_lat, 'lng': o.dest_lng}
    return ll_of(o.customer_commune, o.id)


KIN_CENTER = {'lat': -4.33, 'lng': 15.31}


def valid_kin(lat, lng):
    """Position acceptée pour une boutique ou une livraison : à moins de 120 km du centre de Kinshasa."""
    try:
        lat, lng = float(lat), float(lng)
    except (TypeError, ValueError):
        return None
    if not (-90 <= lat <= 90 and -180 <= lng <= 180) or km_between(KIN_CENTER, {'lat': lat, 'lng': lng}) > 120:
        return None
    return round(lat, 6), round(lng, 6)


# Modes de la navigation guidée (Google Maps sur le téléphone) : l = deux-roues, d = voiture, b = vélo, w = à pied
NAV_MODE = {'moto': 'l', 'voiture': 'd', 'velo': 'b', 'pied': 'w'}


def nav_url(p, vehicle='moto', label=''):
    """Lien « geo: » : ouvre l'application de cartes du téléphone sur la destination (aucun lien vers un autre site).

    L'application LivBNB lit data-nav et lance directement la navigation guidée, dans le mode du véhicule."""
    q = f'{p["lat"]:.6f},{p["lng"]:.6f}'
    lab = ''.join(ch for ch in label if ch not in '()&?#')[:60].strip()
    return f'geo:{q}?q={q}' + (f'({quote(lab)})' if lab else '')


def _pt(p, name, sub=''):
    return {'lat': round(p['lat'], 6), 'lng': round(p['lng'], 6), 'name': name, 'sub': sub}


def map_order(o, who='client'):
    """Données de la carte d'une livraison : boutique, client, livreur et étape en cours."""
    x = liv_state(o)
    a = o.agent
    d = {'id': f'o-{o.id}', 'kind': 'order', 'who': who, 'leg': x['leg'], 'liv': o.liv,
         'shop': _pt(x['sp'], o.shop.name, o.shop.commune),
         'dest': _pt(x['d'], 'Vous' if who == 'client' else o.customer_name,
                     o.customer_commune + (f' · {o.customer_addr}' if o.customer_addr and who != 'client' else '')),
         'exact': o.dest_lat is not None}
    if a and o.liv in ('proposee', 'acceptee', 'enroute', 'recue'):
        pos = agent_pos(a) if o.liv == 'proposee' else x['pos']
        d['agent'] = dict(_pt(pos, a.name, (C.VEH.get(a.vehicle) or ['Moto'])[0]), veh=a.vehicle, gps=bool(x['gps'] or (o.liv == 'proposee' and a.gps_on())))
    if x['leg'] == 1:
        d['from'] = _pt(x['f'], 'Départ')
    return d


def map_fleet(agents, orders=(), shops=()):
    """Carte des livreurs (position, en ligne ou non) et des livraisons en cours."""
    out = {'id': 'fleet', 'kind': 'fleet', 'agents': [], 'missions': [], 'shops': []}
    for a in agents:
        p = agent_pos(a)
        out['agents'].append(dict(_pt(p, a.name, (C.VEH.get(a.vehicle) or ['Moto'])[0]), veh=a.vehicle, online=a.online, gps=a.gps_on(),
                                  st=a.status))
    for o in orders:
        x = liv_state(o)
        out['missions'].append({'num': o.num, 'liv': o.liv, 'leg': x['leg'], 'shop': _pt(x['sp'], o.shop.name), 'dest': _pt(x['d'], o.customer_name),
                                'pos': _pt(x['pos'], o.agent.name if o.agent else '')})
    for s in shops:
        out['shops'].append(_pt(shop_ll(s), s.name, s.commune))
    return out


def speed(a):
    return (C.VEH.get(a.vehicle if a else 'moto') or C.VEH['moto'])[1]


def liv_state(o, now=None):
    x = _liv_state(o, now)
    x['pct'] = round(x['k'] * 50) if x['leg'] == 1 else round(50 + x['k'] * 50) if x['leg'] == 2 else 100 if x['leg'] == 3 else 0
    return x


def _liv_state(o, now=None):
    """Où en est la livraison : étape (0 avant, 1 vers la boutique, 2 vers le client, 3 livré), avancement, position, minutes restantes."""
    now = now or timezone.now()
    a = o.agent
    sp, d = shop_ll(o.shop), dest_ll(o)
    v = speed(a)
    st = o.liv
    if st in ('acceptee', 'enroute') and a and a.gps_on():
        f = ({'lat': o.from_lat, 'lng': o.from_lng} if o.from_lat is not None else sp) if st == 'acceptee' else sp
        t = sp if st == 'acceptee' else d
        km, left = road_km(f, t), road_km(agent_pos(a), t)
        k = max(0, min(1, 1 - left / km)) if km else 1
        return {'leg': 1 if st == 'acceptee' else 2, 'k': k, 'pos': agent_pos(a), 'eta': left / v * 60, 'km': km, 'sp': sp, 'd': d, 'f': f, 'gps': True}
    if st == 'acceptee':
        f = {'lat': o.from_lat, 'lng': o.from_lng} if o.from_lat is not None else sp
        km = road_km(f, sp)
        mn = km / v * 60
        el = ((now - o.accepted_at).total_seconds() if o.accepted_at else 0) * C.SIMX / 60
        k = min(1, el / mn) if mn else 1
        return {'leg': 1, 'k': k, 'pos': lerp(f, sp, k), 'eta': max(0, mn - el), 'km': km, 'sp': sp, 'd': d, 'f': f, 'gps': False}
    if st == 'enroute':
        km = road_km(sp, d)
        mn = km / v * 60
        el = ((now - o.taken_at).total_seconds() if o.taken_at else 0) * C.SIMX / 60
        k = min(1, el / mn) if mn else 1
        return {'leg': 2, 'k': k, 'pos': lerp(sp, d, k), 'eta': max(0, mn - el), 'km': km, 'sp': sp, 'd': d, 'f': sp, 'gps': False}
    if st in ('recue', 'validee'):
        return {'leg': 3, 'k': 1, 'pos': d, 'eta': 0, 'km': road_km(sp, d), 'sp': sp, 'd': d, 'f': sp, 'gps': False}
    p = agent_pos(a) if a else sp
    return {'leg': 0, 'k': 0, 'pos': p, 'eta': None, 'km': road_km(p, d), 'sp': sp, 'd': d, 'f': p, 'gps': False}


def eta_txt(m):
    if m is None:
        return ''
    return 'moins d’une minute' if m < 1 else f'≈ {math.ceil(m)} min'


def liv_txt(o, who='shop'):
    a = o.agent
    n = a.name if a else 'Le livreur'
    x = liv_state(o)
    s = o.shop
    st = o.liv
    if who == 'agent':
        return {
            'proposee': 'Nouvelle mission',
            'acceptee': (f'Vous êtes à la boutique {s.name}' + (' : attendez la confirmation de la commande' if o.status == 'nouvelle' else ' : prenez le colis')) if x['k'] >= 1 else f'Direction la boutique {s.name} ({eta_txt(x["eta"])})',
            'enroute': 'Vous êtes arrivé : remettez le colis au client' if x['k'] >= 1 else f'En route vers le client à {o.customer_commune} ({eta_txt(x["eta"])})',
            'recue': 'Le client a confirmé la réception : validez la livraison',
            'validee': 'Livraison validée : BNB a confirmé la transaction',
        }.get(st, '')
    return {
        'proposee': 'Recherche d’un livreur proche de vous…' if who == 'client' else f'Proposée à {n}, en attente de sa réponse',
        'acceptee': (f'{n} est à la boutique {s.name}' + (' : la commande doit être confirmée' if o.status == 'nouvelle' else '')) if x['k'] >= 1 else f'{n} se rend à la boutique {s.name} ({eta_txt(x["eta"])})',
        'enroute': f'{n} est arrivé à destination' if x['k'] >= 1 else f'{n} est en route vers ' + ('vous' if who == 'client' else o.customer_commune) + f' ({eta_txt(x["eta"])})',
        'recue': 'Vous avez confirmé la réception. Le livreur valide la livraison.' if who == 'client' else f'Le client a confirmé la réception : {n} doit valider',
        'validee': 'Livraison validée par le client et le livreur : BNB a confirmé la transaction',
        'aucun': ('Aucun livreur en voiture disponible pour le moment (article encombrant)' if st == 'aucun' and o.bulky else 'Aucun livreur disponible pour le moment'),
    }.get(st, '')


def mxy(p):
    B = C.MAPB
    x = max(6, min(B['W'] - 6, (p['lng'] - B['lng0']) / (B['lng1'] - B['lng0']) * B['W']))
    y = max(6, min(B['H'] - 6, (p['lat'] - B['lat0']) / (B['lat1'] - B['lat0']) * B['H']))
    return [_r2(x), _r2(y)]


def kin_map(o=None, aria='Plan schématique de Kinshasa', agents=None):
    """Carte SVG : communes, fleuve, boutique, client et livreur."""
    B = C.MAPB
    x = liv_state(o) if o else None
    lab = set()
    if o:
        lab.update([o.shop.commune, o.customer_commune])
    vb = [0, 0, B['W'], B['H']]
    z = 1
    if x:
        P = [mxy(p) for p in (x['sp'], x['d'], x['f'])]
        xs, ys = [p[0] for p in P], [p[1] for p in P]
        ar = B['W'] / B['H']
        x0, x1, y0, y1 = min(xs) - 46, max(xs) + 46, min(ys) - 40, max(ys) + 40
        w, h = x1 - x0, y1 - y0
        if w / h < ar:
            nw = h * ar
            x0 -= (nw - w) / 2
            w = nw
        else:
            nh = w / ar
            y0 -= (nh - h) / 2
            h = nh
        if w < 230:
            k = 230 / w
            x0 -= (230 - w) / 2
            y0 -= (h * k - h) / 2
            w, h = 230, h * k
        if w > B['W']:
            x0, y0, w, h = 0, 0, B['W'], B['H']
        x0 = max(0, min(B['W'] - w, x0))
        y0 = max(0, min(B['H'] - h, y0))
        z = _r2(B['W'] / w)
        vb = [_r2(x0), _r2(y0), _r2(w), _r2(h)]

    def q(v):
        return _r2(v / z)

    river = ' L'.join(' '.join(str(c) for c in mxy({'lat': la, 'lng': ln})) for la, ln in C.RIVER)
    g = [f'<rect class="km-bg" width="{B["W"]}" height="{B["H"]}"/><path class="km-riv" d="M{river} L{B["W"]} 0 L0 0Z"/>'
         f'<text class="km-rl" x="{_r2(vb[0] + vb[2] - q(12))}" y="{_r2(vb[1] + q(18))}" text-anchor="end">Fleuve Congo</text>']
    for n, (la, ln) in C.KLL.items():
        a, b = mxy({'lat': la, 'lng': ln})
        g.append(f'<circle class="km-c" cx="{a}" cy="{b}" r="{q(2.6)}"/>')
        if n in lab:
            g.append(f'<text class="km-l on" x="{_r2(a + q(12))}" y="{_r2(b + q(16))}">{escape(n)}</text>')
        else:
            g.append(f'<text class="km-l" x="{_r2(a + q(5))}" y="{_r2(b + q(11))}">{escape(n)}</text>')
    for ag in agents or []:
        ax, ay = mxy(agent_pos(ag))
        g.append(f'<circle class="km-ag{"" if ag.online else " off"}" cx="{ax}" cy="{ay}" r="{q(5)}"><title>{escape(ag.name)}</title></circle>')
    if o and x:
        sx, sy = mxy(x['sp'])
        dx, dy = mxy(x['d'])
        fx, fy = mxy(x['f'])
        ax, ay = mxy(x['pos'])
        if x['leg'] == 1:
            g.append(f'<line class="km-rt" x1="{fx}" y1="{fy}" x2="{sx}" y2="{sy}"/>')
        g.append(f'<line class="km-rt{" on" if x["leg"] >= 2 else ""}" x1="{sx}" y1="{sy}" x2="{dx}" y2="{dy}"/>'
                 f'<g transform="translate({sx} {sy}) scale({_r2(1 / z)})"><rect class="km-shop" x="-8" y="-8" width="16" height="16" rx="4"/></g>'
                 f'<g transform="translate({dx} {dy}) scale({_r2(1 / z)})"><path class="km-pin" d="M0 1c-6-7-9-10-9-14a9 9 0 0 1 18 0c0 4-3 7-9 14z"/><circle cx="0" cy="-13" r="3.2" fill="#fff"/></g>')
        if o.liv in ('acceptee', 'enroute', 'recue', 'validee'):
            g.append(f'<circle class="km-halo" cx="{ax}" cy="{ay}" r="{q(14)}"/><circle class="km-me" cx="{ax}" cy="{ay}" r="{q(7)}"/>')
    return (f'<svg class="kmap" viewBox="{" ".join(str(v) for v in vb)}" style="--z:{z}" role="img" aria-label="{escape(aria)}">'
            + ''.join(g) + '</svg>')
