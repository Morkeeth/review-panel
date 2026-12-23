"""The MCP server and its installer, against isolated panel data and a throwaway HOME."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from http.server import ThreadingHTTPServer
from urllib.error import HTTPError
from urllib.request import Request, urlopen

APP = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP))
import card_insights  # noqa: E402
import card_templates  # noqa: E402
import panel_mcp  # noqa: E402
import panel_verdict_log  # noqa: E402
import server  # noqa: E402


def invented_card(card_id='apple-tree-label'):
    return {
        'id': card_id, 'title': 'Apple tree label', 'project': 'Garden', 'created': '2026-12-03',
        'lane': 'signs',
        'what': 'The new label names the apple variety and the month the fruit is ready to pick.',
        'why': 'Visitors can tell which tree to pick from without asking.',
        'question': 'Should the orchard use this label?',
        'options': ['Use label', 'Keep old'], 'media': ['media/sun.png'],
        'evidence': ['Invented example card for tests.'], 'recommendation': 'Use label',
    }


class Isolated(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.saved = server.ROOT, server.MEDIA_ROOTS, server.TOKEN
        server.ROOT = Path(self.temp.name).resolve() / 'panel'
        server.MEDIA_ROOTS = [server.ROOT / 'media']
        server.TOKEN = 'test-access-secret-of-sufficient-length'
        server.setup()

    def tearDown(self):
        server.ROOT, server.MEDIA_ROOTS, server.TOKEN = self.saved
        self.temp.cleanup()


class LabTest(Isolated):
    def test_lab_adds_eight_cards_once(self):
        saved, panel_mcp.show = panel_mcp.show, lambda always=False: {'panel': 'http://127.0.0.1:1'}
        try:
            self.assertEqual(panel_mcp.open_lab()['added'], 8)
            self.assertEqual(panel_mcp.open_lab()['added'], 0)
        finally:
            panel_mcp.show = saved
        skipped = []
        lab = [c for c in server.cards(skipped) if c['id'].startswith('lab-')]
        self.assertEqual((len(lab), skipped), (8, []))
        self.assertEqual(sorted(c['visual']['template'] for c in lab), sorted(card_templates.TEMPLATES))  # eight cards, eight kinds
        for card in lab:
            self.assertIn(card_insights.suggested(card), card['options'], card['id'])
        for card in lab:
            for item in card['media']:
                self.assertTrue(server.media_path(item).is_file(), item)


class ToolsTest(Isolated):
    def setUp(self):
        super().setUp()
        self.http = ThreadingHTTPServer(('127.0.0.1', 0), server.Handler)
        threading.Thread(target=self.http.serve_forever, daemon=True).start()
        self.base = 'http://127.0.0.1:' + str(self.http.server_port)

    def tearDown(self):
        self.http.shutdown(); self.http.server_close()
        super().tearDown()

    def answer(self, card_id, verdict, sha, note='Make the month bigger.'):
        body = json.dumps({'id': card_id, 'verdict': verdict, 'note': note, 'shown_sha256': sha}).encode()
        req = Request(self.base + '/verdict', data=body, headers={'Content-Type': 'application/json', 'Authorization': 'Bearer ' + server.TOKEN})
        try:
            with urlopen(req) as r:
                return r.status
        except HTTPError as e:
            return e.code

    def test_publish_refuses_reused_id(self):
        first = panel_mcp.publish_card(invented_card())
        self.assertEqual(first['status'], 'published')
        self.assertEqual(first['card_sha256'], server.shown(server.source('apple-tree-label'))[0]['card_sha256'])
        again = invented_card()
        again['what'] = 'A different result so only the identity repeats in this second card.'
        with self.assertRaisesRegex(panel_mcp.ToolError, 'Identity already exists'):
            panel_mcp.publish_card(again)
        seeded = server.source('sample-1-poster')
        seeded['what'] = 'Another fresh result that reuses only the seeded sample identity.'
        with self.assertRaises(panel_mcp.ToolError):
            panel_mcp.publish_card(seeded)

    def test_publish_refuses_media_outside_roots(self):
        outside = Path(self.temp.name) / 'outside.png'
        shutil.copy(APP / 'examples/media/sun.png', outside)
        card = invented_card('outside-media')
        card['media'] = [str(outside)]
        with self.assertRaisesRegex(panel_mcp.ToolError, 'MEDIA_ROOTS'):
            panel_mcp.publish_card(card)
        card['media'] = ['../outside.png']
        with self.assertRaisesRegex(panel_mcp.ToolError, 'MEDIA_ROOTS'):
            panel_mcp.publish_card(card)
        self.assertFalse((server.ROOT / 'queue/outside-media.json').exists())
        self.assertEqual([p.name for p in server.ROOT.glob('.mcp-card-*')], [])

    def test_wait_ignores_note_and_returns_bound_verdict(self):
        sha = panel_mcp.publish_card(invented_card())['card_sha256']
        started = time.monotonic()
        self.assertEqual(panel_mcp.wait_for_answer('apple-tree-label', 0.3)['status'], 'still_waiting')
        self.assertGreaterEqual(time.monotonic() - started, 0.3)
        self.assertEqual(self.answer('apple-tree-label', 'NOTE', sha, 'First thought only.'), 200)
        waiting = panel_mcp.wait_for_answer('apple-tree-label', 0.3, sha)
        self.assertEqual(waiting['status'], 'still_waiting')
        self.assertNotIn('verdict', waiting)
        self.assertEqual(waiting['notes'], ['First thought only.'])
        threading.Timer(0.4, self.answer, ('apple-tree-label', 'Use label', sha)).start()
        result = panel_mcp.wait_for_answer('apple-tree-label', 10, sha)
        self.assertEqual(result['status'], 'answered')
        self.assertEqual((result['verdict'], result['note'], result['card_sha256']), ('Use label', 'Make the month bigger.', sha))
        self.assertTrue((server.ROOT / result['snapshot'] / 'card.json').is_file())

    def test_wait_reports_other_version_and_unclear(self):
        sha = panel_mcp.publish_card(invented_card())['card_sha256']
        self.assertEqual(self.answer('apple-tree-label', 'Use label', sha), 200)
        other = panel_mcp.wait_for_answer('apple-tree-label', 0, 'f' * 64)
        self.assertEqual(other['status'], 'version_mismatch')
        card = invented_card('pear-tree-label')
        card['what'] = 'The pear label now shows the variety and the week the fruit softens.'
        sha = panel_mcp.publish_card(card)['card_sha256']
        self.assertEqual(self.answer('pear-tree-label', 'UNCLEAR', sha), 200)
        self.assertEqual(panel_mcp.wait_for_answer('pear-tree-label', 0, sha)['status'], 'unclear')

    def test_wait_refuses_unbound_row_and_unknown_id(self):
        panel_mcp.publish_card(invented_card())
        panel_verdict_log.append(server.ROOT / 'verdicts.jsonl', {'id': 'apple-tree-label', 'verdict': 'Use label', 'note': ''})
        self.assertEqual(panel_mcp.wait_for_answer('apple-tree-label', 0)['status'], 'unbound')
        with self.assertRaisesRegex(panel_mcp.ToolError, 'Publish it first'):
            panel_mcp.wait_for_answer('never-published', 0)

    def test_list_open_drops_answered(self):
        sha = panel_mcp.publish_card(invented_card())['card_sha256']
        ids = [c['id'] for c in panel_mcp.list_open()['open']]
        self.assertIn('apple-tree-label', ids)
        self.assertEqual(self.answer('apple-tree-label', 'Keep old', sha), 200)
        self.assertNotIn('apple-tree-label', [c['id'] for c in panel_mcp.list_open()['open']])


class Stdio:
    def __init__(self, cmd, env, cwd=None):
        self.proc = subprocess.Popen(cmd, env=env, cwd=cwd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        self.lines = []
        self.next = 0

    def send(self, method, params=None, notify=False):
        msg = {'jsonrpc': '2.0', 'method': method}
        if params is not None:
            msg['params'] = params
        if not notify:
            self.next += 1
            msg['id'] = self.next
        self.proc.stdin.write(json.dumps(msg) + '\n'); self.proc.stdin.flush()
        if notify:
            return None
        line = self.proc.stdout.readline()
        self.lines.append(line)
        reply = json.loads(line)
        assert reply['id'] == self.next, reply
        return reply

    def close(self):
        self.proc.stdin.close()
        rest = self.proc.stdout.read()
        self.proc.wait(timeout=10)
        self.proc.stdout.close(); self.proc.stderr.close()
        return rest


class StdioTest(Isolated):
    def test_handshake_list_and_call(self):
        (server.ROOT / 'queue/broken-card.json').write_text('{"id": "broken-card"}')
        env = dict(os.environ, PANEL_ROOT=str(server.ROOT), MEDIA_ROOTS=str(server.ROOT / 'media'))
        client = Stdio([sys.executable, str(APP / 'panel_mcp.py')], env)
        try:
            init = client.send('initialize', {'protocolVersion': '2025-06-18', 'capabilities': {}, 'clientInfo': {'name': 'test', 'version': '0'}})
            self.assertEqual(init['result']['protocolVersion'], '2025-06-18')
            self.assertIn('tools', init['result']['capabilities'])
            client.send('notifications/initialized', notify=True)
            names = [t['name'] for t in client.send('tools/list')['result']['tools']]
            self.assertEqual(names, ['publish_card', 'wait_for_answer', 'list_open'])
            listed = client.send('tools/call', {'name': 'list_open', 'arguments': {}})['result']
            self.assertFalse(listed['isError'])
            self.assertEqual([s['id'] for s in listed['structuredContent']['skipped']], ['broken-card'])
            pub = client.send('tools/call', {'name': 'publish_card', 'arguments': {'card': invented_card()}})['result']
            self.assertFalse(pub['isError'], pub)
            self.assertEqual(json.loads(pub['content'][0]['text'])['id'], 'apple-tree-label')
            dup = client.send('tools/call', {'name': 'publish_card', 'arguments': {'card': invented_card()}})['result']
            self.assertTrue(dup['isError'])
            wait = client.send('tools/call', {'name': 'wait_for_answer', 'arguments': {'id': 'apple-tree-label', 'timeout_s': 0}})['result']
            self.assertEqual(wait['structuredContent']['status'], 'still_waiting')
            self.assertIn('error', client.send('tools/call', {'name': 'delete_card', 'arguments': {}}))
            self.assertEqual(client.send('nope')['error']['code'], -32601)
        finally:
            rest = client.close()
        # Every byte on stdout is protocol: the skipped-card print went to stderr.
        for line in client.lines + rest.splitlines(True):
            json.loads(line)
        self.assertEqual(rest, '')


def tree(root):
    return {str(p.relative_to(root)): p.read_bytes() for p in Path(root).rglob('*') if p.is_file()}


class InstallTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.home = Path(self.temp.name).resolve() / 'home'
        self.project = self.home / 'project'
        self.panel = self.home / 'panel-data'
        self.project.mkdir(parents=True)
        (self.home / '.claude').mkdir()
        (self.home / '.claude/settings.json').write_text('{"keep": true}\n')
        self.secret = 'never-written-into-config-0123'
        self.env = {k: v for k, v in os.environ.items() if k not in ('PANEL_ROOT', 'MEDIA_ROOTS', 'PANEL_TOKEN')}
        # Apple's Python writes its bytecode cache under HOME; keep the fake HOME byte-identical.
        self.env.update(HOME=str(self.home), PANEL_ROOT=str(self.panel), PANEL_TOKEN=self.secret, PYTHONDONTWRITEBYTECODE='1')

    def tearDown(self):
        self.temp.cleanup()

    def run_install(self, *args):
        return subprocess.run([sys.executable, str(APP / 'panel_mcp.py'), '--install', *args], env=self.env, cwd=self.home, capture_output=True, text=True)

    def test_dry_run_and_print_write_nothing(self):
        before = tree(self.home)
        for args in (['claude'], ['codex'], ['claude', '--project', str(self.project), '--dry-run'], ['codex', '--project', str(self.project), '--dry-run']):
            r = self.run_install(*args)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn(str(self.panel), r.stdout)
            self.assertNotIn('never-written', r.stdout)
        self.assertIn('+', self.run_install('claude', '--project', str(self.project), '--dry-run').stdout)
        self.assertEqual(tree(self.home), before)

    def test_claude_writes_only_project_mcp_json_and_merges(self):
        (self.project / '.mcp.json').write_text(json.dumps({'mcpServers': {'other': {'command': 'x'}}}))
        before = tree(self.home)
        r = self.run_install('claude', '--project', str(self.project))
        self.assertEqual(r.returncode, 0, r.stderr)
        after = tree(self.home)
        changed = {k for k in set(before) | set(after) if before.get(k) != after.get(k)}
        self.assertEqual(changed, {'project/.mcp.json'})
        config = json.loads((self.project / '.mcp.json').read_text())
        self.assertEqual(config['mcpServers']['other'], {'command': 'x'})
        spec = config['mcpServers']['review-panel']
        self.assertEqual(spec['args'], [str(APP / 'panel_mcp.py')])
        self.assertEqual(spec['env'], {'PANEL_ROOT': str(self.panel)})
        self.assertTrue(Path(spec['command']).is_absolute())
        self.assertEqual(spec['type'], 'stdio')
        self.assertEqual(self.run_install('claude', '--project', str(self.project)).returncode, 0)
        self.assertEqual(tree(self.home), after)
        config['mcpServers']['review-panel']['args'] = ['elsewhere.py']
        (self.project / '.mcp.json').write_text(json.dumps(config))
        refused = self.run_install('claude', '--project', str(self.project))
        self.assertNotEqual(refused.returncode, 0)
        self.assertEqual(json.loads((self.project / '.mcp.json').read_text())['mcpServers']['review-panel']['args'], ['elsewhere.py'])

    def test_codex_paths_with_non_bmp_characters(self):
        folder = self.home / 'work 🧊 and notes'
        r = self.run_install('codex', '--panel-root', str(folder))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertNotIn(r'\ud83e', r.stdout.lower())
        try:
            import tomllib
        except ImportError:
            return
        env = tomllib.loads(r.stdout)['mcp_servers']['review-panel']['env']
        self.assertEqual(env['PANEL_ROOT'], str(folder.resolve()))

    def test_existing_temporary_file_is_preserved(self):
        scratch = self.project / '.mcp.json.tmp'
        scratch.write_text('work in progress')
        r = self.run_install('claude', '--project', str(self.project))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(scratch.exists())
        self.assertEqual(scratch.read_text(), 'work in progress')

    def test_codex_preserves_alternate_table_spellings(self):
        folder = self.project / '.codex'
        folder.mkdir()
        target = folder / 'config.toml'
        for header in ("[mcp_servers.'review-panel']", '[ mcp_servers . review-panel ]'):
            text = header + '\ncommand = "custom"\n'
            target.write_text(text)
            r = self.run_install('codex', '--project', str(self.project))
            self.assertNotEqual(r.returncode, 0, header)
            self.assertEqual(target.read_text(), text)

    def test_codex_appends_once_and_refuses_other_table(self):
        (self.project / '.codex').mkdir()
        (self.project / '.codex/config.toml').write_text('model = "x"\n')
        before = tree(self.home)
        self.assertEqual(self.run_install('codex', '--project', str(self.project)).returncode, 0)
        after = tree(self.home)
        self.assertEqual({k for k in after if before.get(k) != after[k]}, {'project/.codex/config.toml'})
        text = (self.project / '.codex/config.toml').read_text()
        self.assertTrue(text.startswith('model = "x"\n'))
        self.assertEqual(text.count('[mcp_servers.review-panel]'), 1)
        self.assertIn(json.dumps(str(self.panel)), text)
        self.assertNotIn('never-written', text)
        self.assertEqual(self.run_install('codex', '--project', str(self.project)).returncode, 0)
        self.assertEqual(tree(self.home), after)
        (self.project / '.codex/config.toml').write_text('[mcp_servers.review-panel]\ncommand = "other"\n')
        self.assertNotEqual(self.run_install('codex', '--project', str(self.project)).returncode, 0)
        try:
            import tomllib
        except ImportError:
            return
        self.assertEqual(tomllib.loads(text)['mcp_servers']['review-panel']['env'], {'PANEL_ROOT': str(self.panel)})

    def test_written_entry_starts_a_working_server(self):
        self.assertEqual(self.run_install('claude', '--project', str(self.project)).returncode, 0)
        spec = json.loads((self.project / '.mcp.json').read_text())['mcpServers']['review-panel']
        env = {k: v for k, v in self.env.items() if k != 'PANEL_ROOT'}
        env.update(spec['env'])
        client = Stdio([spec['command'], *spec['args']], env, cwd=self.project)
        try:
            client.send('initialize', {'protocolVersion': '2025-06-18', 'capabilities': {}, 'clientInfo': {'name': 't', 'version': '0'}})
            ids = [c['id'] for c in client.send('tools/call', {'name': 'list_open', 'arguments': {}})['result']['structuredContent']['open']]
        finally:
            client.close()
        self.assertEqual(sorted(ids), ["sample-1-poster", "sample-2-page", "sample-3-done"])
        self.assertTrue((self.panel / 'queue').is_dir())


if __name__ == '__main__':
    unittest.main()
