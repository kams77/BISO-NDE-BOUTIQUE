"""Test dans un vrai navigateur (Chromium, Playwright) : la caisse continue sans connexion, puis envoie la vente.

Serveur de démonstration lancé avant (voir .github/workflows/tests-navigateur.yml) :
    python tools/tests-navigateur/caisse_hors_ligne.py http://127.0.0.1:8000
Sortie : code 0 si tout est bon, sinon le détail de l'étape en échec (et une capture d'écran dans echecs/)."""
import sys
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

BASE = (sys.argv[1] if len(sys.argv) > 1 else 'http://127.0.0.1:8000').rstrip('/')
OWNER, PW = '+243 81 555 0101', 'Kin2026!demo'
OUT = Path('echecs')


def main():
    with sync_playwright() as pw:
        b = pw.chromium.launch()
        ctx = b.new_context(viewport={'width': 1280, 'height': 900}, locale='fr-FR')
        page = ctx.new_page()
        page.set_default_timeout(20000)
        try:
            page.goto(f'{BASE}/connexion/?espace=boutique')
            page.fill('input[name=login]', OWNER)
            page.fill('input[name=password]', PW)
            page.locator('input[name=password]').press('Enter')
            page.wait_for_url('**/boutique/**')
            page.goto(f'{BASE}/boutique/caisse/')
            page.wait_for_selector('#pos')
            # coupure du réseau : la caisse passe en mode « sans connexion »
            ctx.set_offline(True)
            page.evaluate("window.dispatchEvent(new Event('offline'))")
            expect(page.locator('#offbar')).to_contain_text('Sans connexion')
            first = page.locator('form[data-off-add]').first
            name = first.get_attribute('data-name')
            first.locator('button').first.click()
            expect(page.locator('#ticket')).to_contain_text(name)
            page.locator('form[data-off-pay] button').click()
            expect(page.locator('#offbar')).to_contain_text('Vente enregistrée sur l’appareil')
            # retour du réseau : la vente part au serveur
            ctx.set_offline(False)
            page.evaluate("window.dispatchEvent(new Event('online'))")
            expect(page.locator('#offbar')).to_contain_text('envoyée', timeout=20000)
            print('OK : vente faite sans connexion, envoyée au retour du réseau.')
        except Exception:
            OUT.mkdir(exist_ok=True)
            page.screenshot(path=str(OUT / 'caisse-hors-ligne.png'), full_page=True)
            raise
        finally:
            b.close()


if __name__ == '__main__':
    main()
