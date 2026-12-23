#!/usr/bin/env python3
"""Local review server. Python 3.9+, standard library only."""
import argparse
import contextlib
import fcntl
import hashlib
import hmac
import json
import mimetypes
import os
from pathlib import Path
import re
import secrets
import shlex
import shutil
import sys
import threading
import time
import webbrowser
from datetime import datetime, timezone
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, unquote, urlsplit

import card_insights
import card_templates
import panel_audio
import panel_home
import panel_verdict_log
from card_gate import assert_card

APP = Path(__file__).resolve().parent
ROOT = Path(os.environ.get('PANEL_ROOT', APP / 'data')).expanduser().resolve()
MEDIA_ROOTS = [Path(p).expanduser().resolve() for p in os.environ.get('MEDIA_ROOTS', str(ROOT / 'media')).split(os.pathsep)]
TOKEN = os.environ.get('PANEL_TOKEN', '')
HOME = os.environ.get('PANEL_HOME') == '1'  # installed as a plugin, see panel_home.py
RUN_KEY = secrets.token_urlsafe(24)
REPO = 'Morkeeth/review-panel'
LOCK = threading.RLock()
PAGES = {'/', '/next', '/history', '/setup', '/phone'}
# The cards that ship with the panel. Any other card means an agent, or a person, has published one.
SAMPLES = {p.stem for p in (APP / 'examples/queue').glob('*.json')} | {'garden-clips', 'garden-sign'}
LAB = {p.stem for p in (APP / 'examples/lab/queue').glob('*.json')}  # the practice cards
EXT = {'.png', '.jpg', '.jpeg', '.webp', '.gif', '.mp4', '.mov', '.m4v', '.webm'}


def encoded(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=False).encode()


def now():
    return datetime.now(timezone.utc).isoformat()


def media_path(value):
    if not isinstance(value, str):
        raise ValueError('Media must be a path string.')
    p = Path(value)
    if not p.is_absolute():
        p = ROOT / p
    p = p.resolve()
    if not any(p.is_relative_to(root) for root in MEDIA_ROOTS) or p.suffix.lower() not in EXT or not p.is_file():
        raise ValueError('Media must be a supported file inside MEDIA_ROOTS.')
    return p


def validate(card):
    assert_card(card)
    for m in card['media']:
        media_path(m)
    return card


def history():
    path = ROOT / 'verdicts.jsonl'
    if not path.exists():
        return []
    # Fail closed: damaged history must never reopen an answered identity.
    rows = [json.loads(line) for line in path.read_text().splitlines() if line.strip()]
    if any(not isinstance(row, dict) or not row.get('id') for row in rows):
        raise ValueError('Invalid verdict history; repair from a backup before continuing.')
    return rows


def source(card_id):
    if not re.fullmatch(r'[A-Za-z0-9-]{1,120}', str(card_id)):
        raise ValueError('Invalid card id.')
    p = ROOT / 'queue' / (card_id + '.json')
    if p.is_symlink() or not p.is_file() or p.stat().st_size > 250000:
        raise ValueError('Card unavailable.')
    card = validate(json.loads(p.read_text()))
    if card['id'] != card_id:
        raise ValueError('Card id does not match filename.')
    return card


def shown(card):
    identities = {m: hashlib.sha256(media_path(m).read_bytes()).hexdigest() for m in card['media']}
    if 'visual' not in card:
        return dict(card, card_sha256=hashlib.sha256(encoded([card, identities])).hexdigest()), identities
    # The answer is bound to the picture that was drawn, and the retained copy keeps that picture.
    drawing = card_templates.draw(card)
    return dict(card, drawing=drawing, card_sha256=hashlib.sha256(encoded([card, identities, drawing])).hexdigest()), identities


def cards(skipped=None):
    # One broken card file must not take the whole queue down; it is reported and left out.
    settled = {r['id'] for r in history() if r.get('verdict') != 'NOTE'}
    result = []
    for p in sorted((ROOT / 'queue').glob('*.json'), key=lambda p: (p.stem in SAMPLES, p.stem)):
        if p.stem in settled:
            continue
        try:
            card = shown(source(p.stem))[0]
        except (ValueError, OSError, KeyError, TypeError) as e:
            if skipped is not None:
                skipped.append({'id': p.stem, 'error': str(e)})
            continue
        notes = [r for r in history() if r['id'] == p.stem and r.get('verdict') == 'NOTE' and r.get('card_sha256') == card['card_sha256']]
        if notes:
            card['saved_note'] = notes[-1]['note']
        result.append(card)
    return result


