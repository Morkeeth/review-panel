#!/usr/bin/env python3
"""Review panel as an MCP server for coding agents. Python 3.9+, standard library only.

Your agent publishes one card, you answer it on your phone, and the agent reads
your answer back. No hand-written JSON files and no HTTP calls.

  python3 panel_mcp.py                              run the stdio server (the agent starts it)
  python3 panel_mcp.py --install claude             print the entry for a project .mcp.json
  python3 panel_mcp.py --install codex --project .  write it into ./.codex/config.toml
  python3 panel_mcp.py --home                       what the plugin runs: cards in ~/.review-panel, page on demand
  add --dry-run to see the change without writing it

Tools:
  publish_card(card)               check the card and put it in the queue
  wait_for_answer(id, timeout_s)   wait for a real answer; silence is never approval
  list_open()                      cards that are still waiting for an answer

The server reads and writes the same files as server.py: PANEL_ROOT and MEDIA_ROOTS.
It never needs PANEL_TOKEN, and the installer never writes it.
"""
import argparse
import contextlib
import difflib
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import time
import webbrowser

APP = Path(__file__).resolve().parent
sys.path.insert(0, str(APP))

import panel_home  # noqa: E402

HOME = '--home' in sys.argv[1:]
if HOME:
    panel_home.use()  # before server.py reads its folders

import card_templates  # noqa: E402
import panel_card_publish  # noqa: E402
import panel_verdict_log  # noqa: E402
import server  # noqa: E402

NAME = 'review-panel'
VERSION = panel_home.VERSION
PROTOCOLS = ('2025-06-18', '2025-03-26', '2024-11-05')
# Codex stops a tool call after tool_timeout_sec (60 by default). The installer
# raises it to 600 for this server; waits stay below that so a call ends cleanly.
DEFAULT_WAIT = 45
MAX_WAIT = 540
CODEX_TRUST = 'Codex reads a project .codex/config.toml only after you trust the project. Check with: codex mcp list'
POLL = 0.5

TOOLS = [
    {
        'name': 'publish_card',
        'description': (
            'Ask the human one decision on their phone. Publishes one review card to the panel queue '
            'after the same checks as panel_card_publish.py: a new id, one question ending in ?, '
            'one to four options of at most three words, a result in what, the change for the '
            'reviewer in why, and media files inside MEDIA_ROOTS. Returns the id and card_sha256. '
            'Then call wait_for_answer. Do not ask the same question in chat.'),
        'inputSchema': {
            'type': 'object',
            'properties': {'card': {
                'type': 'object',
                'description': 'Card with id, title, project, created, what, why, question, options, media, lane, evidence, recommendation. Optional context. ' + f'Copy pictures or clips into {server.MEDIA_ROOTS[0]} first and use the absolute path. media may be an empty list when there is nothing to show. '
                               + 'When the point is a comparison, a number or a graph, do not make a picture of it. Add visual, and the panel draws it in its own design. '
                               + 'Send only words and numbers; a card with its own styling is refused. Start recommendation with the exact option you would pick. Templates:\n' + card_templates.guide(),
            }},
            'required': ['card'],
        },
    },
    {
        'name': 'wait_for_answer',
        'description': (
            'Wait for the human answer to a published card. Returns status answered with the verdict, '
            'note and card_sha256, or status unclear when the human asked for a rewrite, or '
            'still_waiting when the timeout ends. Typed notes saved before the answer are returned as '
            'notes and never count as an answer. Silence is never approval: on still_waiting, do other '
            'work and call again.'),
        'inputSchema': {
            'type': 'object',
            'properties': {
                'id': {'type': 'string'},
                'timeout_s': {'type': 'number', 'minimum': 0, 'maximum': MAX_WAIT, 'default': DEFAULT_WAIT},
                'card_sha256': {'type': 'string', 'description': 'Optional. The hash publish_card returned. An answer to another version is reported as a mismatch.'},
            },
            'required': ['id'],
        },
    },
    {
        'name': 'list_open',
        'description': 'List cards in the queue that have no answer yet, with id, title, question, options and card_sha256.',
        'inputSchema': {'type': 'object', 'properties': {}},
    },
]

if HOME:
    TOOLS.append({
        'name': 'open_panel',
        'description': 'Open the review panel in the browser on this computer, for waiting cards, History, or Set up, where phone access is. Returns its address.',
        'inputSchema': {'type': 'object', 'properties': {}},
    })
    TOOLS.append({
        'name': 'open_lab',
        'description': 'Add eight ready-made practice cards (a photo, wording, a test result, motion, a graph, odds, a pull request, one maths puzzle) and open the panel. Use when the person says "show me the lab" or wants to try the panel. The cards are practice: never act on their answers. Safe to call again.',
        'inputSchema': {'type': 'object', 'properties': {}},
    })

