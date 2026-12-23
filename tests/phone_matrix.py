"""Optional headless phone checks. Runs against an isolated sample queue with a token set.

What it proves, headless only:
- The installable files (manifest, touch icon, service worker, offline page) load without the token,
  and the review page and data do not.
- In WebKit at 320, 375 and 390 wide (568 to 896 tall, plus 320, 375 and 390 tall), a focused note sits
  clear of the bar and nothing scrolls sideways. Where the note is at rest is reported, not judged: the
  pictures are full width and the card scrolls under the bar.
- The same with simulated iPhone safe-area insets. Headless WebKit reports zero insets, so the check
  rewrites env(safe-area-inset-*) in the served CSS. This is a simulation, not an iPhone.
- The offline page appears when the network is gone. Checked in Chromium only.

It does not prove anything about a real iPhone, Tailscale or the glass blur.
"""
import json
import os
from pathlib import Path
import re
import socket
import subprocess
import sys
import tempfile
import time
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen
from playwright.sync_api import sync_playwright

APP = Path(__file__).resolve().parents[1]
TOKEN = 'phone-matrix-token-0123456789abcdef'
WIDTHS = (320, 375, 390)
SIZES = [(w, h) for w in WIDTHS for h in (568, 667, 740, 812, 844, 896)] + [(390, h) for h in (320, 375, 390)]
INSETS = {'none': {}, 'iphone': {'top': '47px', 'bottom': '34px', 'left': '0px', 'right': '0px'}}
ENV = re.compile(r'env\(\s*safe-area-inset-(top|bottom|left|right)\s*(?:,[^()]*(?:\([^()]*\))?[^()]*)?\)')


def status(url):
    try:
        with urlopen(Request(url), timeout=5) as r:
            return r.status
    except HTTPError as e:
        return e.code


def with_insets(text, insets):
    return ENV.sub(lambda m: insets.get(m[1], '0px'), text) if insets else text


def geometry(page):
    return page.evaluate('''() => {
        const note = document.querySelector('.review-controls .note'), bar = document.querySelector('#always-exits');
        const n = note.getBoundingClientRect(), b = bar.getBoundingClientRect();
        return {note_top: n.top, note_bottom: n.bottom, bar_top: b.top, inner_height: innerHeight,
                sideways: document.documentElement.scrollWidth > innerWidth};
    }''')


def placement(g):
    # The bar and the solid strip under it cover everything from the bar's top edge to the screen's bottom.
    if g['note_bottom'] <= g['bar_top'] + 0.5:
        return 'fits'
    if g['note_top'] >= g['bar_top'] - 0.5:
        return 'below'
    return 'cut'


def clear(g):
    return placement(g) != 'cut'


