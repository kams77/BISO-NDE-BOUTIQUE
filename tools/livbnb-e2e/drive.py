"""Essai de bout en bout de LivBNB Tracker sur un émulateur Android (GitHub Actions).

Pilote l'écran LivBNB de l'application (WebView) par le protocole DevTools, vérifie côté serveur que la position
GPS arrive, et prend une capture d'écran à chaque étape (dossier e2e-shots). Usage : python drive.py <niveau d'API>.
"""
import json
import os
import re
import shlex
import subprocess
import sys
import time
import urllib.request

import websocket

API = int(sys.argv[1]) if len(sys.argv) > 1 else 35
PKG = 'cd.bisondeboutique.livbnb'
OUT = 'e2e-shots'
LOG = []
FAIL = []


def sh(cmd, timeout=60):
    try:
        r = subprocess.run(cmd, shell=True, capture_output=True, text=True, timeout=timeout)
        return (r.stdout or '').strip()
    except subprocess.TimeoutExpired:
        return ''


def adb(cmd, timeout=60):
    return sh('adb ' + cmd, timeout)


def note(msg):
    print('E2E', msg, flush=True)
    LOG.append(str(msg))


def check(ok, msg):
    note(('OK   ' if ok else 'ÉCHEC ') + msg)
    if not ok:
        FAIL.append(msg)


def shot(name):
    subprocess.run(f'adb exec-out screencap -p > {OUT}/{name}.png', shell=True, timeout=60)
    note(f'capture {name}')


def django(code):
    out = sh('python manage.py shell -c ' + shlex.quote(code), 120)
    return out.splitlines()[-1] if out else ''


def server(start):
    if start:
        subprocess.Popen('nohup python manage.py runserver 0.0.0.0:8000 --noreload >> server.log 2>&1 &', shell=True)
        for _ in range(30):
            try:
                urllib.request.urlopen('http://127.0.0.1:8000/api/ping/', timeout=3)
                return
            except Exception:
                time.sleep(1)
    else:
        sh("pkill -f 'manage.py runserver'")
        time.sleep(2)


class Page:
    """Onglet du WebView piloté par le protocole DevTools (débogage du WebView activé dans la version d'essai)."""

    def __init__(self):
        self.ws, self.n = None, 0

    def connect(self):
        pages = []
        for _ in range(90):
            socks = re.findall(r'@(webview_devtools_remote_\d+)', adb('shell cat /proc/net/unix'))
            if socks:
                adb(f'forward tcp:9222 localabstract:{socks[-1]}')
                try:
                    pages = [p for p in json.load(urllib.request.urlopen('http://127.0.0.1:9222/json', timeout=5)) if p.get('type') == 'page']
                except Exception:
                    pages = []
                if pages:
                    break
            time.sleep(2)
        if not pages:
            raise AssertionError('WebView introuvable par DevTools')
        self.ws = websocket.create_connection(pages[0]['webSocketDebuggerUrl'], timeout=30, suppress_origin=True)

    def js(self, expr):
        self.n += 1
        self.ws.send(json.dumps({'id': self.n, 'method': 'Runtime.evaluate',
                                 'params': {'expression': expr, 'returnByValue': True, 'awaitPromise': True}}))
        while True:
            m = json.loads(self.ws.recv())
            if m.get('id') == self.n:
                r = m.get('result', {})
                if 'exceptionDetails' in r:
                    raise RuntimeError(json.dumps(r['exceptionDetails'])[:300])
                return r.get('result', {}).get('value')

    def wait(self, expr, timeout=60):
        t = time.time()
        while time.time() - t < timeout:
            try:
                v = self.js(expr)
                if v:
                    return v
            except (RuntimeError, websocket.WebSocketException, OSError):
                try:
                    self.connect()
                except AssertionError:
                    pass
            time.sleep(1)
        raise AssertionError('attente dépassée : ' + expr)


def alive():
    return bool(adb(f'shell pidof {PKG}'))


def tracking_service():
    return 'LocationService' in adb(f'shell dumpsys activity services {PKG}')


def location(on):
    if API >= 30:
        adb(f'shell cmd location set-location-enabled {"true" if on else "false"}')
    else:
        s = '+' if on else '-'
        adb(f'shell settings put secure location_providers_allowed {s}gps')
        adb(f'shell settings put secure location_providers_allowed {s}network')