# True of every tool here: it adds to the panel on this computer, deletes nothing and contacts nobody.
# Clients use this to decide what to ask the person first.
for tool in TOOLS:
    tool['annotations'] = {'readOnlyHint': tool['name'] == 'list_open', 'destructiveHint': False, 'openWorldHint': False}


class ToolError(Exception):
    pass


def quiet():
    """server.setup() prints to stdout; stdout belongs to the protocol."""
    return contextlib.redirect_stdout(sys.stderr)


def show(always=False):
    """Make sure the page runs. It opens in the browser when it was not running, or when asked."""
    try:
        url, started = panel_home.ensure(server.ROOT)
    except OSError as e:
        return {'panel': None, 'panel_error': str(e)}
    if (started or always) and not os.environ.get('PANEL_NO_BROWSER'):
        with quiet(), contextlib.suppress(Exception):
            webbrowser.open(url)
    return {'panel': url}


def open_lab():
    """Copy the practice cards into the queue. Existing files stay as they are, so answers keep matching."""
    with quiet():
        server.setup()
    lab, added = Path(server.APP) / 'examples/lab', 0
    for folder, target in (('media', server.ROOT / 'media/lab'), ('queue', server.ROOT / 'queue')):
        target.mkdir(parents=True, exist_ok=True)
        for source in sorted((lab / folder).iterdir()):
            if not (target / source.name).exists():
                shutil.copyfile(source, target / source.name)
                added += folder == 'queue'
    return {'status': 'ready', 'added': added, **show(always=True),
            'next': 'Tell the person the lab is open. These are practice cards, so do not wait for them or act on them.'}


def current_hash(card_id):
    try:
        return server.shown(server.source(card_id))[0]['card_sha256']
    except (ValueError, OSError, KeyError, TypeError):
        return None


def publish_card(card):
    if not isinstance(card, dict):
        raise ToolError('card must be a JSON object.')
    with quiet():
        server.setup()
        server.ROOT.mkdir(parents=True, exist_ok=True)
        fd, name = tempfile.mkstemp(prefix='.mcp-card-', suffix='.json', dir=server.ROOT)
        try:
            with os.fdopen(fd, 'w') as f:
                json.dump(card, f)
            try:
                result = panel_card_publish.publish(Path(name), write=True)
            except ValueError as e:
                raise ToolError('Card refused: ' + str(e))
        finally:
            os.unlink(name)
        digest = current_hash(result['id'])
    page = show() if HOME else {}
    return {'status': 'published', 'id': result['id'], 'card_sha256': digest, **page,
            'next': 'Call wait_for_answer with this id. Do independent work while waiting.'}


def rows_for(card_id):
    return [r for r in panel_verdict_log.read_rows(server.ROOT / 'verdicts.jsonl') if r.get('id') == card_id]


def wait_for_answer(card_id, timeout_s=DEFAULT_WAIT, card_sha256=None):
    if not isinstance(card_id, str) or not card_id:
        raise ToolError('id must be a card id.')
    try:
        timeout_s = float(timeout_s)
    except (TypeError, ValueError):
        raise ToolError('timeout_s must be a number.')
    timeout_s = max(0.0, min(timeout_s, MAX_WAIT))
    with quiet():
        queued = (server.ROOT / 'queue' / (card_id + '.json')).is_file()
        if not queued and not rows_for(card_id):
            raise ToolError(f'No card with id {card_id} in {server.ROOT / "queue"}. Publish it first.')
        expected = card_sha256 or current_hash(card_id)
        deadline = time.monotonic() + timeout_s
        if HOME:
            show()  # another session's page may have stopped
        while True:
            rows = rows_for(card_id)
            notes = [r.get('note', '') for r in rows if r.get('verdict') == 'NOTE']
            settled = [r for r in rows if r.get('verdict') not in (None, 'NOTE')]
            if settled:
                row = settled[-1]
                if HOME:  # the page then says that the answer was read, also for a rewrite
                    panel_home.received(server.ROOT, card_id)
                base = {'id': card_id, 'verdict': row['verdict'], 'note': row.get('note', ''),
                        'card_sha256': row.get('card_sha256'), 'snapshot': row.get('snapshot'), 'ts': row.get('ts')}
                if not row.get('card_sha256'):
                    return dict(base, status='unbound', next='This answer is not bound to a card version. Do not act on it; publish a new id.')
                if expected and row['card_sha256'] != expected:
                    return dict(base, status='version_mismatch', expected_sha256=expected,
                                next='The human answered a different version of this card. Do not treat it as approval; publish a new id.')
                if row['verdict'] == 'UNCLEAR':
                    return dict(base, status='unclear', next='The human could not decide from this card. Rewrite it and publish a new id.')
                return dict(base, status='answered', notes=notes)
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return {'id': card_id, 'status': 'still_waiting', 'notes': notes, 'card_sha256': expected,
                        'next': 'No answer yet. Silence is not approval. Do other work and call wait_for_answer again.'}
            time.sleep(min(POLL, remaining))


