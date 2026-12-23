"""Optional real-browser check. Runs against an isolated sample queue."""
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time
from urllib.request import urlopen
from playwright.sync_api import sync_playwright

APP = Path(__file__).resolve().parents[1]


def run():
    with tempfile.TemporaryDirectory(prefix='panel-phone-') as temp:
        root = Path(temp) / 'data'
        with socket.socket() as sock:
            sock.bind(('127.0.0.1', 0)); port = sock.getsockname()[1]
        env = dict(os.environ, PANEL_ROOT=str(root))
        for key in ('PANEL_TOKEN', 'MEDIA_ROOTS', 'PANEL_SECURE_COOKIE'):
            env.pop(key, None)
        proc = subprocess.Popen([sys.executable, 'server.py', '--port', str(port)], cwd=APP, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        base = f'http://127.0.0.1:{port}'
        try:
            for _ in range(100):
                try:
                    urlopen(base + '/review.json', timeout=.5).close(); break
                except OSError:
                    time.sleep(.1)
            else:
                raise RuntimeError('Server did not start.')
            with sync_playwright() as p:
                browser = p.chromium.launch(headless=True, args=['--use-fake-ui-for-media-stream', '--use-fake-device-for-media-stream'])
                context = browser.new_context(viewport={'width': 390, 'height': 844}, device_scale_factor=1, permissions=['microphone'])
                page = context.new_page(); page.set_default_timeout(10000); errors = []
                page.add_init_script('''navigator.mediaDevices.getUserMedia=async () => {
                    const context=new AudioContext(), tone=context.createOscillator(), destination=context.createMediaStreamDestination();
                    tone.connect(destination);tone.start();await context.resume();return destination.stream;
                };''')
                page.on('pageerror', lambda e: errors.append(str(e)))
                page.on('response', lambda r: errors.append(f'{r.status}: {r.url}') if r.status >= 400 else None)
                page.on('console', lambda m: errors.append(m.text) if m.type == 'error' else None)
                shots = Path(os.environ.get('PANEL_SCREENSHOTS', temp)); shots.mkdir(parents=True, exist_ok=True)
                shot = lambda name, full=False: page.screenshot(path=str(shots / f'{name}.png'), full_page=full)
                # First run: three samples, in order, each answered the way it asks to be.
                page.goto(base); page.locator('[data-card="sample-1-poster"]').wait_for()
                page.wait_for_function("() => [...document.querySelectorAll('.media img')].length===2 && [...document.querySelectorAll('.media img')].every(i=>i.complete&&i.naturalWidth>0)")
                assert page.locator('#tab-review').inner_text() == 'Review (3)'
                # Both answers show without scrolling, also on a small phone.
                for size in ((375, 667), (390, 844)):
                    page.set_viewport_size({'width': size[0], 'height': size[1]}); page.wait_for_timeout(150)
                    assert page.locator('.media.pair').count() == 1
                    low, bar = (page.locator(q).last.bounding_box() for q in ('.opt', '#always-exits'))
                    assert low['y'] + low['height'] <= bar['y'], (size, low, bar)
                shot('01-first-card'); shot('01-first-card-full', True)
                page.locator('.shot').nth(1).click(); page.locator('#lb.on img').wait_for()
                assert page.locator('#lb.on img').evaluate('(img)=>img.complete && img.naturalWidth>0')
                page.locator('#lb .close').click()
                page.locator('[data-pick="Use the leaf"]').click()
                page.locator('[data-card="sample-2-page"]').wait_for()
                note = 'Make the button dark green.'
                page.locator('textarea[data-note]').fill(note)
                page.wait_for_function("() => document.querySelector('[data-nmsg]').textContent.startsWith('Saved')")
                # Reload proves a saved note is restored from the real log.
                page.reload(); page.locator('[data-card="sample-2-page"] textarea[data-note]').wait_for()
                assert page.locator('textarea[data-note]').input_value() == note
                assert page.locator('#always-exits [data-go]').evaluate_all('(bs)=>bs.length===2&&bs.every(b=>!b.disabled)')
                shot('02-note', True)
                page.locator('[data-pick="Change it"]').click()
                page.locator('[data-card="sample-3-done"]').wait_for()
                # One card left: the arrows have nowhere to go, so they are disabled, not just grey.
                assert page.locator('#always-exits [data-go]').evaluate_all('(bs)=>bs.every(b=>b.disabled)')
                shot('03-done', True)
                page.locator('[data-pick="Close it"]').click()
                # No agent has sent anything yet: the page says how to connect one.
                page.locator('[data-setup]').wait_for(); shot('04-connect', True)
                assert '--install claude' in page.locator('#cmd').inner_text() and 'CLAUDE.md' in page.locator('#rule').inner_text()
                page.locator('[data-agent="codex"]').click()
                assert '--install codex' in page.locator('#cmd').inner_text() and 'AGENTS.md' in page.locator('#rule').inner_text()
                page.locator('.row').click(); page.locator('[data-phone]').wait_for(); shot('05-phone', True)
                assert f'tailscale serve --bg {port}' in page.locator('#phone').inner_text()
                page.locator('#tab-review').click(); page.locator('[data-setup]').wait_for()
                rows = [json.loads(x) for x in (root / 'verdicts.jsonl').read_text().splitlines()]
                answer = next(r for r in rows if r.get('verdict') == 'Change it')
                assert answer['id'] == 'sample-2-page' and answer['note'] == note
                assert (root / answer['snapshot'] / 'card.json').is_file()
                # An agent's card opens by itself on the page that was waiting for it. Two clips and a list to rate.
                extra = json.loads((root / 'queue/sample-1-poster.json').read_text())
                extra.update(id='flower-clips', title='Two flower clips', media=['media/flower.mp4', 'media/flower.webm'], options=['Use clip B', 'Neither'],
                             what='Your agent cut two clips and wrote three captions.\n1. A flower opens\n2. Spring is here\n3. Seeds on Saturday')
                (root / 'queue/flower-clips.json').write_text(json.dumps(extra))
                page.locator('[data-card="flower-clips"]').wait_for(timeout=10000)
                page.wait_for_function("() => [...document.querySelectorAll('.media video')].every(v=>v.readyState>=1)")
                assert page.locator('.media figcaption b').all_inner_texts() == ['A', 'B']
                page.evaluate("() => {for (const v of document.querySelectorAll('.media video')) v.muted = true}")
                page.evaluate("() => document.querySelectorAll('.media video')[0].play()")
                page.evaluate("() => document.querySelectorAll('.media video')[1].play()")
                page.wait_for_function("() => {const v=document.querySelectorAll('.media video');return v[0].paused&&!v[1].paused}")
                page.locator('[data-rate="keep"][data-n="3"]').click()
                page.wait_for_function("() => document.querySelector('[data-nmsg]').textContent.startsWith('Saved')")
                # A card without media is a plain question. It wakes the arrows and the count.
                extra.update(id='flower-words', title='A question in words', media=[], what='A second question arrived while the first was open.')
                (root / 'queue/flower-words.json').write_text(json.dumps(extra))
                page.wait_for_function("() => document.querySelector('#count').textContent === '1 of 2'", timeout=10000)
                page.locator('[data-go="1"]').click(); page.locator('[data-card="flower-words"]').wait_for()
                assert page.locator('.media').count() == 0
                page.locator('[data-pick="Neither"]').click(); page.locator('[data-card="flower-clips"]').wait_for()
                # The required stranger decision above used only a typed note.
                # Separately exercise native MediaRecorder with a synthetic audio stream.
                # No physical microphone is used by this automated check.
                page.locator('[data-mic]').click()
                page.wait_for_timeout(1200)
                page.wait_for_function("() => document.querySelector('[data-mic]').textContent==='Stop and add' || document.querySelector('[data-nmsg]').textContent.startsWith('Not saved')")
                assert page.locator('[data-mic]').inner_text() == 'Stop and add', (page.locator('[data-nmsg]').inner_text(), errors)
                page.wait_for_timeout(500)
                page.locator('[data-mic]').click()
                page.wait_for_function("() => document.querySelector('[data-nmsg]').textContent==='Voice note saved.'")
                page.wait_for_function('() => window.MicOutbox.pending.size===0')
                voice = [json.loads(x) for x in (root / 'voice.jsonl').read_text().splitlines()]
                assert len(voice) == 1 and Path(voice[0]['audio']).stat().st_size > 0
                page.locator('[data-pick="Use clip B"]').click()
                page.locator('.done').wait_for()
                finish = finish_check(page, root)
                shot('06-finish')
                page.locator('#always-exits a').click(); page.locator('.history article', has_text='Two flower clips').get_by_text('Use clip B', exact=True).wait_for()
                assert page.locator('.history article', has_text='Two flower clips').get_by_text('keep 3', exact=True).count() == 1
                shot('07-history')
                page.locator('input[type=search]').fill('dark green')
                assert page.locator('.history article:visible').count() == 1
                assert page.locator('audio').count() == 1
                assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
                assert not errors, errors
                browser.close()
                result = {'status': 'PASS', 'viewport': 390, 'console_errors': errors, 'typed_note': note, 'verdict': answer, 'audio_recordings': len(voice), 'finish': finish, 'microphone_source': 'synthetic Web Audio stream; no physical device claim'}
                print(json.dumps(result))
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill(); proc.wait()


def finish_check(page, root):
    page.locator('[data-finish]').wait_for()
    page.wait_for_function("() => document.documentElement.dataset.confetti === '12'")
    page.wait_for_function("() => !document.querySelector('canvas.bit')")  # the confetti is gone within a second
    rows = [json.loads(x) for x in (root / 'verdicts.jsonl').read_text().splitlines()]
    answers = [r for r in rows if r.get('verdict') != 'NOTE']
    answered = lambda: page.locator('[data-finish]').get_attribute('data-answered')
    assert answered() == '2' and len(answers) == 5, answered()  # the samples do not count
    assert page.locator('[data-finish] h1').inner_text() == '2 cards answered'
    # Two answers are too few to say anything about them.
    assert page.locator('[data-finish] .look, [data-finish] .stats, [data-finish] #next').count() == 0
    assert page.locator('a[href="/history"]').count() == 1  # one way to History, not two
    # A reload keeps the scores and does not throw the confetti again.
    page.reload(); page.locator('[data-finish]').wait_for(); page.wait_for_timeout(300)
    assert answered() == '2' and page.evaluate("() => (document.documentElement.dataset.confetti || '') === ''")
    # Reduced motion: no confetti at all.
    page.emulate_media(reduced_motion='reduce'); page.evaluate('confetti()')
    assert page.evaluate("() => document.documentElement.dataset.confetti === '0' && !document.querySelector('canvas.bit')")
    page.emulate_media(reduced_motion='no-preference')
    return {'answered': answered()}


def answer(base, card_id, option, token=None):
    """Answer one named card on a running panel at phone width, the way a person would.

    Used by the agent cold start: an agent publishes a card, this taps the answer,
    and the agent reads it back. Fails if any other card is in front of it.
    """
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(viewport={'width': 390, 'height': 844}, device_scale_factor=1)
        page = context.new_page(); page.set_default_timeout(10000); errors = []
        page.on('pageerror', lambda e: errors.append(str(e)))
        page.on('response', lambda r: errors.append(f'{r.status}: {r.url}') if r.status >= 400 else None)
        page.on('console', lambda m: errors.append(m.text) if m.type == 'error' else None)
        if token:
            page.goto(base + '/login'); page.locator('input[type=password]').fill(token)
            page.locator('form button').click(); page.wait_for_url(base + '/')
            errors.clear()  # the login page itself requests nothing that can fail after success
        else:
            page.goto(base)
        page.locator('[data-card]').first.wait_for()
        shown = page.locator('[data-card]').first.get_attribute('data-card')
        assert shown == card_id, f'Card in front is {shown}, not {card_id}.'
        sha = page.locator('[data-card]').first.get_attribute('data-shown-sha256')
        screenshot_dir = os.environ.get('PANEL_SCREENSHOTS')
        if screenshot_dir:
            Path(screenshot_dir).mkdir(parents=True, exist_ok=True)
            page.screenshot(path=str(Path(screenshot_dir) / f'{card_id}.png'), full_page=False)
        page.locator(f'[data-card="{card_id}"] [data-pick="{option}"]').click()
        page.wait_for_function('(id) => !document.querySelector(`[data-card="${id}"]`)', arg=card_id)
        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
        assert not errors, errors
        browser.close()
    result = {'status': 'PASS', 'viewport': 390, 'card': card_id, 'picked': option, 'shown_sha256': sha, 'console_errors': errors}
    print(json.dumps(result))
    return result


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser(description='Without arguments: the isolated garden check. With --base: answer one card on a running panel.')
    parser.add_argument('--base'); parser.add_argument('--answer'); parser.add_argument('--pick')
    args = parser.parse_args()
    if args.base:
        if not (args.answer and args.pick):
            parser.error('--base needs --answer CARD_ID and --pick OPTION')
        answer(args.base.rstrip('/'), args.answer, args.pick, os.environ.get('PANEL_TOKEN'))
    else:
        run()