def main():
    os.makedirs(OUT, exist_ok=True)
    a = json.loads(django(open('tools/livbnb-e2e/prepare.py', encoding='utf-8').read()))
    note(f'livreur {a["name"]} ({a["id"]}), mission {a["order"]}')
    adb(f'shell am start -n {PKG}/.MainActivity')
    p = Page()
    p.connect()
    p.wait("!!document.querySelector('select[name=agent]')", 120)
    time.sleep(3)
    shot('01-connexion')
    info = p.js("JSON.stringify({v: LivBNBNative.version(), code: LivBNBNative.versionCode(), app: document.body.classList.contains('lvapp'),"
                " ver: (document.querySelector('[data-appver]')||{}).textContent})")
    note('application ' + str(info))
    check('"code":4' in (info or ''), 'pont LivBNBNative présent dans la version minifiée (R8)')

    p.js(f"var f=document.querySelector('.lvform');f.agent.value={json.dumps(a['id'])};f.code.value='2468';f.requestSubmit();1")
    p.wait("!!document.getElementById('lvbody')", 60)
    p.wait("!!document.querySelector('[data-mission][data-state=proposee]')", 40)
    time.sleep(5)
    shot('02-mission-proposee')

    check(bool(p.wait('LivBNBNative.isTracking()', 60)), 'service de position démarré par la page')
    note('état du GPS : ' + str(p.js('LivBNBNative.gpsState()')))
    got = ''
    for _ in range(45):
        got = django(f"from bnb.models import Agent;x=Agent.objects.get(pk={a['id']!r});print(x.lat, x.lng, x.acc, x.gps_at is not None)")
        if got.endswith('True'):
            break
        time.sleep(2)
    check(got.endswith('True'), 'position GPS reçue par le serveur BNB : ' + got)

    adb('shell cmd statusbar expand-notifications')
    time.sleep(3)
    shot('03-notifications')
    adb('shell cmd statusbar collapse')
    time.sleep(1)

    p.js("document.querySelector('button[value=accept]').click();1")
    p.wait("!!document.querySelector('[data-mission][data-state=acceptee]')", 40)
    time.sleep(5)
    shot('04-mission-acceptee')
    check(bool(p.js("!!document.querySelector('[data-nav][href^=\"geo:\"]')")), 'itinéraire en lien geo: (aucun lien vers un autre site)')
    check(not p.js("[...document.querySelectorAll('a[href^=\"http\"]')].some(x=>!x.href.startsWith(location.origin))"), 'aucun lien vers un autre site sur l’écran LivBNB')

    p.js("document.querySelector('[data-nav]').click();1")
    time.sleep(2)
    shot('05-itineraire')
    top = adb('shell dumpsys activity activities | grep -m1 -E "mResumedActivity|topResumedActivity"')
    note('au premier plan après « Itinéraire » : ' + top)
    adb(f'shell am start -n {PKG}/.MainActivity')
    time.sleep(2)

    # Android 8 à 10 : couper puis rallumer la localisation ne doit pas arrêter l'application
    location(False)
    time.sleep(4)
    location(True)
    time.sleep(4)
    check(alive() and tracking_service(), 'localisation coupée puis rallumée : application et suivi toujours actifs')

    adb('shell input keyevent 4')
    time.sleep(3)
    check(alive() and tracking_service(), 'touche Retour : LivBNB passe en arrière-plan, le suivi continue')
    shot('06-arriere-plan')
    adb(f'shell am start -n {PKG}/.MainActivity')
    time.sleep(3)

    # mise à jour proposée : APK déposé sur le serveur avec un numéro de version plus élevé
    out = sh('python manage.py bnb_livbnb_apk e2e/livbnb-final-non-signe.apk', 120)
    note('bnb_livbnb_apk : ' + out[-300:])
    check('3.0.0' in out and 'n° 4' in out, 'version lue dans l’APK par le serveur')
    django("import json;from django.core.files.storage import default_storage as s;d=json.load(s.open('telechargements/livbnb.json'));"
           "d['code']=99;d['name']='9.9.9';s.delete('telechargements/livbnb.json');from django.core.files.base import ContentFile;"
           "s.save('telechargements/livbnb.json',ContentFile(json.dumps(d).encode()));print('ok')")
    p.js('location.reload();1')
    time.sleep(2)
    p.wait("!!document.getElementById('lvbody')", 40)
    check(bool(p.wait("!document.getElementById('lvupd').hidden", 20)), 'bandeau « Nouvelle version » affiché')
    time.sleep(2)
    shot('07-mise-a-jour')
    p.js("document.querySelector('[data-update]').click();1")
    time.sleep(4)
    shot('08-autorisation-installation')
    adb('shell input keyevent 4')
    time.sleep(2)
    adb(f'shell am start -n {PKG}/.MainActivity')
    django("from django.core.files.storage import default_storage as s;s.delete('telechargements/livbnb.json');print('ok')")

    p.js('LivBNBNative.openSetup();1')
    time.sleep(3)
    shot('09-reglage-serveur')
    adb('shell input keyevent 4')
    time.sleep(2)

    server(False)
    p.js('location.reload();1')
    time.sleep(6)
    shot('10-serveur-injoignable')
    server(True)
    time.sleep(3)
    try:
        p.js("(document.querySelector('a[href*=livbnb]')||{click(){location.reload()}}).click();1")
    except Exception:
        p.connect()
    p.wait("!!document.getElementById('lvbody')", 60)
    time.sleep(3)
    shot('11-retour-du-reseau')

    p.js("location.href='/livbnb/?t=hist';1")
    time.sleep(4)
    shot('12-historique')
    check(alive(), 'application toujours en marche à la fin de l’essai')


if __name__ == '__main__':
    os.makedirs(OUT, exist_ok=True)
    try:
        main()
    except Exception as e:  # noqa: BLE001 - l'essai doit toujours rendre ses captures
        FAIL.append(f'{type(e).__name__}: {e}')
        note(f'ERREUR {type(e).__name__}: {e}')
        try:
            shot('99-erreur')
        except Exception:
            pass
    crash = adb('logcat -d -b crash')
    check(PKG not in crash, 'aucun plantage de LivBNB dans le journal Android')
    with open(f'{OUT}/crash.txt', 'w', encoding='utf-8') as f:
        f.write(crash)
    with open(f'{OUT}/logcat.txt', 'w', encoding='utf-8') as f:
        f.write(adb('logcat -d -t 600 *:W'))
    with open(f'{OUT}/rapport.txt', 'w', encoding='utf-8') as f:
        f.write(f'API {API}\n' + '\n'.join(LOG) + '\n')
    print('E2E RÉSULTAT', 'ÉCHEC' if FAIL else 'RÉUSSI', FAIL, flush=True)
    sys.exit(1 if FAIL else 0)