def list_open():
    with quiet():
        server.setup()
        skipped = []
        items = server.cards(skipped)
    keep = ('id', 'title', 'question', 'options', 'recommendation', 'card_sha256', 'saved_note')
    return {'open': [{k: c[k] for k in keep if k in c} for c in items], 'skipped': skipped}


def call(name, args):
    args = args or {}
    if name == 'publish_card':
        return publish_card(args.get('card'))
    if name == 'wait_for_answer':
        return wait_for_answer(args.get('id'), args.get('timeout_s', DEFAULT_WAIT), args.get('card_sha256'))
    if name == 'list_open':
        return list_open()
    if name == 'open_panel':
        return show(always=True)
    if name == 'open_lab':
        return open_lab()
    raise KeyError(name)


def handle(msg):
    """Return the response for one JSON-RPC message, or None for a notification."""
    if not isinstance(msg, dict) or msg.get('jsonrpc') != '2.0' or not isinstance(msg.get('method'), str):
        return {'jsonrpc': '2.0', 'id': msg.get('id') if isinstance(msg, dict) else None,
                'error': {'code': -32600, 'message': 'Invalid request'}}
    method, mid = msg['method'], msg.get('id')
    if 'id' not in msg:
        return None
    params = msg.get('params') or {}
    if method == 'initialize':
        asked = params.get('protocolVersion')
        result = {'protocolVersion': asked if asked in PROTOCOLS else PROTOCOLS[0],
                  'capabilities': {'tools': {'listChanged': False}},
                  'serverInfo': {'name': NAME, 'version': VERSION},
                  'instructions': 'Use publish_card to ask the human one decision on their phone, then wait_for_answer. Never treat silence as approval.'}
    elif method == 'ping':
        result = {}
    elif method == 'tools/list':
        result = {'tools': TOOLS}
    elif method == 'tools/call':
        name = params.get('name')
        if name not in {t['name'] for t in TOOLS}:
            return {'jsonrpc': '2.0', 'id': mid, 'error': {'code': -32602, 'message': f'Unknown tool: {name}'}}
        try:
            value = call(name, params.get('arguments'))
            result = {'content': [{'type': 'text', 'text': json.dumps(value, ensure_ascii=False)}],
                      'structuredContent': value, 'isError': False}
        except (ToolError, ValueError, OSError) as e:
            result = {'content': [{'type': 'text', 'text': str(e)}], 'isError': True}
    else:
        return {'jsonrpc': '2.0', 'id': mid, 'error': {'code': -32601, 'message': f'Method not found: {method}'}}
    return {'jsonrpc': '2.0', 'id': mid, 'result': result}


def serve(stdin=None, stdout=None):
    stdin = stdin or sys.stdin
    out = stdout or sys.stdout
    for line in stdin:
        if not line.strip():
            continue
        try:
            msg = json.loads(line)
        except ValueError:
            reply = {'jsonrpc': '2.0', 'id': None, 'error': {'code': -32700, 'message': 'Parse error'}}
        else:
            if isinstance(msg, list):
                replies = [r for r in (handle(m) for m in msg) if r is not None]
                reply = replies or None
            else:
                reply = handle(msg)
        if reply is not None:
            out.write(json.dumps(reply, ensure_ascii=False) + '\n')
            out.flush()


# ---------------------------------------------------------------- installer

def entry(panel_root, media_roots, python):
    env = {'PANEL_ROOT': str(panel_root)}
    if media_roots:
        env['MEDIA_ROOTS'] = media_roots
    return {'command': python, 'args': [str(APP / 'panel_mcp.py')], 'env': env}


def claude_text(path, spec):
    config = {}
    if path.exists():
        try:
            config = json.loads(path.read_text())
        except ValueError:
            raise SystemExit(f'{path} is not valid JSON. Fix it first; nothing was written.')
        if not isinstance(config, dict):
            raise SystemExit(f'{path} must hold a JSON object. Nothing was written.')
    servers = config.setdefault('mcpServers', {})
    if not isinstance(servers, dict):
        raise SystemExit(f'mcpServers in {path} must be an object. Nothing was written.')
    old = servers.get(NAME)
    if old is not None and old != spec:
        raise SystemExit(f'{path} already has a different {NAME} entry. Remove it first; nothing was written.')
    servers[NAME] = spec
    return json.dumps(config, indent=2) + '\n'


def toml_string(value):
    # TOML accepts Unicode scalars, but not JSON surrogate pairs.
    return json.dumps(value, ensure_ascii=False).replace(chr(127), r'\u007f')