def titled(rows):
    """Add the card title from the retained copy, so History can show words instead of an id."""
    out = []
    for row in rows:
        try:
            row = dict(row, title=json.loads((ROOT / row['snapshot'] / 'card.json').read_text())['title'])
        except (OSError, ValueError, KeyError, TypeError):
            pass  # History still lists the answer under its id.
        out.append(row)
    return out


def finish():
    """The last round of answers with their cards, for the page after the last card."""
    def card(row):
        try:
            return json.loads((ROOT / row['snapshot'] / 'card.json').read_text())
        except (OSError, ValueError, KeyError, TypeError):
            return {}
    answers = card_insights.last_round(history(), SAMPLES)
    if answers and answers[-1]['id'] not in LAB:  # after a real card, practice no longer counts
        answers = card_insights.last_round(history(), SAMPLES | LAB)
    if not answers or time.time() - card_insights.when(answers[-1]) > 12 * 3600:
        return {'answered': 0}  # an old round is history, not news
    return card_insights.summary([(row, card(row)) for row in answers])


def setup_info(port, here=True):
    """What the Set up pages need: commands that already carry the right folders for this computer."""
    if HOME:
        answers = [r['id'] for r in history() if r.get('verdict') != 'NOTE']
        ids = {p.stem for p in (ROOT / 'queue').glob('*.json')} | set(answers)
        got = panel_home.was_received(ROOT)
        info = {'home': True, 'agent_seen': bool(ids), 'connected': bool(got), 'read': bool(answers) and answers[-1] in got, 'practice': bool(answers) and answers[-1] in LAB, 'samples': [], 'root': str(ROOT), 'folder': '~/.review-panel' if ROOT == (Path.home() / '.review-panel').resolve() else str(ROOT), 'pid': os.getpid(), 'version': panel_home.VERSION,
                'commands': {a: f'{a} plugin marketplace add {REPO} && {a} plugin {verb} review-panel@review-panel'
                             for a, verb in (('claude', 'install'), ('codex', 'add'))},
                'serve': f'tailscale serve --bg {port}', 'phone_on': bool(TOKEN), 'here': here}
        # The password is shown only on the computer itself.
        return dict(info, password=TOKEN) if TOKEN and here else info
    env = []
    if ROOT != (APP / 'data').resolve():
        env.append('PANEL_ROOT=' + shlex.quote(str(ROOT)))
    if os.environ.get('MEDIA_ROOTS'):
        env.append('MEDIA_ROOTS=' + shlex.quote(os.pathsep.join(map(str, MEDIA_ROOTS))))
    prefix = ' '.join(env) + ' ' if env else ''
    tool = shlex.quote(str(APP / 'panel_mcp.py'))
    ids = {p.stem for p in (ROOT / 'queue').glob('*.json')} | {r['id'] for r in history()}
    return {'agent_seen': bool(ids - SAMPLES), 'samples': sorted(SAMPLES),
            'commands': {a: f'{prefix}python3 {tool} --install {a} --project .' for a in ('claude', 'codex')},
            'phone': '\n'.join([f'cd {shlex.quote(str(APP))} &&',
                                'export PANEL_TOKEN="$(python3 -c \'import secrets; print(secrets.token_urlsafe(32))\')" &&',
                                'echo "Password: $PANEL_TOKEN" &&', f'tailscale serve --bg {port} &&',
                                f'{prefix}PANEL_SECURE_COOKIE=1 python3 server.py --port {port}'])}


def snapshot(card, identities):
    folder = ROOT / 'snapshots' / card['card_sha256']
    folder.mkdir(parents=True, exist_ok=True)
    for i, m in enumerate(card['media']):
        target = folder / (str(i) + media_path(m).suffix.lower())
        raw = media_path(m).read_bytes()
        if hashlib.sha256(raw).hexdigest() != identities[m]:
            raise ValueError('Media changed while saving. Reload and review again.')
        immutable(target, raw)
    immutable(folder / 'card.json', encoded(card))
    immutable(folder / 'media.json', encoded(identities))
    return str(folder.relative_to(ROOT))


