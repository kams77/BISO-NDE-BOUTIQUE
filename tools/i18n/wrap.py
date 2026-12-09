"""Outil ponctuel : entoure les textes visibles d'un gabarit Django de {% translate %} / {% blocktranslate %}.

    python tools/i18n/wrap.py bnb/templates/bnb/market/home.html …

- texte pur → {% translate "…" %} ; texte avec des {{ variables }} → {% blocktranslate trimmed with v=… %}…{% endblocktranslate %}
- attributs placeholder, title, aria-label, alt (sans variable) → {% translate %}
- rien n'est touché dans <script>, <style>, les commentaires, ni les textes sans lettre (« · », « $ », nombres)."""
import re
import sys

TOK = re.compile(r'({%.*?%}|{{.*?}}|{#.*?#}|<!--.*?-->|<[^>]*>)', re.S)
ATTR = re.compile(r'(\s(?:placeholder|title|aria-label|alt)=")([^"{}<>]*[A-Za-zÀ-ÿ][^"{}<>]*)(")')
LETTER = re.compile(r'[A-Za-zÀ-ÿ]{2,}')


def q(s):
    return '"' + s.replace('\\', '\\\\').replace('"', '\\"') + '"'


def varname(expr, used):
    base = re.sub(r'\|.*', '', expr).strip().split('.')[-1]
    base = re.sub(r'\W', '_', base) or 'v'
    if base[0].isdigit():
        base = 'v' + base
    n, i = base, 2
    while n in used and used[n] != expr:
        n, i = f'{base}{i}', i + 1
    used[n] = expr
    return n


def wrap_run(run):
    """run : liste de (genre, texte) avec genre 'txt' ou 'var'. Renvoie le texte transformé."""
    text = ''.join(t for k, t in run)
    if not LETTER.search(''.join(t for k, t in run if k == 'txt')):
        return text
    lead = re.match(r'\s*', text).group(0)
    trail = re.search(r'\s*$', text).group(0)
    # on retire les espaces de bord des morceaux extrêmes
    if all(k == 'txt' for k, _ in run):
        core = text.strip()
        if '%' in core or '{' in core:
            return text
        return lead + '{% translate ' + q(core) + ' %}' + trail
    used, parts = {}, []
    for k, t in run:
        if k == 'var':
            expr = t[2:-2].strip()
            parts.append('{{ ' + varname(expr, used) + ' }}')
        else:
            parts.append(t)
    body = ''.join(parts).strip()
    if '%' in body:
        return text
    withs = ' '.join(f'{n}={e}' for n, e in used.items())
    return lead + '{% blocktranslate trimmed with ' + withs + ' %}' + body + '{% endblocktranslate %}' + trail


def transform(src):
    out, run = [], []
    skip = None

    def flush():
        if run:
            out.append(wrap_run(run) if not skip else ''.join(t for _, t in run))
            run.clear()
    for tok in TOK.split(src):
        if not tok:
            continue
        if tok.startswith('{{') and not skip:
            run.append(('var', tok))
            continue
        if tok.startswith(('{%', '{#', '<!--', '<')):
            flush()
            low = tok.lower()
            if low.startswith('<script') or low.startswith('<style'):
                skip = 'script' if low.startswith('<script') else 'style'
            elif skip and low.startswith('</' + skip):
                skip = None
            if tok.startswith('<') and not tok.startswith('<!--') and not skip:
                tok = ATTR.sub(lambda m: m.group(1) + '{% translate ' + q(m.group(2).strip()).replace('"', "'", 1)[:-1] + "' %}" + m.group(3)
                               if "'" not in m.group(2) else m.group(0), tok)
            out.append(tok)
            continue
        run.append(('txt', tok))
    flush()
    res = ''.join(out)
    # {% load i18n %}
    if '{% load' in res:
        res = re.sub(r'{% load ([^%]*?)%}', lambda m: m.group(0) if 'i18n' in m.group(1) else '{% load ' + m.group(1).strip() + ' i18n %}', res, count=1)
    else:
        m = re.match(r'({% extends [^%]*%})', res)
        res = (m.group(1) + '{% load i18n %}' + res[m.end():]) if m else '{% load i18n %}' + res
    return res


if __name__ == '__main__':
    for f in sys.argv[1:]:
        s = open(f, encoding='utf-8').read()
        if '{% translate' in s or '{% blocktranslate' in s:
            print('déjà traduit :', f)
            continue
        open(f, 'w', encoding='utf-8').write(transform(s))
        print('ok', f)
