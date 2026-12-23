"""Optional cold start of the agent path, as a stranger would run it.

Clones this repository into an empty home folder, starts server.py on a free port,
registers the MCP server with `panel_mcp.py --install claude`, then starts the MCP
server exactly as the written .mcp.json says. A scripted MCP client publishes one
invented card, tests/phone_flow.py answers it at phone width, and the client reads
the answer back through wait_for_answer.

  python3 tests/agent_flow.py [--keep]

Needs git and Playwright (see the README). Browsers are found through
PLAYWRIGHT_BROWSERS_PATH, or the default cache of the person running the check.
"""
import json
import os
from pathlib import Path
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from urllib.request import Request, urlopen

APP = Path(__file__).resolve().parents[1]
CARD = {
    'id': 'apple-tree-label', 'title': 'Apple tree label', 'project': 'Garden', 'created': '2026-12-03',
    'lane': 'signs',
    'what': 'The new label names the apple variety and the month the fruit is ready to pick.',
    'why': 'Visitors can tell which tree to pick from without asking.',
    'question': 'Should the orchard use this label?',
    'options': ['Use label', 'Keep old'], 'media': ['media/leaf.png'],
    'evidence': ['Invented example card for the cold start.'], 'recommendation': 'Use label',
}


def git(*args, cwd=None):
    return subprocess.run(['git', *args], cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()


def browsers_path():
    if os.environ.get('PLAYWRIGHT_BROWSERS_PATH'):
        return os.environ['PLAYWRIGHT_BROWSERS_PATH']
    real = Path.home()
    for p in (real / 'Library/Caches/ms-playwright', real / '.cache/ms-playwright'):
        if p.is_dir():
            return str(p)
    raise SystemExit('Playwright browsers not found. Run: python3 -m playwright install chromium')


class Client:
    def __init__(self, cmd, env, cwd):
        self.proc = subprocess.Popen(cmd, env=env, cwd=cwd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        self.n = 0

    def call(self, method, params=None, notify=False):
        msg = {'jsonrpc': '2.0', 'method': method, **({'params': params} if params is not None else {})}
        if not notify:
            self.n += 1; msg['id'] = self.n
        self.proc.stdin.write(json.dumps(msg) + '\n'); self.proc.stdin.flush()
        if notify:
            return None
        reply = json.loads(self.proc.stdout.readline())
        assert reply.get('id') == self.n and 'result' in reply, reply
        return reply['result']

    def tool(self, name, **arguments):
        result = self.call('tools/call', {'name': name, 'arguments': arguments})
        assert not result['isError'], result
        return result['structuredContent']

    def close(self):
        self.proc.stdin.close(); self.proc.wait(timeout=10)


def run(keep=False):
    temp = Path(tempfile.mkdtemp(prefix='panel-stranger-'))
    home = temp / 'home'; home.mkdir()
    head = git('rev-parse', 'HEAD', cwd=APP)
    clone = home / 'review-panel'
    git('clone', '--quiet', '--no-checkout', str(APP), str(clone))
    git('checkout', '--quiet', '--detach', head, cwd=clone)
    assert git('rev-parse', 'HEAD', cwd=clone) == head, 'Clone is not at the checked commit.'
    base_env = {'HOME': str(home), 'PATH': os.environ.get('PATH', '/usr/bin:/bin'), 'TMPDIR': str(temp), 'LANG': 'C.UTF-8'}
    panel = home / 'panel-data'
    token = secrets.token_urlsafe(32)
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0)); port = s.getsockname()[1]
    web = subprocess.Popen([sys.executable, 'server.py', '--port', str(port)], cwd=clone,
                           env=dict(base_env, PANEL_ROOT=str(panel), PANEL_TOKEN=token), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    base = f'http://127.0.0.1:{port}'
    client = None
    try:
        for _ in range(100):
            try:
                urlopen(Request(base + '/review.json', headers={'Authorization': 'Bearer ' + token}), timeout=.5).close(); break
            except OSError:
                time.sleep(.1)
        else:
            raise RuntimeError('Server did not start.')
        project = home / 'my-project'; project.mkdir()
        install = subprocess.run([sys.executable, str(clone / 'panel_mcp.py'), '--install', 'claude', '--project', '.'],
                                 cwd=project, env=dict(base_env, PANEL_ROOT=str(panel)), capture_output=True, text=True)
        assert install.returncode == 0, install.stderr
        spec = json.loads((project / '.mcp.json').read_text())['mcpServers']['review-panel']
        client = Client([spec['command'], *spec['args']], dict(base_env, **spec['env']), project)
        init = client.call('initialize', {'protocolVersion': '2025-06-18', 'capabilities': {}, 'clientInfo': {'name': 'cold-start', 'version': '0'}})
        client.call('notifications/initialized', notify=True)
        tools = [t['name'] for t in client.call('tools/list')['tools']]
        published = client.tool('publish_card', card=CARD)
        before = client.tool('wait_for_answer', id=CARD['id'], timeout_s=1, card_sha256=published['card_sha256'])
        assert before['status'] == 'still_waiting', before
        phone = subprocess.run([sys.executable, str(clone / 'tests/phone_flow.py'), '--base', base, '--answer', CARD['id'], '--pick', 'Use label'],
                               cwd=clone, env=dict(base_env, PANEL_TOKEN=token, PLAYWRIGHT_BROWSERS_PATH=browsers_path(),
                                                   **({'PANEL_SCREENSHOTS': os.environ['PANEL_SCREENSHOTS']} if os.environ.get('PANEL_SCREENSHOTS') else {})),
                               capture_output=True, text=True, timeout=120)
        assert phone.returncode == 0, phone.stdout + phone.stderr
        tapped = json.loads(phone.stdout.strip().splitlines()[-1])
        after = client.tool('wait_for_answer', id=CARD['id'], timeout_s=20, card_sha256=published['card_sha256'])
        assert after['status'] == 'answered' and after['verdict'] == 'Use label', after
        assert after['card_sha256'] == published['card_sha256'] == tapped['shown_sha256'], (after, published, tapped)
        written = sorted(str(p.relative_to(home)) for p in home.rglob('*') if p.is_file() and not p.is_relative_to(clone) and not p.is_relative_to(panel))
        assert written == ['my-project/.mcp.json'], written
        result = {'status': 'PASS', 'commit': head, 'server_protocol': init['protocolVersion'], 'tools': tools,
                  'published': published['id'], 'waiting_before_tap': before['status'], 'phone': tapped['status'],
                  'answer': after['status'], 'verdict': after['verdict'], 'sha_bound': True,
                  'files_written_outside_clone_and_panel': written}
        print(json.dumps(result))
        return result
    finally:
        if client:
            client.close()
        web.terminate()
        try:
            web.wait(timeout=5)
        except subprocess.TimeoutExpired:
            web.kill(); web.wait()
        if keep:
            print(f'Kept {temp}', file=sys.stderr)
        else:
            shutil.rmtree(temp, ignore_errors=True)


if __name__ == '__main__':
    run('--keep' in sys.argv[1:])
