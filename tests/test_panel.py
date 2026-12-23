"""Exercise the actual server, storage and publisher on isolated real demo files."""
import base64
import copy
import http.client
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import uuid
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import server
from panel_card_publish import publish
from http.server import ThreadingHTTPServer
import threading
from urllib.request import Request, urlopen
from urllib.error import HTTPError


class PanelTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        server.ROOT = Path(self.temp.name).resolve()
        server.MEDIA_ROOTS = [server.ROOT / 'media']
        server.TOKEN = 'test-access-secret-of-sufficient-length'
        server.setup()
        self.http = ThreadingHTTPServer(('127.0.0.1', 0), server.Handler)
        self.thread = threading.Thread(target=self.http.serve_forever, daemon=True)
        self.thread.start()
        self.base = 'http://127.0.0.1:' + str(self.http.server_port)

    def tearDown(self):
        self.http.shutdown(); self.http.server_close(); self.temp.cleanup()

    def request(self, path, body=None, auth=True):
        headers = {'Authorization': 'Bearer ' + server.TOKEN} if auth else {}
        data = None
        if body is not None:
            headers['Content-Type'] = 'application/json'; data = json.dumps(body).encode()
        try:
            with urlopen(Request(self.base + path, data=data, headers=headers)) as r:
                return r.status, json.loads(r.read())
        except HTTPError as e:
            return e.code, json.loads(e.read())

    def card(self):
        return self.request('/review.json')[1]['items'][0]

    def answer(self, card, **extra):
        return dict(id=card['id'], verdict=card['options'][0], note='Keep this welcome.', shown_sha256=card['card_sha256'], **extra)

    def test_broken_card_is_skipped_not_fatal(self):
        (server.ROOT / 'queue/broken-card.json').write_text('{"id": "broken-card"}')
        status, body = self.request('/review.json')
        self.assertEqual(status, 200)
        self.assertEqual(len(body["items"]), 3)
        self.assertEqual([s['id'] for s in body['skipped']], ['broken-card'])
        with urlopen(Request(self.base + '/media?p=media/sun.png', headers={'Authorization': 'Bearer ' + server.TOKEN})) as r:
            self.assertEqual(r.status, 200)  # the other cards keep their pictures

    def test_auth_and_media_boundary(self):
        for path in ['/review.json', '/history.json', '/media?p=media/sun.png', '/audio?id=unknown']:
            self.assertEqual(self.request(path, auth=False)[0], 401)
        with self.assertRaises(ValueError):
            server.media_path('../server.py')
        with self.assertRaises(ValueError):
            server.media_path('/etc/passwd')
        (server.ROOT / 'media/escape.png').symlink_to('/etc/passwd')
        with self.assertRaises(ValueError):
            server.media_path('media/escape.png')

    def test_login_cookie_and_cross_origin(self):
        from http.cookiejar import CookieJar
        from urllib.request import build_opener, HTTPCookieProcessor
        opener = build_opener(HTTPCookieProcessor(CookieJar()))
        req = Request(self.base + '/login', data=json.dumps({'token': server.TOKEN}).encode(), headers={'Content-Type': 'application/json'})
        with opener.open(req) as response:
            self.assertIn('HttpOnly', response.headers['Set-Cookie'])
            self.assertIn('SameSite=Strict', response.headers['Set-Cookie'])
        with opener.open(self.base + '/review.json') as response:
            self.assertTrue(json.loads(response.read())['items'])
        card = self.card()
        req = Request(self.base + '/verdict', data=json.dumps(self.answer(card)).encode(), headers={'Content-Type': 'application/json', 'Origin': 'https://other.example', 'Authorization': 'Bearer ' + server.TOKEN})
        with self.assertRaises(HTTPError) as result:
            urlopen(req)
        self.assertEqual(result.exception.code, 403)

    def at(self, host, path='/review.json', body=None, **headers):
        """One request with a chosen Host header; None sends no Host at all."""
        c = http.client.HTTPConnection('127.0.0.1', self.http.server_port, timeout=5)
        c.putrequest('POST' if body is not None else 'GET', path, skip_host=True)
        raw = json.dumps(body).encode() if body is not None else b''
        if host is not None:
            c.putheader('Host', host)
        for k, v in ({'Content-Type': 'application/json', 'Content-Length': str(len(raw))} if raw else {}).items():
            c.putheader(k, v)
        for k, v in headers.items():
            c.putheader(k, v)
        c.endheaders(raw or None); r = c.getresponse(); value = r.read(); c.close()
        return r.status, value

    def test_without_a_token_only_this_computers_address_is_answered(self):
        server.TOKEN = ''
        port = self.http.server_port
        for host in (f'127.0.0.1:{port}', '127.0.0.1', f'localhost:{port}', f'LOCALHOST:{port}', f'[::1]:{port}'):
            self.assertEqual(self.at(host)[0], 200, host)
        body = self.answer(json.loads(self.at('localhost')[1])['items'][0])
        for host in (f'other.example:{port}', f'other.localhost:{port}', f'127.0.0.1.other.example:{port}', f'x@127.0.0.1:{port}', '0.0.0.0', '', None):
            for path in ('/', '/review.json', '/history.json', '/media?p=x', '/audio?id=x', '/panel.js'):
                self.assertEqual(self.at(host, path)[0], 403, (host, path))
            for path in ('/verdict', '/voice', '/voice/activity', '/login'):
                self.assertEqual(self.at(host, path, body, Origin=f'http://{host}')[0], 403, (host, path))
        self.assertFalse((server.ROOT / 'verdicts.jsonl').exists())
        self.assertEqual(self.at(f'localhost:{port}', '/verdict', body, Origin=f'http://localhost:{port}')[0], 200)

    def test_with_a_token_another_address_works_after_login_only(self):
        host = 'panel.other.example'
        self.assertEqual(self.at(host)[0], 401)
        self.assertEqual(self.at(host, '/login')[0], 200)
        key = {'Authorization': 'Bearer ' + server.TOKEN}
        status, raw = self.at(host, **key)
        self.assertEqual(status, 200)
        body = self.answer(json.loads(raw)['items'][0])
        self.assertEqual(self.at(host, '/verdict', body, Origin='https://' + host)[0], 401)
        self.assertEqual(self.at(host, '/verdict', body, Origin='https://' + host, **key)[0], 200)

    def test_append_retry_snapshot_and_conflict(self):
        card = self.card(); body = self.answer(card)
        body['verdict'] = 'NOTE'
        self.assertEqual(self.request('/verdict', body)[0], 200)
        prefix = (server.ROOT / 'verdicts.jsonl').read_bytes()
        self.assertEqual(self.card()['saved_note'], body['note'])
        body['verdict'] = card['options'][0]
        status, result = self.request('/verdict', body)
        self.assertEqual(status, 200)
        path = server.ROOT / result['row']['snapshot']
        self.assertTrue((path / 'card.json').is_file())
        self.assertEqual((path / '0.png').read_bytes(), server.media_path(card['media'][0]).read_bytes())
        saved = (server.ROOT / 'verdicts.jsonl').read_bytes()
        self.assertTrue(saved.startswith(prefix))
        self.assertEqual(self.request('/verdict', body)[0], 200)
        self.assertEqual((server.ROOT / 'verdicts.jsonl').read_bytes(), saved)
        body['note'] = 'Conflicting retry'
        self.assertEqual(self.request('/verdict', body)[0], 409)

    def test_changed_media_refuses_answer(self):
        card = self.card()
        p = server.media_path(card['media'][0]); p.write_bytes(p.read_bytes() + b'changed')
        self.assertEqual(self.request('/verdict', self.answer(card))[0], 409)
        self.assertEqual(server.history(), [])

    def test_changed_card_refuses_answer(self):
        card = self.card(); p = server.ROOT / 'queue' / (card['id'] + '.json')
        value = json.loads(p.read_text()); value['title'] = 'Updated welcome'; p.write_text(json.dumps(value))
        self.assertEqual(self.request('/verdict', self.answer(card))[0], 409)

    def test_publisher_preserves_identities(self):
        card = server.source(self.card()['id']); p = server.ROOT / 'proposal.json'
        p.write_text(json.dumps(card))
        with self.assertRaises(ValueError): publish(p, True)
        card['id'] = 'fresh-welcome'; p.write_text(json.dumps(card))
        with self.assertRaises(ValueError): publish(p, True)
        card['what'] = 'New visitors now follow the arrows to the seed exchange without asking a volunteer.'
        p.write_text(json.dumps(card)); self.assertEqual(publish(p, True)['status'], 'GREEN')
        with self.assertRaises(ValueError): publish(p, True)

    def test_broken_card_does_not_block_publishing(self):
        (server.ROOT / 'queue/broken-card.json').write_text('{"id": "broken-card"}')
        card = server.source(self.card()['id']); p = server.ROOT / 'proposal.json'
        card['id'] = 'fresh-welcome'
        card['what'] = 'New visitors now follow the arrows to the seed exchange without asking a volunteer.'
        p.write_text(json.dumps(card)); self.assertEqual(publish(p, True)['status'], 'GREEN')
        card['id'] = 'broken-card'; card['what'] = 'A second fresh result that reuses the broken file identity.'
        p.write_text(json.dumps(card))
        with self.assertRaises(ValueError): publish(p, True)

    def test_audio_original_and_retry(self):
        card = self.card(); cid = str(uuid.uuid4())
        # A real bundled clip provides reproducible binary input for durable storage.
        raw = server.media_path(card['media'][1]).read_bytes()[:1024]
        body = dict(card=card['id'], shown_sha256=card['card_sha256'], chunk_id=cid,
                    audio_base64=base64.b64encode(raw).decode(), audio_type='audio/webm',
                    segment_started_at='2026-11-15T10:00:00+00:00', segment_ended_at='2026-11-15T10:00:01+00:00')
        status, result = self.request('/voice', body)
        self.assertEqual(status, 200, result); self.assertTrue(result['audio_durable']); self.assertTrue(result['durable'])
        path = server.ROOT / 'voice.jsonl'; before = path.read_bytes()
        self.assertEqual(self.request('/voice', body)[0], 200)
        self.assertEqual(path.read_bytes(), before)
        row = json.loads(before)
        self.assertEqual(Path(row['audio']).read_bytes(), raw)
        body['audio_base64'] = base64.b64encode(b'different original').decode()
        self.assertEqual(self.request('/voice', body)[0], 409)


