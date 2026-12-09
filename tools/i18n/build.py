"""Traductions du Market, de LivBNB et des SMS aux clients : français (langue source), lingala, swahili, anglais.

    python tools/i18n/build.py            extrait les textes, met à jour les .po et compile les .mo (sans gettext installé)
    python tools/i18n/build.py --manque   liste les textes pas encore traduits

Les traductions sont tenues dans tools/i18n/<langue>.json ({"texte français": "traduction"}) : ce fichier est la source,
le .po (pour Poedit ou Weblate) et le .mo (lu par Django) sont produits à partir de lui. Un texte sans traduction reste
en français. Faites relire les traductions par des locuteurs natifs avant la mise en ligne."""
import ast
import json
import re
import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
LANGS = {'ln': ('Lingála', 'nplurals=2; plural=(n > 1);'), 'sw': ('Kiswahili', 'nplurals=2; plural=(n != 1);'),
         'en': ('English', 'nplurals=2; plural=(n != 1);')}
TPL = ROOT / 'bnb' / 'templates'
PY = [ROOT / 'bnb' / f for f in ('notify.py', 'pawapay.py', 'delivery.py', 'geo.py', 'payments.py', 'services.py', 'clients.py')] + \
     list((ROOT / 'bnb' / 'views').glob('*.py'))

T1 = re.compile(r'{%\s*(?:translate|trans)\s+("(?:[^"\\]|\\.)*"|\'(?:[^\'\\]|\\.)*\')')
TB = re.compile(r'{%\s*blocktranslate\b([^%]*)%}(.*?){%\s*endblocktranslate\s*%}', re.S)
PYCALL = re.compile(r'\b(?:_|gettext|gettext_lazy|_lazy)\(\s*((?:\'(?:[^\'\\]|\\.)*\'|"(?:[^"\\]|\\.)*")(?:\s*(?:\'(?:[^\'\\]|\\.)*\'|"(?:[^"\\]|\\.)*"))*)\s*[,)]')


def block_msgid(opts, body):
    if 'trimmed' in opts:
        body = ' '.join(x.strip() for x in body.strip().splitlines() if x.strip())
    body = body.replace('%', '%%')
    return re.sub(r'{{\s*(\w+)\s*}}', r'%(\1)s', body)


PLURALS = ['article', 'articles', 'jour', 'jours', 'commune', 'communes', 'avis', 'commande livrée', 'commandes livrées',
           'établissement vérifié', 'établissements vérifiés', 'livraison', 'livraisons']


def constants():
    """Libellés venant des constantes, affichés avec le filtre |tr ou les filtres ost, payname, condname."""
    sys.path.insert(0, str(ROOT))
    import importlib
    C = importlib.import_module('bnb.constants')
    out = [n for _k, n, _s in C.SEGMENTS] + [s for _k, _n, s in C.SEGMENTS] + [n for _s, _k, n in C.MKNAV]
    out += [n for _k, n in C.CONDITIONS] + [n for _k, n in C.PAY_CHOICES] + [n for _k, n in C.ORDER_STATUS]
    out += [r for r in C.DREASONS] + [v[0] for v in C.VEH.values()] + PLURALS
    return [x for x in out if isinstance(x, str) and x]


def extract():
    ids = {k: 'bnb/constants.py' for k in constants()}
    for f in sorted(TPL.rglob('*.html')):
        s = f.read_text(encoding='utf-8')
        for m in T1.finditer(s):
            ids.setdefault(ast.literal_eval(m.group(1)), f.relative_to(ROOT).as_posix())
        for m in TB.finditer(s):
            ids.setdefault(block_msgid(m.group(1), m.group(2)), f.relative_to(ROOT).as_posix())
    for f in PY:
        s = f.read_text(encoding='utf-8')
        for m in PYCALL.finditer(s):
            ids.setdefault(''.join(ast.literal_eval(x) for x in re.findall(r'\'(?:[^\'\\]|\\.)*\'|"(?:[^"\\]|\\.)*"', m.group(1))),
                           f.relative_to(ROOT).as_posix())
    return ids


def po_escape(s):
    return s.replace('\\', '\\\\').replace('"', '\\"').replace('\n', '\\n')


def write_po(lang, ids, tr):
    name, plural = LANGS[lang]
    out = ['# Boutique nde Biso — ' + name + ' (produit par tools/i18n/build.py depuis tools/i18n/' + lang + '.json)', 'msgid ""', 'msgstr ""',
           '"Content-Type: text/plain; charset=UTF-8\\n"', f'"Language: {lang}\\n"', f'"Plural-Forms: {plural}\\n"', '']
    for k, src in ids.items():
        out += [f'#: {src}', f'msgid "{po_escape(k)}"', f'msgstr "{po_escape(tr.get(k, ""))}"', '']
    d = ROOT / 'bnb' / 'locale' / lang / 'LC_MESSAGES'
    d.mkdir(parents=True, exist_ok=True)
    (d / 'django.po').write_text('\n'.join(out), encoding='utf-8')
    return d


def write_mo(d, lang, ids, tr):
    """Fichier .mo (format GNU gettext), comme msgfmt."""
    plural = LANGS[lang][1]
    cat = {'': f'Content-Type: text/plain; charset=UTF-8\nLanguage: {lang}\nPlural-Forms: {plural}\n'}
    cat.update({k: v for k, v in tr.items() if k in ids and v})
    keys = sorted(cat)
    kb = [k.encode() for k in keys]
    vb = [cat[k].encode() for k in keys]
    n = len(keys)
    ko = 7 * 4
    vo = ko + n * 8
    start = vo + n * 8
    kdat, vdat, kt, vt = b'', b'', [], []
    for k in kb:
        kt.append((len(k), start + len(kdat)))
        kdat += k + b'\0'
    vstart = start + len(kdat)
    for v in vb:
        vt.append((len(v), vstart + len(vdat)))
        vdat += v + b'\0'
    data = struct.pack('<7I', 0x950412de, 0, n, ko, vo, 0, 0)
    data += b''.join(struct.pack('<2I', *x) for x in kt) + b''.join(struct.pack('<2I', *x) for x in vt) + kdat + vdat
    (d / 'django.mo').write_bytes(data)
    return len(cat) - 1


def main():
    ids = extract()
    missing_only = '--manque' in sys.argv
    for lang in LANGS:
        src = Path(__file__).with_name(f'{lang}.json')
        tr = json.loads(src.read_text(encoding='utf-8')) if src.exists() else {}
        miss = [k for k in ids if not tr.get(k)]
        if missing_only:
            print(f'--- {lang} : {len(miss)} texte(s) à traduire')
            for k in miss:
                print(json.dumps(k, ensure_ascii=False))
            continue
        d = write_po(lang, ids, tr)
        n = write_mo(d, lang, ids, tr)
        print(f'{lang} : {n} / {len(ids)} textes traduits')


if __name__ == '__main__':
    main()
