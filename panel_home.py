"""The panel as an installed tool: one folder in the home directory, started when a card needs it.

A plugin's own folder is replaced on every update, so cards and answers live in ~/.review-panel.
The page runs as its own small process, shared by every agent session of this person. It stops
by itself about ten minutes after the last session closes, or when its folder is removed.
"""
import contextlib
import fcntl
import hashlib
import hmac
from http.client import HTTPException
import json
import os
from pathlib import Path
import secrets
import signal
import subprocess
import sys
import threading
import time
from urllib.request import ProxyHandler, build_opener

APP = Path(__file__).resolve().parent
VERSION = '0.3.0'
BEAT = 15        # seconds between signs of life from an agent session
QUIET = 40       # checks without one before the page stops, about ten minutes
OPEN = build_opener(ProxyHandler({}))  # never through a proxy: this is our own computer


def use():
    """Choose the shared folder. Must run before server.py is imported."""
    os.environ['PANEL_HOME'] = '1'
    os.environ.setdefault('PANEL_ROOT', str(Path.home() / '.review-panel'))


def read(path):
    try:
        value = json.loads(path.read_text())
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError):
        return {}


def write(path, value):
    """Replace a small private file in one step; only this person can read it."""
    tmp = path.with_name(f'.{path.name}.{os.getpid()}')
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, 'w') as f:
        json.dump(value, f)
    os.replace(tmp, path)


def received(root, card_id):
    """Note that an agent has read this answer, so the page can say so. Never blocks the answer itself."""
    with contextlib.suppress(OSError):
        if card_id not in was_received(root):
            with (root / 'received.txt').open('a') as f:
                f.write(card_id + '\n')


def was_received(root):
    try:
        return set((root / 'received.txt').read_text().splitlines())
    except OSError:
        return set()


def order(version):
    return tuple(int(x) if x.isdigit() else 0 for x in str(version).split('.'))


def private(root):
    """The panel's folder. Other accounts on this computer cannot look inside."""
    root.mkdir(parents=True, exist_ok=True)
    root.chmod(0o700)


def proof(key, nonce):
    return hmac.new(str(key).encode(), str(nonce).encode(), hashlib.sha256).hexdigest()


def running(root):
    """The page that serves this folder now, or None.

    Another program may have taken the port since. So the page has to prove that it knows the key in
    run.json, and nothing secret is sent to find out."""
    info = read(root / 'run.json')
    if not all(isinstance(info.get(k), t) for k, t in (('port', int), ('pid', int), ('key', str), ('version', str))):
        return None
    nonce = secrets.token_urlsafe(18)
    try:
        with OPEN.open(f'http://127.0.0.1:{info["port"]}/alive?n={nonce}', timeout=3) as r:
            seen = json.loads(r.read(1000)).get('proof')
    except (OSError, ValueError, AttributeError, HTTPException):
        return None
    return info if hmac.compare_digest(str(seen).encode(), proof(info['key'], nonce).encode()) else None


def ensure(root):
    """Return (url, started). One page per folder; a newer version replaces an older one."""
    private(root)
    with (root / '.start.lock').open('a') as guard:
        fcntl.flock(guard, fcntl.LOCK_EX)
        page = running(root)
        if page and order(page['version']) < order(VERSION):
            with contextlib.suppress(OSError):
                os.kill(page['pid'], signal.SIGTERM)
            for _ in range(50):
                if not running(root):
                    break
                time.sleep(.1)
            page = None
        if page:
            return f'http://127.0.0.1:{page["port"]}', False
        with (root / 'panel.log').open('ab') as log:
            child = subprocess.Popen([sys.executable, str(APP / 'server.py'), '--no-open'], cwd=root, stdin=subprocess.DEVNULL,
                                     stdout=log, stderr=log, start_new_session=True, close_fds=True)
        for _ in range(150):
            page = running(root)
            if page:
                return f'http://127.0.0.1:{page["port"]}', True
            if child.poll() is not None:
                break
            time.sleep(.1)
    raise OSError(f'The panel page did not start. See {root / "panel.log"}.')


def alive(root):
    """Say, for as long as this process lives, that an agent session is open."""
    folder = root / 'sessions'
    mark = folder / str(os.getpid())

    def beat():
        while True:
            with contextlib.suppress(OSError):
                private(root)
                folder.mkdir(exist_ok=True)
                mark.touch()
            time.sleep(BEAT)
    threading.Thread(target=beat, daemon=True).start()
    return mark


def stop_when_unused(root, stop, beat=BEAT, quiet=QUIET):
    """Count checks, not clock time, so a computer that slept does not look unused."""
    last, still = None, 0
    while True:
        time.sleep(beat)
        if not root.is_dir() or not (APP / 'server.py').is_file():
            return stop()
        marks = {}
        for p in (root / 'sessions').glob('*'):
            with contextlib.suppress(OSError):
                marks[p.name] = p.stat().st_mtime_ns
        still = still + 1 if marks == last else 0
        last = marks
        if still >= quiet:
            for name in marks:
                with contextlib.suppress(OSError):
                    (root / 'sessions' / name).unlink()
            return stop()
