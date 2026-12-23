"""The installed tool: page on demand, one folder for every session, updates, phone access, stopping."""
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, HTTPServer

APP = Path(__file__).resolve().parents[1]
CARD = dict(id='name-tag', title='A name tag', project='Garden', created='2026-12-22', lane='signs',
            what='The new name tag shows the plant name and when to water it.', why='Visitors can water it without asking you first.',
            question='Should the garden use this tag?', options=['Use it', 'Change it'], media=[], evidence=['Invented example.'], recommendation='Use it')


class Session:
    """One agent session: the MCP server exactly as the plugin starts it."""
    def __init__(self, home, app=APP):
        env = {k: v for k, v in os.environ.items() if not k.startswith(('PANEL_', 'MEDIA_ROOTS'))}
        self.p = subprocess.Popen([sys.executable, str(app / 'panel_mcp.py'), '--home'], cwd=home, env={**env, 'HOME': str(home), 'PANEL_NO_BROWSER': '1'},
                                  stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        self.n = 0

    def call(self, method, params=None):
        self.n += 1
        self.p.stdin.write(json.dumps({'jsonrpc': '2.0', 'id': self.n, 'method': method, 'params': params or {}}) + '\n'); self.p.stdin.flush()
        return json.loads(self.p.stdout.readline())['result']

    def tool(self, name, **args):
        r = self.call('tools/call', {'name': name, 'arguments': args})
        assert not r['isError'], r
        return r['structuredContent']

    def close(self):
        self.p.stdin.close(); self.p.wait(timeout=10); self.p.stdout.close()


class HomeTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.home = Path(self.temp.name).resolve()
        self.root = self.home / '.review-panel'
        self.sessions = []

    def tearDown(self):
        for s in self.sessions:
            if s.p.poll() is None:
                s.close()
        try:
            os.kill(self.pid(), signal.SIGKILL)
        except (OSError, KeyError, TypeError):
            pass
        self.temp.cleanup()

    def session(self, app=APP):
        self.sessions.append(Session(self.home, app)); return self.sessions[-1]

    def request(self, path, body=None, host=None, **headers):
        port = json.loads((self.root / 'run.json').read_text())['port']
        c = HTTPConnection('127.0.0.1', port, timeout=5)
        headers = {'Host': host or f'127.0.0.1:{port}', **({'Content-Type': 'application/json'} if body is not None else {}), **headers}
        c.request('GET' if body is None else 'POST', path, None if body is None else json.dumps(body), headers)
        r = c.getresponse(); raw = r.read(); c.close()
        try:
            return r.status, json.loads(raw), r.headers
        except ValueError:
            return r.status, raw, r.headers

    def pid(self):
        token = json.loads((self.root / 'phone.json').read_text())['password'] if (self.root / 'phone.json').exists() else ''
        return self.request('/setup.json', Authorization='Bearer ' + token)[1]['pid']

    def test_first_card_starts_the_page_and_sessions_share_it(self):
        a, b = self.session(), self.session()
        self.assertFalse((self.root / 'run.json').exists())  # nothing runs until it is needed
        sent = a.tool('publish_card', card=CARD)
        self.assertRegex(sent['panel'], r'^http://127\.0\.0\.1:\d+$')
        items = self.request('/review.json')[1]['items']
        self.assertEqual([i['id'] for i in items], ['name-tag'])  # the person's own card, no samples
        self.assertTrue(all(t['annotations']['destructiveHint'] is False and t['annotations']['openWorldHint'] is False for t in a.call('tools/list')['tools']))
        first = self.pid()
        self.assertEqual(b.tool('open_panel')['panel'], sent['panel'])
        self.assertEqual(self.pid(), first)
        self.assertEqual(b.tool('wait_for_answer', id='name-tag', timeout_s=0)['status'], 'still_waiting')
        self.assertEqual(self.request('/verdict', dict(id='name-tag', verdict='Use it', note='Nice.', shown_sha256=sent['card_sha256']))[0], 200)
        self.assertEqual([self.request('/setup.json')[1][k] for k in ('connected', 'read')], [False, False])
        got = a.tool('wait_for_answer', id='name-tag', timeout_s=5, card_sha256=sent['card_sha256'])
        self.assertEqual((got['status'], got['verdict'], got['note']), ('answered', 'Use it', 'Nice.'))
        self.assertEqual([self.request('/setup.json')[1][k] for k in ('connected', 'read')], [True, True])

    def test_the_page_does_not_wait_for_an_agent_after_practice_cards(self):
        a = self.session()
        self.assertEqual(a.tool('open_lab')['added'], 8)
        card = self.request('/review.json')[1]['items'][0]
        self.request('/verdict', dict(id=card['id'], verdict=card['options'][0], note='', shown_sha256=card['card_sha256']))
        self.assertEqual([self.request('/setup.json')[1][k] for k in ('practice', 'read')], [True, False])
        sent = a.tool('publish_card', card=CARD)
        self.request('/verdict', dict(id='name-tag', verdict='Use it', note='', shown_sha256=sent['card_sha256']))
        self.assertEqual([self.request('/setup.json')[1][k] for k in ('practice', 'read')], [False, False])
        self.assertEqual(self.request('/finish.json')[1]['answered'], 1)  # the real card, without the practice one

    def test_an_update_replaces_the_page_and_keeps_answers_and_address(self):
        old = self.home / 'old'; shutil.copytree(APP, old, ignore=shutil.ignore_patterns('.git', 'data', '__pycache__'))
        code = (old / 'panel_home.py').read_text(); self.assertIn("VERSION = '", code)
        (old / 'panel_home.py').write_text(code.replace("VERSION = '", "VERSION = '0.0."))
        a = self.session(old); sent = a.tool('publish_card', card=CARD); first = self.pid()
        self.request('/verdict', dict(id='name-tag', verdict='Use it', note='', shown_sha256=sent['card_sha256']))
        b = self.session(); self.assertEqual(b.tool('open_panel')['panel'], sent['panel'])
        self.assertNotEqual(self.pid(), first)
        self.assertEqual(b.tool('wait_for_answer', id='name-tag', timeout_s=0)['verdict'], 'Use it')
        now = self.pid(); a.tool('open_panel')
        self.assertEqual(self.pid(), now)  # an older session does not put the old page back

    def test_a_stopped_page_comes_back_while_an_agent_waits(self):
        a = self.session(); sent = a.tool('publish_card', card=CARD); os.kill(self.pid(), signal.SIGTERM); time.sleep(.5)
        a.tool('wait_for_answer', id='name-tag', timeout_s=0)
        self.assertEqual(self.request('/review.json')[0], 200)
        self.assertEqual(a.tool('open_panel')['panel'], sent['panel'])

    def test_phone_access_needs_the_password_and_is_changed_only_here(self):
        a = self.session(); a.tool('publish_card', card=CARD); far = 'laptop.other.example'
        self.assertEqual(self.request('/review.json', host=far)[0], 403)
        self.assertEqual(self.request('/phone', {'on': True}, host=far, Origin='http://' + far)[0], 403)
        self.assertEqual(self.request('/phone', {'on': True}, Origin='http://other.example')[0], 403)
        status, _, headers = self.request('/phone', {'on': True})
        self.assertEqual(status, 200); self.assertNotIn('Secure', headers['Set-Cookie'])
        password = json.loads((self.root / 'phone.json').read_text())['password']
        self.assertGreaterEqual(len(password), 24); self.assertEqual((self.root / 'phone.json').stat().st_mode & 0o777, 0o600)
        key = {'Authorization': 'Bearer ' + password}
        self.assertEqual(self.request('/review.json')[0], 401)
        self.assertEqual(self.request('/review.json', host=far)[0], 401)
        self.assertEqual(self.request('/review.json', host=far, **key)[0], 200)
        self.assertIn('Secure', self.request('/login', {'token': password}, host=far)[2]['Set-Cookie'])
        self.assertNotIn('password', self.request('/setup.json', host=far, **key)[1])
        self.assertEqual(self.request('/phone', {'on': False}, host=far, **key)[0], 403)
        self.assertEqual(self.request('/phone', {'on': False})[0], 401)
        # The password survives a restart, and the agent does not need it.
        os.kill(self.pid(), signal.SIGTERM); time.sleep(.5); a.tool('open_panel')
        self.assertEqual(self.request('/review.json', host=far)[0], 401)
        self.assertEqual(self.request('/phone', {'on': False}, **key)[0], 200)
        self.assertEqual((self.request('/review.json')[0], self.request('/review.json', host=far)[0]), (200, 403))

    def test_a_request_that_a_proxy_passed_on_is_never_from_here(self):
        a = self.session(); a.tool('publish_card', card=CARD)
        for name in ('X-Forwarded-For', 'X-Forwarded-Host', 'Forwarded', 'Tailscale-User-Login'):
            self.assertEqual(self.request('/review.json', **{name: 'x'})[0], 403, name)
            self.assertEqual(self.request('/phone', {'on': True}, **{name: 'x'})[0], 403, name)
        self.request('/phone', {'on': True})
        key = {'Authorization': 'Bearer ' + json.loads((self.root / 'phone.json').read_text())['password']}
        self.assertIn('password', self.request('/setup.json', **key)[1])
        self.assertNotIn('password', self.request('/setup.json', **key, **{'X-Forwarded-For': '100.64.0.1'})[1])
        self.assertEqual(self.request('/phone', {'on': False}, **key, **{'X-Forwarded-For': '100.64.0.1'})[0], 403)

    def test_another_program_on_the_port_gets_no_password_and_is_not_trusted(self):
        a = self.session(); sent = a.tool('publish_card', card=CARD); self.request('/phone', {'on': True})
        password = json.loads((self.root / 'phone.json').read_text())['password']
        os.kill(self.pid(), signal.SIGTERM); time.sleep(.5); heard = []

        class Other(BaseHTTPRequestHandler):
            def do_GET(self):
                heard.append(self.path + str(self.headers)); self.send_response(200); self.end_headers(); self.wfile.write(b'{"proof": "x"}')

            def log_message(self, *args):
                pass
        other = HTTPServer(('127.0.0.1', int(sent['panel'].rsplit(':', 1)[1])), Other)
        threading.Thread(target=other.serve_forever, daemon=True).start()
        try:
            self.assertNotEqual(a.tool('open_panel')['panel'], sent['panel'])
        finally:
            other.shutdown(); other.server_close()
        self.assertTrue(heard); self.assertNotIn(password, ''.join(heard)); self.assertNotIn('Authorization', ''.join(heard))

    def test_a_rewrite_answer_counts_as_read_and_the_folder_is_private(self):
        a = self.session(); sent = a.tool('publish_card', card=CARD)
        self.assertEqual(self.request('/verdict', dict(id='name-tag', verdict='UNCLEAR', note='Which plant?', shown_sha256=sent['card_sha256']))[0], 200)
        self.assertEqual(a.tool('wait_for_answer', id='name-tag', timeout_s=2)['status'], 'unclear')
        self.assertTrue(self.request('/setup.json')[1]['read'])
        self.assertEqual(self.root.stat().st_mode & 0o777, 0o700)

    def test_the_page_stops_when_no_session_is_left_or_its_folder_is_gone(self):
        sys.path.insert(0, str(APP)); import panel_home
        root = self.home / 'x'; (root / 'sessions').mkdir(parents=True); mark = root / 'sessions/1'; mark.touch(); beats = []

        def stop():
            beats.append(time.monotonic())
        t = threading.Thread(target=panel_home.stop_when_unused, args=(root, stop, .05, 6), daemon=True); t.start()
        for i in range(12):
            time.sleep(.05); os.utime(mark, ns=(i, i + 1))
        self.assertEqual(beats, [])  # a live session keeps it open
        t.join(3); self.assertEqual(len(beats), 1); self.assertFalse(mark.exists())
        gone = self.home / 'y'; gone.mkdir(); t = threading.Thread(target=panel_home.stop_when_unused, args=(gone, stop, .05, 999), daemon=True); t.start()
        gone.rmdir(); t.join(3); self.assertEqual(len(beats), 2)

    def test_versions_and_names_match_in_every_manifest(self):
        sys.path.insert(0, str(APP)); import panel_home
        read = lambda p: json.loads((APP / p).read_text())
        for p in ('.claude-plugin/plugin.json', '.codex-plugin/plugin.json'):
            self.assertEqual((read(p)['name'], read(p)['version']), ('review-panel', panel_home.VERSION), p)
        for p in ('.claude-plugin/marketplace.json', '.agents/plugins/marketplace.json'):
            self.assertEqual((read(p)['name'], read(p)['plugins'][0]['name']), ('review-panel', 'review-panel'), p)


if __name__ == '__main__':
    unittest.main()