def run():
    out = {'status': 'FAIL', 'routes': {}, 'sizes': [], 'offline': None, 'engine': 'webkit',
           'unverified': ['iPhone hardware', 'Tailscale path', 'glass blur'],
           'safe_area': 'simulated by rewriting env(safe-area-inset-*) to 47px top and 34px bottom'}
    with tempfile.TemporaryDirectory(prefix='panel-matrix-') as temp:
        with socket.socket() as sock:
            sock.bind(('127.0.0.1', 0)); port = sock.getsockname()[1]
        env = dict(os.environ, PANEL_ROOT=str(Path(temp) / 'data'), PANEL_TOKEN=TOKEN)
        for key in ('MEDIA_ROOTS', 'PANEL_SECURE_COOKIE'):
            env.pop(key, None)
        proc = subprocess.Popen([sys.executable, 'server.py', '--port', str(port)], cwd=APP, env=env,
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        base = f'http://127.0.0.1:{port}'
        try:
            for _ in range(100):
                try:
                    urlopen(base + '/manifest.webmanifest', timeout=.5).close(); break
                except OSError:
                    time.sleep(.1)
            else:
                raise RuntimeError('Server did not start.')
            public = ['/manifest.webmanifest', '/apple-touch-icon.png', '/sw.js', '/pwa/offline.html', '/pwa/icon-192.png', '/login']
            private = ['/review.json', '/history.json', '/panel.js']
            out['routes'] = {p: status(base + p) for p in public + private + ['/']}
            routes_ok = all(out['routes'][p] == 200 for p in public) and all(out['routes'][p] == 401 for p in private)
            with urlopen(base + '/', timeout=5) as r:  # urllib follows the 303; it must land on the login page
                out['routes']['/ lands on'] = urlsplit(r.url).path
            routes_ok = routes_ok and out['routes']['/ lands on'] == '/login'
            errors = []
            with sync_playwright() as p:
                browser = p.webkit.launch()
                for inset_name, insets in INSETS.items():
                    for w, h in SIZES:
                        context = browser.new_context(viewport={'width': w, 'height': h}, device_scale_factor=2, has_touch=True, is_mobile=False)
                        page = context.new_page(); page.set_default_timeout(10000)
                        page.on('pageerror', lambda e: errors.append(str(e)))

                        if insets:
                            def rewrite(route, _request, insets=insets):
                                r = route.fetch(); route.fulfill(response=r, body=with_insets(r.text(), insets))
                            page.route(re.compile(r'.*/(review-presentation\.css|next|)$'), rewrite)
                        page.goto(base + '/login'); page.locator('input[type=password]').fill(TOKEN)
                        page.locator('form button').click(); page.wait_for_url(base + '/')
                        page.locator('[data-card]').wait_for(); page.wait_for_timeout(500)
                        for card in ('sample-1-poster', 'sample-2-page'):
                            if page.locator(f'[data-card="{card}"]').count() == 0:
                                page.locator('#always-exits [data-go="1"]').click(); page.locator(f'[data-card="{card}"]').wait_for()
                            page.evaluate('scrollTo(0, 0)'); page.wait_for_timeout(500)
                            rest = geometry(page)
                            page.locator('textarea[data-note]').focus()
                            try:
                                page.wait_for_function("() => { const n = document.querySelector('.review-controls .note').getBoundingClientRect(); return n.top >= 0 && n.bottom <= document.querySelector('#always-exits').getBoundingClientRect().top; }", timeout=2000)
                            except Exception:
                                pass  # measured and reported below
                            focused = geometry(page)
                            page.locator('textarea[data-note]').blur()
                            row = {'card': card, 'width': w, 'height': h, 'insets': inset_name, 'rest': rest, 'focused': focused, 'note_at_rest': placement(rest),
                                   'rest_clear': clear(rest), 'focused_clear': focused['note_bottom'] <= focused['bar_top'] + 0.5 and focused['note_top'] >= 0,
                                   'no_sideways': not rest['sideways']}
                            out['sizes'].append(row)
                        context.close()
                browser.close()
                # Offline page through the service worker, checked in Chromium only.
                browser = p.chromium.launch(); context = browser.new_context(viewport={'width': 390, 'height': 844})
                page = context.new_page()
                page.goto(base + '/login')
                page.evaluate("navigator.serviceWorker.register('/sw.js').then(()=>navigator.serviceWorker.ready)")
                page.wait_for_function("navigator.serviceWorker.controller !== null || true")
                page.wait_for_timeout(800)
                context.set_offline(True)
                try:
                    page.goto(base + '/next')
                    text = page.locator('h1').inner_text()
                except Exception as e:
                    text = f'error: {e}'
                out['offline'] = {'engine': 'chromium', 'heading': text, 'ok': text == "You're offline"}
                browser.close()
            sizes_ok = all(r['focused_clear'] and r['no_sideways'] for r in out['sizes'])
            out['page_errors'] = errors
            out['routes_ok'] = routes_ok; out['sizes_ok'] = sizes_ok
            out['status'] = 'PASS' if routes_ok and sizes_ok and out['offline']['ok'] and not errors else 'FAIL'
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill(); proc.wait()
    print(json.dumps(out, indent=1) if os.environ.get('PANEL_MATRIX_VERBOSE') else json.dumps(
        {k: v for k, v in out.items() if k != 'sizes'} | {'failing_sizes': [
            {k: r[k] for k in ('card', 'width', 'height', 'insets', 'rest_clear', 'focused_clear', 'no_sideways')}
            for r in out['sizes'] if not (r['focused_clear'] and r['no_sideways'])],
            'sizes_checked': len(out['sizes']),
            'note_fits_above_bar': [f"{r['card']} {r['width']}x{r['height']} {r['insets']}" for r in out['sizes'] if r['note_at_rest'] == 'fits'],
            'note_starts_under_bar': [f"{r['card']} {r['width']}x{r['height']} {r['insets']}" for r in out['sizes'] if r['note_at_rest'] == 'below']}))
    if os.environ.get('PANEL_MATRIX_OUT'):
        Path(os.environ['PANEL_MATRIX_OUT']).write_text(json.dumps(out, indent=1) + '\n')
    return out


if __name__ == '__main__':
    sys.exit(0 if run()['status'] == 'PASS' else 1)
