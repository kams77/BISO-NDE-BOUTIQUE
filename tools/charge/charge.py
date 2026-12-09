"""Test de charge simple (sans dépendance) : N visiteurs simultanés parcourent le Market pendant D secondes.

    python tools/charge/charge.py http://127.0.0.1:8000 --visiteurs 30 --duree 60

Affiche le nombre de pages servies, les erreurs et les temps de réponse (médian, 95e centile, maximum). Code de sortie 1 si
plus de 1 % d'erreurs ou si le 95e centile dépasse --p95 millisecondes (1 500 par défaut)."""
import argparse
import random
import statistics
import threading
import time
import urllib.error
import urllib.request

PAGES = ['/', '/articles/', '/articles/?seg=quinc', '/articles/?q=robe', '/articles/?sort=asc&page=2', '/a/p01/', '/a/p02/', '/b/s1/',
         '/b/s3/', '/panier/', '/conditions/vente/', '/api/sante/']


def visitor(base, until, out, errors):
    op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor())
    while time.time() < until:
        url = base + random.choice(PAGES)
        t = time.perf_counter()
        try:
            with op.open(url, timeout=30) as r:
                r.read()
                ok = r.status < 500
        except urllib.error.HTTPError as e:
            ok = e.code < 500
        except Exception:
            ok = False
        out.append((time.perf_counter() - t) * 1000)
        if not ok:
            errors.append(url)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('base', nargs='?', default='http://127.0.0.1:8000')
    ap.add_argument('--visiteurs', type=int, default=30)
    ap.add_argument('--duree', type=int, default=60)
    ap.add_argument('--p95', type=float, default=1500)
    a = ap.parse_args()
    out, errors = [], []
    until = time.time() + a.duree
    th = [threading.Thread(target=visitor, args=(a.base.rstrip('/'), until, out, errors)) for _ in range(a.visiteurs)]
    for t in th:
        t.start()
    for t in th:
        t.join()
    if not out:
        raise SystemExit('Aucune réponse du serveur.')
    q = statistics.quantiles(out, n=100)
    rate = len(errors) / len(out) * 100
    print(f'{len(out)} pages en {a.duree} s ({len(out) / a.duree:.1f}/s) avec {a.visiteurs} visiteurs · erreurs {len(errors)} ({rate:.2f} %)')
    print(f'temps de réponse : médian {statistics.median(out):.0f} ms · 95e centile {q[94]:.0f} ms · maximum {max(out):.0f} ms')
    if rate > 1 or q[94] > a.p95:
        raise SystemExit(1)


if __name__ == '__main__':
    main()