def codex_block(spec):
    lines = [f'[mcp_servers.{NAME}]',
             f'command = {toml_string(spec["command"])}',
             'args = [' + ', '.join(toml_string(a) for a in spec['args']) + ']',
             'tool_timeout_sec = 600',
             '',
             f'[mcp_servers.{NAME}.env]']
    lines += [f'{k} = {toml_string(v)}' for k, v in spec['env'].items()]
    return '\n'.join(lines) + '\n'


def codex_text(path, spec):
    old = path.read_text() if path.exists() else ''
    block = codex_block(spec)
    sep = '' if not old or old.endswith('\n\n') else ('\n' if old.endswith('\n') else '\n\n')
    updated = old + sep + block
    conflict = f'{path} already has a different {NAME} table. Remove it first; nothing was written.'
    try:
        import tomllib
    except ImportError:
        # Python 3.9 and 3.10 have no TOML parser. Do not risk duplicating a
        # quoted or dotted entry on these versions.
        if block in old:
            return old
        if any(NAME in line and not line.lstrip().startswith('#') for line in old.splitlines()):
            raise SystemExit(conflict)
        return updated
    try:
        servers = tomllib.loads(old).get('mcp_servers', {})
        if not isinstance(servers, dict):
            raise SystemExit(conflict)
        if NAME in servers:
            if servers[NAME] == tomllib.loads(block)['mcp_servers'][NAME]:
                return old
            raise SystemExit(conflict)
        tomllib.loads(updated)
    except tomllib.TOMLDecodeError:
        raise SystemExit(f'Cannot add {NAME} to {path}. Check the TOML. Nothing was written.')
    return updated


def install(argv):
    p = argparse.ArgumentParser(prog='panel_mcp.py --install')
    p.add_argument('--install', choices=['claude', 'codex'], required=True)
    p.add_argument('--project', type=Path, help='Write into this project folder. Without it, the entry is printed only.')
    p.add_argument('--dry-run', action='store_true', help='Show the change and write nothing.')
    p.add_argument('--panel-root', type=Path, help='Defaults to PANEL_ROOT, else the server default.')
    p.add_argument('--python', default=sys.executable or 'python3')
    a = p.parse_args(argv)
    panel_root = (a.panel_root.expanduser().resolve() if a.panel_root else server.ROOT)
    media = os.environ.get('MEDIA_ROOTS')
    media = os.pathsep.join(str(Path(m).expanduser().resolve()) for m in media.split(os.pathsep)) if media else None
    spec = entry(panel_root, media, a.python)
    if a.install == 'claude':
        spec = {'type': 'stdio', **spec}
    if a.project is None:
        if a.install == 'claude':
            print(json.dumps({'mcpServers': {NAME: spec}}, indent=2))
            print('\nPut this in .mcp.json at your project root, or run with --project DIR.', file=sys.stderr)
        else:
            print(codex_block(spec), end='')
            print('\nPut this in .codex/config.toml in your project, or run with --project DIR.', file=sys.stderr)
            print(CODEX_TRUST, file=sys.stderr)
        return 0
    project = a.project.expanduser().resolve()
    if not project.is_dir():
        raise SystemExit(f'{project} is not a folder. Nothing was written.')
    target = project / '.mcp.json' if a.install == 'claude' else project / '.codex' / 'config.toml'
    old = target.read_text() if target.exists() else ''
    new = claude_text(target, spec) if a.install == 'claude' else codex_text(target, spec)
    diff = ''.join(difflib.unified_diff(old.splitlines(True), new.splitlines(True), str(target) + ' (before)', str(target) + ' (after)'))
    if a.dry_run:
        print(diff or f'{target} already has this entry. No change.')
        return 0
    if new == old:
        print(f'{target} already has this entry. No change.')
        return 0
    target.parent.mkdir(exist_ok=True)
    fd, filename = tempfile.mkstemp(dir=target.parent, prefix=target.name + '.')
    tmp = Path(filename)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as out:
            out.write(new)
            if target.exists():
                os.fchmod(out.fileno(), target.stat().st_mode & 0o777)
        os.replace(tmp, target)
    finally:
        tmp.unlink(missing_ok=True)
    print(diff)
    print(f'Wrote {target}. Restart your agent in {project} to load {NAME}.', file=sys.stderr)
    if a.install == 'codex':
        print(CODEX_TRUST, file=sys.stderr)
    return 0


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if any(x == '--install' or x.startswith('--install=') for x in argv):
        return install(argv)
    if argv and argv != ['--home']:
        print(__doc__, file=sys.stderr)
        return 2
    mark = panel_home.alive(server.ROOT) if HOME else None
    try:
        serve()
    finally:
        if mark:
            mark.unlink(missing_ok=True)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