def immutable(path, raw):
    if path.exists():
        if path.read_bytes() != raw:
            raise ValueError('Retained version differs; save refused.')
        return
    with path.open('xb') as f:
        f.write(raw)
        f.flush()
        os.fsync(f.fileno())
    fd = os.open(path.parent, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


LOCAL_HOST = re.compile(r'(?:127\.0\.0\.1|localhost|\[::1\])(?::\d{1,5})?', re.I)


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def send(self, status, value, mime='application/json', extra=None):
        raw = encoded(value) if mime == 'application/json' else value
        self.send_response(status)
        for key, value in {'Content-Type': mime, 'Content-Length': str(len(raw)), 'Cache-Control': 'no-store',
                           'X-Content-Type-Options': 'nosniff', 'Referrer-Policy': 'no-referrer',
                           'Content-Security-Policy': "default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; img-src 'self' blob:; media-src 'self' blob:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'", **(extra or {})}.items():
            self.send_header(key, value)
        self.end_headers()
        self.wfile.write(raw)

    def here(self):
        """True only for a page opened on this computer itself, never for a request that a proxy passed on."""
        passed_on = any(k.lower().startswith(('x-forwarded', 'x-real-ip', 'forwarded', 'via', 'tailscale-')) for k in self.headers)
        return not passed_on and bool(LOCAL_HOST.fullmatch(self.headers.get('Host', '')))

    def wrong_address(self):
        """Without a token, answer only pages opened at this computer's own address."""
        if TOKEN or self.here():
            return False
        self.close_connection = True
        self.send(403, {'error': f'Open the panel at http://127.0.0.1:{self.server.server_port}. To use another address, set PANEL_TOKEN.'})
        return True

    def session(self):
        value = hmac.new(TOKEN.encode(), b'review-panel-session', hashlib.sha256).hexdigest()
        secure = '; Secure' if os.environ.get('PANEL_SECURE_COOKIE') == '1' or HOME and not self.here() else ''
        return {'Set-Cookie': f'panel={value}; HttpOnly; SameSite=Strict; Path=/{secure}'}

    def phone(self, on):
        """Turn phone access on or off. Only from this computer; the password is kept for the next start."""
        global TOKEN
        if not HOME or not self.here():
            return self.send(403, {'error': 'Change this on the computer that runs the panel.'})
        if os.environ.get('PANEL_TOKEN'):
            return self.send(409, {'error': 'PANEL_TOKEN is set for this panel. Change it there.'})
        with LOCK:
            if on and not TOKEN:
                password = secrets.token_urlsafe(18)
                panel_home.write(ROOT / 'phone.json', {'password': password})
                TOKEN = password
            elif not on:
                (ROOT / 'phone.json').unlink(missing_ok=True)
                TOKEN = ''
        return self.send(200, {'ok': True}, extra=self.session() if TOKEN else None)

    def authenticated(self):
        if not TOKEN:
            return True
        cookie = SimpleCookie()
        try:
            cookie.load(self.headers.get('Cookie', ''))
        except Exception:
            return False
        supplied = cookie['panel'].value if 'panel' in cookie else self.headers.get('Authorization', '').removeprefix('Bearer ')
        expected = hmac.new(TOKEN.encode(), b'review-panel-session', hashlib.sha256).hexdigest()
        return hmac.compare_digest(supplied, expected) or hmac.compare_digest(supplied, TOKEN)

    def body(self):
        n = int(self.headers.get('Content-Length', '0'))
        if not 0 < n <= 6000000 or self.headers.get_content_type() != 'application/json':
            raise ValueError('Expected a JSON object within the request limit.')
        value = json.loads(self.rfile.read(n))
        if not isinstance(value, dict):
            raise ValueError('Expected an object.')
        return value

    def do_GET(self):
        if self.wrong_address():
            return
        u = urlsplit(self.path)
        path = unquote(u.path)
        try:
            if path == '/alive' and HOME and self.here():  # shows an agent session that this is the real page
                return self.send(200, {'proof': panel_home.proof(RUN_KEY, parse_qs(u.query).get('n', [''])[0])})
            public = path in {'/login', '/manifest.webmanifest', '/sw.js', '/apple-touch-icon.png', '/favicon.ico'} or path.startswith('/pwa/')
            if not public and not self.authenticated():
                if path in PAGES:
                    return self.send(303, b'', 'text/plain', {'Location': '/login'})
                return self.send(401, {'error': 'Enter the access token.'})
            if path == '/login':
                return self.send(200, b'''<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover"><title>Review login</title><meta name="theme-color" content="#ffffff"><style>body{margin:0;color:#000;background:#fff;font:16px/1.5 -apple-system,BlinkMacSystemFont,system-ui,sans-serif}main{max-width:420px;margin:0 auto;padding:calc(96px + env(safe-area-inset-top)) 24px 24px}h1{font-size:20px;font-weight:500;letter-spacing:-.01em;margin:0 0 32px}label{display:block;font-size:13px;color:#575757}input[type=password]{display:block;width:100%;box-sizing:border-box;margin-top:4px;font-size:16px;min-height:48px;border:0;border-bottom:1px solid #dcdcdc;padding:8px 0;outline:0;border-radius:0;background:none}input[type=password]:focus{border-bottom-color:#000}form button{display:block;width:100%;margin-top:24px;min-height:48px;border:0;border-radius:8px;background:#0047ff;color:#fff;font-size:16px;font-weight:500;cursor:pointer}p[role=status]{margin:12px 0 0;font-size:13px;color:#c0182c}@media(prefers-color-scheme:dark){:root{color-scheme:dark}body{color:#fff;background:#0b0b0c}label{color:#a6a6ab}input[type=password]{color:#fff;border-bottom-color:#333336}input[type=password]:focus{border-bottom-color:#fff}p[role=status]{color:#ff6675}}</style><body><main><h1>Review</h1><form><label>Password <input type="password" autocomplete="current-password" required autocapitalize="off" autocorrect="off" spellcheck="false"></label><button>Unlock</button></form><p role="status"></p></main><script>document.querySelector('form').onsubmit=async e=>{e.preventDefault();const r=await fetch('/login',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({token:document.querySelector('input').value})});if(r.ok)location.href='/';else{let m='That password is not right.';try{const j=await r.json();if(j.error)m=j.error;}catch(_){}document.querySelector('p').textContent=m;}};</script></body></html>''', 'text/html')
            if path in {'/review.json', '/review-list.json'}:
                skipped = []
                return self.send(200, {'items': cards(skipped), 'skipped': skipped, 'scanned_at': time.time()})
            if path == '/history.json':
                return self.send(200, {'verdicts': titled(history()), 'voice': titled(panel_verdict_log.read_rows(ROOT / 'voice.jsonl'))})
            if path == '/setup.json':
                return self.send(200, setup_info(self.server.server_port, self.here()))
            if path == '/finish.json':
                return self.send(200, finish())
            if path == '/audio':
                cid = parse_qs(u.query).get('id', [''])[0]
                rows = panel_verdict_log.read_rows(ROOT / 'voice.jsonl')
                row = next((r for r in rows if r.get('chunk_id') == cid), None)
                if not row:
                    return self.send(404, {'error': 'Audio unavailable.'})
                p = Path(row['audio'])
                return self.send(200, p.read_bytes(), row['audio_type'])
            if path == '/media':
                value = parse_qs(u.query).get('p', [''])[0]
                allowed = set()
                for p in (ROOT / 'queue').glob('*.json'):
                    with contextlib.suppress(ValueError, OSError, KeyError, TypeError):  # a broken card hides only its own pictures
                        allowed.update(source(p.stem)['media'])
                if value not in allowed:
                    return self.send(404, {'error': 'Attachment unavailable.'})
                p = media_path(value)
                return self.file(p)
            names = {**{p: 'review-next.html' for p in PAGES}, '/manifest.webmanifest': 'pwa/manifest.webmanifest', '/sw.js': 'pwa/sw.js', '/apple-touch-icon.png': 'pwa/apple-touch-icon.png', '/favicon.ico': 'pwa/review-favicon.svg'}
            name = names.get(path)
            if name is None and path in {'/panel.js', '/mic-outbox.js', '/review-presentation.js', '/review-presentation.css'}:
                name = path[1:]
            if name is None and path in {'/fonts/' + p.name for p in (APP / 'fonts').glob('*.woff2')}:
                name = path[1:]
            if name is None and path == '/pwa/' + Path(path).name and Path(path).name in {p.name for p in (APP / 'pwa').iterdir()}:
                name = path[1:]
            if name:
                return self.file(APP / name)
            self.send(404, {'error': 'Not found.'})
        except (ValueError, OSError) as e:
            self.send(409, {'error': str(e)})

    def file(self, path):
        raw = path.read_bytes()
        mime = mimetypes.guess_type(path.name)[0] or 'application/octet-stream'
        match = re.fullmatch(r'bytes=(\d+)-(\d*)', self.headers.get('Range', ''))
        if match:
            start = int(match[1]); end = min(int(match[2]) if match[2] else len(raw)-1, len(raw)-1)
            if start > end:
                return self.send(416, b'', mime, {'Content-Range': f'bytes */{len(raw)}'})
            return self.send(206, raw[start:end+1], mime, {'Content-Range': f'bytes {start}-{end}/{len(raw)}', 'Accept-Ranges': 'bytes'})
        return self.send(200, raw, mime, {'Accept-Ranges': 'bytes'})

    def do_POST(self):
        if self.wrong_address():
            return
        try:
            # Same-origin JSON writes only; authentication also applies to voice.
            origin = self.headers.get('Origin')
            if origin and urlsplit(origin).netloc != self.headers.get('Host'):
                return self.send(403, {'error': 'Cross-origin write refused.'})
            if self.path == '/voice/activity':
                return self.send(200 if self.authenticated() else 401, {'ok': self.authenticated()})
            body = self.body()
            if self.path == '/login':
                if not TOKEN or not hmac.compare_digest(str(body.get('token', '')), TOKEN):
                    return self.send(403, {'error': 'That password is not right.'})
                return self.send(200, {'ok': True}, extra=self.session())
            if not self.authenticated():
                return self.send(401, {'error': 'Enter the access token.'})
            if self.path == '/phone':
                return self.phone(body.get('on') is True)
            if self.path not in {'/verdict', '/voice'}:
                return self.send(404, {'error': 'Not found.'})
            with LOCK, (ROOT / '.write.lock').open('a') as guard:
                fcntl.flock(guard, fcntl.LOCK_EX)
                cid = body.get('id') if self.path == '/verdict' else body.get('card')
                card, identities = shown(source(cid))
                if body.get('shown_sha256') != card['card_sha256']:
                    return self.send(409, {'error': 'Card or media changed. Reload and review again.'})
                retained = snapshot(card, identities)
                if self.path == '/voice':
                    store = panel_audio.CaptureStore(ROOT / 'voice.jsonl')
                    row = {'card': cid, 'text': '', 'ts': now()}
                    result = store.save(body, row)
                    if result.get('audio_durable') is not True:
                        raise ValueError('Audio was not retained.')
                    entry = store.preferred / body['chunk_id']
                    if not entry.exists():
                        entry = store.fallback / body['chunk_id']
                    manifest = json.loads((entry / 'manifest.json').read_text())
                    panel_verdict_log.append(ROOT / 'voice.jsonl', {'id': cid, 'card': cid, 'ts': now(), 'chunk_id': body['chunk_id'], 'request_id': body['chunk_id'], 'card_sha256': card['card_sha256'], 'audio': str(entry / manifest['audio_filename']), 'audio_type': body['audio_type'], 'snapshot': retained}, request_id=body['chunk_id'])
                    result.update(durable=True, feedback_status='durable')
                    return self.send(200, result)
                verdict = body.get('verdict')
                note = body.get('note', '')
                if verdict not in card['options'] + ['NOTE', 'UNCLEAR'] or not isinstance(note, str) or len(note) > 8000:
                    raise ValueError('Invalid answer or note.')
                settled = [r for r in history() if r['id'] == cid and r.get('verdict') != 'NOTE']
                if settled:
                    old = settled[-1]
                    if old['verdict'] == verdict and old['note'] == note and old['card_sha256'] == card['card_sha256']:
                        return self.send(200, {'ok': True, 'row': old})
                    return self.send(409, {'error': 'This card is answered. Publish a new identity for another decision.'})
                row = {'id': cid, 'verdict': verdict, 'note': note, 'ts': now(), 'card_sha256': card['card_sha256'], 'snapshot': retained}
                for key in ('clip_index', 't_seconds', 'elapsed_ms'):
                    if key in body:
                        row[key] = body[key]
                row = panel_verdict_log.append(ROOT / 'verdicts.jsonl', row)
                self.send(200, {'ok': True, 'row': row})
        except panel_audio.SaveError as e:
            self.send(e.status, e.response())
        except (ValueError, OSError, KeyError, TypeError) as e:
            self.send(409, {'error': str(e)})


def setup():
    panel_home.private(ROOT) if HOME else ROOT.mkdir(parents=True, exist_ok=True)
    queue = ROOT / 'queue'
    if HOME:  # an installed panel opens on your agent's own first card
        for folder in (queue, ROOT / 'media'):
            folder.mkdir(exist_ok=True)
    elif not queue.exists():
        shutil.copytree(APP / 'examples/queue', queue)
        shutil.copytree(APP / 'examples/media', ROOT / 'media', dirs_exist_ok=True)
    skipped = []
    ready = cards(skipped)
    for item in skipped:
        print(f"Skipped queue/{item['id']}.json: {item['error']}", flush=True)
    return ready


MIN_TOKEN = 24


def token_problem(host, token=None, secure_cookie=None):
    """Return why the server must not start, or None. The token itself is never echoed.

    A token, once set, protects the panel on every host, because the recommended phone path
    (Tailscale Serve or a reverse proxy) binds loopback and forwards outside traffic to it.
    """
    token = TOKEN if token is None else token
    secure_cookie = os.environ.get('PANEL_SECURE_COOKIE') == '1' if secure_cookie is None else secure_cookie
    if token and len(token) < MIN_TOKEN:
        return f'PANEL_TOKEN is {len(token)} characters. Use at least {MIN_TOKEN}.'
    if secure_cookie and not token:
        return f'PANEL_SECURE_COOKIE=1 is for phone access. Set PANEL_TOKEN to at least {MIN_TOKEN} characters.'
    if host not in {'127.0.0.1', 'localhost', '::1'} and not token:
        return f'Set PANEL_TOKEN to at least {MIN_TOKEN} characters before binding beyond localhost.'
    return None


def main():
    global TOKEN
    parser = argparse.ArgumentParser()
    parser.add_argument('--host', default='127.0.0.1')
    parser.add_argument('--port', type=int, help='Default: 8080, or the next free port up to 8089.')
    parser.add_argument('--no-open', action='store_true', help='Do not open the page in a browser.')
    args = parser.parse_args()
    if HOME and not TOKEN:
        TOKEN = str(panel_home.read(ROOT / 'phone.json').get('password') or '')
    problem = token_problem(args.host)
    if problem:
        parser.error(problem)
    setup()
    server = None
    ports = [args.port] if args.port is not None else list(range(8080, 8090))
    last = panel_home.read(ROOT / 'run.json').get('port') if HOME and args.port is None else None
    if isinstance(last, int) and 1024 <= last < 65536:
        ports = [last] + [p for p in ports if p != last]  # keep the address a phone already knows
    for port in ports:
        try:
            server = ThreadingHTTPServer((args.host, port), Handler)
            break
        except OSError as e:
            reason = e.strerror
    if server is None:
        parser.exit(1, f'Port {port} is not available ({reason}). Try: python3 server.py --port 8095\n')
    url = f'http://{args.host}:{server.server_port}'
    print(f'Review panel: {url}  (Control-C stops it)', flush=True)
    if HOME:
        panel_home.write(ROOT / 'run.json', {'port': server.server_port, 'pid': os.getpid(), 'version': panel_home.VERSION, 'key': RUN_KEY})
        threading.Thread(target=panel_home.stop_when_unused, args=(ROOT, server.shutdown), daemon=True).start()
    # Only for a person at a terminal, on this computer, without a password to type first.
    if sys.stdout.isatty() and not TOKEN and not args.no_open:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print('\nStopped. Your answers are saved.')


if __name__ == '__main__':
    main()