class TokenGuardTest(unittest.TestCase):
    """The phone path binds loopback behind Tailscale or a proxy, so a set token is checked on every host."""

    def test_rules(self):
        good = 'x' * 24
        self.assertIsNone(server.token_problem('127.0.0.1', '', False))
        self.assertIsNone(server.token_problem('127.0.0.1', good, True))
        self.assertIsNone(server.token_problem('0.0.0.0', good, False))
        self.assertIn('23 characters', server.token_problem('127.0.0.1', 'x' * 23, False))
        self.assertIn('at least 24', server.token_problem('127.0.0.1', '', True))
        self.assertIn('beyond localhost', server.token_problem('0.0.0.0', '', False))
        self.assertNotIn('short-secret', server.token_problem('127.0.0.1', 'short-secret', False))

    def start(self, **env):
        import socket
        with socket.socket() as sock:
            sock.bind(('127.0.0.1', 0)); port = sock.getsockname()[1]
        with tempfile.TemporaryDirectory() as temp:
            clean = {k: v for k, v in os.environ.items() if k not in ('PANEL_TOKEN', 'PANEL_SECURE_COOKIE', 'MEDIA_ROOTS')}
            clean.update(PANEL_ROOT=str(Path(temp) / 'data'), **env)
            result = subprocess.run([sys.executable, 'server.py', '--port', str(port)], cwd=server.APP, env=clean,
                                    capture_output=True, text=True, timeout=10)
            with socket.socket() as sock:
                sock.bind(('127.0.0.1', port))  # still free: the server never bound it
            self.assertFalse((Path(temp) / 'data').exists(), 'refused before touching the panel folder')
        return result

    def test_short_token_on_loopback_refuses_to_start(self):
        result = self.start(PANEL_TOKEN='short-secret')
        self.assertEqual(result.returncode, 2)
        self.assertIn('Use at least 24', result.stderr)
        self.assertNotIn('short-secret', result.stderr + result.stdout)

    def test_secure_cookie_without_token_refuses_to_start(self):
        result = self.start(PANEL_SECURE_COOKIE='1')
        self.assertEqual(result.returncode, 2)
        self.assertIn('PANEL_SECURE_COOKIE=1', result.stderr)


if __name__ == '__main__': unittest.main()
