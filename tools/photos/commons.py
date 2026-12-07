"""Photos réelles de la démonstration, sous licence libre (Wikimedia Commons).

Lancé par GitHub Actions (le poste de développement n'a pas toujours accès à Internet) :

- pour chaque article de tools/photos/articles.json sans « file », cherche des candidates
  et dessine des planches dans le dossier indiqué par --candidats ;
- pour chaque article avec « file » (titre « File:… » choisi sur les planches), télécharge
  la photo en 1 200 px dans bnb/fixtures/photos/<clé>.jpg et note l'auteur et la licence
  dans bnb/fixtures/photos/credits.json.

Licences acceptées : domaine public, CC0, CC BY, CC BY-SA (Commons n'accepte que des licences libres).
"""
import argparse
import html
import io
import json
import re
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageOps

API = 'https://commons.wikimedia.org/w/api.php'
UA = 'BNB-photos-demo/1.0 (https://github.com/kams77/BISO-NDE-BOUTIQUE; boutique de démonstration)'
ROOT = Path(__file__).resolve().parents[2]
LIST = ROOT / 'tools' / 'photos' / 'articles.json'
OUT = ROOT / 'bnb' / 'fixtures' / 'photos'
OK_LIC = re.compile(r'^(public domain|pd|cc0|cc[- ]by(-sa)?([- ][0-9.]+)?( [a-z-]+)?)', re.I)


def get(url, tries=4):
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={'User-Agent': UA})
            with urllib.request.urlopen(req, timeout=40) as r:
                return r.read()
        except Exception as e:  # réseau capricieux : on réessaie
            if i == tries - 1:
                raise
            print('  nouvel essai :', e, file=sys.stderr)
            time.sleep(3 * (i + 1))


def api(**params):
    params.update(format='json', formatversion='2')
    return json.loads(get(API + '?' + urllib.parse.urlencode(params)))


def clean(s):
    s = re.sub(r'<[^>]+>', '', s or '')
    return re.sub(r'\s+', ' ', html.unescape(s)).strip()


def info(page):
    ii = (page.get('imageinfo') or [{}])[0]
    meta = ii.get('extmetadata') or {}
    m = lambda k: clean((meta.get(k) or {}).get('value', ''))
    return {
        'title': page['title'], 'w': ii.get('width', 0), 'h': ii.get('height', 0), 'mime': ii.get('mime', ''),
        'thumb': ii.get('thumburl', ''), 'page': ii.get('descriptionurl', ''),
        'license': m('LicenseShortName'), 'license_url': m('LicenseUrl'),
        'author': m('Artist') or m('Credit') or 'Auteur inconnu',
    }


def licence_ok(x):
    return bool(OK_LIC.match(x['license'] or '')) and 'nc' not in x['license'].lower().split('-')


def search(q, n=8, width=260):
    found = []
    for extra in (' filetype:bitmap filew:>700', ' filetype:bitmap'):
        r = api(action='query', generator='search', gsrnamespace=6, gsrsearch=q + extra, gsrlimit=30,
                prop='imageinfo', iiprop='url|size|mime|extmetadata', iiurlwidth=width,
                iiextmetadatafilter='LicenseShortName|LicenseUrl|Artist|Credit')
        pages = sorted((r.get('query') or {}).get('pages', []), key=lambda p: p.get('index', 99))
        for p in pages:
            x = info(p)
            if x['mime'] in ('image/jpeg', 'image/png') and licence_ok(x) and min(x['w'], x['h']) >= 450 \
                    and x['title'] not in {f['title'] for f in found}:
                found.append(x)
        if len(found) >= n:
            break
    return found[:n]


def font(size):
    for f in ('/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf', '/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf'):
        try:
            return ImageFont.truetype(f, size)
        except OSError:
            pass
    return ImageFont.load_default()


def candidates(items, outdir):
    outdir.mkdir(parents=True, exist_ok=True)
    tile, per_sheet, rows = 230, 5, []
    report = {}
    for key, it in items:
        print('candidates :', key, '←', it['q'])
        found = search(it['q'])
        report[key] = [{k: f[k] for k in ('title', 'license', 'author', 'w', 'h')} for f in found]
        thumbs = []
        for f in found:
            try:
                im = Image.open(io.BytesIO(get(f['thumb']))).convert('RGB')
                thumbs.append(ImageOps.pad(im, (tile, tile), color=(240, 240, 240)))
            except Exception as e:
                print('  vignette illisible', f['title'], e, file=sys.stderr)
                thumbs.append(Image.new('RGB', (tile, tile), (255, 200, 200)))
        rows.append((key, it['q'], thumbs))
    big, small = font(20), font(15)
    for i in range(0, len(rows), per_sheet):
        chunk = rows[i:i + per_sheet]
        sheet = Image.new('RGB', (190 + 8 * (tile + 6), len(chunk) * (tile + 34) + 6), 'white')
        d = ImageDraw.Draw(sheet)
        for r, (key, q, thumbs) in enumerate(chunk):
            y = 6 + r * (tile + 34)
            d.text((8, y + 8), key, fill='black', font=big)
            d.text((8, y + 36), q[:22], fill=(90, 90, 90), font=small)
            for c, t in enumerate(thumbs):
                x = 190 + c * (tile + 6)
                sheet.paste(t, (x, y))
                d.rectangle((x, y + tile, x + 30, y + tile + 26), fill=(20, 40, 200))
                d.text((x + 9, y + tile + 3), str(c), fill='white', font=big)
        sheet.save(outdir / f'planche-{i // per_sheet + 1:02d}.jpg', quality=82)
    (outdir / 'candidats.json').write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding='utf-8')


def finals(items):
    OUT.mkdir(parents=True, exist_ok=True)
    cred_path = OUT / 'credits.json'
    credits = json.loads(cred_path.read_text(encoding='utf-8')) if cred_path.exists() else {}
    for key, it in items:
        title = it['file'] if it['file'].startswith('File:') else 'File:' + it['file']
        dest = OUT / f'{key}.jpg'
        if dest.exists() and credits.get(key, {}).get('title') == title:
            continue
        print('photo :', key, '←', title)
        r = api(action='query', titles=title, prop='imageinfo', iiprop='url|size|mime|extmetadata', iiurlwidth=1200,
                iiextmetadatafilter='LicenseShortName|LicenseUrl|Artist|Credit')
        page = r['query']['pages'][0]
        if page.get('missing'):
            print('  introuvable :', title, file=sys.stderr)
            continue
        x = info(page)
        if not licence_ok(x):
            print('  licence refusée :', x['license'], file=sys.stderr)
            continue
        im = Image.open(io.BytesIO(get(x['thumb'] or ''))).convert('RGB')
        im = ImageOps.exif_transpose(im)
        im.thumbnail((1200, 1200))
        im.save(dest, 'JPEG', quality=84, optimize=True, progressive=True)  # sans métadonnées
        credits[key] = {'title': title, 'author': x['author'][:160], 'license': x['license'], 'license_url': x['license_url'], 'source': x['page']}
    cred_path.write_text(json.dumps(dict(sorted(credits.items())), ensure_ascii=False, indent=1), encoding='utf-8')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--candidats', default='/tmp/candidats')
    o = ap.parse_args()
    items = json.loads(LIST.read_text(encoding='utf-8'))
    todo = [(k, v) for k, v in items.items() if not v.get('file')]
    done = [(k, v) for k, v in items.items() if v.get('file')]
    if done:
        finals(done)
    if todo:
        candidates(todo, Path(o.candidats))
    print(f'{len(done)} photos choisies, {len(todo)} articles à choisir.')


if __name__ == '__main__':
    main()
