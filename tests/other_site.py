"""In a real browser: a page from another site must not read the cards or answer one.

Everything stays on this computer. A harmless page is served on [::1] under the name
other.localhost, on the same port number as the panel on 127.0.0.1. Then its server closes, so the
browser reaches the panel under that other name. A second page, on another port, tries it directly.
PANEL_APP=/path tests another copy. The test exits 1 if either page gets through.
"""
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.request import urlopen

from playwright.sync_api import sync_playwright

APP = Path(os.environ.get('PANEL_APP') or Path(__file__).resolve().parents[1])
TRY = """async base => {
  const out = {};
  try { const r = await fetch(base + '/review.json'); out.read = r.status; out.cards = (await r.json()).items?.length || 0;
        out.card = 0; const c = (await (await fetch(base + '/review.json')).json()).items?.[0];
        if (c) { const w = await fetch(base + '/verdict', {method: 'POST', headers: {'Content-Type': 'application/json'},
          body: JSON.stringify({id: c.id, verdict: c.options[0], note: '', shown_sha256: c.card_sha256})}); out.write = w.status; } }
  catch (e) { out.blocked = String(e).slice(0, 80); }
  try { const w = await fetch(base + '/verdict', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: '{}'}); out.bare_write = w.status; }
  catch (e) { out.bare_blocked = true; }
  return out;
}"""


class Other(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        raw = b'<!doctype html><title>Another site</title>'
        self.send_response(200); self.send_header('Content-Type', 'text/html')
        self.send_header('Content-Length', str(len(raw))); self.send_header('Connection', 'close'); self.end_headers()
        self.wfile.write(raw)


class Other6(ThreadingHTTPServer):
    address_family = socket.AF_INET6


def free_port():
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0))
        return s.getsockname()[1]


def main():
    port = free_port()
    with tempfile.TemporaryDirectory() as temp, sync_playwright() as pw:
        root = Path(temp).resolve() / 'data'
        env = {k: v for k, v in os.environ.items() if k not in ('PANEL_TOKEN', 'MEDIA_ROOTS', 'PANEL_SECURE_COOKIE')}
        panel = subprocess.Popen([sys.executable, 'server.py', '--port', str(port)], cwd=APP, env={**env, 'PANEL_ROOT': str(root)},
                                 stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL)
        same, direct = Other6(('::1', port), Other), ThreadingHTTPServer(('127.0.0.1', 0), Other)
        for s in (same, direct):
            threading.Thread(target=s.serve_forever, daemon=True).start()
        browser = pw.chromium.launch()
        try:
            for _ in range(80):
                try:
                    urlopen(f'http://127.0.0.1:{port}/review.json').close()
                    break
                except OSError:
                    time.sleep(.1)
            answers = lambda: len((root / 'verdicts.jsonl').read_text().splitlines()) if (root / 'verdicts.jsonl').exists() else 0

            page = browser.new_page(); page.goto(f'http://127.0.0.1:{direct.server_port}/')
            plain = page.evaluate(TRY, f'http://127.0.0.1:{port}'); plain['saved'] = answers()

            page = browser.new_page(); page.goto(f'http://other.localhost:{port}/')
            assert page.title() == 'Another site', page.title()  # the page really came from the other server
            same.shutdown(); same.server_close(); page.wait_for_timeout(500)
            renamed = page.evaluate(TRY, ''); renamed['saved'] = answers() - plain['saved']

            page = browser.new_page(); page.goto(f'http://127.0.0.1:{port}/')
            own = page.evaluate(TRY, ''); own['saved'] = answers() - plain['saved'] - renamed['saved']
            page.goto(f'http://localhost:{port}/'); own['localhost'] = page.evaluate("async () => (await fetch('/review.json')).status")
        finally:
            browser.close(); panel.terminate(); direct.shutdown()
        held = not any(x.get('cards') or x['saved'] for x in (plain, renamed)) and renamed.get('read') == 403
        works = own.get('read') == 200 and own.get('write') == 200 and own['saved'] == 1 and own['localhost'] == 200
        print(json.dumps({'status': 'PASS' if held and works else 'FAIL', 'page_on_another_port': plain,
                          'page_under_another_name': renamed, 'the_panel_itself': own, 'browser': 'chromium'}))
        return 0 if held and works else 1


if __name__ == '__main__':
    raise SystemExit(main())
